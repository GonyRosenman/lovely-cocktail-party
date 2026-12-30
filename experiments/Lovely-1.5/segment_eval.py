from corpus import *

def scaled(x):
    return x*(0.045/(1e-7+np.mean(x*x)**.5))
def pair(a,b,db=0):
    x,y=scaled(a),scaled(b)*10**(db/20)
    return (x+y)/max(1,np.max(abs(x+y)))
def run(ids):
    xs=[clips(u)[1] for u in ids]
    sessions={s:Graph(s) for s in ['pyannote','reverb']}
    samples=[]
    for i,u in enumerate(ids):
        for k in range(6):
            a=xs[i][k][1]
            b=xs[(i+1+k) % len(ids)][k+2][1]
            for t,x in [('solo',a),('mix',pair(a,b,[-6,0,6][k%3]))]:
                out={}
                for name,s in sessions.items():
                    out[name]=[]
                    for d in DUR:
                        y=s(x[:d*16])
                        out[name].append([float((1-y[:,0]).mean()),float(y[:,4:].sum(1).mean()),float(y[:,4:].sum(1)[-15:].mean())])
                samples.append((t,u,k,out))
    (CACHE/'segment.json').write_text(json.dumps(samples))
    for n in [*sessions,'both']:
        for t in ['solo','mix']:
            y=np.array([r[n] if n in r else (np.array(r['pyannote'])+r['reverb'])*.5 for typ,u,k,r in samples if typ==t])
            print(n,t,'speech min/med',np.percentile(y[:,:,0],[0,50],axis=0).round(2),'overlap',np.percentile(y[:,:,1],[0,5,25,50,95,100],axis=0).round(3))
if __name__=='__main__':run(DEV)
