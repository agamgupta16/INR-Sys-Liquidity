#!/usr/bin/env python3
"""RBI's net short forward book: updater. Reads official RBI pages only (rbi_site.py says where they are):
  1. reserves template, monthly: the forward book by maturity (actual figures), and RBI's release calendar
  2. foreign exchange turnover, one page a week: the forwards banks' customers bought, sold and cancelled
  3. Weekly Statistical Supplement: foreign currency assets, and the euro against the dollar
Actual figures are shown as RBI prints them. Weeks after RBI's last month-end are estimated:
    change in the short book = - FPI net inflow + customers' net forward buying (less cancelled) + change in reserves
FPI flows are NSDL's, read from site/fpi.json, which update_fpi.py refreshes first. They stand in for spot dollar demand.
Reserves leave out gold and the currency effect (SHARE of assets assumed to move with the euro).
Weeks whose turnover RBI has not published yet use the average of the last FILL published weeks.
Saved in site/book.json. US$ billion unless said. Run: python3 update_book.py"""
import os,re,sys,json,time,subprocess,calendar,datetime as dt
from bs4 import BeautifulSoup
from rbi_site import SCRIPTS,WHERE,page
FILE='site/book.json'; FPI='site/fpi.json'; R=SCRIPTS; SHARE=.40; FILL=8; D7=dt.timedelta(7); D=dt.date
CAL=R+'SDDS_ViewDetails.aspx?'; TPL=R+'Bs_sddsviewhtmldetails.aspx?pg='; FXL=R+'BS_ForeignExchangeDisplay.aspx'; WSL=R+'WSSViewDetail.aspx?TYPE=Section&PARAM1=2'; WSS=R+'WSSView.aspx?Id='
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
def read_turnover(h):
    """bank customers, FCY/INR, US$ bn: bought (banks' sales) and sold (banks' purchases) as [spot, forward, cancelled]"""
    day={}; side=None
    for c in rows(h)[0]:
        j=' '.join(c).replace(' ','')
        if re.fullmatch(r'Purchases?',j): side='sold'; continue
        if re.fullmatch(r'Sales?',j): side='bought'; continue
        m=re.fullmatch(r'(\d{1,2})[-/. ](\d{1,2}|[A-Za-z]{3})[-/. ](\d{2,4})',c[0]) if c else None
        if m and side and len(c)>=13:
            mo=int(m[2]) if m[2].isdigit() else dt.datetime.strptime(m[2].title(),'%b').month; y=int(m[3]); y+=2000 if y<100 else 0
            v=[num(x) if x.strip(' -') else 0.0 for x in c[1:13]]
            if None in v: raise ValueError(f'a figure for {c[0]} could not be read')
            day.setdefault(D(y,mo,int(m[1])),{})[side]=v[:3]
    if not day or any(len(x)<2 for x in day.values()): raise ValueError('daily rows are missing')
    w={d+dt.timedelta((4-d.weekday())%7) for d in day}
    if len(w)>1: raise ValueError('the page covers more than one week')
    o={k:[round(sum(x[k][i] for x in day.values())/1e3,3) for i in range(3)] for k in('bought','sold')}
    if any(not 0<=a<2000 for k in o for a in o[k]) or o['bought'][0]<1: raise ValueError('turnover is not plausible')
    return str(w.pop()),dict(n=len(day),**o)
def read_reserves(h):
    r,s=rows(h); m=re.search(r'As on ([A-Z][a-z]+\.? \d+, ?\d{4})',txt(s)); d=longdate(m[1]) if m else None
    c=next((x for x in r if x and 'Foreign Currency Assets' in x[0] and len(x)>4),None)
    if not d or not c: raise ValueError('reserves table not found')
    v=[num(x) for x in c[1:]]
    if v[1] is None or v[3] is None or not 1e5<v[1]<1e7: raise ValueError('foreign currency assets not plausible')
    return d,round(v[1]/1e3,3),round(v[3]/1e3,3)
