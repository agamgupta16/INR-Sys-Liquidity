#!/usr/bin/env python3
"""Banks' credit-deposit ratio and funding: updater. Reads official RBI pages only (rbi_site.py says where they are):
  1. Weekly Statistical Supplement, table 4: deposits, loans, investments, borrowings and cash of scheduled commercial banks
  2. the same report, table 5: repo rate, 364-day T-bill yield, and RBI's own credit-deposit ratio (used as a check)
  3. the same report, table 10: certificates of deposit
  4. the monthly release on lending and deposit rates
  5. RBI's release calendar, for the next due date
All figures are RBI's, and always the latest RBI has given for a date. RBI revises its last figure in most reports, so the
date before the newest one is taken as the new total less the change RBI prints. A report also repeats the figures of one and
two years ago; past() takes them where RBI has corrected them. A report is saved only if it passes every check in check().
Saved in site/banks.json. Rupees crore. Run: python3 update_banks.py"""
import os,re,sys,json,time,copy,subprocess,calendar,datetime as dt
from bs4 import BeautifulSoup
from rbi_site import SCRIPTS,WHERE,page
FILE='site/banks.json'; R=SCRIPTS; WSS=R+'WSSView.aspx?Id='; LIST=R+'WSSViewDetail.aspx?TYPE=Section&PARAM1=3'
LDR=R+'Pr_DataRelease.aspx?SectionID=369&DateFilter=Year'; PR=R+'BS_PressReleaseDisplay.aspx?prid='; CAL=R+'PublicationsView.aspx?Id=8326'
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"; IST=dt.timezone(dt.timedelta(hours=5,minutes=30)); D=dt.date; iso=D.fromisoformat; day=lambda n:dt.timedelta(n)
clock=lambda: dt.datetime.now(IST)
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
    x=re.sub(r'[,*#@\s()₹]','',(x or '').replace('−','-').replace('–','-')); return float(x) if re.fullmatch(r'-?\d+(\.\d+)?',x) else None
def rows(h):
    s=BeautifulSoup(h,'lxml'); return [c for c in ([txt(x) for x in tr.find_all(['td','th'],recursive=False)] for tr in s.find_all('tr') if not tr.find('table')) if any(c)]
def longdate(x):
    m=re.search(r'([A-Z][a-z]{2})[a-z]*\.? ?(\d{1,2}),? ?(\d{4})',x); return dt.datetime.strptime(' '.join(m.groups()),'%b %d %Y').date() if m else None
def issue(r,title):
    """date of the report, after making sure the page is the right table"""
    if not any(title in ' '.join(x) for x in r[:6]): raise ValueError(f'the page is not the table "{title}"')
    p=next((longdate(' '.join(x)) for x in r[:6] if 'Date :' in ' '.join(x)),None)
    if not p: raise ValueError('the report has no date')
    return p
# ------------------------------------------------------------------ readers
KEY={'1.1':'l1','1.2':'l2','1.3':'l3','2.1':'dep','2.1.1':'demand','2.1.2':'time','2.2':'bor','2.3':'oth','3':'rbi','4':'cash','4.1':'hand','4.2':'crr','5.1':'a1','5.2':'a2','5.3':'a3','5.4':'a4','6':'inv','6.1':'gsec','6.2':'oas','7':'cr','7a.1':'food','7a.2':'nonfood'}
def read_business(h):
    """table 4. Every line: [total, fortnight, year so far a year ago, year so far, 12 months a year ago, 12 months]"""
    r=rows(h); o=dict(pub=issue(r,'Scheduled Commercial Banks - Business in India'),g={},ga={}); j=' '.join(' '.join(x) for x in r[:12]); m=re.search(r'Outstanding as on (.{6,18}?\d{4})',j); o['d']=longdate(m[1]) if m else None
    if not o['d']: raise ValueError('the date of the figures was not found')
    for c in r:
        if len(c)!=7: continue
        m=re.match(r'(\d(?:\.\d)*[a-z]?(?:\.\d)?)\.? ',c[0]+' ')
        if not m: continue
        if m[1] in KEY and KEY[m[1]] not in o and num(c[1]) is not None:
            v=[num(x) for x in c[1:]]
            if None in(v[0],v[1],v[4],v[5]): raise ValueError(f'a figure on the line "{c[0]}" could not be read')
            o[KEY[m[1]]]=[None if x is None else int(x) for x in v]
        elif m[1] in('2.1a','6.1a','7.1a') and 'Growth' in c[0]: k={'2':'dep','6':'inv','7':'cr'}[m[1][0]]; o['g'].setdefault(k,num(c[6])); o['ga'].setdefault(k,num(c[5]))      # 12-month growth now, and a year ago
    miss=[k for k in KEY.values() if k not in o]+[k for k in('dep','inv','cr') if o['g'].get(k) is None]
    if miss: raise ValueError(f'lines missing from the table: {miss}')
    return o
