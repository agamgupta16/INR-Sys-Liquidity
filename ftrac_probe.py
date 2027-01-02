import json,datetime as dt,os,time
from ftrac_read import *
D=dt.date; os.makedirs('out',exist_ok=True); D1=dt.timedelta(1); end=D(2027,1,2); t0=time.time(); log=[]
for k,s,a in(('CD','PRI',D(2023,1,2)),('CP','PRI',D(2023,1,2)),('CD','SEC',D(2026,1,5)),('CP','SEC',D(2026,1,5))):
    rows=[]
    while a<=end:
        b=min(a+6*D1,end)
        for n in range(3):
            try: t,m,h=export(k,s,a,b); break
            except Exception as e: print(k,s,a,'retry',e); time.sleep(20); STATE.clear(); t=None; h=''
        if t is None: log.append([k,s,str(a),re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',h))[-120:]])
        else: rows+=t
        a=b+D1
    json.dump(rows,open(f'out/{k}_{s}.json','w')); print(k,s,len(rows),round(time.time()-t0),flush=True)
json.dump(log,open('out/log.json','w')); print('windows without rows',len(log),log[:30])
