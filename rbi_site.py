"""Where RBI's pages are. The only place to change if RBI moves them again.
On 1 January 2027 RBI put a new website on www.rbi.org.in, and every old address there now leads to its home page.
RBI keeps the old pages, with new figures, on its "Classic Website": web.rbi.org.in."""
import re
SCRIPTS='https://web.rbi.org.in/Scripts/'
MARK='\n@@landed '                         # curl adds this line, so a page that leads somewhere else is noticed
WHERE=['-w',MARK+'%{http_code} %{url_effective} %{redirect_url}']
def page(h,url):
    """the page without the added line. Stops if RBI sent us to another page than the one asked for"""
    h,_,t=h.rpartition(MARK); code,_,to=t.partition(' '); name=lambda u:re.sub(r'[?#].*','',u).rstrip('/').rsplit('/',1)[-1].lower()
    for u in to.split():
        if name(u)!=name(url): raise RuntimeError(f'RBI has moved this page: {url} now leads to {u}')
    if not h.strip(): raise RuntimeError(f'RBI returned an empty page for {url} (code {code})')
    return h
