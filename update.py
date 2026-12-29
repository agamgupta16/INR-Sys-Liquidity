#!/usr/bin/env python3
"""INR banking system liquidity: daily updater.
Reads official pages on www.rbi.org.in only:
  1. "Money Market Operations", daily: liquidity, operations, CRR, durable (core) liquidity
  2. press releases: bond, T-bill and state loan auctions, OMOs, buybacks, dollar swaps, announcements
  3. notifications about CRR and liquidity rules
  4. Weekly Statistical Supplement, table 1: notes in circulation
Figures are checked before they are saved in site/data.json. state.json remembers what was read.
    system liquidity = banks' cash with RBI - CRR requirement - RBI's net liquidity injection
All amounts are in rupees crore. Run: python3 update.py"""
import os,sys,re,json,time,subprocess,datetime as dt,tempfile
from collections import defaultdict
from bs4 import BeautifulSoup
FILE='site/data.json'; MM='https://www.rbi.org.in/Scripts/BS_ViewMMO.aspx'; START=dt.date(2026,11,1); RECHECK=15
BASE='https://www.rbi.org.in/Scripts/'; PR=BASE+'BS_PressReleaseDisplay.aspx'; NO=BASE+'NotificationUser.aspx'; WS=BASE+'WSSViewDetail.aspx?TYPE=Section&PARAM1=1'
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
IST=dt.timezone(dt.timedelta(hours=5,minutes=30)); D1=dt.timedelta(1)
class Refused(RuntimeError):
    hit=False      # once RBI refuses a page, ask for nothing more in this run
def curl(url,data=None,cj=None):
    c=["curl","-sSf","-m","90","--retry","3","--retry-delay","3","-A",UA]+(["-b",cj,"-c",cj] if cj else [])+[url]
    for k,v in (data or {}).items(): c+=["--data-urlencode",f"{k}={v}"]
    if Refused.hit: raise Refused('skipped: RBI asked us to slow down earlier in this run')
    time.sleep(3); r=subprocess.run(c,capture_output=True); e=r.stderr.decode()
    if r.returncode==22 and re.search(r'error: (403|418|429)',e): Refused.hit=True; raise Refused(f'RBI refused {url}. Stopping here; the next run carries on')
    if r.returncode: raise RuntimeError(f'could not fetch {url}: {r.stderr.decode()[:200]}')
    return r.stdout.decode('utf-8','ignore')
def month_index(base,y,m,pat):
    cj=tempfile.mktemp(); s=BeautifulSoup(curl(base,cj=cj),'lxml')
    d={i.get('name'):i.get('value') or '' for i in s.find_all('input',type='hidden') if i.get('name')}
    btn=[i.get('name') for i in s.find_all('input') if i.get('id')=='btn']
    d['hdnYear']=str(y); d['hdnMonth']=str(m); d[btn[0] if btn else 'btn']=''
    g=BeautifulSoup(curl(base,d,cj),'lxml'); out={}; cur=None
    for tr in g.find_all('tr'):
        tx=tr.get_text(' ',strip=True); md=re.fullmatch(r'([A-Z][a-z]{2} \d{2}, \d{4})',tx)
        if md: cur=md[1]
        for l in tr.find_all('a',href=True):
            mm=re.search(pat,l['href']); t=l.get_text(' ',strip=True)
            if mm and t and mm[1] not in out: out[mm[1]]=(cur,t)
    return out
def num(x):
    x=re.sub(r'[₹,\s*#@$]','',(x or '').replace('−','-').replace('–','-')); m=re.fullmatch(r'-?\d+(\.\d+)?%?',x); return float(x.strip('%')) if m else None
def ldate(x):
    m=re.search(r'([A-Z][a-z]+)\.? (\d{1,2}), (\d{4})',x)
    if not m: return None
    return dt.datetime.strptime(f'{m[1][:3]} {m[2]} {m[3]}','%b %d %Y').date()
def sdate(x):
    m=re.search(r'(\d{2})/(\d{2})/(\d{4})',x); return dt.date(int(m[3]),int(m[2]),int(m[1])) if m else None