def shortdates(r,row,pub):
    """dates in the heading above a line, such as "Dec. 15", oldest first. The first one is a year ago and is left out"""
    hd=[x for x in r[:row] if sum(bool(re.fullmatch(r'[A-Z][a-z]{2,8}\.? ?\d{1,2}',c)) for c in x)>=2]
    if not hd: raise ValueError('the dates above the rates were not found')
    out=[]
    for c in [c for c in hd[-1] if re.fullmatch(r'[A-Z][a-z]{2,8}\.? ?\d{1,2}',c)][1:]:
        m=re.match(r'([A-Z][a-z]{2})[a-z]*\.? ?(\d+)',c); y=pub.year if (dt.datetime.strptime(m[1],'%b').month,int(m[2]))<=(pub.month,pub.day) else pub.year-1; out.append(dt.datetime.strptime(f'{m[1]} {m[2]} {y}','%b %d %Y').date())
    return out
def read_ratios(h):
    """table 5: {date: RBI's own credit-deposit ratio} and {week ending: repo rate, 364-day T-bill yield}"""
    r=rows(h); pub=issue(r,'Ratios and Rates'); at=lambda s:next((k for k,x in enumerate(r) if x[0].startswith(s)),None); a,b=at('Credit-Deposit Ratio'),at('Policy Repo Rate')
    if a is None or b is None: raise ValueError('the ratio or the repo rate was not found')
    ds=shortdates(r,a,pub); own={str(d):num(v) for d,v in zip(ds,r[a][-len(ds):]) if num(v) is not None}; ws=shortdates(r,b,pub); wk={str(d):{} for d in ws}
    for k,s in (('repo','Policy Repo Rate'),('t364','364-Day Treasury Bill')):
        i=at(s)
        if i is None: raise ValueError(f'"{s}" was not found')
        for d,v in zip(ws,r[i][-len(ws):]):
            if num(v) is not None: wk[str(d)][k]=num(v)
    if not any('repo' in x for x in wk.values()) or any(not 1<v<15 for x in wk.values() for v in x.values()): raise ValueError('the rates are not plausible')
    return pub,own,wk
def read_cds(h):
    """table 10: [fortnight to, outstanding, issued, lowest rate, highest rate]"""
    r=rows(h); pub=issue(r,'Certificates of Deposit'); out=[]
    for c in r:
        d=longdate(c[0]) if len(c)==4 else None
        if not d: continue
        q=[num(x) for x in re.split(r'\s*[-–−]\s*(?=\d)',c[3])]; v=[num(c[1]),num(c[2]),q[0],q[-1]]
        if None in v or not 1<v[2]<=v[3]<20 or not 0<=v[1]<v[0]: raise ValueError(f'certificates of deposit for {c[0]} are not plausible')
        out.append([str(d),int(v[0]),int(v[1]),v[2],v[3]])
    if not out: raise ValueError('certificates of deposit were not found')
    return pub,out
