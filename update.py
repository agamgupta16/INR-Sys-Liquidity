#!/usr/bin/env python3
"""INR banking system liquidity: daily updater.
Reads one official source, RBI's "Money Market Operations" press release for each day
(www.rbi.org.in), checks that the figures add up, and adds the day to site/data.json.
    system liquidity = banks' cash with RBI - CRR requirement - RBI's net liquidity injection
All amounts are in rupees crore. Run: python3 update.py"""
import sys,re,json,time,subprocess,datetime as dt,tempfile
from collections import defaultdict
from bs4 import BeautifulSoup
FILE='site/data.json'; MM='https://www.rbi.org.in/Scripts/BS_ViewMMO.aspx'; START=dt.date(2026,11,1)
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
IST=dt.timezone(dt.timedelta(hours=5,minutes=30)); D1=dt.timedelta(1)
def curl(url,data=None,cj=None):
    c=["curl","-sS","-m","90","--retry","3","--retry-delay","3","-A",UA]+(["-b",cj,"-c",cj] if cj else [])+[url]
    for k,v in (data or {}).items(): c+=["--data-urlencode",f"{k}={v}"]
    time.sleep(0.2); r=subprocess.run(c,capture_output=True)
    if r.returncode: raise RuntimeError(f'could not fetch {url}: {r.stderr.decode()[:200]}')
    return r.stdout.decode('utf-8','ignore')
def month_index(base,y,m,pat):
    cj=tempfile.mktemp(); s=BeautifulSoup(curl(base,cj=cj),'lxml')
    d={i.get('name'):i.get('value') or '' for i in s.find_all('input',type='hidden') if i.get('name')}
    btn=[i.get('name') for i in s.find_all('input') if i.get('id')=='btn']
    d['hdnYear']=str(y); d['hdnMonth']=str(m); d[btn[0] if btn else 'btn']=''
    g=BeautifulSoup(curl(base,d,cj),'lxml'); out={}; cur=None
    for tr in g.find_all('tr'):
        tx=tr.get_text(' ',strip=True); md=re.fullmatch(r'([A-Z][a-z]{2} \d{2}, \d{4})',tx)
        if md: cur=md[1]
        for l in tr.find_all('a',href=True):
            mm=re.search(pat,l['href']); t=l.get_text(' ',strip=True)
            if mm and t and mm[1] not in out: out[mm[1]]=(cur,t)
    return out
def num(x):
    x=re.sub(r'[₹,\s*#@$]','',(x or '').replace('−','-').replace('–','-')); m=re.fullmatch(r'-?\d+(\.\d+)?%?',x); return float(x.strip('%')) if m else None
def ldate(x):
    m=re.search(r'([A-Z][a-z]+)\.? (\d{1,2}), (\d{4})',x)
    if not m: return None
    return dt.datetime.strptime(f'{m[1][:3]} {m[2]} {m[3]}','%b %d %Y').date()
def sdate(x):
    m=re.search(r'(\d{2})/(\d{2})/(\d{4})',x); return dt.date(int(m[3]),int(m[2]),int(m[1])) if m else None
def parse_mmo(h):
    s=BeautifulSoup(h,'lxml'); best=None
    for t in s.find_all('table'):
        tx=t.get_text(' ',strip=True)
        if 'Net liquidity injected' in tx and 'Cash balances with RBI' in tx and (best is None or len(tx)<len(best.get_text(' ',strip=True))): best=t
    if best is None: raise ValueError('daily table not found')
    r=dict(ops=[]); sec=typ=None
    for tr in best.find_all('tr'):
        c=[x.get_text(' ',strip=True) for x in tr.find_all(['td','th'])]; j=' '.join(c); c0=c[0] if c else ''
        if "Today's Operations" in j and 'Net' not in j: sec='today'
        elif re.search(r'II\. *Outstanding Operations',j): sec='out'
        if re.search(r'\(a\) *Repo Operation',j): typ='VRR'
        elif re.search(r'\(b\) *Reverse Repo',j): typ='VRRR'
        elif re.search(r'\bMSF\b',c0): typ='MSF'
        elif re.search(r'\bSDF\b',c0): typ='SDF'
        elif re.search(r'1\. *Fixed Rate',j): typ='FR'
        ds=[(k,sdate(x)) for k,x in enumerate(c) if sdate(x)]
        if len(ds)==2 and sec:
            nn=[n for n in (num(x) for x in c[ds[1][0]+1:]) if n is not None]; tn=[n for n in (num(x) for x in c[ds[0][0]+1:ds[1][0]]) if n is not None]
            r['ops'].append([typ,str(ds[0][1]),int(tn[0]) if tn else None,str(ds[1][1]),nn[0] if nn else 0.0,nn[1] if len(nn)>1 else None])
        v=[x for x in (num(x) for x in c) if x is not None]
        if 'Net liquidity injected from today' in j: r['today']=v[-1]
        elif 'Net liquidity injected from outstanding' in j: r['outst']=v[-1] if v else 0.0
        elif 'Net liquidity injected (outstanding' in j: r['net']=v[-1]
        elif 'Standing Liquidity Facility' in j and v: r['slf']=v[-1]
        elif 'Cash balances with RBI' in j: r['cash']=v[-1]; r['cash_dt']=str(ldate(j))
        elif 'Average daily cash reserve requirement' in j: r['req']=v[-1]
        elif re.match(r'I\. *Call Money',c0): r['wacr']=v[1] if len(v)>1 else None
    for k in ('cash','req','slf','today','outst','net'):
        if k not in r: raise ValueError(f'daily table: {k} not found')
    return r
