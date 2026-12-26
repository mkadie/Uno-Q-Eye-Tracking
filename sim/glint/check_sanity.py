from pccr import *; import time
L4=[[-190,-110,10],[190,-110,10],[-190,115,10],[190,115,10]]
t=time.time()
print('sanity: no noise, sphere, perfect rig, known R/K:',fmt(run(L4,sg=1e-3,sp=1e-3,geo_led=0,geo_cam=0,cam_ang=0,shift_sd=0,Qmean=0,Qsd=0,known_RK=True)),time.time()-t)
print('same, R/K fitted:',fmt(run(L4,sg=1e-3,sp=1e-3,geo_led=0,geo_cam=0,cam_ang=0,shift_sd=0,Qmean=0,Qsd=0)))
print('+ asphere only:',fmt(run(L4,sg=1e-3,sp=1e-3,geo_led=0,geo_cam=0,cam_ang=0,shift_sd=0)))
print('px noise only .15:',fmt(run(L4,geo_led=0,geo_cam=0,cam_ang=0,shift_sd=0,Qmean=0,Qsd=0)))
print('rig err only:',fmt(run(L4,sg=1e-3,sp=1e-3,shift_sd=0,Qmean=0,Qsd=0)))
print('pupil shift only:',fmt(run(L4,sg=1e-3,sp=1e-3,geo_led=0,geo_cam=0,cam_ang=0,Qmean=0,Qsd=0)))
print('all:',fmt(run(L4)),time.time()-t)
