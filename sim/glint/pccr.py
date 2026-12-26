"""Monte Carlo of stereo pupil + corneal-glint gaze on the measured UNO Q rig.
Truth: aspheric (conicoid) cornea, per-person R/K/kappa, pupil refraction, exact
Fermat ray paths. Solver: spherical cornea, per-person R/K/kappa learned from 9
noisy calibration points. Frame: screen centre, x right, y down, z to viewer, mm."""
import numpy as np
CAM=np.array([[91.,-144,31],[-105,-141,31]]); FPX=1361.
W,H=338.,190.; N_AQ=1.3375; IPD=63.; ROT=5.3+7.8   # rot centre -> corneal apex ~13.1
def unit(v): return v/np.linalg.norm(v,axis=-1,keepdims=True)
def frame(ax):
    up=np.zeros_like(ax); up[...,1]=1.
    e1=unit(np.cross(up,ax)); return e1,np.cross(ax,e1)
def surf(xy,R,Q):
    r2=(xy**2).sum(-1); s=np.sqrt(np.maximum(1-(1+Q)*r2/R**2,1e-4))
    return r2/R/(1+s), xy/(R*s)[...,None]
def path(o,l,apex,ax,e1,e2,R,Q,n2,xy0,it=7):
    """stationary point on the cornea of |o-q|+n2|q-l|  (n2=1 mirror, n2=n refraction)"""
    xy=xy0.copy()
    def grad(xy):
        z,dz=surf(xy,R,Q)
        q=apex+xy[...,:1]*e1+xy[...,1:]*e2-z[...,None]*ax
        g=unit(q-o)+n2*unit(q-l) if n2==1 else unit(q-o)-n2*unit(l-q)
        t1=e1-dz[...,:1]*ax; t2=e2-dz[...,1:]*ax
        return np.stack([(g*t1).sum(-1),(g*t2).sum(-1)],-1),q
    h=1e-5
    for _ in range(it):
        g,_q=grad(xy)
        a=(grad(xy+[h,0])[0]-g)/h; b=(grad(xy+[0,h])[0]-g)/h
        det=a[...,0]*b[...,1]-a[...,1]*b[...,0]; det=np.where(np.abs(det)<1e-12,1e-12,det)
        d=np.stack([(b[...,1]*g[...,0]-b[...,0]*g[...,1])/det,(-a[...,1]*g[...,0]+a[...,0]*g[...,1])/det],-1)
        xy=xy-np.clip(d,-2,2); r=np.linalg.norm(xy,axis=-1,keepdims=True); xy=xy*np.minimum(1,6.8/np.maximum(r,1e-9))
    return grad(xy)[1],xy
def proj(q,o,f): d=q-o; return -f*d[...,:2]/d[...,2:]*-1
def predict(c,ax,R,K,Q,leds,f,cams,shift=None):
    """c: corneal centre of curvature (sphere centre at apex-R*ax). -> glints[n,cam,led,2], pupil[n,cam,2], glint xy on cornea"""
    e1,e2=frame(ax); apex=c+R[...,None]*ax
    pup=c+K[...,None]*ax
    if shift is not None: pup=pup+shift[...,:1]*e1+shift[...,1:]*e2
    G=[];P=[];S=[]
    for o in cams:
        g=[];s=[]
        for l in leds:
            m=unit(unit(o-c)+unit(l-c)); x0=R[...,None]*np.stack([(m*e1).sum(-1),(m*e2).sum(-1)],-1)
            q,xy=path(o,l,apex,ax,e1,e2,R,Q,1,x0); g.append(proj(q,o,f)); s.append(xy)
        m=unit(o-c); x0=.45*R[...,None]*np.stack([(m*e1).sum(-1),(m*e2).sum(-1)],-1)
        q,_=path(o,pup,apex,ax,e1,e2,R,Q,N_AQ,x0); P.append(proj(q,o,f)); G.append(np.stack(g,1)); S.append(np.stack(s,1))
    return np.stack(G,1),np.stack(P,1),np.stack(S,1)
def ang2v(a): # yaw,pitch -> unit vec toward screen (-z)
    y,p=a[...,0],a[...,1]; return np.stack([np.sin(y)*np.cos(p),np.sin(p),-np.cos(y)*np.cos(p)],-1)