def check_day(d,r,prev):
    e=[]; t=defaultdict(float)
    for o in r['ops']: t[o[0]]+=o[4]
    if r['cash_dt']!=str(d): e.append(f"cash date is {r['cash_dt']}")
    if abs(r['today']+r['outst']-r['net'])>1.5: e.append('today + outstanding does not equal the total')
    if abs(t['VRR']-t['VRRR']+t['MSF']-t['SDF']+t['FR']+r['slf']-r['net'])>1.5: e.append('operations do not add up to the total')
    if not 5e5<r['cash']<15e5 or not 6e5<r['req']<12e5: e.append('cash or CRR out of the plausible range')
    if prev and abs((r['cash']-r['net'])-(prev['cash']-prev['net']))>4e5: e.append('system cash moved more than 4 lakh crore in a day')
    return e

def months(a,b):
    y,m=a.year,a.month
    while (y,m)<=(b.year,b.month): yield y,m; y,m=(y,m+1) if m<12 else (y+1,1)
def main():
    T=json.load(open(FILE)); days={r['d']:r for r in T['days']}; now=dt.datetime.now(IST); problems=[]; new=0
    since=(dt.date.fromisoformat(max(days))-D1*10) if days else START; Q={}
    for y,m in months(since,now.date()+D1*0): Q.update(month_index(MM,y,m,r'prid=(\d+)'))
    # early in a month the previous day's release can be listed under either month, so `since` looks back 10 days
    if not Q: print('STOP: RBI returned an empty list. Nothing was changed.'); sys.exit(1)
    for i,(rd,t) in sorted(Q.items(),key=lambda z:int(z[0])):
        m=re.search(r'Money Market Operations as on ([A-Z][a-z]+ \d{1,2}, \d{4})',t)
        if not m: continue
        d=ldate(m[1]); k=str(d)
        if d<START or (k in days and int(i)<=int(days[k]['prid'])): continue
        try:
            h=curl(f'{MM}?prid={i}'); r=parse_mmo(h); p=days.get(str(d-D1)); e=check_day(d,r,dict(cash=p['cash'],net=p['net']) if p else None)
            if e: raise ValueError('; '.join(e))
            o=defaultdict(float)
            for x in r['ops']: o[x[0]]+=x[4]
            n=re.findall(r'Press Release\s*:\s*(20\d\d-20\d\d/\d+)',BeautifulSoup(h,'lxml').get_text(' ',strip=True))
            days[k]=dict(d=k,sys=round(r['cash']-r['req']-r['net'],2),cash=r['cash'],crr=r['req'],net=r['net'],repo=round(o['VRR']+o['FR'],2),msf=o['MSF'],slf=r['slf'],rev=o['VRRR'],sdf=o['SDF'],call=r.get('wacr'),pr=n[-1] if n else None,prid=i); new+=1
            print(f"added {k}: system liquidity {days[k]['sys']:,.0f}")
        except Exception as x: problems.append(f'{t} (prid {i}): {x}')
    rows=[days[k] for k in sorted(days)]
    json.dump(dict(updated=now.isoformat(timespec='minutes'),days=rows),open(FILE,'w'),ensure_ascii=False,indent=0)
    last=rows[-1]; print(f"latest RBI day {last['d']}: system liquidity {last['sys']:,.0f}; {new} new, {len(rows)} days in all")
    have={r['d'] for r in rows}; a=dt.date.fromisoformat(rows[0]['d']); gaps=[str(a+D1*k) for k in range((dt.date.fromisoformat(last['d'])-a).days) if str(a+D1*k) not in have]
    if gaps: print('note: no figure for',', '.join(gaps[-10:]))
    if (now.date()-dt.date.fromisoformat(last['d'])).days>6: problems.append(f"no new RBI release since {last['d']}")
    if problems: open('problems.txt','w').write('\n'.join(problems)); print('PROBLEMS (good figures were still saved):',*problems,sep='\n  ')
if __name__=='__main__': main()
