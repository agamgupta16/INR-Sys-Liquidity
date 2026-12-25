import update_fpi as u,datetime as dt,re
from bs4 import BeautifulSoup
for d in(dt.date(2026,12,24),dt.date(2024,3,28)):
    on=0
    for tr in BeautifulSoup(u.report(d),'lxml').find_all('tr'):
        if tr.find('table'): continue
        c=[re.sub(r'\s+',' ',x.get_text(' ',strip=True)) for x in tr.find_all(['td','th'],recursive=False)]
        if c and 'otal for' in ' '.join(c): on=1
        if on: print('ROW',c)
