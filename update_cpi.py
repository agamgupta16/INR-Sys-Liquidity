#!/usr/bin/env python3
"""CPI inflation: updater. Reads MoSPI's open data service (api.mospi.gov.in), consumer price index, base 2024=100, All India.
MoSPI releases a month's CPI at 4 PM on the 12th of the next month, or on the next working day.
cpi_items.json   the 358 items: official weight, goods or services, and the bucket each one belongs to
cpi_index.json   every index read so far
site/cpi.json    what the page shows, worked out from the two files above
Headline, food and the official divisions are MoSPI's own indices. Core, goods, services and the food groups are weighted averages
of the item indices. A month is saved only if it passes every check in check().
Run: python3 update_cpi.py          one look, does nothing if no new month is out
     python3 update_cpi.py --wait   on release day: keeps looking every two minutes from 4 PM to 6 PM IST"""
import json,os,re,subprocess,sys,time,datetime as dt
API='https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2024&Format=JSON&limit=100&state_code=1'; UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
ITEMS,STORE,OUT,BANKS='cpi_items.json','cpi_index.json','site/cpi.json','site/banks.json'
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
    wk=max(K['wk']); n=due(a,now.date())
    long=S['back']+[[m,S['pub'][m]['00']] for m in M if '00' in S['pub'][m]]; long=[[m,v] for m,v in {m:v for m,v in long}.items()]
    return dict(months=M,b=B,ru=[[m,G[m]['R'][1],G[m]['U'][1]] for m in M if G[m]['R'][1] is not None],br=br,items=it,long=sorted(long),repo=sorted([m,v] for m,v in q.items()),reponow=[wk,K['wk'][wk]],next=str(n),updated=now.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),read=S['read'],issues=issues)
def put(f,o):
    with open(f+'.new','w') as h: json.dump(o,h,separators=(',',':'),ensure_ascii=False)
    os.replace(f+'.new',f)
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
    S=json.load(open(STORE)); I=json.load(open(ITEMS)); now=clock(); bad=None; d=due(max(S['idx']),now.date()); got=False
    if wait:
        if now.date()<d: print(f'the next CPI is due on {d}'); return
        t=now.replace(hour=16,minute=0,second=20); nap(max(0,(t-now).total_seconds()))
    while True:
        try: got=look(S,I); bad=None
        except Exception as x: bad=str(x) or repr(x); print(bad)
        if got or not wait or clock().hour>=18: break
        nap(120)
    now=clock(); d=due(max(S['idx']),now.date()); P=[bad] if bad else []
    if (now.date()-d).days>=4: P.append(f'the CPI due on {d} has not been read')
    put(STORE,S); put(OUT,build(S,I,now,len(P))); m=max(S['idx']); print(f"latest {m}, inflation {S['pub'][m]['00']}%; next due {d}; {len(P)} problems")
    if P:
        with open('problems_cpi.txt','a') as f: f.write('CPI:\n'+'\n'.join(P)+'\n')
if __name__=='__main__': main('--wait' in sys.argv)
