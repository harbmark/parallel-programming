"""Numerical experiments for the background-notes solutions (Tasks 3.2c, 3.5, 4.1, 6.7, 7.2).
Run: python3 numerics.py   (needs numpy). Part 2 below prints extra checks for Tasks 4.1c and 6.7."""
import numpy as np, json
out={}
# 3.2c: D2 for sin at x=1
f=np.sin; x=1.0; ex=-np.sin(1.0)
rows=[]
prev=None
for h in [0.1,0.05,0.025,0.0125]:
    d=(f(x+h)-2*f(x)+f(x-h))/h**2; e=abs(d-ex)
    rows.append((h,e,None if prev is None else prev/e)); prev=e
out['32c']=rows
# 3.5: h=1e-1..1e-10
r35=[]
for k in range(1,11):
    h=10.0**-k; d=(f(x+h)-2*f(x)+f(x-h))/h**2; r35.append((h,abs(d-ex)))
out['35']=r35
# 4.1
lam=50.
def fe(dt,T=1.0):
    n=int(round(T/dt)); u=1.0
    for _ in range(n): u=(1-lam*dt)*u
    return u
def be(dt,T=1.0):
    n=int(round(T/dt)); u=1.0
    for _ in range(n): u=u/(1+lam*dt)
    return u
# largest dt without blowup (|g|<=1): scan dt = 1/n
res={}
blow=[]
for n in [20,25,30,40,50,60,100,200,400,800,1600,3200]:
    dt=1.0/n; blow.append((dt,lam*dt,abs(fe(dt))))
out['41b']=blow
# finer scan: dt around 0.04
scan=[]
for dt in [0.038,0.039,0.04,0.041,0.042]:
    n=1000; u=1.0
    for _ in range(n): u*=(1-lam*dt)
    scan.append((dt,abs(1-lam*dt),abs(u)))
out['41b2']=scan
ex1=np.exp(-lam)
conv=[]; prev=None
for n in [100,200,400,800,1600]:
    dt=1.0/n; e=abs(fe(dt)-ex1); conv.append((dt,e,None if prev is None else prev/e)); prev=e
out['41c']=conv
bec=[]
for dt in [1.0,0.5,0.1,0.04,0.02,0.01]:
    bec.append((dt,be(dt,T=1.0 if dt<=1 else 1)))
out['41d']=bec
# 6.6d
# 7.2 convergence & 6.7
def run(N,r,steps,mode='sin'):
    h=1.0/N; x=np.linspace(0,1,N+1); X,Y=np.meshgrid(x,x,indexing='ij')
    u=np.sin(np.pi*X)*np.sin(np.pi*Y)
    for _ in range(steps):
        un=u.copy()
        un[1:-1,1:-1]=u[1:-1,1:-1]+r*(u[2:,1:-1]+u[:-2,1:-1]+u[1:-1,2:]+u[1:-1,:-2]-4*u[1:-1,1:-1])
        u=un
    return u,X,Y,h
T=0.05; r=0.2
tab=[]; prev=None
for N in [16,32,64,128,256]:
    h=1.0/N; dt=r*h*h; steps=int(round(T/dt))
    # T/dt must be integer: r=0.2 -> steps=T*N^2/0.2 = 0.25 N^2 integer for N even
    u,X,Y,h=run(N,r,steps)
    Tfin=steps*dt
    ue=np.sin(np.pi*X)*np.sin(np.pi*Y)*np.exp(-2*np.pi**2*Tfin)
    e=u-ue; einf=np.abs(e).max(); e2=h*np.sqrt((e**2).sum())
    tab.append((N,h,steps,einf,e2,None if prev is None else np.log2(prev/e2))); prev=e2
out['72']=tab
# 6.7: 5% above bound r=0.25*1.05
N=64; rr=0.25*1.05
h=1/N; x=np.linspace(0,1,N+1); X,Y=np.meshgrid(x,x,indexing='ij')
u=np.sin(np.pi*X)*np.sin(np.pi*Y)+1e-8*np.random.default_rng(0).standard_normal(X.shape)*((X>0)&(X<1)&(Y>0)&(Y<1))
mx=[]
for s in range(1,401):
    un=u.copy(); un[1:-1,1:-1]=u[1:-1,1:-1]+rr*(u[2:,1:-1]+u[:-2,1:-1]+u[1:-1,2:]+u[1:-1,:-2]-4*u[1:-1,1:-1]); u=un
    if s in (50,100,150,200,250,300,400): mx.append((s,float(np.abs(u).max())))
out['67']=mx
# sign pattern check: checkerboard correlation
i=np.arange(N+1); cb=(-1.0)**(i[:,None]+i[None,:])
inner=u[1:-1,1:-1]; c=cb[1:-1,1:-1]
out['67cb']=float(abs((inner*c).sum())/ (np.linalg.norm(inner)*np.linalg.norm(c)))
am=np.unravel_index(np.abs(u).argmax(),u.shape); out['67arg']=(int(am[0]),int(am[1]))
# also r=0.25 exact stable test and r=0.26 growth
# 6.6d
for N in (1000,4000):
    pts=(N+1)**2; steps=0.1/(0.25/N**2); fl=7*pts*steps  # 6 flops? decide below
    out['66_%d'%N]=(pts,steps)
print("\n--- Part 2 ---")
import numpy as np
lam=50.;T=1.0
print("41c relative error forward Euler")
prev=None
for n in [10000,20000,40000,80000,160000]:
    dt=T/n; rel=abs(np.expm1(n*np.log1p(-lam*dt)+lam*T)); print(n,dt,rel,None if prev is None else prev/rel); prev=rel
# 6.7 patch
N=64; rr=0.25*1.05
x=np.linspace(0,1,N+1); X,Y=np.meshgrid(x,x,indexing='ij')
u=np.sin(np.pi*X)*np.sin(np.pi*Y)+1e-8*np.random.default_rng(0).standard_normal(X.shape)*((X>0)&(X<1)&(Y>0)&(Y<1))
for s in range(1,301):
    un=u.copy(); un[1:-1,1:-1]=u[1:-1,1:-1]+rr*(u[2:,1:-1]+u[:-2,1:-1]+u[1:-1,2:]+u[1:-1,:-2]-4*u[1:-1,1:-1]); u=un
    if s in (200,250,300):
        a=np.abs(u).max(); am=np.unravel_index(np.abs(u).argmax(),u.shape); print(s,a,am)
i,j=am
print(np.sign(u[i-2:i+3,j-2:j+3]).astype(int))
# fraction of neighbour pairs with opposite sign in interior
s=np.sign(u[1:-1,1:-1]); print("opp-sign frac x:",(s[1:,:]*s[:-1,:]<0).mean(),"y:",(s[:,1:]*s[:,:-1]<0).mean())
# same with r=0.2 for comparison

for k,v in out.items(): print(k,v)
