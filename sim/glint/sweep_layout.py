"""LED placement: 15 layouts, 6 seeds, normal and stressed (35% of glints lost, larger head box)."""
import sys,time,pccr,numpy as np
from multiprocessing import Pool
def corners(w,t,b): return [[-w,t,10],[w,t,10],[-w,b,10],[w,b,10]]
P={
'1: one lamp between cameras (top centre)':[[-7,-140,31]],
'2: beside each lens (on-axis, 10 mm)':[[101,-144,31],[-115,-141,31]],
'2: top corners':[[-190,-115,10],[190,-115,10]],
'2: bottom corners':[[-190,115,10],[190,115,10]],
'2: mid left/right sides':[[-190,0,10],[190,0,10]],
'2: bottom centre pair +-60':[[-60,120,10],[60,120,10]],
'2: top centre + bottom centre':[[-7,-140,20],[0,115,10]],
'2: diagonal':[[-190,-110,10],[190,115,10]],
'3: bottom corners + top centre':[[-190,115,10],[190,115,10],[-7,-140,20]],
'4: four corners':corners(190,-110,115),
'4: wide +-300 mm':corners(300,-150,150),
'4: tight around cameras':[[-60,-120,20],[60,-120,20],[-60,-165,20],[60,-165,20]],
'4: bottom row':[[-190,115,10],[-60,115,10],[60,115,10],[190,115,10]],
'6: corners + mid sides':corners(190,-110,115)+[[-190,0,10],[190,0,10]],
'8: full ring':corners(190,-110,115)+[[-190,0,10],[190,0,10],[0,115,10],[-7,-115,10]],
}
V0=pccr.visible
def job(a):
    n,l,seed,mode=a
    k=dict(leds=l,known_RK=True,seed=seed,npeople=24,ntest=16)
    if mode=='stress':
        r=np.random.default_rng(seed+99)
        pccr.visible=lambda S,G,Pu,f,z:V0(S,G,Pu,f,z)&(r.random(S.shape[:-1])>.35)
        k['box']=(120,80,120); k['z0']=620
    else: pccr.visible=V0
    x=pccr.run(**k); return n,mode,x['med'],x['p95'],x['cov']
if __name__=='__main__':
    t=time.time(); J=[(n,l,s,m) for n,l in P.items() for s in range(int(sys.argv[1]) if len(sys.argv)>1 else 6) for m in('normal','stress')]
    with Pool(4) as p: R=p.map(job,J,chunksize=2)
    print(f"{'layout':44s} normal med±se   p95 | stress med±se  p95  usable")
    for n in P:
        f=lambda m:np.array([r[2:] for r in R if r[0]==n and r[1]==m])
        a,b=f('normal'),f('stress')
        print(f"{n:44s} {a[:,0].mean():.2f}±{a[:,0].std(ddof=1)/len(a)**.5:.2f} {a[:,1].mean():.2f} | {b[:,0].mean():.2f}±{b[:,0].std(ddof=1)/len(a)**.5:.2f} {b[:,1].mean():.2f} {100*b[:,2].mean():.0f}%")
    print(round(time.time()-t),'s')
