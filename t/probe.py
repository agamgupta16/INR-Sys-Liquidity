import subprocess,json,time
U='https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2024&Format=JSON&limit=100&state_code=1'; UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
def pages(q):
    p=1; out=[]
    while True:
        r=subprocess.run(['curl','-sSf','-m','60','--retry','3','-A',UA,U+q+f'&page={p}'],capture_output=True,text=True); j=json.loads(r.stdout); out+=j['data']
        if p>=j['meta_data']['totalPages'] or not j['data']: return out
        p+=1; time.sleep(.8)
D={'cur':{},'back':[]}
D['back']=[[x['year'],x['month'],x['sector'],x['code'],x['index'],x['inflation']] for x in pages('&series=Back')]; print('back',len(D['back']))
t=time.time(); a=pages('&series=Current&year=2026&month_code=11&sector_code=3'); b=pages('&series=Current&year=2026&month_code=11&division_code=0'); print('combined only',len(a),{x['sector'] for x in a},'general',len(b),[(x['sector'],x['code'],x['index']) for x in b],round(time.time()-t),'s')
for y in (2025,2026):
    for m in range(1,13):
        r=pages(f'&series=Current&year={y}&month_code={m}'); D['cur'][f'{y}-{m:02}']={x['sector'][0]+'|'+(x['code'] or '00'):[x['index'],x['inflation'],x['imputation']] for x in r}; print(y,m,len(r),flush=True)
json.dump(D,open('t/data.json','w'),separators=(',',':'))
