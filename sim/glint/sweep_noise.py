from drv import *
c=[]
for s in(.1,.15,.3,.5):
    c.append((f'binned 1640 noise {s}px, 1 frame',dict(leds=L4,sg=s,sp=s)))
    c.append((f'binned 1640 noise {s}px, 10-frame dwell',dict(leds=L4,sg=s,sp=s,frames=10)))
    c.append((f'full-res f=2722 noise {s}px, 1 frame',dict(leds=L4,sg=s,sp=s,f=2722.)))
go(c)
