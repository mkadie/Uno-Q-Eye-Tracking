import sys,time,numpy as np
from multiprocessing import Pool
from pccr import *
L3=[[-190,115,10],[190,115,10],[-7,-140,20]]
one=CAM[:1]
C={'BASE 2 cams, 3 LEDs, 0.15px, 0.5mm rig':{},
'1 camera':dict(cams=one),
'1 camera, 0.3px':dict(cams=one,sg=.3,sp=.3),
'2 cams, 0.3px':dict(sg=.3,sp=.3),
'1 camera, head box +-120/80/120':dict(cams=one,box=(120,80,120)),
'2 cams, head box +-120/80/120':dict(box=(120,80,120)),
'rig error 2 mm':dict(geo_led=2,geo_cam=2),
'rig error 10 mm (tape, as today)':dict(geo_led=10,geo_cam=10),
'10 mm rig + big head box':dict(geo_led=10,geo_cam=10,box=(120,80,120)),
'camera angle error 0.3 deg':dict(cam_ang=.3),
'pupil drift 0 (constant light)':dict(shift_sd=0),
'pupil drift 0.10 mm (light changes)':dict(shift_sd=.1),
'OPTIMISTIC full-res .15px, drift .03':dict(f=2722.,shift_sd=.03),
'PESSIMISTIC .5px, drift .1, 2mm, big box':dict(sg=.5,sp=.5,shift_sd=.1,geo_led=2,geo_cam=2,box=(120,80,120)),
'PESSIMISTIC + 10-frame dwell':dict(sg=.5,sp=.5,shift_sd=.1,geo_led=2,geo_cam=2,box=(120,80,120),frames=10)}
def job(a):
    n,s=a; r=run(L3,seed=s,npeople=12,ntest=16,**C[n]); return n,r['med'],r['mean'],r['p95'],r['cov']
if __name__=='__main__':
    t=time.time(); seeds=[int(x) for x in sys.argv[1:]]
    with Pool(4) as p: R=p.map(job,[(n,s) for n in C for s in seeds],chunksize=1)
    for n in C:
        a=np.array([r[1:] for r in R if r[0]==n]); m=a.mean(0); se=a[:,0].std(ddof=1)/len(a)**.5
        print(f"{n:42s} med {m[0]:.2f}±{se:.2f} mean {m[1]:.2f} p95 {m[2]:.2f} usable {100*m[3]:.0f}%")
    print(round(time.time()-t),'s')