MO='January|February|March|April|May|June|July|August|September|October|November|December'; ym=lambda s:dt.datetime.strptime(s,'%B %Y').strftime('%Y-%m')
def read_monthly(h):
    """average rates from the highlights: {line: {month: rate}}, this month's and RBI's revised one for the month before"""
    t=re.sub(r'\s+',' ',BeautifulSoup(h,'lxml').get_text(' ')); t=t[t.find('Date : '):][:4500]; out={}
    for q in re.split(r'\.\s+(?=[A-Z1•])|(?<=\))\s+(?=[A-Z1•])',t):
        L=q.lower(); k=None
        if 'spread' in L or 'share' in L: continue
        if 'mclr' in L and 'median' in L: k='mc'
        elif re.search('walr|lending rate',L) and 'rupee loans' in L: k='ol' if 'outstanding rupee' in L and 'fresh' not in L else 'nl' if 'fresh rupee' in L and 'outstanding' not in L else None
        elif re.search('wadtdr|deposit rate',L) and 'rupee term deposits' in L: k='od' if 'outstanding rupee' in L and 'fresh' not in L else 'nd' if 'fresh rupee' in L and 'outstanding' not in L else None
        if not k or k in out: continue
        v={ym(b):float(a) for a,b in re.findall(rf'(\d+\.\d+) per cent,? (?:in|for|during|of)? ?(?:the month of )?((?:{MO}) \d{{4}})',q)}
        if len(v)==1 and re.search('unchanged|same',L):
            for x in re.findall(rf'((?:{MO}) \d{{4}})',q): v.setdefault(ym(x),list(v.values())[0])
        if v: out[k]=v
    miss=[k for k in('nl','nd','ol','od','mc') if k not in out]
    if miss: raise ValueError(f'rates missing from the highlights: {miss}')
    if any(not 2<x<16 for v in out.values() for x in v.values()) or len({max(out[k]) for k in('nl','nd','ol','od')})>1: raise ValueError('the monthly rates are not plausible')
    return out
# ------------------------------------------------------------------ checks and saving
def close(d): return (d+day(1)).day==1 or d.day==15           # RBI reports for the 15th and the last day of the month
def after(d): return D(d.year,d.month,15) if d.day<15 else D(d.year,d.month,calendar.monthrange(d.year,d.month)[1]) if (d+day(1)).day!=1 else (d+day(1)).replace(day=15)
def check(o,own,T):
    d=o['d']; L=T['rows'][-1]
    if not close(d) or not day(4)<=o['pub']-d<=day(75): raise ValueError(f'the date {d} is not expected in a report of {o["pub"]}')
    for t,p in (('dep',('demand','time')),('inv',('gsec','oas')),('cr',('food','nonfood')),('cash',('hand','crr'))):
        for j in range(2):
            if abs(o[t][j]-sum(o[x][j] for x in p))>4: raise ValueError(f'the parts of "{t}" do not add up to the total')
    for k in('dep','inv','cr'):
        if abs(o[k][5]/(o[k][0]-o[k][5])*100-o['g'][k])>.11: raise ValueError(f'the 12-month growth of "{k}" does not fit its change')
    r=o['cr'][0]/o['dep'][0]*100; p=own.get(str(d))
    if p is None: print(f'RBI prints no credit-deposit ratio for {d} yet; the other checks still apply')
    elif abs(r-p)>.021: raise ValueError(f'loans divided by deposits is {r:.2f}, RBI prints {p}')
    if str(d)>L[0]:
        for k,i in (('dep',3),('cr',4),('inv',5)):
            was=o[k][0]-o[k][1]
            if iso(L[0])==before(d) and abs(was/L[i]-1)>.015: raise ValueError(f'the change in "{k}" does not fit the last saved total')
            if not .8<o[k][0]/L[i]<1.25: raise ValueError(f'the total of "{k}" is not plausible')