def parse_mmo(h):
    s=BeautifulSoup(h,'lxml'); best=None
    for t in s.find_all('table'):
        tx=t.get_text(' ',strip=True)
        if 'Net liquidity injected' in tx and 'Cash balances with RBI' in tx and (best is None or len(tx)<len(best.get_text(' ',strip=True))): best=t
    if best is None: raise ValueError('daily table not found')
    r=dict(ops=[]); sec=typ=None
    for tr in best.find_all('tr'):
        c=[x.get_text(' ',strip=True) for x in tr.find_all(['td','th'])]; j=' '.join(c); c0=c[0] if c else ''
        if "Today's Operations" in j and 'Net' not in j: sec='today'
        elif re.search(r'II\. *Outstanding Operations',j): sec='out'
        if re.search(r'\(a\) *Repo Operation',j): typ='VRR'
        elif re.search(r'\(b\) *Reverse Repo',j): typ='VRRR'
        elif re.search(r'\bMSF\b',c0): typ='MSF'
        elif re.search(r'\bSDF\b',c0): typ='SDF'
        elif re.search(r'1\. *Fixed Rate',j): typ='FR'
        ds=[(k,sdate(x)) for k,x in enumerate(c) if sdate(x)]
        if len(ds)==2 and sec:
            nn=[n for n in (num(x) for x in c[ds[1][0]+1:]) if n is not None]; tn=[n for n in (num(x) for x in c[ds[0][0]+1:ds[1][0]]) if n is not None]
            r['ops'].append([typ,str(ds[0][1]),int(tn[0]) if tn else None,str(ds[1][1]),nn[0] if nn else 0.0,nn[1] if len(nn)>1 else None])
        v=[x for x in (num(x) for x in c) if x is not None]
        if 'Net liquidity injected from today' in j: r['today']=v[-1]
        elif 'Net liquidity injected from outstanding' in j: r['outst']=v[-1] if v else 0.0
        elif 'Net liquidity injected (outstanding' in j: r['net']=v[-1]
        elif 'Standing Liquidity Facility' in j and v: r['slf']=v[-1]
        elif 'Cash balances with RBI' in j: r['cash']=v[-1]; r['cash_dt']=str(ldate(j))
        elif 'Average daily cash reserve requirement' in j: r['req']=v[-1]
        elif 'Net durable liquidity' in j: r['ndl']=v[-1]; r['ndl_dt']=str(ldate(j))
        elif re.match(r'I\. *Call Money',c0): r['wacr']=v[1] if len(v)>1 else None
    for k in ('cash','req','slf','today','outst','net'):
        if k not in r: raise ValueError(f'daily table: {k} not found')
    return r
def check_day(d,r,prev):
    e=[]; t=defaultdict(float)
    for o in r['ops']: t[o[0]]+=o[4]
    if r['cash_dt']!=str(d): e.append(f"cash date is {r['cash_dt']}")
    if abs(r['today']+r['outst']-r['net'])>1.5: e.append('today + outstanding does not equal the total')
    if abs(t['VRR']-t['VRRR']+t['MSF']-t['SDF']+t['FR']+r['slf']-r['net'])>1.5: e.append('operations do not add up to the total')
    if prev and prev.get('crr') and not (.6<r['cash']/prev['cash']<1.6 and .6<r['req']/prev['crr']<1.6) or min(r['cash'],r['req'])<1e5: e.append('cash or CRR out of the plausible range')      # against the day before, so it never goes out of date
    if prev and abs((r['cash']-r['net'])-(prev['cash']-prev['net']))>max(4e5,.45*prev['cash']): e.append('system cash moved too much in a day')
    return e

def lead(x):
    x=re.sub(r'[₹,\s]','',x or ''); m=re.match(r'-?\d+(\.\d+)?',x); return float(m[0]) if m else None
def tables(h):
    s=BeautifulSoup(h,'lxml'); out=[]
    for t in s.find_all('table'):
        if t.find('table'): continue
        rows=[[c.get_text(' ',strip=True) for c in tr.find_all(['td','th'])] for tr in t.find_all('tr')]
        rows=[r for r in rows if any(r)]
        if rows: out.append(rows)
    return out,re.sub(r'\s+',' ',s.get_text(' ',strip=True))
def months(a,b):
    y,m=a.year,a.month
    while (y,m)<=(b.year,b.month): yield y,m; y,m=(y,m+1) if m<12 else (y+1,1)
def index(base,a,b,pat):
    out={}
    for y,m in months(a,b): out.update(month_index(base,y,m,pat))
    return out
