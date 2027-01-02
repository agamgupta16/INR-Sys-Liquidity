#!/usr/bin/env python3
"""RBI's reserves and net short forward book: updater. Reads official RBI pages only (rbi_site.py says where they are):
  1. Weekly Statistical Supplement, every Friday: total reserves, foreign currency assets, gold, SDRs, IMF position
  2. reserves template, monthly: the forward book by maturity, and RBI's release calendar
Nothing is estimated. Every figure is RBI's, or a plain sum or difference of RBI's.
Saved in site/reserves.json. Weekly reserves and maturities are in US$ million, `net` is in US$ billion. Run: python3 update_reserves.py"""
import os,re,sys,json,time,subprocess,calendar,datetime as dt
from bs4 import BeautifulSoup
from rbi_site import SCRIPTS,WHERE,page
FILE='site/reserves.json'; R=SCRIPTS; D7=dt.timedelta(7); D=dt.date; KEYS=('tot','fca','gold','sdr','imf')
CAL=R+'SDDS_ViewDetails.aspx?'; TPL=R+'Bs_sddsviewhtmldetails.aspx?pg='; WSL=R+'WSSViewDetail.aspx?TYPE=Section&PARAM1=2'; WSS=R+'WSSView.aspx?Id='
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"; IST=dt.timezone(dt.timedelta(hours=5,minutes=30)); iso=D.fromisoformat
class Refused(RuntimeError): pass
def get(url):
    time.sleep(4); r=subprocess.run(['curl','-sSfL','-m','90','--retry','2','--retry-delay','5','-A',UA,*WHERE,url],capture_output=True); e=r.stderr.decode()
    if r.returncode==22 and re.search(r'error: (403|418|429)',e): raise Refused(f'RBI refused {url}. The next run carries on')
    if r.returncode: raise RuntimeError(f'could not fetch {url}: {e[:160]}')
    h=page(r.stdout.decode('utf-8','ignore'),url)
    if 'Unauthorised Access' in h: raise Refused(f'RBI refused {url}. The next run carries on')
    return h
txt=lambda x: re.sub(r'\s+',' ',x.get_text(' ',strip=True))
def num(x):
    x=(x or '').replace(',','').replace('−','-').strip(); return float(x) if re.fullmatch(r'-?\d+(\.\d+)?',x) else None
def rows(h):
    s=BeautifulSoup(h,'lxml'); return [[txt(c) for c in tr.find_all(['td','th'],recursive=False)] for tr in s.find_all('tr') if not tr.find('table')],s
def longdate(x):
    m=re.search(r'([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}),? ?(\d{4})',x); return dt.datetime.strptime(f'{m[1]} {m[2]} {m[3]}','%b %d %Y').date() if m else None
# ------------------------------------------------------------------ readers
def read_template(h):
    """forward book, US$ mn: short and long by maturity, and the net part over one year"""
    s=BeautifulSoup(h,'lxml'); [z.decompose() for z in s(['script','style'])]
    rs=[c for c in ([txt(x) for x in tr.find_all(['td','th'],recursive=False)] for tr in s.find_all('tr')) if any(c)]; o={}; side=None
    i=next((k for k,r in enumerate(rs) if len(r[0])<400 and re.match(r'2\. Aggregate short and long positions',r[0])),None)
    if i is None: raise ValueError('forward section not found')
    for r in rs[i+1:i+14]:
        l=r[0].lower(); v=num(r[-1]) if len(r)>1 else None
        if 'short position' in l: side='s'
        elif 'long position' in l: side='l'
        elif l.startswith('3. other'): break
        k='t' if 'position' in l or l.startswith('total') else '1' if l.startswith('up to 1 m') else '3' if 'up to 3 m' in l else '12' if 'up to 1 y' in l else None
        if side and k and v is not None: o[side+k]=-abs(v) if side=='s' else abs(v)       # sign from RBI's heading: its November 2026 page left out the minus on short positions
    y=next((num(r[-1]) for r in rs if r[0].lower().startswith('(f) derivatives') and len(r)>1),None); m=re.search(r'\(approximate market value\)[ \d]*([A-Z][a-z]+) ?,? ?(\d{4})',' '.join(' '.join(r) for r in rs[:14]))
    if y is None or not m: raise ValueError('over-one-year line or month not found')
    S=[o.get('s'+k,0.0) for k in('1','3','12')]; G=[o.get('l'+k,0.0) for k in('1','3','12')]
    for a,t in((S,o.get('st')),(G,o.get('lt'))):
        if t is not None and abs(sum(a)-t)>1.5: raise ValueError(f'maturities add to {sum(a):,.0f}, RBI total is {t:,.0f}')
    k=dt.datetime.strptime(m[1][:3]+m[2],'%b%Y'); net=round(-(sum(S)+sum(G)+y)/1e3,3)
    if any(x>0 for x in S) or any(x<0 for x in G) or not -2000<net<2000: raise ValueError(f'net short {net} is not plausible')
    return dict(d=str(D(k.year,k.month,calendar.monthrange(k.year,k.month)[1])),s=S,l=G,y=y,net=net)
