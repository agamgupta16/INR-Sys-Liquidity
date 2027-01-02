import json,datetime as dt,os,time
from ftrac_read import *
D=dt.date; os.makedirs('out',exist_ok=True); D6=dt.timedelta(6)
for k,s in(('CD','PRI'),('CP','PRI'),('CD','SEC'),('CP','SEC')):
    try: t,m,h=export(k,s,D(2026,12,28),D(2027,1,2)); print(k,s,m,None if t is None else len(t)); print('   ',t[:2] if t else h[:300])
    except Exception as e: print(k,s,'ERROR',e)
for a in(D(2026,6,1),D(2025,6,2),D(2024,1,1),D(2022,1,3),D(2019,1,7),D(2017,12,4)):
    for k in('CD','CP'):
        try: t,m,h=export(k,'PRI',a,a+D6); print(a,k,m,None if t is None else len(t), '' if t else re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',h))[:160])
        except Exception as e: print(a,k,'ERROR',e)
t0=time.time(); print('one window takes',round((time.time()-t0),1))