DAYDATE=r'([A-Z][a-z]+ \d{1,2}, \d{4}) ?\((?:Mon|Tues|Wednes|Thurs|Fri|Satur)day\)'
# ------------------------------------------------------------------ press releases
def full_result(h):
    """bond and T-bill auctions: name, offered, accepted (all bids), cut-off yield for each security"""
    out=[]
    for rows in tables(h)[0]:
        if 'Competitive Bids Accepted' not in ' '.join(' '.join(r) for r in rows): continue
        cols=[]; sect=None
        for r in rows:
            j=' '.join(r)
            if not cols:
                if re.search(r'GS|SGrB|FRB|Day|GOI',j) and 'Notified' not in j and len(r)>=2:
                    cols=[dict(n=re.sub(r'[*#$@^ ]+$','',x),o=None,a=0.0,nc=0.0,y=None) for x in r if x and not re.match(r'Auction Results?$',x)]
                continue
            k=len(cols); v=r[-k:]
            if len(v)<k: continue
            if 'Notified Amount' in j and 'Underwriting' not in j:
                for c,x in zip(cols,v): c['o']=lead(x)
            if re.search(r'Non\s*-?\s*Competitive Bids Accepted',j): sect='nc'
            elif re.search(r'Competitive Bids Accepted',j): sect='a'
            elif re.search(r'Cut-?\s?off',j): sect='cut'
            elif re.search(r'Bids Received|Partial Allotment|Underwriting|Devolvement|Weighted Average',j): sect=None
            if sect in('a','nc') and r[0].startswith('(ii)'):
                for c,x in zip(cols,v): c[sect]=lead(x) or 0.0
            if sect=='cut' and 'YTM' in j:
                for c,x in zip(cols,v):
                    m=re.search(r'YTM:?\s*([\d.]+)',x); c['y']=float(m[1]) if m else None
        out+=cols
    if not out: raise ValueError('auction table not found')
    for c in out:
        if not c['o'] or not 0<=c['a']<=c['o']*1.5 or not 0<=c['nc']<=2e5: raise ValueError(f"{c['n']}: offered {c['o']}, accepted {c['a']} is not plausible")
    return out
def state_result(h):
    tb,_=tables(h); acc=off=0; k=0; total=None; names=set()
    for rows in tb:
        if 'Accepted' not in ' '.join(' '.join(r) for r in rows): continue
        for r in rows:
            if any(re.match(r'\s*Total',x) for x in r):
                n=[lead(x) for x in r if lead(x) is not None]; total=n if len(n)>=2 else total; continue
            if 'Amount to be' in ' '.join(r) or len(r)<4: continue
            o=lead(r[-4]); a=0.0 if r[-3].strip() in('-','NIL','Nil') else lead(r[-3])
            if o is None or a is None: continue
            off+=o; acc+=a; k+=1
            if len(r)>=5: names.add(re.sub(r'[*#$@^ ]+$','',r[-5]))
    if not k: raise ValueError('state loan table not found')
    if total and abs(total[1]-acc)>1: raise ValueError(f'accepted amounts add to {acc:,.1f}, RBI total is {total[1]:,.1f}')
    return off,acc,k,len(names)
def pairs(h):
    """two-column fact tables on OMO, buyback and swap pages"""
    d={}
    for rows in tables(h)[0]:
        for r in rows:
            r=[x for x in r if x.strip(' :')]
            if len(r)==2: d.setdefault(r[0].lower(),r[1].lstrip(': '))
    return d
def fact(d,*w):
    for k,v in d.items():
        if all(x in k for x in w): return v
    raise ValueError('not found: '+' '.join(w))