NAMES=dict(tot='Total Reserves',fca='Foreign Currency Assets',gold='Gold',sdr='SDRs',imf='Reserve Position in the IMF')
def read_reserves(h):
    """one weekly page: level, and RBI's own change over the week, since end-March and over the year, US$ mn"""
    r,s=rows(h); m=re.search(r'As on ([A-Z][a-z]+\.? \d+, ?\d{4})',txt(s)); d=longdate(m[1]) if m else None
    f=re.search(r'End-? ?March,? (\d{4})',txt(s)); o=dict(d=str(d),fy=int(f[1]) if f else None,now={},wk={},ytd={},yr={})
    for k,name in NAMES.items():
        c=next((x for x in r if x and re.match(r'[\d. ]*'+re.escape(name),x[0]) and len(x)>4),None)
        if not d or not c: raise ValueError(f'reserves table not found: {name}')
        v=[num(x) for x in c[1:]]+[None]*8; o['now'][k],o['wk'][k],o['ytd'][k],o['yr'][k]=v[1],v[3],v[5],v[7]
        if v[1] is None or v[3] is None: raise ValueError(f'{name} could not be read')
    for k in('now','wk'):
        if abs(o[k]['tot']-sum(o[k][j] for j in KEYS[1:]))>3: raise ValueError(f'the four parts do not add up to total reserves on {d} ({k})')
    if not 1e5<o['now']['tot']<1e7: raise ValueError('total reserves not plausible')
    return o
# ------------------------------------------------------------------ what is new at RBI
def new_books(T,today):
    if T.get('next') and today<iso(T['next']['on']): return
    s=BeautifulSoup(get(CAL+'ID=7'),'lxml'); ids=[]
    for a in s.find_all('a',href=re.compile(r'SDDSID=\d+')):
        i=int(re.search(r'SDDSID=(\d+)',a['href'])[1])
        if 'Template' in txt(a) and i not in ids: ids.append(i)
    have={b['d'] for b in T['book']}; last=max(have); plan=[]
    for i in sorted(ids)[-2:]:
        for tr in BeautifulSoup(get(f'{CAL}SDDSID={i}&ID=7'),'lxml').find_all('tr'):
            td=tr.find_all('td',recursive=False)
            if len(td)!=2 or not longdate(txt(td[0])) or not longdate(txt(td[1])): continue
            ref,on=longdate(txt(td[0])),longdate(txt(td[1])); a=tr.find('a',href=re.compile('pg=IMF',re.I)); plan.append((ref,on))
            if a and str(ref)>last:
                f=re.search(r'pg=([^&]+)',a['href'],re.I)[1]; b=read_template(get(TPL+f))
                if b['d']!=str(ref): raise ValueError(f"RBI's page for {ref} shows {b['d']}")
                y0=T['book'][-1]['y']
                if b['y']*y0<0 and min(abs(b['y']),abs(y0))>20000: raise ValueError(f"the over-one-year line for {ref} changed sign, {y0:,.0f} to {b['y']:,.0f}")
                T['book'].append(dict(b,on=str(on),pg=f)); T['book'].sort(key=lambda x:x['d']); have.add(b['d']); print(f"added RBI's book for {ref}: net short {b['net']:.1f}")
    if not plan: raise ValueError("RBI's release calendar could not be read")
    nx=min((p for p in plan if str(p[0])>max(have)),default=None); T['next']=dict(d=str(nx[0]),on=str(nx[1])) if nx else None
def new_reserves(T,today):
    W=T['weeks']; last=max(D.fromisoformat(k) for k in W)
    if today<last+D7: return
    ids=[int(i) for i in dict.fromkeys(re.findall(r'WSSView\.aspx\?Id=(\d+)',get(WSL)))][:12]
    if not ids: raise ValueError('list of weekly supplements could not be read')
    for i in sorted(i for i in ids if i>T['latest']['rid']): add_week(T,read_reserves(get(WSS+str(i))),i)
def add_week(T,x,i):
    W=T['weeks']; d=D.fromisoformat(x['d']); p=str(d-D7)
    if x['d']<=T['latest']['d']: raise ValueError(f"page {i} is for {x['d']}, which is not newer than {T['latest']['d']}")
    before={k:x['now'][k]-x['wk'][k] for k in KEYS}        # last week as RBI sees it now
    if p not in W: W[p]=before
    elif any(abs(before[k]-W[p][k])>2 for k in KEYS): print(f"corrected reserves for {p}: {W[p]['tot']:,.0f} to {before['tot']:,.0f}"); W[p]=before
    W[x['d']]=x['now']; T['latest']=dict(x,rid=i); print(f"added reserves for {d}: {x['now']['tot']/1e3:.1f}, change {x['wk']['tot']/1e3:+.1f}")
def main():
    T=json.load(open(FILE)); now=dt.datetime.now(IST); today=now.date(); problems=[]; iso=D.fromisoformat
    for name,f in(('reserves',new_reserves),('forward book',new_books)):
        try: f(T,today)
        except Refused as x: T['refused']=T.get('refused',0)+1; print(x); T['refused']>=6 and problems.append('RBI has refused these pages in the last six runs'); break
        except Exception as x: problems.append(f'{name}: {x}')
    else: T['refused']=0
    if (today-iso(T['latest']['d'])).days>16: problems.append(f"no new weekly reserves since {T['latest']['d']}")
    if T.get('next') and (today-iso(T['next']['on'])).days>5: problems.append(f"RBI's book for {T['next']['d']} was due on {T['next']['on']} and has not been read")
    if not T.get('next') and (today-iso(T['book'][-1]['d'])).days>70: problems.append('the next release date is not known')
    T['weeks']=dict(sorted(T['weeks'].items())); T['updated']=now.isoformat(timespec='minutes'); T['issues']=len(problems)
    json.dump(T,open(FILE,'w'),indent=0); b=T['book'][-1]; print(f"reserves {T['latest']['d']}: {T['latest']['now']['tot']/1e3:.1f}; forward book {b['d']}: {b['net']:.1f}; {len(T['weeks'])} weeks, {len(T['book'])} months")
    if problems: open('problems_reserves.txt','w').write('\n'.join(problems)+'\n'); print('\n'.join(problems))
if __name__=='__main__': main()
