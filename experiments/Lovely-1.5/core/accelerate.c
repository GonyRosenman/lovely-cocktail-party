// macOS tensor primitives for the Love separator. Same FP32 weights and
// activations as the public ONNX graph. Apple Accelerate uses one BLAS thread.
#define ACCELERATE_NEW_LAPACK
#include <Accelerate/Accelerate.h>
#include <stdint.h>
#include <dispatch/dispatch.h>
#define halves(n, ...) dispatch_apply(2,DISPATCH_APPLY_AUTO,^(size_t j_){const size_t first=(n)*j_/2,last=(n)*(j_+1)/2; __VA_ARGS__ })
#include <string.h>
#include <math.h>
#include <arm_neon.h>
typedef size_t N;
static inline void product(N t,N in,N out,const float *a,const float *b,float *c,float keep){
    halves(t,cblas_sgemm(CblasRowMajor,CblasNoTrans,CblasTrans,(int)(last-first),(int)out,(int)in,1,a+first*in,(int)in,b,(int)in,keep,c+first*out,(int)out););
}
static inline void bias(N t,N width,float *restrict x,const float *restrict b){
    halves(t,for(N j=first;j<last;j++)for(N k=0;k<width;k++)x[j*width+k]+=b[k];);
}
// Fold global scalar normalization into channel-wise gain and shift.
static inline void norm(N t,float *restrict x,const float *restrict g,const float *restrict b){
    float av[2],sqv[2];float *m=av,*q=sqv;
    halves(t,
        vDSP_meanv(x+first*512,1,&m[j_],(last-first)*512);
        vDSP_measqv(x+first*512,1,&q[j_],(last-first)*512);
    );
    float mean=(m[0]*(t/2)+m[1]*(t-t/2))/t;
    float sq=(q[0]*(t/2)+q[1]*(t-t/2))/t;
    float inv=1.f/sqrtf(fmaxf(sq-mean*mean,0)+1e-8f);
    float g0[512],s0[512];float *gain=g0,*shift=s0;
    for(int i=0;i<512;i++){gain[i]=g[i]*inv;shift[i]=b[i]-mean*gain[i];}
    halves(t,for(N j=first;j<last;j++){
        float *p=x+512*j;
        for(int i=0;i<512;i++)p[i]=p[i]*gain[i]+shift[i];
    });
}
static inline float32x4_t activate(float32x4_t v,float alpha){
    return vbslq_f32(vcltzq_f32(v),vmulq_n_f32(v,alpha),v);
}
static inline void prelu(N t,float *restrict x,const float *restrict b,float alpha){
    halves(t,for(N j=first;j<last;j++){
        float *p=x+512*j;
        for(int i=0;i<512;i+=4)vst1q_f32(p+i,activate(vaddq_f32(vld1q_f32(p+i),vld1q_f32(b+i)),alpha));
    });
}
void vl_analysis(const float *x,N n,const float *w,N wn,float *z,N zn){
    N t=n/16-1;
    float *r=z+512*t,*skip=r+128*t,*a=skip+128*t,*frames=a+512*t;
    for(N j=0;j<t;j++)memcpy(frames+j*32,x+j*16,32*sizeof(float));
    product(t,32,512,frames,w,z,0);
    w+=16384;
    memcpy(a,z,t*512*sizeof(float));
    norm(t,a,w,w+512);w+=1024;
    product(t,512,128,a,w,r,0);
    bias(t,128,r,w+65536);memset(skip,0,t*128*sizeof(float));
}
void vl_project(N t,const float *w,N wn,float *z,N zn){
    float *a=z+768*t;
    product(t,128,512,z+512*t,w,a,0);w+=65536;
    prelu(t,a,w,w[512]);w+=513;
    norm(t,a,w,w+512);
}
void vl_temporal(N t,N d,const float *restrict w,N wn,float *restrict z,N zn){
    const float *a=z+768*t;
    float *b=z+1280*t;
    static const float zeros[512]={0};
    halves(t,for(N j=first;j<last;j++){
        const float *l=j>=d?a+(j-d)*512:zeros,*p=a+j*512,*r=j+d<t?a+(j+d)*512:zeros;
        float *q=b+512*j;
        for(N k=0;k<512;k+=4){
            float32x4_t v=vmulq_f32(vld1q_f32(l+k),vld1q_f32(w+k));
            v=vfmaq_f32(v,vld1q_f32(p+k),vld1q_f32(w+k+512));
            v=vfmaq_f32(v,vld1q_f32(r+k),vld1q_f32(w+k+1024));
            vst1q_f32(q+k,activate(vaddq_f32(v,vld1q_f32(w+k+1536)),w[2048]));
        }
    });
    norm(t,b,w+2049,w+2561);
}
void vl_accumulate(N t,int skip,const float *w,N wn,float *z,N zn){
    float *c=z+(skip?640:512)*t;
    product(t,512,128,z+1280*t,w,c,1);
    bias(t,128,c,w+65536);
}
void vl_synthesis(N t,const float *restrict w,N wn,float *restrict z,N zn,float *restrict y,N yn){
    float *skip=z+640*t,*a=z+768*t,*frames=z+512*t;
    for(N j=0;j<t*128;j++)if(skip[j]<0)skip[j]*=w[0];
    product(t,128,1024,skip,w+1,a,0);
    w+=1+131072;
    for(N i=0;i<2;i++){
        float *lane=y+i*(yn/2);
        for(N j=0;j<t;j++){
            float *v=a+1024*j+i*512;
            for(N k=0;k<512;k++)v[k]=fmaxf(0.f,v[k]+w[k+512*i])*z[j*512+k];
        }
        cblas_sgemm(CblasRowMajor,CblasNoTrans,CblasNoTrans,t,32,512,1,a+512*i,1024,w+1024,32,0,frames,32);
        memset(lane,0,(yn/2)*sizeof(float));
        for(N j=0;j<t;j++)for(int k=0;k<32;k++)lane[j*16+k]+=frames[j*32+k];
    }
}