def before(d): return D(d.year,d.month,15) if (d+day(1)).day==1 else d.replace(day=1)-day(1)
def flow(o,j):
    """where the money came from and went, from one column of the table. "els" is what the table leaves out, net"""
    g=lambda *k:sum(o[x][j] for x in k); r=dict(dep=g('dep'),rbi=g('rbi'),bor=g('bor'),oth=g('oth'),cr=g('cr'),inv=g('inv'),cash=g('cash')); r['els']=r['cr']+r['inv']+r['cash']-r['dep']-r['rbi']-r['bor']-r['oth']; return r
def nearest(wk,k,d):
    c=[(abs((iso(w)-d).days),w) for w in wk if k in wk[w]]; return wk[min(c)[1]][k] if c and min(c)[0]<=11 else None
def past(X,o):
    """RBI's corrections to the same date one and two years ago, which its report repeats: total less the 12-month changes"""
    d=o['d']; KD=('dep','cr','inv')
    for n in(1,2):
        a=str(D(d.year-n,d.month,15 if d.day==15 else calendar.monthrange(d.year-n,d.month)[1])); r=next((x for x in X if x[0]==a),None)
        if not r: continue
        t=[o[k][0]-o[k][5]-(o[k][4] if n==2 else 0) for k in KD]
        if any(abs(u/v-1)>.03 for u,v in zip(t,r[3:6])): print(f'{a}: the totals RBI now gives are too far from the saved ones and are left out'); continue
        if any(abs(u-v)>5 for u,v in zip(t,r[3:6])): print(f'{a}: RBI corrected deposits by {t[0]-r[3]:+,}, loans by {t[1]-r[4]:+,}, bonds by {t[2]-r[5]:+,} crore'); r[3:6]=t      # up to 5 crore is rounding
        if n==1:
            for j,k in enumerate(KD):
                g=o['ga'].get(k); c=o[k][4]
                if g is not None and g!=r[9+j] and abs(c/(t[j]-c)*100-g)<=.11 and abs(g-r[9+j])<3: print(f'{a}: RBI corrected 12-month growth of "{k}" from {r[9+j]} to {g}'); r[9+j]=g; r[12+j]=c
def add(T,o,own,wk,i):
    """puts one checked report into the figures"""
    d=o['d']; k=str(d); X=T['rows']; row=[k,str(o['pub']),i]+[o[x][0] for x in('dep','cr','inv')]+[o[x][1] for x in('dep','cr','inv')]+[o['g'][x] for x in('dep','cr','inv')]+[o[x][5] for x in('dep','cr','inv')]+[nearest(wk,'t364',d),nearest(wk,'repo',d)]
    if k<X[-1][0]: return
    p=before(d); tot=[o[x][0]-o[x][1] for x in('dep','cr','inv')]           # what this report says the total was on the date before
    if k==X[-1][0]:                                         # same date again: keep the first report's link and rates, take corrected figures
        if row[3:15]!=X[-1][3:15]: print(f'RBI corrected its figures for {k}'); X[-1][3:15]=row[3:15]
    else:
        if X[-1][0]<str(p):                                  # a report could not be read: this one still gives the total it had
            y=min(X,key=lambda x:abs((iso(x[0])-(p-day(365))).days)); c=[a-b for a,b in zip(tot,y[3:6])]
            X.append([str(p),str(o['pub']),i]+tot+[a-b for a,b in zip(tot,X[-1][3:6])]+[round(a/b*100,1) for a,b in zip(c,y[3:6])]+c+[nearest(wk,'t364',p),nearest(wk,'repo',p)]); print(f'filled in {p} from the report for {k}')
        X.append(row); print(f"added {k}: credit-deposit ratio {o['cr'][0]/o['dep'][0]*100:.2f}")
    past(X,o); q=X[-2]
    if iso(q[0])==p and q[3:6]!=tot: print(f'{q[0]}: RBI revised deposits by {tot[0]-q[3]:+,}, loans by {tot[1]-q[4]:+,}, bonds by {tot[2]-q[5]:+,} crore'); q[3:6]=tot
    T['fort'][k]=flow(o,1); T['fort']={x:v for x,v in T['fort'].items() if iso(x)>=d-day(420)}
    p=min(T['fort'],key=lambda x:abs((iso(x)-(d-day(365))).days)); y=lambda n:o[n][0]-o[n][5]
    T['now']=dict(d=k,pd=p,f=T['fort'][k],fp=T['fort'][p] if abs((iso(p)-(d-day(365))).days)<=10 else None,y=flow(o,5),yp=flow(o,4),ya=round(y('cr')/y('dep')*100,2))
