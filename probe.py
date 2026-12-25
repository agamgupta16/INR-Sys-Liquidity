import requests,re,time
from bs4 import BeautifulSoup
S=requests.Session();S.headers['User-Agent']='Mozilla/5.0 (compatible; INR-Sys-Liquidity/1.0; +https://agamgupta16.github.io/INR-Sys-Liquidity/)'
B='https://www.fpi.nsdl.co.in/web/'
for u in('Reports/Latest.aspx','Reports/Archive.aspx'):
    try: r=S.get(B+u,timeout=60)
    except Exception as e: print(u,'FAILED',repr(e)[:300]);continue
    s=BeautifulSoup(r.text,'lxml');print('\n##',u,r.status_code,len(r.text),s.title and s.title.text.strip())
    for i in s.find_all(['input','select','form']):
        print(i.name,{k:(v if len(str(v))<90 else str(v)[:40]+'...%d'%len(v)) for k,v in i.attrs.items()})
    if 'Archive' in u:
        for x in s.find_all('script'):
            t=x.string or ''
            if re.search('hdn|txtDate|Calendar|btnSubmit1',t): print('JS:',t[:1500])
        print([a.get('href') for a in s.find_all('a') if 'doPostBack' in str(a.get('href'))],[a.get('onclick') for a in s.find_all('a') if a.get('onclick')])
    else:
        for tr in s.find_all('tr')[:6]: print([c.get_text(' ',strip=True)[:60] for c in tr.find_all(['td','th'],recursive=False)])
    time.sleep(8)
try: print('\nrobots',S.get('https://www.fpi.nsdl.co.in/robots.txt',timeout=30).text[:600])
except Exception as e: print(repr(e)[:200])