amount=lambda x: 0.0 if re.match(r'\s*nil',x,re.I) else lead(x)
LOOK=r'OMO|Open Market|Buy-?back|USD/INR|Buy/Sell|Sell/Buy|Swap Auction|[Cc]alendar.*(Treasury|Dated|State|borrowings)|Cash Reserve|\bCRR\b|Foreign Exchange Risk|[Ll]iquidity (measure|management|condition|operation)|(inject|absorb) .*liquidity|Monetary Policy Statement'
SKIP=r'Sovereign Gold|SAARC|Bilateral|Money Market Operations|Cut-?\s?[Oo]ffs?$|FCNR'
class Book:
    """auctions and RBI operations, one entry for each kind and auction date"""
    def __init__(s,ev): s.e={(x['k'],x['on']):x for x in ev}
    def announce(s,k,on,settle,offered,unit=None):
        if not on or offered is None: raise ValueError('announcement not read')
        x=s.e.setdefault((k,str(on)),dict(k=k,on=str(on),settle=None,off=None,acc=None)); x['settle']=str(settle) if settle else x['settle']; x['off']=offered
        if unit: x['u']=unit
        return f'{k} {on}: {offered:,.10g} on offer'
    def result(s,k,rd,acc,off=None,nc=None,sec=None,settle=None,unit=None,on=None):
        if acc is None: raise ValueError('accepted amount not read')
        c=[x for x in s.e.values() if x['k']==k and 0<=(rd-dt.date.fromisoformat(x['on'])).days<=3]
        x=max(c,key=lambda z:z['on']) if c and not on else s.e.setdefault((k,str(on or rd)),dict(k=k,on=str(on or rd),settle=None,off=None,acc=None))
        x['acc']=round(acc,3)
        if off is not None: x['off']=off
        if nc is not None: x['nc']=round(nc,3)
        if sec: x['sec']=sec
        if settle: x['settle']=str(settle)
        if unit: x['u']=unit
        return f"{k} {x['on']}: {acc:,.10g} accepted"
def read_release(B,i,rd,t):
    """'' = nothing for the auction tables"""
    get=lambda: curl(f'{PR}?prid={i}'); m=None
    if re.search(r'Government Stock\s*[-–]\s*Full Auction Result',t):
        c=full_result(get()); return B.result('Government bonds',rd,sum(x['a'] for x in c),sum(x['o'] for x in c),sum(x['nc'] for x in c),c)
    if re.search(r'Treasury Bills?\s*:?\s*Full Auction',t):
        c=full_result(get()); return B.result('Treasury bills',rd,sum(x['a'] for x in c),sum(x['o'] for x in c),sum(x['nc'] for x in c),c)
    if re.search(r'Result of Yield.*State',t):
        off,acc,k,n=state_result(get()); return B.result('State loans',rd,acc,off,None,[dict(n=f'{k} loans from {n} states and UTs',o=off,a=round(acc,3),y=None)])
    if re.match(r'Auction of State Government Securities',t):
        x=tables(get())[1]; a=re.search(r'aggregate amount of ₹? ?([\d,]+)',x); o=re.search(r'\(E-Kuber\) system on '+DAYDATE,x); p=re.search(r'payment by successful bidders will be made.{0,40}? on '+DAYDATE,x)
        return B.announce('State loans',ldate(o[1]) if o else None,ldate(p[1]) if p else None,lead(a[1]) if a else None)
    if re.match(r'Auction of (91-Day|Government of India Dated Securit)',t):
        x=tables(get())[1]; ds=[ldate(z) for z in re.findall(DAYDATE,x)]; tb='91-Day' in t
        a=re.search(r'Total ([\d,]+)' if tb else r'notified amount of ₹? ?([\d,]+)',x)
        if len(ds)<2: raise ValueError('auction and settlement dates not read')
        return B.announce('Treasury bills' if tb else 'Government bonds',ds[0],ds[1],lead(a[1]) if a else None)
    m=re.search(r'OMO (Purchase|Sale) Auction held on ([A-Z][a-z]+ \d{1,2}, \d{4}),? and\s+Settlement\s+on ([A-Z][a-z]+ \d{1,2}, \d{4})',t,re.I)
    if m:
        h=get(); d=pairs(h); parts=[sum(amount(x) or 0 for x in q[1:]) for w in tables(h)[0] for q in w if re.search(r'accepted by RBI',q[0]) and len([x for x in q if x.strip(' :')])>2]; tot=amount(fact(d,'total amount accepted'))
        if parts and tot is not None and abs(parts[0]-tot)>5: raise ValueError(f'securities add to {parts[0]:,.0f}, RBI total is {tot:,.0f}')
        return B.result('OMO '+m[1].lower(),rd,tot,amount(fact(d,'notified')),settle=ldate(m[3]),on=ldate(m[2]))
    m=re.search(r'announces OMO (Purchase|Sale)',t,re.I)
    if m:
        x=tables(get())[1]; a=re.search(r'aggregate amount of ₹? ?([\d,]+) crore on ([A-Z][a-z]+ \d{1,2}, \d{4})',x)
        return B.announce('OMO '+m[1].lower(),ldate(a[2]),None,lead(a[1])) if a else ''
    if re.search(r'Results? of Buyback',t,re.I):
        d=pairs(get()); return B.result('Government buyback',rd,amount(fact(d,'total amount accepted')),amount(fact(d,'notified')))
    if re.match(r'Buyback of Government',t,re.I):
        x=tables(get())[1]; a=re.search(r'aggregate amount of ₹? ?([\d,]+)',x); o=re.search(r'\(E-Kuber\) system on '+DAYDATE,x); p=re.search(r'settlement will take place on '+DAYDATE,x)
        return B.announce('Government buyback',ldate(o[1]) if o else None,ldate(p[1]) if p else None,lead(a[1]) if a else None)
    if re.search(r'Result of the USD/INR|Swap Auction, .*Result',t):
        d=pairs(get()); side='sell/buy' if re.search('Sell/Buy',t) else 'buy/sell'
        return B.result(f'Dollar swap, {side}',rd,amount(fact(d,'total amount accepted')),amount(fact(d,'notified')),settle=ldate(fact(d,'first leg settlement')) ,unit='USD bn')
    return ''
