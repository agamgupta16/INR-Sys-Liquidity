#!/usr/bin/env python3
"""FPI flows: daily updater. Reads NSDL's FPI Monitor archive only:
  https://www.fpi.nsdl.co.in/web/Reports/Archive.aspx
Asked for a date, that page gives every daily report of the month up to that date, plus NSDL's own month total.
Kept, in US$ million net: equity on the exchanges (sec), equity in the primary market (pri), debt (General + VRR + FAR).
Each day must add up to NSDL's own totals, and the days must add up to NSDL's month total, or nothing is saved.
Every run re-reads the current month, and the previous one early in a month, so NSDL's corrections are picked up.
Months with no daily figures yet are loaded too. Run: python3 update_fpi.py"""
import re,json,time,sys,datetime as dt,calendar
import requests
from bs4 import BeautifulSoup
FILE='site/fpi.json'; URL='https://www.fpi.nsdl.co.in/web/Reports/Archive.aspx'; FIRST='2024-01'; GAP=6
IST=dt.timezone(dt.timedelta(hours=5,minutes=30))
S=requests.Session(); S.headers['User-Agent']='Mozilla/5.0 (compatible; INR-Sys-Liquidity/1.0; +https://agamgupta16.github.io/INR-Sys-Liquidity/)'
class Refused(RuntimeError): pass
def ask(method,**k):
    for n in range(3):
        time.sleep(GAP*(1+4*n))
        try: r=S.request(method,URL,timeout=90,**k)
        except requests.RequestException as x: err=x; continue
        if r.status_code in(401,403,418,429): raise Refused(f'NSDL refused the page (code {r.status_code})')   # never pushed or worked around
        if r.ok: r.encoding='utf-8'; return r.text
        err=f'code {r.status_code}'
    raise RuntimeError(f'NSDL page could not be read: {err}')
def report(d):
    s=BeautifulSoup(ask('GET'),'lxml'); f={i['name']:i.get('value') or '' for i in s.find_all('input',type='hidden') if i.get('name')}
    if 'hdnDate' not in f: raise ValueError('NSDL changed its archive page: date box not found')
    x=d.strftime('%d-%b-%Y'); f.update({'__EVENTTARGET':'btnSubmit1','__EVENTARGUMENT':'','hdnDate':x,'txtDate':x}); return ask('POST',data=f)
def num(x):
    x=x.replace(',','').strip(); m=re.fullmatch(r'\(?-?\d+(\.\d+)?\)?',x)
    return None if not m else (-1 if x[0]=='(' else 1)*float(x.strip('()'))
def parse(h):
    """{date or 'Total for ...': {(category, route): (net rupees crore, net US$ mn), 'rate': r}}"""
    out={}; cur=cat=None
    for tr in BeautifulSoup(h,'lxml').find_all('tr'):
        if tr.find('table'): continue
        c=[re.sub(r'\s+',' ',x.get_text(' ',strip=True)) for x in tr.find_all(['td','th'],recursive=False)]
        if out and 'Derivative' in ' '.join(c): break          # futures and options start here: not used
        if not c: continue
        if re.fullmatch(r'\d{2}-[A-Z][a-z]{2}-\d{4}',c[0]): cur=str(dt.datetime.strptime(c[0],'%d-%b-%Y').date()); out[cur]={}; cat=None; c=c[1:]
        elif re.match(r'Total for',c[0]): cur=c[0].strip(' *'); out[cur]={}; cat=None; c=c[1:]
        if cur is None or not c: continue
        m=re.search(r'Rs\.? ?(\d+\.\d+)',c[-1])
        if m: out[cur]['rate']=float(m[1]); c=c[:-1]
        if re.match(r'(Equity|Debt|Hybrid|Mutual|AIF)',c[0]) and not re.search('schemes$',c[0]): cat=c[0]; c=c[1:]
        v=[num(x) for x in c[1:]]
        if len(v)==4 and None not in v: out[cur][('all','Total') if c[0]=='Total' else (cat,c[0])]=(v[2],v[3])
    return out
