import subprocess,json,time,os
U='https://api.mospi.gov.in/api/cpi/'; UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36'; os.makedirs('out',exist_ok=True)
def get(u):
    t=time.time(); r=subprocess.run(['curl','-sS','-m','90','--retry','2','-A',UA,'-w','\n%{http_code}',u],capture_output=True,text=True); b,_,c=r.stdout.rpartition('\n'); return c,b,round(time.time()-t,1),r.stderr[:200]
def q(p,**k): return U+p+'?'+'&'.join(f'{a}={b}' for a,b in dict(base_year=2024,Format='JSON',**k).items())
for L in (2004,1000,500,200,100):
    c,b,t,e=get(q('getCPIData',series='Current',year=2026,month_code=11,state_code=1,limit=L,page=1)); 
    try: n=len(json.loads(b).get('data',[]))
    except Exception: n=None
    print('limit',L,'http',c,'rows',n,'sec',t,e,b[:140] if not n else ''); time.sleep(2)
    if n==min(L,2004): LIM=L; break
c,b,t,e=get(q('getCPIData',series='Current',year=2026,month_code=12,state_code=1,limit=10,page=1)); print('December, not out yet:',c,b[:200])
def month(s,y,m,**k):
    out=[]; p=1
    while True:
        c,b,t,e=get(q('getCPIData',series=s,year=y,month_code=m,state_code=1,limit=LIM,page=p,**k)); j=json.loads(b); out+=j['data']; 
        if p>=j['meta_data']['totalPages'] or not j['data']: return out,j['meta_data']['totalRecords'],t
        p+=1; time.sleep(1)
for y,m in [(2025,i) for i in range(1,13)]+[(2026,i) for i in range(1,12)]:
    try: r,n,t=month('Current',y,m); json.dump(r,open(f'out/c{y}{m:02}.json','w')); print(y,m,len(r),n,t,flush=True)
    except Exception as x: print(y,m,'FAILED',repr(x)[:200],flush=True)
    time.sleep(1.5)
for y in range(2013,2025):
    for m in ((1,12) if y not in(2023,2024) else range(1,13)):
        try: r,n,t=month('Back',y,m); json.dump(r,open(f'out/b{y}{m:02}.json','w')); print('back',y,m,len(r),n,t,flush=True)
        except Exception as x: print('back',y,m,'FAILED',repr(x)[:200],flush=True)
        time.sleep(1.5)