def weekly(T,problems):
    known={r['id'] for r in T['notes']}; ids=list(dict.fromkeys(re.findall(r'WSSView\.aspx\?Id=(\d+)',curl(WS))))[:3 if known else 9]; N={r['d']:r for r in T['notes']}
    if not ids: raise ValueError('issue list not read')
    for i in reversed(ids):
        if i in known: continue
        s=BeautifulSoup(curl(f'{BASE}WSSView.aspx?Id={i}'),'lxml'); rel=ldate(re.search(r'Date : ([A-Z][a-z]{2} \d{2}, \d{4})',s.get_text(' ',strip=True))[1])
        rows=[[x.get_text(' ',strip=True) for x in tr.find_all(['td','th'])] for tr in s.find_all('tr') if not tr.find('table')]
        hd=[c for c in rows if len(c)>=5 and re.match(r'[A-Z][a-z]{2,4}\.? \d',c[0])][0]; n=[c for c in rows if c and c[0].startswith('1.1 Notes in Circulation')][0]
        a=re.match(r'([A-Z][a-z]{2})[a-z]*\.? (\d+)',hd[2]); d=dt.datetime.strptime(f'{a[1]} {a[2]} {rel.year}','%b %d %Y').date(); d=d.replace(year=rel.year-1) if d>rel else d; v=num(n[3]); was=N[max(N)]['v'] if N else v
        if not v or not .85<v/was<1.18 or not 0<(rel-d).days<15: raise ValueError(f'notes in circulation not read: {d} {v}')
        if d>=START-D1*8: N[str(d)]=dict(d=str(d),v=v,id=i); print(f'added notes in circulation {d}: {v:,.0f}')
    T['notes']=[N[k] for k in sorted(N)]