def v2ang(v): return np.stack([np.arctan2(v[...,0],-v[...,2]),np.arcsin(np.clip(v[...,1],-1,1))],-1)
def solve(Gm,Pm,Wg,c0,a0,R,K,leds,f,cams,sg,sp,it=5):
    n=len(c0); th=np.concatenate([c0,a0],-1); Q0=np.zeros(n)
    def res(t):
        G,P,_=predict(t[:,:3],ang2v(t[:,3:]),R,K,Q0,leds,f,cams)
        return np.concatenate([((G-Gm)*Wg[...,None]/sg).reshape(n,-1),((P-Pm)/sp).reshape(n,-1),
              (t[:,:3]-c0)/30.,(t[:,3:]-a0)/.6],-1)
    st=np.array([.02,.02,.05,1e-3,1e-3])
    for _ in range(it):
        r=res(th); J=np.stack([(res(th+st*(np.arange(5)==k))-r)/st[k] for k in range(5)],-1)
        A=np.einsum('nij,nik->njk',J,J)+1e-9*np.eye(5); g=np.einsum('nij,ni->nj',J,r)
        d=np.linalg.solve(A,g[...,None])[...,0]
        th=th-np.clip(d,[-15,-15,-15,-.4,-.4],[15,15,15,.4,.4])
    return th
def scene(tgt,eyec,kap):
    """eye pose so that visual axis hits tgt. eyec = rotation centre"""
    a=v2ang(unit(tgt-eyec))-kap
    for _ in range(4):
        ax=ang2v(a); c=eyec+5.3*ax; vis=ang2v(a+kap); 
        s=-c[...,2]/vis[...,2]; hit=c+s[...,None]*vis
        a=a+(v2ang(unit(tgt-c))-v2ang(unit(hit-c)))
    return c,a
def visible(S,G,P,f,z,rp=2.0,sep_mm=.9):
    """usable glint: on cornea, not under a lid, separable from other glints and off the pupil edge"""
    x,y=S[...,0],S[...,1]; r=np.hypot(x,y)
    ok=(r<5.2)&(y>-3.6)&(y<4.6)
    return ok
