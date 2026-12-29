#!/usr/bin/env python3
"""CPI inflation: updater. Reads MoSPI's open data service (api.mospi.gov.in), consumer price index, base 2024=100, All India.
MoSPI releases a month's CPI at 4 PM on the 12th of the next month, or on the next working day.
cpi_items.json   the 358 items: official weight, goods or services, and the bucket each one belongs to
cpi_index.json   every index read so far
site/cpi.json    what the page shows, worked out from the two files above
Headline, food and the official divisions are MoSPI's own indices. Core, goods, services and the food groups are weighted averages
of the item indices. A month is saved only if it passes every check in check().
MoSPI is asked once a day, at 4:30 PM, from the 10th until the month's data is in. After that it is not asked again until next month.
A look that was missed or got no answer is made up for by the next ordinary run.
RBI's inflation projections come from its Monetary Policy Statement and always carry the date of that policy.
Run: python3 update_cpi.py          brings the page up to date
     python3 update_cpi.py --wait   the same, but waits for 4:30 PM first if that is less than 90 minutes away"""
import json,os,re,subprocess,sys,time,datetime as dt
API='https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2024&Format=JSON&limit=100&state_code=1'; UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
ITEMS,STORE,OUT,BANKS,NEWS='cpi_items.json','cpi_index.json','site/cpi.json','site/banks.json','site/data.json'
IST=dt.timezone(dt.timedelta(hours=5,minutes=30)); clock=lambda:dt.datetime.now(IST); nap=time.sleep
MN='January February March April May June July August September October November December'.split()
def fetch(url):
    r=subprocess.run(['curl','-sSf','-m','60','--retry','3','--retry-delay','3','-A',UA,url],capture_output=True,text=True)
    if r.returncode: raise RuntimeError(f'MoSPI did not answer: {r.stderr.strip()[:150]}')
    return r.stdout
def rows(q):
    out=[]; p=1
    while True:
        j=json.loads(fetch(API+q+f'&page={p}'))
        if 'data' not in j: raise ValueError(f'unexpected answer from MoSPI: {str(j)[:150]}')
        out+=j['data']; last=j['meta_data']['totalPages']
        if p>=last or not j['data']: break
        p+=1; nap(.8)
    if len(out)!=j['meta_data']['totalRecords']: raise ValueError(f"MoSPI lists {j['meta_data']['totalRecords']} rows, {len(out)} were read")
    return out
shift=lambda m,k:(lambda n:f'{n//12}-{n%12+1:02}')(int(m[:4])*12+int(m[5:])-1+k)
num=lambda x:None if x in(None,'','-','NA') else float(x)
def general(m):
    """headline for rural, urban and combined, or None if the month is not out yet"""
    q=f"&series=Current&year={m[:4]}&month_code={int(m[5:])}"; r=[x for x in rows(q+'&division_code=0') if x['code'] is None and x['division']=='CPI (General)']
    if not r: return None
    g={x['sector'][0]:[num(x['index']),num(x['inflation'])] for x in r if x['year']==m[:4] and x['month']==MN[int(m[5:])-1]}
    if set(g)!=set('RUC'): raise ValueError(f'the headline for {m} is incomplete')
    return g
def month(m):
    """{code: [index, inflation]} for every line of the combined index"""
    o={}
    for x in rows(f"&series=Current&year={m[:4]}&month_code={int(m[5:])}&sector_code=3"):
        if x['year']!=m[:4] or x['month']!=MN[int(m[5:])-1] or x['sector']!='Combined' or x['state']!='All India': raise ValueError(f'MoSPI returned other data than {m}, All India, combined')
        c=x['code'] or '00'
        if c in o: raise ValueError(f'the code {c} appears twice')
        o[c]=[num(x['index']),num(x['inflation'])]
    return o
def check(m,o,g,S,I):
    lost=[i[1] for i in I if i[0] not in o or o[i[0]][0] is None]; new=set(o)-set(S['codes'])
    if lost: raise ValueError(f'{len(lost)} items are missing, such as {lost[:3]}')
    if new: raise ValueError(f'MoSPI has new lines that have no bucket yet: {sorted(new)[:5]}')
    if o['00'][0]!=g['C'][0]: raise ValueError('the headline differs between two readings')
    if any(v[0] is None or not 10<v[0]<3000 for v in o.values()): raise ValueError('an index is missing or not plausible')
    w=sum(i[2]*o[i[0]][0] for i in I)/sum(i[2] for i in I)
    if abs(w-o['00'][0])>.03: raise ValueError(f"the 358 items add up to {w:.3f}, MoSPI's headline is {o['00'][0]}")
    p,y=shift(m,-1),shift(m,-12)
    if p in S['idx'] and abs(o['00'][0]/S['idx'][p]['00']-1)>.05: raise ValueError('the headline moved by more than 5% in a month')
    if y in S['idx'] and o['00'][1] is not None and abs((o['00'][0]/S['idx'][y]['00']-1)*100-o['00'][1])>.02: raise ValueError(f"the headline inflation worked out does not match MoSPI's {o['00'][1]}")
