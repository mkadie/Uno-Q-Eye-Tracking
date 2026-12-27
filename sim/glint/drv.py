import os,sys,time,json
from multiprocessing import Pool
from pccr import *
from pccr import fmt
L4=[[-190,-110,10],[190,-110,10],[-190,115,10],[190,115,10]]
C1,C2=CAM
def one(a):
    n,k=a; r=run(**k); r['name']=n; return r
def go(cfgs,base=dict(npeople=16,ntest=24)):
    t=time.time()
    with Pool(4) as p:
        res=p.map(one,[(n,{**base,**k}) for n,k in cfgs],chunksize=1)
    for r in res: print(f"{r['name']:52s}",fmt(r))
    print('secs',round(time.time()-t))