def read_euro(h,last):
    """{week ending: euro in dollars}, from the rupee rates RBI prints. `last` is the newest week on the page"""
    r,_=rows(h); i=next((k for k,x in enumerate(r) if x and re.match(r'Item/ ?Week Ended',x[0])),None)
    if i is None: raise ValueError('weekly rates not found')
    ds=[x for x in r[i+1] if re.match(r'[A-Z][a-z]{2}',x)] if all(re.fullmatch(r'20\d\d',x) for x in r[i][1:] if x) else r[i][1:]; out={}
    q={k:next((x for x in r[i:] if x and x[0].startswith(k)),None) for k in('INR-US','INR-Euro')}
    if None in q.values(): raise ValueError('dollar or euro rate not found')
    for j in range(1,len(ds)):       # the first column is a year ago
        m=re.match(r'([A-Z][a-z]{2})[a-z]*\.? ?(\d+)',ds[-j]); a,b=(num(q[k][-j]) for k in('INR-US','INR-Euro')); y=last.year
        d=dt.datetime.strptime(f'{m[1]} {m[2]} {y}','%b %d %Y').date(); d=d if d<=last+D7 else d.replace(year=y-1)
        if a and b and .8<b/a<1.6: out[d]=b/a
    if last not in out: raise ValueError(f'no rate for {last}')
    return out
# ------------------------------------------------------------------ estimate
def nearest_friday(d): return d+dt.timedelta(3)-dt.timedelta((d+dt.timedelta(3)-D(2024,1,5)).days%7)
def net(x): b,s=x['bought'],x['sold']; return round(sum(b[1:])-sum(s[1:]),3)      # forwards only: new, less cancelled
def flows():
    """{week ending: FPI net inflow, US$ bn} and the latest NSDL report date"""
    F=json.load(open(FPI)); o={}
    for x in F['days']:
        d=iso(x['d']); w=str(d+dt.timedelta((4-d.weekday())%7)); o[w]=o.get(w,0)+(x['sec']+x['pri']+x['debt'])/1e3
    return o,iso(F['asof'])
def steps(T,P,a,b,fill=True):
    """week by week between two Fridays (a excluded, b included)"""
    W=T['weeks']; done=[net(W[k]) for k in sorted(W) if 'bought' in W[k]]; av=round(sum(done[-FILL:])/len(done[-FILL:]),3); out=[]; w=a+D7
    while w<=b:
        x,p=W.get(str(w)),W.get(str(w-D7))
        if not x or not p or 'fca' not in x or 'fca' not in p or 'eu' not in x: raise ValueError(f'reserves or euro rate missing for the week to {w}')
        known='bought' in x
        if not known and not fill: raise ValueError(f'turnover missing for {w}')
        if str(w) not in P: raise ValueError(f'FPI flows missing for the week to {w}')
        f=round(P[str(w)],3); c=net(x) if known else av; ch=round(x['fca']-p['fca'],3); fx=round(SHARE*p['fca']*x['eu'],3)
        out.append(dict(w=str(w),fpi=f,fwd=c,known=known,res=ch,fx=fx,chg=round(c-f+ch-fx,3))); w+=D7
    return out
def estimate(T):
    B=T['book']; last=B[-1]; hi=max(iso(k) for k in T['weeks'] if 'fca' in T['weeks'][k]); P,asof=flows()
    while hi>asof: hi-=D7          # wait for NSDL if its reports stop before the week ends
    run=last['net']; T['est']=steps(T,P,nearest_friday(iso(last['d'])),hi)
    for x in T['est']: run=round(run+x['chg'],3); x['net']=run
    miss=[]
    for p,q in zip(B,B[1:]):          # the same sum on months RBI has published
        try: miss.append(round(sum(x['chg'] for x in steps(T,P,nearest_friday(iso(p['d'])),nearest_friday(iso(q['d'])),False))-(q['net']-p['net']),3))
        except ValueError: pass
    miss=miss[-12:]; T['past']=dict(n=len(miss),size=round(sum(map(abs,miss))/len(miss),2),lean=round(sum(miss)/len(miss),2),high=sum(x>0 for x in miss)) if miss else None
    for p,q in zip([None]+B,B):
        q['matured']=round(-(p['s'][0]+p['l'][0])/1e3,3) if p else None; q['new']=round(q['net']-p['net']+q['matured'],3) if p else None
    T['share']=SHARE; T['fill']=FILL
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
def new_turnover(T,today,problems):
    seen={x.get('pg'):x.get('rev') for x in T['weeks'].values()}; floor=today-dt.timedelta(120); n=0
    for a in BeautifulSoup(get(FXL),'lxml').find_all('a',href=re.compile(r'ForeignExchangeDisplay.*prid=\d+')):
        t=txt(a); p=int(re.search(r'prid=(\d+)',a['href'])[1]); rev=bool(re.search('revised',t,re.I)); e=re.findall(r'[A-Z][a-z]+ \d+, ?\d{4}',t); n+=1
        if not e or longdate(e[-1])<floor or (p in seen and bool(seen[p])==rev): continue
        try:
            w,x=read_turnover(get(f'{FXL}?prid={p}')); old=T['weeks'].get(w,{})
            if old.get('pg') and old['pg']>p: continue
            print('corrected' if 'bought' in old else 'added',f'turnover for the week to {w}: net forward buying {net(x):+.2f}'); T['weeks'].setdefault(w,{}).update(x,pg=p,rev=rev)
        except Refused: raise
        except Exception as x: problems.append(f'turnover page {p}, "{t}": {x}')
    if not n: raise ValueError("RBI's list of turnover pages could not be read")