def save(m,o,g,S):
    if m in S['idx']:
        d=[c for c in o if S['idx'][m].get(c)!=o[c][0]]
        if d: print(f'MoSPI revised {len(d)} lines for {m}, headline {S["idx"][m]["00"]} to {o["00"][0]}')
    S['idx'][m]={c:v[0] for c,v in o.items()}; S['pub'][m]={c:v[1] for c,v in o.items() if c in OFFICIAL.values() and v[1] is not None}; S['gen'][m]={k:g[k] for k in'RU'}
# ------------------------------------------------------------------ buckets, as in the workbook
OFFICIAL={'Headline CPI':'00','Food & beverages':'01','Food (CFPI)':'01.1','Fuel & light':'04.5','Housing rent':'04.1','Clothing & footwear':'03','Paan, tobacco & intoxicants':'02','Health':'06','Information & communication':'08','Recreation & culture':'09','Education':'10','Restaurants & accommodation':'11'}
b1=lambda *a:lambda i:i[4] in a; b2=lambda *a:lambda i:i[5] in a; core=b1('Core')
BUCKETS=[(0,'Headline CPI',lambda i:1),(0,'Food & beverages',b1('Food & beverages'))]+[(1,n,b2(n)) for n in('Cereals','Pulses','Vegetables','Fruits','Milk & products','Egg, meat & fish','Oils & fats','Sugar & confectionery','Spices','Other food & beverages')]+[(0,'Fuel & light',b1('Fuel & light')),
 (0,'Core (ex food & fuel)',core),(1,'Core goods',lambda i:core(i) and i[3]=='Goods'),(1,'Core services',lambda i:core(i) and i[3]=='Services')]+[(1,n,b2(n)) for n in('Housing rent','Housing maintenance & water','Clothing & footwear','Paan, tobacco & intoxicants','Household goods & services','Health','Transport fuel','Transport ex fuel','Information & communication','Recreation & culture','Education','Restaurants & accommodation','Personal care & other','Gold & silver')]+[
 (0,'Core ex gold & silver',lambda i:core(i) and i[5]!='Gold & silver'), (0,'Goods',lambda i:i[3]=='Goods'),(0,'Services',lambda i:i[3]=='Services'),(0,'Food (CFPI)',lambda i:i[0].startswith('01.1')),(0,'Headline ex vegetables',lambda i:i[5]!='Vegetables'),(0,'Tomato, onion, potato',lambda i:i[6]==1)]
r=lambda v,d=3:None if v is None else round(v,d)
def due(m,today):
    d=dt.date(*map(int,shift(m,2).split('-')),12); return d+dt.timedelta({5:2,6:1}.get(d.weekday(),0))
