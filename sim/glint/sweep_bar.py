"""Bar-specific questions: camera spacing, and monitor size with arms extended."""
import time,numpy as np,pccr
from multiprocessing import Pool
def cams(b,h): return np.array([[b/2,-h/2-49,31],[-b/2,-h/2-49,31.]])
def leds(w,h): return [[-w/2-21,h/2+15,10],[w/2+21,h/2+15,10],[0,-h/2-45,20]]
C={}
for b in(60,100,150,196,300): C[f'15in 338x190, 600 mm, camera spacing {b}']=(338,190,600,cams(b,190))
for nm,w,h,z in(('24in 531x299',531,299,650),('27in 598x336',598,336,650)):
    for b in(196,300): C[f'{nm}, {z} mm, camera spacing {b}']=(w,h,z,cams(b,h))
def job(a):
    n,s=a; w,h,z,c=C[n]; pccr.W,pccr.H=float(w),float(h)
    r=pccr.run(leds(w,h),cams=c,z0=z,seed=s,npeople=24,ntest=16,known_RK=True); return n,r['med'],r['p95'],r['cov'],r['nv']
if __name__=='__main__':
    t=time.time()
    with Pool(4) as p: R=p.map(job,[(n,s) for n in C for s in range(6)],chunksize=2)
    for n in C:
        a=np.array([r[1:] for r in R if r[0]==n]); m=a.mean(0)
        print(f"{n:46s} med {m[0]:.2f}±{a[:,0].std(ddof=1)/6**.5:.2f} p95 {m[1]:.2f} usable {100*m[2]:.0f}% glints/view {m[3]:.2f}")
    print(round(time.time()-t),'s')