def new_reserves(T,today):
    W=T['weeks']; last=max(iso(k) for k in W if 'fca' in W[k] and 'eu' in W[k])
    if today<last+D7: return
    ids=[int(i) for i in dict.fromkeys(re.findall(r'WSSView\.aspx\?Id=(\d+)',get(WSL)))][:12]
    if not ids: raise ValueError('list of weekly supplements could not be read')
    todo=[]
    for i in ids:
        if i<=max(x.get('rid',0) for x in W.values()): break
        todo.append(i)
    for i in reversed(todo):
        d,v,ch=read_reserves(get(WSS+str(i))); eu=None
        for j in(3,2,4,1,5):       # the page with rates sits a few numbers after the reserves page
            h=get(WSS+str(i+j))
            if 'INR-Euro' in h: eu=read_euro(h,d); break
        if not eu: raise ValueError(f'no page with the euro rate for {d}')
        p=str(d-D7)
        if p in W and 'fca' in W[p] and abs(v-ch-W[p]['fca'])>.0021: print(f"corrected reserves for {p}: {W[p]['fca']} to {v-ch:.3f}"); W[p]['fca']=round(v-ch,3)
        if p not in W or 'fca' not in W[p]: W.setdefault(p,{})['fca']=round(v-ch,3)
        if d-D7 not in eu: raise ValueError(f'no euro rate for the week before {d}')
        W.setdefault(str(d),{}).update(fca=v,eu=round(eu[d]/eu[d-D7]-1,6),rid=i); print(f'added reserves for {d}: {v:.2f}, change {ch:+.2f}')
def main():
    T=json.load(open(FILE)); now=dt.datetime.now(IST); today=now.date(); problems=[]
    for name,f in(('forward book',lambda: new_books(T,today)),('turnover',lambda: new_turnover(T,today,problems)),('reserves',lambda: new_reserves(T,today))):
        try: f()
        except Refused as x: T['refused']=T.get('refused',0)+1; print(x); T['refused']>=6 and problems.append('RBI has refused these pages in the last six runs'); break
        except Exception as x: problems.append(f'{name}: {x}')
    else: T['refused']=0
    W=T['weeks']; hi=lambda k: max(iso(w) for w in W if k in W[w])
    if (today-hi('fca')).days>16: problems.append(f"no new weekly reserves since {hi('fca')}")
    if (today-hi('bought')).days>50: problems.append(f"no new turnover since {hi('bought')}")
    if T.get('next') and (today-iso(T['next']['on'])).days>5: problems.append(f"RBI's book for {T['next']['d']} was due on {T['next']['on']} and has not been read")
    if not T.get('next') and (today-iso(T['book'][-1]['d'])).days>70: problems.append('the next release date is not known')
    try: estimate(T)
    except Exception as x: problems.append(f'estimate: {x}')
    T['weeks']=dict(sorted(W.items())); T['updated']=now.isoformat(timespec='minutes'); T['issues']=len(problems)
    json.dump(T,open(FILE,'w'),indent=0); e=T['est'][-1] if T.get('est') else None
    print(f"RBI's last book {T['book'][-1]['d']}: {T['book'][-1]['net']:.1f}"+(f"; estimate for {e['w']}: {e['net']:.1f}" if e else '')+f"; past months {T['past']}")
    if problems: open('problems_book.txt','w').write('\n'.join(problems)); print('PROBLEMS (the last good figures are kept):',*problems,sep='\n  ')
if __name__=='__main__': main()
