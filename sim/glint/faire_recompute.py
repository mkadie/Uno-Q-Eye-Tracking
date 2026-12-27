import json,collections,numpy as np,sys
rng=np.random.default_rng(0)
R=[]
for l in open(sys.argv[1]):
    try: R.append(json.loads(l))
    except Exception: pass
kinds=collections.Counter(','.join(k for k in r if k.startswith('_') or k in('type','event','kind')) for r in R); print(kinds)
sess=[];cur=None
for r in R:
    if 'shot' in r:
        if cur is None or r['shot']<=cur[-1]['shot'] : cur=[];sess.append(cur)
        cur.append(r)
    elif cur is not None and not 'shot' in r: cur=None
thr=[r for s in sess for r in s]
print('sessions',len(sess),'throws',len(thr))
v=[r for r in thr if r.get('valid') and r.get('err_deg') is not None]
e=np.array([r['err_deg'] for r in v]);print('valid',len(v),'p50/p95',np.percentile(e,[50,95]))
med=[];raw=[];loo=[];roll=[];held=None
for s in sess:
    q=[r for r in s if r.get('valid') and r.get('err_deg') is not None and r.get('err_dx') is not None]
    if not q: continue
    k=np.median([r['err_deg']/max(r['err_px'],1e-6) for r in q])
    d=np.array([[r['err_dx'],r['err_dy']] for r in q])
    m=np.median([r['err_deg'] for r in q]);med.append(m)
    if len(q)>=30-6 and m<2.6: print('held-ish',len(s),len(q),m,np.percentile([r['err_deg'] for r in q],95))
    if len(q)>=8:
        n=len(q)
        raw.append(np.median(np.hypot(*d.T))*k)
        l=np.array([d[i]-np.median(np.delete(d,i,0),0) for i in range(n)]);loo.append(np.median(np.hypot(*l.T))*k)
        # causal: correct by median of previous 5 throws
        c=np.array([d[i]-(np.median(d[max(0,i-5):i],0) if i>=3 else 0) for i in range(n)]);roll.append(np.median(np.hypot(*c.T))*k)
med=np.array(med);print('visitors',len(med),'median of medians',np.median(med),'<=1.5:',(med<=1.5).mean(),'<=2:',(med<=2).mean(),'<=5:',(med<=5).mean(),'best',np.sort(med)[:6])
print('n>=8 sessions',len(raw),'raw',np.median(raw),'LOO const-offset removed',np.median(loo),'causal prev-5 offset',np.median(roll))
