#!/usr/bin/env python3
"""CD and CP rates: updater. Source: CCIL F-TRAC's public export pages, used with CCIL's permission.
Reads four reports: new issues and trades between investors, for certificates of deposit (C) and commercial paper (P).
Every run reads the last 7 days again, so late and corrected entries are picked up.
Rates are averages weighted by amount. Nothing is estimated.
  cdcp_deals.json   deals kept for working: new issues until they mature, trades for 45 days
  site/cdcp.json    what the page shows
Run: python3 update_cdcp.py
     python3 update_cdcp.py --from 2023-01-02    once, to load the history of new issues (about 40 minutes)
     python3 update_cdcp.py --weeks 2024-12-30 2025-01-03    read some past weeks again (Monday to Friday)"""
import re,sys,json,time,subprocess,html,os,datetime as dt
from cdcp_names import group,nice
STORE='cdcp_deals.json'; FILE='site/cdcp.json'; ISS='cdcp_issuers.json'; BASE='https://www.ftrac.co.in/'; JAR='/tmp/ftrac.jar'; CT='ctl00$SuperMainContent$'
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"; IST=dt.timezone(dt.timedelta(hours=5,minutes=30)); D=dt.date; iso=D.fromisoformat; D1=dt.timedelta(1)
NEED={'PRI':['ISIN','ISIN Description','Maturity Date','Issuer','Deal Date','Trade Count','Issue Amount (Rs.)','Minimum Yield (%)','Maximum Yield (%)','WAY (%)'],'SEC':['ISIN','ISIN Description','Maturity Date','Deal Date','Trade Amount (Rs)','Traded Yield (%)']}
EDGE=[45,75,100,190,285,366]                # last day of each tenor: 1, 2, 3, 4 to 6, 7 to 9, 12 months; then over a year
SHOW_NEW,SHOW_TR,KEEP_TR=130,30,45          # days of deals on the page, and of trades kept
def tenor(n): return next((i for i,e in enumerate(EDGE) if n<=e),len(EDGE))
def days(a,b): return (iso(b)-iso(a)).days
def friday(d): d=iso(d); return str(d+dt.timedelta((4-d.weekday())%7))
# ------------------------------------------------------------------ reading F-TRAC
def curl(url,data=None):
    time.sleep(3); a=['curl','-sS','-m','120','--retry','2','--retry-delay','5','-A',UA,'-b',JAR,'-c',JAR,'-w','\n@@%{http_code}',url]
    if data is not None:
        a+=['-H','Referer: '+url]
        for k,v in data.items(): a+=['--data-urlencode',f'{k}={v}']
    r=subprocess.run(a,capture_output=True)
    if r.returncode: raise RuntimeError('F-TRAC could not be reached: '+r.stderr.decode()[:140])
    b,_,c=r.stdout.decode('utf-8-sig','replace').rpartition('\n@@')
    if c!='200': raise RuntimeError(f'F-TRAC answered with code {c}')
    return b
def hidden(n,h):
    m=re.search(r'name="%s"[^>]*?value="([^"]*)"'%n,h); return html.unescape(m[1]) if m else ''