def build(S,I,now,issues):
    M=sorted(S['idx']); X=S['idx']; B=[]; total=sum(i[2] for i in I)
    for lv,n,f in BUCKETS:
        T=[i for i in I if f(i)]; w=sum(i[2] for i in T); o=OFFICIAL.get(n); ix=[X[m][o] if o else sum(i[2]*X[m][i[0]] for i in T)/w for m in M]
        yo=[None if k<12 else S['pub'][m].get(o,(ix[k]/ix[k-12]-1)*100) if o else (ix[k]/ix[k-12]-1)*100 for k,m in enumerate(M)]; mo=[None if not k else (ix[k]/ix[k-1]-1)*100 for k in range(len(M))]
        co=[None if k<12 else w/total*(ix[k]-ix[k-12])/X[M[k-12]]['00']*100 for k in range(len(M))]; B.append(dict(n=n,l=lv,w=r(w,2),i=[r(v,2) for v in ix],y=[r(v) for v in yo],m=[r(v) for v in mo],c=[r(v) for v in co]))
    br=[]; it=[]
    for k in range(12,len(M)):
        y={i[0]:X[M[k]][i[0]]/X[M[k-12]][i[0]]*100-100 for i in I}; br.append([M[k]]+[r(sum(i[2] for i in I if y[i[0]]>c)/total*100,1) for c in(4,6)])
    a,p,ya,yp=M[-1],M[-2],M[-13],M[-14] if len(M)>13 else None
    for i in I:
        c=i[0]; it.append([i[1],i[5],r(i[2]),r(X[a][c]/X[ya][c]*100-100),r(X[p][c]/X[yp][c]*100-100) if yp else None,r(X[a][c]/X[p][c]*100-100),r(i[2]/total*(X[a][c]-X[ya][c])/X[ya]['00']*100,4),r(i[2]/total*(X[p][c]-X[yp][c])/X[yp]['00']*100,4) if yp else None])
    G=S['gen']; K=json.load(open(BANKS)); q={}
    for x in K['rows']:
        if x[16] is not None: q[x[0][:7]]=x[16]              # the last reporting date in a month wins
    for x in K['rates']:
        if x.get('repo') is not None: q[x['m']]=x['repo']
    wk=max(K['wk']); n=due(a,now.date()); rn=[wk,K['wk'][wk]]; Z=S['policy']
    if Z[-1]['repo'] is not None and Z[-1]['d']>wk: rn=[Z[-1]['d'],Z[-1]['repo']]       # a new policy rate shows at once
    def span(k):
        y=int(k[-7:-3]); f=lambda q:f'{y+(q==4)}-{(q%4)*3+1:02}'; return [shift(f(int(k[1])),j) for j in range(3)] if k[0]=='Q' else [shift(f'{y}-04',j) for j in range(12)]
    def so_far(k):
        v=[dict(zip(M,next(b for b in B if b['n']==('Core (ex food & fuel)' if k[0]=='C' else 'Headline CPI'))['y'])).get(m) for m in span(k)]; v=[x for x in v if x is not None]; return [r(sum(v)/len(v),2) if v else None,len(v)]
    old=dict(Z[-2]['p']) if len(Z)>1 else {}; pol=dict(d=Z[-1]['d'],id=Z[-1]['id'],next=Z[-1]['next'],was=Z[-2]['d'] if len(Z)>1 else None,p=[[k,v,old.get(k)]+so_far(k) for k,v in Z[-1]['p']])
    long=S['back']+[[m,S['pub'][m]['00']] for m in M if '00' in S['pub'][m]]; long=[[m,v] for m,v in {m:v for m,v in long}.items()]
    return dict(months=M,b=B,ru=[[m,G[m]['R'][1],G[m]['U'][1]] for m in M if G[m]['R'][1] is not None],br=br,items=it,long=sorted(long),repo=sorted([m,v] for m,v in q.items()),reponow=rn,policy=pol,next=str(n),updated=now.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),read=S['read'],issues=issues)
def put(f,o):
    with open(f+'.new','w') as h: json.dump(o,h,separators=(',',':'),ensure_ascii=False)
    os.replace(f+'.new',f)
# ------------------------------------------------------------------ RBI's projections
DAY=r'(January|February|March|April|May|June|July|August|September|October|November|December)'; LAST=lambda t:dt.datetime.strptime(t,'%B %d %Y').date()
def read_policy(t):
    """projections from the text of a Monetary Policy Statement: [[period, %], ...], such as 2026-27 or Q3:2026-27"""
    t=re.sub(r'\s+',' ',t); m=re.search(r'Date : (\w{3}) (\d{1,2}), (\d{4})',t); d=dt.datetime.strptime(' '.join(m.groups()),'%b %d %Y').date() if m else None; P={}
    if not d or 'Resolution of the Monetary Policy Committee' not in t: raise ValueError('the page is not a Monetary Policy Statement')
    pc=r'(-?\d+(?:\.\d+)?) per cent'
    for x in re.split(r'(?<=[a-z)0-9])\. (?=[A-Z0-9])',t):
        k=re.search(r'projected (?:to be |at )+',x)
        if not k or 'nflation' not in x[:k.start()] or re.search('GDP|earlier projected',x): continue
        y=re.search(r'(?<!:)\b(20\d\d-\d\d)\b',x); v=re.findall(pc,x[k.start():])
        if not v: continue
        if re.match(r'(?:.*, )?Core inflation is',x): 
            if y: P['Core '+y[1]]=float(v[0])
            continue
        if re.search(r'\b[Cc]ore|per cent over|close to|above',x): continue
        q=re.findall(r'Q([1-4])(?::(20\d\d-\d\d))?',x[:k.start()])
        if q:                                             # "Inflation for Q1:2027-28 and Q2:2027-28 is projected at 5.8 per cent and 5.3 per cent"
            if len(q)!=len(v): raise ValueError(f'could not match the quarters in "{x[:120]}"')
            f=None
            for (n,fy),z in zip(q,v): f=fy or f; P[f'Q{n}:{f}']=float(z)
        elif y:
            P[y[1]]=float(v[0])
            for n,z in re.findall(r'Q([1-4]) at '+pc,x): P[f'Q{n}:{y[1]}']=float(z)
    fy=[k for k in P if re.fullmatch(r'20\d\d-\d\d',k)]
    if not fy or not any(k[0]=='Q' for k in P) or any('None' in k for k in P) or any(not -1<z<15 for z in P.values()): raise ValueError(f'the projections were not found or are not plausible: {P}')
    r=re.search(r'policy repo rate under the liquidity adjustment facility \(LAF\)[^.]*?(?:to|at) (\d+\.\d+) per cent',t); n=re.search(rf'next meeting of the MPC is scheduled for {DAY} \d+(?: to | and |-)(?:{DAY} )?(\d+), (\d{{4}})',t)
    order=lambda k:(k.startswith('Core'),k[-7:],k[0]=='Q',k)
    return dict(d=str(d),p=[[k,P[k]] for k in sorted(P,key=order)],repo=float(r[1]) if r else None,next=str(LAST(f'{n[2] or n[1]} {n[3]} {n[4]}')) if n else None)