# ------------------------------------------------------------------ daily liquidity
def daily(T,today,problems,recheck=False):
    days={r['d']:r for r in T['days']}; since=(today-D1*RECHECK if recheck else dt.date.fromisoformat(max(days))-D1*3) if days else START
    Q=index(MM,since,today,r'prid=(\d+)'); best={}
    if not Q: raise RuntimeError('RBI returned an empty list of daily releases')
    for i,(rd,t) in Q.items():
        m=re.search(r'Money Market Operations as on ([A-Z][a-z]+ \d{1,2}, \d{4})',t)
        if m:
            d=ldate(m[1])
            if d>=START and (d not in best or int(i)>int(best[d][0])): best[d]=(i,t)
    for d,(i,t) in sorted(best.items()):
        T['days']=[days[z] for z in sorted(days)]; k=str(d); old=days.get(k)
        if old and int(i)<=int(old['prid']) and not (recheck and (today-d).days<=RECHECK): continue
        try:
            h=curl(f'{MM}?prid={i}'); r=parse_mmo(h); p=days.get(str(d-D1)); e=check_day(d,r,dict(cash=p['cash'],net=p['net'],crr=p['crr']) if p else None)
            if e: raise ValueError('; '.join(e))
            o=defaultdict(float); due=defaultdict(float)
            for x in r['ops']:
                o[x[0]]+=x[4]
                if x[0] in('VRR','VRRR') and x[3]>k and x[4]: due[(x[3],x[0],x[1],x[2])]+=x[4]
            n=re.findall(r'Press Release\s*:\s*(20\d\d-20\d\d/\d+)',BeautifulSoup(h,'lxml').get_text(' ',strip=True))
            new=dict(d=k,sys=round(r['cash']-r['req']-r['net'],2),cash=r['cash'],crr=r['req'],net=r['net'],repo=round(o['VRR']+o['FR'],2),msf=o['MSF'],slf=r['slf'],rev=o['VRRR'],sdf=o['SDF'],call=r.get('wacr'),pr=n[-1] if n else None,prid=i)
            if old!=new: print(('corrected' if old else 'added'),f"{k}: system liquidity {new['sys']:,.0f}"+(f" (was {old['sys']:,.0f})" if old else ''))
            days[k]=new
            if r.get('ndl') and r.get('ndl_dt') and r['ndl_dt']!='None':
                if abs(r['ndl'])>2*r['cash']+20e5: raise ValueError('durable liquidity not plausible')
                if T['core'].get(r['ndl_dt'])!=r['ndl'] and (r['ndl_dt'] not in T['core'] or k>=T.get('core_from','')): print(f"core liquidity {r['ndl_dt']}: {r['ndl']:,.0f}"); T['core'][r['ndl_dt']]=r['ndl']; T['core_from']=k
            if k==max(days): T['due']=[dict(d=a[0],k=a[1],sold=a[2],ten=a[3],amt=v) for a,v in sorted(due.items())]
        except Refused as x: raise
        except Exception as x: problems.append(f'{t} (prid {i}): {x}')
    else:
        if recheck: T['rechecked']=str(today)
    T['days']=[days[k] for k in sorted(days)]
def releases(T,S,today,problems):
    held=None; first=not S['seen']; since=dt.date(2026,10,26) if first else today-D1*RECHECK; B=Book(T['events']); A={(a['d'],a['t']):a for a in T['news']}; seen=set(S['seen'])
    P=index(PR,since,today,r'prid=(\d+)'); N=index(NO,since,today,r'Id=(\d+)')
    if not P: raise RuntimeError('RBI returned an empty list of press releases')
    P={**{k:tuple(v) for k,v in S.get('retry',{}).items()},**P}      # anything an earlier run could not read
    for i,(rd,t) in sorted(P.items(),key=lambda z:int(z[0])):
        if i in seen: continue
        t=re.sub(r'\s+',' ',t); d=ldate(rd)
        if re.search(LOOK,t) and not re.search(SKIP,t) and d>=START: A[(str(d),t)]=dict(d=str(d),t=t)
        try:
            u=read_release(B,i,d,t)
            if u: print('auction:',u)
            seen.add(i)
        except Refused as x: held=x; break
        except Exception as x: problems.append(f'press release {i}, "{t}": {x}')
    for i,(rd,t) in sorted(N.items(),key=lambda z:int(z[0])):
        if 'n'+i in seen: continue
        seen.add('n'+i); t=re.sub(r'\s+',' ',t); d=ldate(rd)
        if d>=START and re.search(r'Cash Reserve|\bCRR\b|Risk Reserve|Liquidity Adjustment|Standing Deposit|Standing Liquidity|Marginal Standing|Repo Rate|Bank Rate',t): A[(str(d),t)]=dict(d=str(d),t=t)
    T['events']=sorted((x for x in B.e.values() if x['on']>=str(START)),key=lambda x:(x['on'],x['k'])); T['news']=sorted(A.values(),key=lambda a:(a['d'],a['t'])); S['seen']=sorted(seen,key=lambda x:int(x.strip('n')))[-4000:]; S['retry']={i:v for i,v in P.items() if i not in seen}
    if held: raise held
