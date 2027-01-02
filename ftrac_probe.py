import update_cdcp as U, datetime as dt
D=dt.date; real=U.read
def read(h,k,s):
    r=real(h,k,s); M.append((len(h),'form' if 'btnExprtExcel' in h else 'file')); return r
U.read=read
for a,z in((D(2024,12,30),D(2025,1,3)),):
    for k in('CD','CP'):
        d=a
        while d<=z:
            if d.weekday()<5: M=[]; r=U.export(k,'PRI',d,d); print(k,d,len(r),round(sum(U.num(x['Issue Amount (Rs.)']) or 0 for x in r)/1e7),M)
            d+=U.D1
for a in(D(2024,12,30),):
    for k in('CD','CP'): M=[]; r=U.export(k,'PRI',a,a+6*U.D1); print('week',k,a,len(r),M)
