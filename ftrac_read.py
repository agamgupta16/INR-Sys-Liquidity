"""Reads CCIL F-TRAC's public export pages. One window is at most 7 days."""
import re,time,subprocess,datetime as dt,html as H
BASE='https://www.ftrac.co.in/'; UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"; C='ctl00$SuperMainContent$'; JAR='/tmp/ft.jar'
def curl(url,data=None,gap=2):
    time.sleep(gap); a=['curl','-sS','-m','120','--retry','2','--retry-delay','5','-A',UA,'-b',JAR,'-c',JAR,'-w','\n@@%{http_code} %{content_type}',url]
    if data is not None:
        a+=['-H','Referer: '+url]
        for k,v in data.items(): a+=['--data-urlencode',f'{k}={v}']
    r=subprocess.run(a,capture_output=True)
    if r.returncode: raise RuntimeError('F-TRAC could not be reached: '+r.stderr.decode()[:160])
    b,_,m=r.stdout.decode('utf-8-sig','replace').rpartition('\n@@'); return b,m
def hid(n,h):
    m=re.search(r'name="%s"[^>]*?value="([^"]*)"'%n,h); return H.unescape(m[1]) if m else ''
def table(h):
    R=[[H.unescape(re.sub(r'<[^>]+>','',c)).replace('\xa0',' ').strip() for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>',r,re.S|re.I)] for r in re.findall(r'<tr[^>]*>(.*?)</tr>',h,re.S|re.I)]
    R=[r for r in R if r]; return [dict(zip(R[0],r)) for r in R[1:] if len(r)==len(R[0])] if R and 'ISIN' in R[0] else None
STATE={}
def export(kind,seg,a,b):
    u=f'{BASE}{kind}_{seg}_MEM_TRAD_MARK_WATC_VIEW.aspx'
    if u not in STATE:
        h,m=curl(u)
        if 'btnExprtExcel' not in h or not hid('__VIEWSTATE',h): raise RuntimeError(f'{kind} {seg}: export page not as expected ({m}) {h[:120]!r}')
        STATE[u]={k:hid(k,h) for k in('__VIEWSTATE','__VIEWSTATEGENERATOR','__EVENTVALIDATION')}
    f=lambda d:d.strftime('%d/%m/%Y')
    h,m=curl(u,{'__EVENTTARGET':'','__EVENTARGUMENT':'','__VIEWSTATEENCRYPTED':'',**STATE[u],C+'txtFrmDealDate':f(a),C+'txtToDealDate':f(b),C+'ddlExport':'EXCEL',C+'btnExprtExcel':'Export'})
    return table(h),m,h