# ------------------------------------------------------------------ what is new at RBI
def new_reports(T,today,problems):
    if today<iso(T['pub'])+day(6) and T['cid']>=T['id']: return
    ids=sorted([int(x) for x in dict.fromkeys(re.findall(r'WSSView\.aspx\?Id=(\d+)',get(LIST)))][:20])       # newest 20
    if not ids: raise ValueError('the list of weekly reports could not be read')
    def page(i,j,title):       # the other tables of a report sit a few numbers after table 4
        for q in (j,j+1,j-1,j+2):
            h=get(WSS+str(i+q))
            if any(title in ' '.join(x) for x in rows(h)[:6]): return h
        raise ValueError(f'no page with the table "{title}" near {i+j}')
    def each(todo,f,what):     # a report that cannot be read is tried again on every run, until a later one is read
        bad={}
        for i in todo:
            try: f(i); bad.clear()
            except Refused: raise
            except Exception as x: bad[i]=x; print(f'{what} {i}: {x}')
        problems.extend(f'{what} {i}: {x}' for i,x in bad.items())
    def bank(i):
        o=read_business(get(WSS+str(i))); pub,own,wk=read_ratios(page(i,1,'Ratios and Rates'))
        if pub!=o['pub']: raise ValueError(f"the tables are from different reports, {o['pub']} and {pub}")
        N=copy.deepcopy(T); check(o,own,N); add(N,o,own,wk,i); N['wk'].update({w:v['repo'] for w,v in wk.items() if 'repo' in v}); N['wk']=dict(sorted(N['wk'].items())[-30:]); N.update(id=i,pub=str(o['pub'])); T.clear(); T.update(N)
    def certs(i):
        pub,c=read_cds(page(i,6,'Certificates of Deposit')); C={x[0]:x for x in T['cds']}; last=max(C)
        for x in c:
            if x[0]>last and not .5<x[1]/C[last][1]<2: raise ValueError(f'the total for {x[0]} is not plausible')
        for x in c:
            if C.get(x[0])!=x: print(('corrected' if x[0] in C else 'added')+f' certificates of deposit for {x[0]}: {x[1]:,} crore'); C[x[0]]=x
        T['cds']=[C[k] for k in sorted(C)]; T['cid']=i
    each([x for x in ids if x>T['id']],bank,'weekly report'); each([x for x in ids if x>T['cid']],certs,'certificates of deposit, report')
def new_monthly(T,today):
    last=T['rates'][-1]['m']; end=D(int(last[:4]),int(last[5:]),calendar.monthrange(int(last[:4]),int(last[5:]))[1])
    if today<end+day(56): return
    L=[(int(a['href'].split('prid=')[1]),txt(a)) for a in BeautifulSoup(get(LDR),'lxml').find_all('a',href=re.compile(r'prid=\d+$')) if 'Lending and Deposit Rates' in txt(a)]
    if not L and today.month>1: raise ValueError('the list of monthly releases could not be read')
    for p,t in sorted(L):
        if p<=T['lid']: continue
        m=read_monthly(get(PR+str(p))); M={x['m']:x for x in T['rates']}
        for k in('nl','nd','ol','od'):
            for a,v in m[k].items():
                if M.get(a,{}).get(k) not in(None,v): print(f'RBI revised {k} for {a}: {M[a][k]} to {v}')
                M.setdefault(a,dict(m=a))[k]=v
        T['mc'].update(m['mc']); T['mc']=dict(sorted(T['mc'].items())[-6:]); T['rates']=[M[a] for a in sorted(M)]; T['lid']=p; print(f'added monthly rates: {t}')
