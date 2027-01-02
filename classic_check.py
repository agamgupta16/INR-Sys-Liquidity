"""Test only: reads old figures again from the classic website and compares each with the saved one."""
import json,copy,sys,datetime as dt,traceback
import update as U, update_book as B, update_banks as K, update_cpi as C
from bs4 import BeautifulSoup
bad=0; today=dt.datetime.now(U.IST).date()
def part(n,f):
    global bad
    try: f()
    except Exception as x: bad+=1; print('FAIL',n,repr(x)); traceback.print_exc()
def same(n,a,b):
    global bad; d=[k for k in a if a[k]!=b.get(k)]; x=[k for k in b if k not in a]; bad+=bool(d); print(('FAIL ' if d else 'OK   ')+f'{n}: {len(a)} saved, {len(a)-len(d)} identical; new or extra {len(x)}'); [print('   saved',a[k],'\n   now  ',b.get(k)) for k in d[:6]]
L=lambda f:json.load(open('/tmp/before/'+f))
def liq():
    S=L('data.json'); T=copy.deepcopy(S); T.update(days=[],core={},due=[]); P=[]; U.daily(T,today,P); print(P); same('daily liquidity',{r['d']:r for r in S['days']},{r['d']:r for r in T['days']}); same('RBI core',S['core'],T['core'])
    T.update(events=[],news=[],notes=[]); P=[]; U.releases(T,dict(seen=[]),today,P); print(P); key=lambda q:{x['k']+' '+x['on']:x for x in q}; same('auctions',key(S['events']),key(T['events'])); same('announcements',{a['d']+a['t']:a for a in S['news']},{a['d']+a['t']:a for a in T['news']})
    U.weekly(T,P); same('notes in circulation',{x['d']:x for x in S['notes'][-8:]},{x['d']:x for x in T['notes']})
def book():
    S=L('book.json'); T=copy.deepcopy(S); T['book']=T['book'][:-3]; T['next']=None; P=[]; B.new_books(T,today); B.estimate
    z=lambda q:{b['d']:{k:b[k] for k in('d','s','l','y','net','on','pg')} for b in q[-3:]}; same('forward book',z(S['book']),z(T['book'])); print('next',T['next'],'saved',S['next'])
    W=T['weeks']; ks=sorted(W)
    for k in [k for k in ks if 'bought' in W[k]][-9:]: [W[k].pop(x,None) for x in('n','bought','sold','pg','rev')]
    for k in ks[-5:]: [W[k].pop(x,None) for x in('fca','eu','rid')]
    B.new_turnover(T,today,P); B.new_reserves(T,today); print(P); same('turnover and reserves by week',{k:S['weeks'][k] for k in ks[-14:]},T['weeks'])
def banks():
    S=L('banks.json'); T=copy.deepcopy(S); q=T['rows'][-4]; T['rows']=T['rows'][:-3]; T.update(id=q[2],pub=q[1],cid=q[2]); T['cds']=T['cds'][:-3]; P=[]; T['fort']={k:v for k,v in T['fort'].items() if k<=q[0]}; K.new_reports(T,today,P); print(P)
    same('bank figures',{r[0]:r for r in S['rows']},{r[0]:r for r in T['rows']}); same('certificates of deposit',{r[0]:r for r in S['cds']},{r[0]:r for r in T['cds']}); same('money in and out',S['fort'],T['fort'])
    m=K.read_monthly(K.get(K.PR+str(S['lid']))); r=S['rates'][-1]; same('monthly rates',{k:r[k] for k in('nl','nd','ol','od')},{k:m[k][r['m']] for k in('nl','nd','ol','od')}); K.get(K.LDR); T['calread']=None; T['cal']={}; K.due(T,today); print('release calendar',T.get('cal'),T['next'],'saved',S['next'])
def policy():
    p=json.load(open('cpi_index.json'))['policy'][-1]; n=C.read_policy(BeautifulSoup(U.curl(f"{U.PR}?prid={p['id']}"),'lxml').get_text(' ')); same("RBI's projections",{k:v for k,v in p.items() if k!='id'},n)
for n,f in(('liquidity',liq),('book',book),('banks',banks),('policy',policy)): part(n,f)
print('RESULT',bad,'problems'); sys.exit(bad>0)