def policy(S,now):
    """a new statement is looked for from the day the next meeting ends, or as soon as RBI's announcements show one"""
    Z=S['policy']; a=Z[-1]; seen=[x['d'] for x in json.load(open(NEWS))['news'] if x['t'].startswith('Monetary Policy Statement') and x['d']>a['d']] if os.path.exists(NEWS) else []
    w=min([x for x in [a['next']]+seen if x] or [str(dt.date.fromisoformat(a['d'])+dt.timedelta(60))])
    if str(now.date())<w or w==str(now.date()) and now.hour<11: return
    import update as R; from bs4 import BeautifulSoup
    L=R.index(R.PR,dt.date.fromisoformat(w).replace(day=1),now.date(),r'prid=(\d+)')
    for i in sorted(L,key=int):
        if not re.search(r'Monetary Policy Statement.*Resolution',' '.join(map(str,L[i])) if isinstance(L[i],(list,tuple)) else str(L[i])): continue
        p=read_policy(BeautifulSoup(R.curl(f'{R.PR}?prid={i}'),'lxml').get_text(' '))
        if p['d']>Z[-1]['d']: p['id']=int(i); Z.append(p); print(f"added RBI's projections of {p['d']}: {p['p']}")
    del Z[:-3]
    if Z[-1] is a and (now.date()-dt.date.fromisoformat(w)).days>=2: raise ValueError(f"RBI's policy of {w} has not been read")
def look(S,I):
    """reads a new month if MoSPI has released one. The two months before it are read again, in case MoSPI revised them"""
    m=shift(max(S['idx']),1); g=general(m)
    if not g: return False
    N=json.loads(json.dumps(S)); o=month(m); check(m,o,g,N,I); save(m,o,g,N)
    for k in(-1,-2,-12):
        q=shift(m,k)
        try: h=general(q); z=month(q); check(q,z,h,N,I); save(q,z,h,N)
        except Exception as x: print(f'{q} was not read again: {x}')
    N['read']=clock().strftime('%Y-%m-%dT%H:%M'); S.clear(); S.update(N); print(f"added {m}: inflation {g['C'][1]}%, index {g['C'][0]}"); return True
def main(wait=False):
    S=json.load(open(STORE)); I=json.load(open(ITEMS)); now=clock(); P=[]; at=now.replace(hour=16,minute=30,second=0,microsecond=0)
    want=lambda:max(S['idx'])<shift(f'{now:%Y-%m}',-1)
    if wait and not want(): print('the latest month is already in; nothing to do until next month'); return
    if wait and want() and now.day>=10 and 0<(at-now).total_seconds()<5400: nap((at-now).total_seconds()); now=clock()
    slot=at if now>=at else at-dt.timedelta(1)                                             # the last 4:30 PM that has passed
    if want() and (slot.day>=10 and slot.month==now.month or max(S['idx'])<shift(f'{now:%Y-%m}',-2)) and S.get('looked','')<f'{slot:%Y-%m-%dT%H:%M}':
        try:
            while look(S,I) and want(): pass
            S['looked']=f'{clock():%Y-%m-%dT%H:%M}'; want() and print('MoSPI has not released the month yet. Next look tomorrow at 4:30 PM')
        except Exception as x: P.append(str(x) or repr(x)); print(x)                        # the next run tries again
    else: print('no need to ask MoSPI now')
    try: policy(S,now)
    except Exception as x: P.append(f"RBI's projections: {x}"); print(x)
    now=clock(); d=due(max(S['idx']),now.date())
    if (now.date()-d).days>=4: P.append(f'the CPI due on {d} has not been read')
    put(STORE,S); put(OUT,build(S,I,now,len(P))); m=max(S['idx']); print(f"latest {m}, inflation {S['pub'][m]['00']}%; next due {d}; RBI's projections of {S['policy'][-1]['d']}, next policy {S['policy'][-1]['next']}; {len(P)} problems")
    if P:
        with open('problems_cpi.txt','a') as f: f.write('CPI:\n'+'\n'.join(P)+'\n')
if __name__=='__main__': main('--wait' in sys.argv)