def pick(b,name):
    g=lambda cat,route: next((v for (k) ,v in b.items() if isinstance(k,tuple) and k==(cat,route)),None)
    e=[g('Equity',r) for r in('Stock Exchange','Primary market & others','Sub-total')]; debts=[v for k,v in b.items() if isinstance(k,tuple) and (k[0] or '').startswith('Debt') and k[1]=='Sub-total']; t=b.get(('all','Total'))
    if None in e or not debts or t is None: raise ValueError(f'{name}: some lines are missing on NSDL\'s page')
    subs=[v for k,v in b.items() if isinstance(k,tuple) and k[1]=='Sub-total']
    for i,tol in((0,.06),(1,.06)):
        if abs(e[0][i]+e[1][i]-e[2][i])>tol or abs(sum(x[i] for x in subs)-t[i])>tol: raise ValueError(f'{name}: lines do not add up to NSDL\'s total')
    return dict(sec=e[0][1],pri=e[1][1],debt=round(sum(x[1] for x in debts),2)),e[2]
def month(m,today):
    """all daily reports of month m that NSDL has published"""
    y,k=map(int,m.split('-')); d=min(today,dt.date(y,k,calendar.monthrange(y,k)[1]))
    for _ in range(8):          # weekends and holidays may give an empty page: step back
        b=parse(report(d)); days=sorted(x for x in b if x.startswith(m))
        if days: break
        d-=dt.timedelta(1)
        if str(d)[:7]!=m: return []
    else: raise ValueError(f'{m}: no daily reports found')
    out=[]
    for x in days:
        v,e=pick(b[x],x); r=b[x].get('rate')
        if not r or not 50<r<200: raise ValueError(f'{x}: exchange rate missing')
        if abs(e[0]*10/r-e[1])>.05: raise ValueError(f'{x}: rupees and dollars do not match')
        out.append(dict(d=x,rate=r,**v))
    t=[k for k in b if re.match(r'Total for '+calendar.month_name[k_(m)],k)]
    if not t: raise ValueError(f'{m}: NSDL\'s month total not found')
    v,_=pick(b[t[0]],m+' total')
    for c in v:
        if abs(sum(x[c] for x in out)-v[c])>.02*len(out)+.05: raise ValueError(f'{m}: days do not add up to NSDL\'s month total ({c})')
    return out
def k_(m): return int(m[5:])
def main():
    T=json.load(open(FILE)); now=dt.datetime.now(IST); today=now.date(); problems=[]; D={r['d']:r for r in T['days']}; M={r['m']:r for r in T['months']}
    this=str(today)[:7]; last=str(today.replace(day=1)-dt.timedelta(1))[:7]; allm=[f'{y}-{k:02d}' for y in range(2024,today.year+1) for k in range(1,13) if FIRST<=f'{y}-{k:02d}'<=this]
    have={d[:7] for d in D}; todo=[this]+([last] if today.day<=10 else [])+[m for m in reversed(allm) if m not in have and m not in(this,last)]+([last] if last not in have and today.day>10 else [])
    for m in dict.fromkeys(todo):
        try:
            new=month(m,today); old={d for d in D if d[:7]==m}
            if not new: print(m,'no report yet'); continue
            gone=old-{x['d'] for x in new}
            if gone: raise ValueError(f'{m}: NSDL\'s page lacks {len(gone)} days read earlier')
            for x in new:
                if D.get(x['d'])!=x: print('corrected' if x['d'] in D else 'added',x['d'],*(f"{c} {x[c]:,.2f}" for c in('sec','pri','debt')))
                D[x['d']]=x
            M[m]=dict(m=m,**{c:round(sum(x[c] for x in new),2) for c in('sec','pri','debt')}); print(m,len(new),'days',M[m])
        except Refused as x: problems.append(str(x)); break
        except Exception as x: problems.append(f'FPI {m}: {x}')
    T['days']=[D[d] for d in sorted(D)]; T['months']=[M[m] for m in sorted(M)]; T['asof']=T['days'][-1]['d']
    if (today-dt.date.fromisoformat(T['asof'])).days>6: problems.append(f"no new NSDL report since {T['asof']}")
    T['updated']=now.isoformat(timespec='minutes'); T['issues']=len(problems)
    json.dump(T,open(FILE,'w'),indent=0); print('latest NSDL report',T['asof'],'|',len(D),'days in',len(M),'months')
    if problems: open('problems_fpi.txt','w').write('\n'.join(problems)+'\n'); print('PROBLEMS (good figures were kept):',*problems,sep='\n  ')
if __name__=='__main__': main()