# ------------------------------------------------------------------ daily estimate of core liquidity and government cash
def estimate(T,rate=None,upto=None):
    """RBI gives core (durable) liquidity for the 15th and month-end only, about two weeks late. Every other day is estimated:
    core today = core yesterday - rise in CRR requirement - rise in notes in circulation + OMOs and dollar swaps + other flows.
    "Other flows" (mostly RBI's dollar sales) is not published. Between two RBI figures it is what makes the path meet both;
    after the latest RBI figure it is assumed to run at the average weekday pace of the last two gaps.
    Government cash = core liquidity - system liquidity. A new RBI figure replaces the estimates before it on the next run."""
    day=dt.date.fromisoformat; days={day(r['d']):r for r in T['days']}; crr={**{day(b['d']):b['crr'] for b in T['base']},**{d:r['crr'] for d,r in days.items()}}
    known={**{day(b['d']):b['core'] for b in T['base']},**{day(k):v for k,v in T['core'].items() if day(k) in days}}
    if upto: known={k:v for k,v in known.items() if k<=upto}
    K=sorted(known); last=max(days); wd=lambda a,b:[a+D1*i for i in range(1,(b-a).days+1) if (a+D1*i).weekday()<5]
    N=sorted((day(n['d']),n['v']) for n in T['notes'])
    if upto: N=[n for n in N if n[0]<=upto+D1*3]
    cur=defaultdict(float)
    for (a,x),(b,y) in zip(N,N[1:]):
        for d in wd(a,b): cur[d]=(y-x)/len(wd(a,b))
    a,b=N[max(0,len(N)-5)],N[-1]; pace=(b[1]-a[1])/len(wd(a[0],b[0]))
    for d in wd(b[0],last): cur[d]=pace
    ops=defaultdict(float); missing=[]
    for e in T['events']:
        if not e.get('acc') or not e.get('settle') or not re.match('OMO|Dollar swap',e['k']): continue
        v=e['acc']
        if e.get('u'):
            if not rate: missing.append(e['k']); continue
            v=v*rate*100                    # US$ billion to rupees crore
        ops[day(e['settle'])]+=v*(-1 if re.search('sale|sell/buy',e['k']) else 1)
    def crr_on(d):
        while d not in crr: d-=D1
        return crr[d]
    tot=lambda f,a,b: sum(f[a+D1*i] for i in range(1,(b-a).days+1)); gaps=[]; other={}
    for p,q in zip(K,K[1:]):
        o=known[q]-known[p]+crr_on(q)-crr_on(p)+tot(cur,p,q)-tot(ops,p,q); gaps.append((o,len(wd(p,q))))
        for d in wd(p,q): other[d]=o/len(wd(p,q))
    g=gaps[-2:]; run=sum(x for x,_ in g)/sum(n for _,n in g)
    for d in wd(K[-1],last): other[d]=run
    core={K[0]:known[K[0]]}; d=K[0]
    while d<last:
        d+=D1; core[d]=known[d] if d in known else core[d-D1]-(crr_on(d)-crr_on(d-D1))-cur[d]+ops[d]+other.get(d,0)
    rows=[dict(d=str(d),core=round(core[d]),gov=round(core[d]-days[d]['sys']),k='rbi' if d in known else 'mid' if d<K[-1] else 'est') for d in sorted(days)]
    p=K[-1]; return dict(rows=rows,last=str(p),steps=dict(start=known[p],crr=-(crr_on(last)-crr_on(p)),notes=-tot(cur,p,last),ops=tot(ops,p,last),other=run*len(wd(p,last)),end=core[last]),pace=round(run),notes_to=str(N[-1][0]),known=[str(k) for k in K],missing=missing)
def half(d):
    """first and last day of the CRR fortnight that d falls in: 1st to 15th, 16th to month-end"""
    if d.day<16: return d.replace(day=1),d.replace(day=15)
    return d.replace(day=16),(d.replace(day=28)+D1*4).replace(day=1)-D1