def run(leds,f=FPX,sg=.15,sp=.15,npeople=24,ntest=40,seed=0,box=(40,30,60),z0=600,caltime_still=True,
        geo_led=.5,geo_cam=.5,cam_ang=.03,shift_sd=.05,Qmean=-.26,Qsd=.1,cams=CAM,frames_cal=20,frames=1,known_RK=False,ret=False,x0=(0,0)):
    rng=np.random.default_rng(seed); leds=np.asarray(leds,float); ncal=9
    # assumed vs true geometry (calibration-of-the-rig error)
    ledT=leds+rng.normal(0,geo_led,leds.shape); camT=cams+rng.normal(0,geo_cam,cams.shape)
    camOff=rng.normal(0,np.radians(cam_ang),(len(cams),2))*f
    out=[];jit=[];nv=[]
    P=npeople
    R=rng.normal(7.8,.25,P); K=rng.normal(4.2,.2,P); Q=rng.normal(Qmean,Qsd,P)
    pog={}
    gx,gy=np.meshgrid([-.4,0,.4],[-.4,0,.4]); calT=np.stack([gx.ravel()*W,gy.ravel()*H],-1)
    est=[]
    headc=np.stack([rng.uniform(-20,20,P)+x0[0],rng.uniform(-15,15,P)+x0[1],rng.normal(z0,15,P)],-1)
    tT=np.stack([rng.uniform(-.47,.47,(P,ntest))*W,rng.uniform(-.47,.47,(P,ntest))*H],-1)
    hT=headc[:,None]+rng.uniform(-1,1,(P,ntest,3))*np.array(box)
    for eye in(-1,1):
        kap=np.radians(np.stack([rng.normal(5,1.2,P)*-eye,rng.normal(-1.5,1,P)],-1))
        sh=rng.normal(0,shift_sd,(P,ntest,2))            # pupil-centre drift with pupil size since calibration
        T=np.concatenate([np.broadcast_to(calT,(P,ncal,2)),tT],1); T=np.concatenate([T,np.zeros((P,ncal+ntest,1))],-1)
        Hd=np.concatenate([np.broadcast_to(headc[:,None],(P,ncal,3))+rng.normal(0,3,(P,ncal,3)),hT],1)
        E=Hd+np.array([eye*IPD/2,0,0]); n=P*(ncal+ntest); rep=ncal+ntest
        pid=np.repeat(np.arange(P),rep); T=T.reshape(-1,3); E=E.reshape(-1,3)
        c,a=scene(T,E,kap[pid]); S=np.concatenate([np.zeros((P,ncal,2)),sh],1).reshape(-1,2)
        G,Pu,Sf=predict(c,ang2v(a),R[pid],K[pid],Q[pid],ledT,f,camT,S)
        ok=visible(Sf,G,Pu,f,z0)
        # glints closer than 3 px merge: drop the second
        for i in range(len(leds)):
            for j in range(i):
                ok[...,i]&=~((np.linalg.norm(G[:,:,i]-G[:,:,j],axis=-1)<3)&ok[...,j])
        iscal=np.tile(np.arange(rep)<ncal,P)
        avg=np.where(iscal,np.sqrt(frames_cal),np.sqrt(frames))[:,None]
        Gm=G+rng.normal(0,1,G.shape)*sg/avg[...,None,None]+camOff[None,:,None]
        Pm=Pu+rng.normal(0,1,Pu.shape)*sp/avg[...,None]+camOff[None]
        Wg=ok.astype(float); nvis=ok.sum(-1); good=(nvis>=1).all(-1)&(nvis.sum(-1)>=(2 if len(cams)>1 else 2))
        rng2=np.random.default_rng(seed+7)
        c0=c+rng2.normal(0,8,c.shape); a0=a+rng2.normal(0,.1,a.shape)
        Rh=np.full(P,7.8) ;Kh=np.full(P,4.2)
        if known_RK: Rh,Kh=R.copy(),K.copy()
        ci=np.where(iscal)[0]
        def fitk(Rh,Kh):
            th=solve(Gm[ci],Pm[ci],Wg[ci],c0[ci],a0[ci],Rh[pid[ci]],Kh[pid[ci]],leds,f,cams,sg,sp)
            want=v2ang(unit(T[ci]-th[:,:3])); d=(want-th[:,3:]).reshape(P,ncal,2); w=good[ci].reshape(P,ncal,1)+1e-9
            k=(d*w).sum(1)/w.sum(1); e=((d-k[:,None])**2*w).sum((1,2)); return k,e
        if not known_RK:  # small grid search on K (gain) and R per person
            best=np.full(P,np.inf); bR=Rh.copy();bK=Kh.copy();bk=np.zeros((P,2))
            for r in(7.4,7.8,8.2):
                for kk in(3.7,3.95,4.2,4.45,4.7):
                    k,e=fitk(np.full(P,r),np.full(P,kk)); e=e+1e-6*(((r-7.8)/.25)**2+((kk-4.2)/.2)**2)
                    m=e<best; best[m]=e[m];bR[m]=r;bK[m]=kk;bk[m]=k[m]
            Rh,Kh,kh=bR,bK,bk
        else: kh,_=fitk(Rh,Kh)
        ti=np.where(~iscal)[0]
        th=solve(Gm[ti],Pm[ti],Wg[ti],c0[ti],a0[ti],Rh[pid[ti]],Kh[pid[ti]],leds,f,cams,sg,sp)
        vis=ang2v(th[:,3:]+kh[pid[ti]]); cc=th[:,:3]; hit=cc-(cc[:,2]/vis[:,2])[:,None]*vis
        g=good[ti]; hit[~g]=np.nan; pog[eye]=hit[:,:2]; nv.append(nvis[ti]); TT=T[ti]; mid=(E[ti])
    H2=np.stack([pog[-1],pog[1]]); import warnings; warnings.simplefilter('ignore')
    m=np.nanmean(H2,0); d=np.linalg.norm(m-TT[:,:2],axis=-1); dist=np.linalg.norm(TT-mid,axis=-1)
    err=np.degrees(np.arctan(d/dist)); cov=np.isfinite(err).mean()
    return dict(med=np.nanmedian(err),mean=np.nanmean(err),p95=np.nanpercentile(err,95),cov=cov,nv=np.mean(nv),err=err)
def fmt(r): return f"med {r['med']:.2f}  mean {r['mean']:.2f}  p95 {r['p95']:.2f}  coverage {100*r['cov']:.0f}%  glints/view {r['nv']:.2f}"