def fill_repo(T):
    for x in T['rates']:
        w=[k for k in T['wk'] if k[:7]==x['m']]
        if w and (x.get('repo') is None or x['m']>=min(T['wk'])[:7] and min(w)[8:]<='08'): x['repo']=T['wk'][max(w)]
def due(T,today):
    """next reporting date and the day RBI plans to publish it. Outside RBI's calendar the day is worked out and marked as about"""
    n=after(iso(T['rows'][-1][0])); k=str(n)
    if k not in T['cal'] and T.get('calread')!=str(today) and today.weekday() in(0,4) or not T.get('calread') or iso(T['calread'])<today-day(30):
        try:
            r=rows(get(CAL)); a=next(i for i,x in enumerate(r) if 'Analytical Accounts of the Banking Sector' in ' '.join(x)); C={}
            for x in r[a+1:]:
                if 'Advance Release Calendar of' in ' '.join(x): break
                if len(x)>=2 and longdate(x[0]) and longdate(x[1]) and len(x[0])<16 and len(x[1])<16: C[str(longdate(x[0]))]=str(longdate(x[1]))
            if len(C)>5: T['cal']=C
            T['calread']=str(today)
        except Refused: raise
        except Exception as x: print(f'release calendar not read: {x}')
    if k in T['cal'] and iso(T['cal'][k])>n: T['next']=dict(d=k,on=T['cal'][k])
    else:
        e=n+day(14 if (n.month,n.day)==(3,31) else 8); T['next']=dict(d=k,on=str(e+day((4-e.weekday())%7)),about=1)
def main():
    T=json.load(open(FILE)); now=clock(); today=now.date(); problems=[]
    for name,f in (('weekly report',lambda:new_reports(T,today,problems)),('monthly rates',lambda:new_monthly(T,today)),('release calendar',lambda:due(T,today))):
        try: f()
        except Refused as x: T['refused']=T.get('refused',0)+1; print(x); T['refused']>=6 and problems.append('RBI has refused these pages in the last six runs'); break
        except Exception as x: problems.append(f'{name}: {x}')
    else: T['refused']=0
    fill_repo(T); z=T['rows'][-1][0]; last=T['rates'][-1]['m']
    if (today-iso(T['pub'])).days>16: problems.append(f"no new weekly report since {T['pub']}")
    if after(iso(z))==iso(T['next']['d']) and (today-iso(T['next']['on'])).days>12: problems.append(f"bank figures for {T['next']['d']} were due on {T['next']['on']} and have not been read")
    if (today-iso(T['cds'][-1][0])).days>55: problems.append(f"no new certificates of deposit since {T['cds'][-1][0]}")
    if (today-D(int(last[:4]),int(last[5:]),28)).days>75: problems.append(f'no new monthly rates since {last}')
    T['updated']=now.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'); T['issues']=len(problems)
    with open(FILE+'.new','w') as f: json.dump(T,f,separators=(',',':'),ensure_ascii=False)
    os.replace(FILE+'.new',FILE)          # the old file stays until the new one is complete
    x=T['rows'][-1]; print(f"latest {x[0]}, ratio {x[4]/x[3]*100:.2f}; next {T['next']['d']} due {T['next']['on']}; certificates to {T['cds'][-1][0]}; monthly rates to {last}; {len(problems)} problems")
    if problems:
        with open('problems_banks.txt','a') as f: f.write('Bank figures:\n'+'\n'.join(problems)+'\n')
        print('PROBLEMS (the last good figures are kept):',*problems,sep='\n  ')
if __name__=='__main__': main()