CUSHION=1925      # average cash above CRR in three full fortnights before the reserve began: 1,871, 1,859 and 2,044
def locked(T):
    """FERR (Foreign Exchange Risk Reserve): cash banks must keep with RBI every day on top of CRR. RBI does not publish the total.
    On one day, cash above CRR = FERR + cushion + CRR money held early or late. Over a full fortnight the last part averages out, so
    FERR = fortnight average of (cash - CRR requirement) - cushion. An unfinished fortnight keeps the last finished one's figure.
    It cannot exceed the lowest day's cash minus the daily CRR minimum (99% of the requirement, 90% since 1 December 2026)."""
    days={dt.date.fromisoformat(x['d']):x for x in T['days']}; rows=[dict(x) for x in T['ferr_base']]; newmin=min((dt.date.fromisoformat(n['d']) for n in T['news'] if re.search('Daily Minimum Cash Reserve',n['t']) and n['d']>'2026-12-01'),default=None); a=min(days); last=max(days)
    while a<=last:
        a,b=half(a); D=[a+D1*i for i in range((b-a).days+1)]
        if all(d in days for d in D):
            ex=sum(days[d]['cash']-days[d]['crr'] for d in D)/len(D); cap=min(days[d]['cash']-(.99 if d<dt.date(2026,12,1) else .90)*days[d]['crr'] for d in D) if not newmin or b<newmin else ex      # RBI changed the daily minimum again: do without this limit
            rows.append(dict(a=str(a),b=str(b),n=len(D),ex=round(ex),cap=round(cap),ferr=round(max(0,min(ex-CUSHION,cap)))))
        a=b+D1
    out={}
    for d in sorted(days):
        k=[x for x in rows if x['b']<=str(half(d)[1])]; out[str(d)]=k[-1]['ferr']
    rule=[n for n in T['news'] if 'Risk Reserve' in n['t'] and n['d']>'2026-12-03']
    return dict(cushion=CUSHION,rows=rows,days=out,open=str(half(last)[1]) if rows[-1]['b']!=str(half(last)[1]) else None,rule=rule[-1] if rule else None)
def update_estimate(T):
    old=T.get('est'); rate=None
    try: rate=[x['rate'] for x in json.load(open('site/fpi.json'))['days'] if x.get('rate')][-1]
    except Exception: pass
    new=estimate(T,rate); T.setdefault('score',[])
    for k in new['known']:                  # RBI has published a figure that was an estimate until now: keep score
        o=[r for r in (old or {}).get('rows',[]) if r['d']==k and r['k']=='est']
        if o and k not in [x['d'] for x in T['score']]: T['score'].append(dict(d=k,est=o[0]['core'],act=T['core'][k],how='live')); print(f"estimate for {k} was {o[0]['core']:,.0f}, RBI says {T['core'][k]:,.0f}: replaced")
    T['est']=new; T['ferr']=locked(T)
    if new['missing']: raise ValueError('dollar rate not available, so a swap is not in the core estimate')
    if (dt.date.fromisoformat(T['days'][-1]['d'])-dt.date.fromisoformat(new['last'])).days>50: raise ValueError(f"no new core figure from RBI since {new['last']}")
def main():
    T=json.load(open(FILE)); S=json.load(open('state.json')) if os.path.exists('state.json') else dict(seen=[]); now=dt.datetime.now(IST); today=now.date(); problems=[]; refused=False
    for k,v in dict(days=[],core={},due=[],events=[],news=[],notes=[]).items(): T.setdefault(k,v)
    for name,f in (('daily figures',lambda: daily(T,today,problems)),('press releases',lambda: releases(T,S,today,problems)),('weekly supplement',lambda: weekly(T,problems)),('re-check of the last 15 days',lambda: T.get('rechecked')==str(today) or daily(T,today,problems,True))):
        try: f()
        except Refused as x: refused=True; print(f'{name}: {x}')
        except Exception as x: problems.append(f'{name}: {x}')
    try: update_estimate(T)
    except Exception as x: problems.append(f'core estimate: {x}')
    S['refused']=S.get('refused',0)+1 if refused else 0
    if S['refused']>=6: problems.append('RBI has refused some pages in the last six runs')
    if not T['days']: print('STOP:',problems); sys.exit(1)
    last=T['days'][-1]; have={r['d'] for r in T['days']}; a=dt.date.fromisoformat(T['days'][0]['d'])
    gaps=[str(a+D1*k) for k in range((dt.date.fromisoformat(last['d'])-a).days) if str(a+D1*k) not in have]
    if gaps: print('note: no figure for',', '.join(gaps[-10:]))
    if (today-dt.date.fromisoformat(last['d'])).days>6: problems.append(f"no new daily RBI release since {last['d']}")
    T['updated']=now.isoformat(timespec='minutes'); T['issues']=len(problems)
    json.dump(T,open(FILE,'w'),ensure_ascii=False,indent=0); json.dump(S,open('state.json','w'))
    print(f"latest RBI day {last['d']}: system liquidity {last['sys']:,.0f}; {len(T['days'])} days, {len(T['events'])} auctions, {len(T['core'])} core figures, {len(T['news'])} announcements")
    if problems: open('problems.txt','w').write('\n'.join(problems)); print('PROBLEMS (good figures were still saved):',*problems,sep='\n  ')
if __name__=='__main__': main()