def cells(h):
    R=[[html.unescape(re.sub(r'<[^>]+>','',c)).replace('\xa0',' ').strip() for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>',r,re.S|re.I)] for r in re.findall(r'<tr[^>]*>(.*?)</tr>',h,re.S|re.I)]; return [r for r in R if r]
FORM={}
def export(kind,seg,a,b):
    """One report for some days. F-TRAC can answer "nothing" for a week that has deals, so an empty week is read again day by day"""
    rows=attempt(kind,seg,a,b)
    if not rows and a<b:
        for n in range((b-a).days+1):
            d=a+n*D1
            if d.weekday()<5: rows+=attempt(kind,seg,d,d)
        if rows: print(f'{kind} {seg} {a}: empty as a week, {len(rows)} rows day by day')
    return rows
def attempt(kind,seg,a,b):
    """up to three tries, as F-TRAC is sometimes slow"""
    for n in range(3):
        try: return export_once(kind,seg,a,b)
        except RuntimeError as x:
            if n==2: raise
            print(f'{kind} {seg} {a}: {x}; trying again'); FORM.clear(); time.sleep(20*(n+1))
def export_once(kind,seg,a,b):
    """rows of one report for at most 7 days; an empty list if F-TRAC has none"""
    u=f'{BASE}{kind}_{seg}_MEM_TRAD_MARK_WATC_VIEW.aspx'
    if u not in FORM:
        h=curl(u)
        if 'btnExprtExcel' not in h or 'txtFrmDealDate' not in h or not hidden('__VIEWSTATE',h): raise RuntimeError(f'F-TRAC\'s {kind} {seg} page has changed')
        FORM[u]={k:hidden(k,h) for k in('__VIEWSTATE','__VIEWSTATEGENERATOR','__EVENTVALIDATION')}
    f=lambda d:d.strftime('%d/%m/%Y'); h=curl(u,{'__EVENTTARGET':'','__EVENTARGUMENT':'','__VIEWSTATEENCRYPTED':'',**FORM[u],CT+'txtFrmDealDate':f(a),CT+'txtToDealDate':f(b),CT+'ddlExport':'EXCEL',CT+'btnExprtExcel':'Export'})
    return read(h,kind,seg)
def read(h,kind,seg):
    R=cells(h)
    if not R or 'ISIN' not in R[0]:
        if 'btnExprtExcel' in h: return []          # the form again, with no file: no deals in these days
        raise RuntimeError(f'F-TRAC\'s {kind} {seg} answer could not be read')
    miss=[c for c in NEED[seg] if c not in R[0]]
    if miss: raise RuntimeError(f'F-TRAC\'s {kind} {seg} columns have changed: {", ".join(miss)}')
    return [dict(zip(R[0],r)) for r in R[1:] if len(r)==len(R[0])]
def num(x):
    try: return float(x.replace(',',''))
    except ValueError: return None
def day(x): return str(dt.datetime.strptime(x,'%d-%b-%Y').date())
def tidy(rows,kind,seg,names,old=False):
    """new issues: [date, kind, ISIN, maturity, Rs crore, rate, low, high, deals]. Trades of one paper in a day are joined into one such row"""
    k='C' if kind=='CD' else 'P'; out={}; bad=0
    for r in rows:
        try:
            d,m,i=day(r['Deal Date']),day(r['Maturity Date']),r['ISIN']
            if seg=='PRI': cr,y,lo,hi,n=num(r['Issue Amount (Rs.)']),num(r['WAY (%)']),num(r['Minimum Yield (%)']),num(r['Maximum Yield (%)']),int(num(r['Trade Count']) or 1)
            else: cr,y,n=num(r['Trade Amount (Rs)']),num(r['Traded Yield (%)']),1; lo=hi=y
            cr=cr/1e7
            if not(re.fullmatch(r'IN[A-Z0-9]{10}',i) and cr>0 and 1<y<25 and 1<lo<=hi<25 and 0<days(d,m)<1100): raise ValueError
        except (ValueError,TypeError,KeyError): bad+=1; continue
        names.setdefault(i[:7],(r.get('Issuer') or re.sub(r'\s+(\d+D\s+)?C[DP]\s+\S+\s*$','',r['ISIN Description']),k)); q=out.setdefault((d,i,m),[0,0,lo,hi,0]); q[0]+=cr; q[1]+=cr*y; q[2]=min(q[2],lo); q[3]=max(q[3],hi); q[4]+=n
    if bad: print(f'{bad} of {len(rows)} {kind} {seg} rows left out, e.g. {[x for x in rows if x][0].get("Deal Date")}')
    if bad>max(3,.05*len(rows)) and not old: raise RuntimeError(f'{bad} of {len(rows)} {kind} {seg} rows did not pass the checks')
    return [[d,k,i,m,round(q[0],2),round(q[1]/q[0],4),q[2],q[3],q[4]] for (d,i,m),q in sorted(out.items())]
# ------------------------------------------------------------------ putting it together
def merge(old,new,k,a,b,today,what):
    """replace one report's rows for the days a to b"""
    was=[r for r in old if r[1]==k and a<=r[0]<=b]; done=[r for r in was if r[0]<today]; now=[r for r in new if r[0]<today]
    if len(done)>=10 and len(now)<.7*len(done): raise RuntimeError(f'{what}: F-TRAC gave {len(now)} rows for days that had {len(done)}')
    return sorted([r for r in old if not(r[1]==k and a<=r[0]<=b)]+new)
def weeks(rows,T,since):
    """{Friday: [[kind, type, tenor, Rs crore, average rate, deals]]} for weeks ending on or after `since`"""
    G={}
    for r in rows:
        w=friday(r[0])
        if w>=since: q=G.setdefault(w,{}).setdefault((r[1],T['iss'][r[2][:7]][1],tenor(days(r[0],r[3]))),[0,0,0]); q[0]+=r[4]; q[1]+=r[4]*r[5]; q[2]+=r[8]
    return {w:[[*k,round(q[0],1),round(q[1]/q[0],4),q[2]] for k,q in sorted(g.items())] for w,g in G.items()}
def build(S,T,L,names,today):
    I={c:v for c,v in T.get('iss',{}).items()}
    for c in {r[2][:7] for r in S['new']+S['tr']}:
        if c in L: I[c]=L[c]
        elif c in names: n,k=names[c]; I[c]=[nice(n),group(k,n)]; print('new issuer, type from its name:',I[c])
    T['iss']=I; new,tr=S['new'],S['tr']; last=max(r[0] for r in new); T['asof']=last; cut=lambda n:str(iso(last)-dt.timedelta(n))
    frozen=friday(cut(28)); T['wk']={**T.get('wk',{}),**weeks(new,T,frozen)}
    T['new']=[r for r in new if r[0]>cut(SHOW_NEW)]; T['tr']=[r for r in tr if r[0]>cut(SHOW_TR)]
    live=[r for r in new if r[3]>last]; o={}; m={'C':[0]*5,'P':[0]*5}
    for r in live:
        n=days(last,r[3]); q=o.setdefault((r[1],r[2][:7]),[0,0]); q[0]+=r[4]; q[1]+=r[4]*(n<=30); m[r[1]][0 if n<=30 else 1 if n<=91 else 2 if n<=182 else 3 if n<=366 else 4]+=r[4]
    T['out']=[[*k,round(v[0],1),round(v[1],1)] for k,v in sorted(o.items(),key=lambda z:-z[1][0])]; T['mat']={k:[round(x) for x in v] for k,v in m.items()}
    used={r[2][:7] for r in T['new']+T['tr']}|{x[1] for x in T['out']}; T['iss']={c:v for c,v in I.items() if c in used}
def history_types(rows,T,L,names): return {c:L.get(c) or T['iss'].get(c) or [nice(names[c][0]),group(names[c][1],names[c][0])] for c in {r[2][:7] for r in rows}}
def check_rbi(T,S,problems):
    """RBI's total of CDs sold by banks in a fortnight, against the same days here (face value, so usually 1 to 3% more)"""
    try: c=json.load(open('site/banks.json'))['cds']
    except Exception: return
    for p,q in zip(c,c[1:]):
        if q[2] and q[0]<=T['asof'] and min(r[0] for r in S['new'])<=p[0]:
            x=sum(r[4] for r in S['new'] if r[1]=='C' and p[0]<r[0]<=q[0] and T['iss'].get(r[2][:7],['','dev'])[1]!='dev'); T['rbi']=dict(a=p[0],b=q[0],rbi=q[2],here=round(x),out=q[1])
    if T.get('rbi') and not -.05<T['rbi']['here']/T['rbi']['rbi']-1<.10: problems.append(f"CDs sold to {T['rbi']['b']}: F-TRAC {T['rbi']['here']:,}, RBI {T['rbi']['rbi']:,}")
def bills(T):
    try: e=[x for x in json.load(open('site/data.json'))['events'] if x['k']=='Treasury bills' and x.get('acc') and any(s.get('y') for s in x.get('sec',[]))]
    except Exception: return
    if e: T['tb']=[e[-1]['on'],{s['n'].split('-')[0]:s['y'] for s in e[-1]['sec'] if s.get('y')}]
def save(f,x):
    """one row a line, so a day's change stays small"""
    s=json.dumps(x,separators=(',',':'),ensure_ascii=False); s=s.replace('],[','],\n['); open(f+'.tmp','w').write(s); os.replace(f+'.tmp',f)
def fill(a,b):
    """read the new issues of some past weeks again and put them in the weekly figures"""
    T=json.load(open(FILE)); L=json.load(open(ISS)); names={}; rows=[]; a=iso(a); b=iso(b)
    while a<=b:
        for kind in('CD','CP'): rows+=tidy(export(kind,'PRI',a,min(a+6*D1,b)),kind,'PRI',names)
        a+=7*D1
    new=weeks(rows,dict(iss=history_types(rows,T,L,names)),'2000-01-01'); print({w:(len(T['wk'].get(w,[])),len(v)) for w,v in new.items()}); T['wk']=dict(sorted({**T['wk'],**new}.items())); save(FILE,T)
def main():
    S=json.load(open(STORE)); T=json.load(open(FILE)); L=json.load(open(ISS)); now=dt.datetime.now(IST); today=now.date(); problems=[]; names={}; since=sys.argv[2] if sys.argv[1:2]==['--from'] else None
    for kind,k in(('CD','C'),('CP','P')):
        for seg,key in(('PRI','new'),('SEC','tr')):
            try:
                a=min(today-6*D1,max(iso(S['to'][key+k])-6*D1,today-dt.timedelta(40))); keep=S[key]
                if since and key=='new': a=iso(since); keep=[r for r in keep if r[1]!=k]
                while a<=today:
                    b=min(a+6*D1,today); rows=export(kind,seg,a,b); keep=merge(keep,tidy(rows,kind,seg,names,bool(since)),k,str(a),str(b),str(today),f'{kind} {seg}'); a=b+D1
                S[key]=keep; S['to'][key+k]=str(today)
            except Exception as x: problems.append(str(x))
    if since and problems: sys.exit('History not loaded, nothing saved: '+'; '.join(problems))
    everything=S['new']
    S['new']=[r for r in S['new'] if r[3]>str(today-dt.timedelta(10)) or r[0]>str(today-dt.timedelta(SHOW_NEW+20))]; S['tr']=[r for r in S['tr'] if r[0]>str(today-dt.timedelta(KEEP_TR))]
    try:
        if since:
            A={}
            for x in everything: A[x[2][:7]]=A.get(x[2][:7],0)+x[4]
            for c,v in sorted(history_types(everything,T,L,names).items(),key=lambda z:-A[z[0]]):
                if c not in L: print('not on the list:',c,round(A[c]),*v,sep=' | ')
            T.update(wk=weeks(everything,dict(iss=history_types(everything,T,L,names)),since)); T['from']=min(r[0] for r in everything)
        build(S,T,L,names,today); check_rbi(T,S,problems); bills(T)
    except Exception as x: problems.append(f'CD and CP tab: {type(x).__name__} {x}'); S=None
    if S and (today-iso(T['asof'])).days>6: problems.append(f"no new CD or CP deals since {T['asof']}")
    if S: save(STORE,S)
    else: T=json.load(open(FILE))
    T['updated']=now.isoformat(timespec='minutes'); T['issues']=len(problems); save(FILE,T); print(f"CD and CP deals to {T['asof']}: {sum(r[0]==T['asof'] for r in T['new'])} new issues that day; {len(T['iss'])} issuers; {len(problems)} problems")
    if problems: open('problems_cdcp.txt','w').write('\n'.join(problems)+'\n'); print('\n'.join(problems))
if __name__=='__main__': fill(*sys.argv[2:4]) if sys.argv[1:2]==['--weeks'] else main()
