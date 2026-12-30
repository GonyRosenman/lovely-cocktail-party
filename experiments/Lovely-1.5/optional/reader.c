// ABI shim for the external Sherpa C API and the local binary pipe.
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "c-api.h"
#include <dlfcn.h>
// Load only the signed app's existing CPU runtime.
static __typeof__(&SherpaOnnxCreateOnlineRecognizer) p_SherpaOnnxCreateOnlineRecognizer;
static __typeof__(&SherpaOnnxCreateOnlineStream) p_SherpaOnnxCreateOnlineStream;
static __typeof__(&SherpaOnnxOnlineStreamAcceptWaveform) p_SherpaOnnxOnlineStreamAcceptWaveform;
static __typeof__(&SherpaOnnxOnlineStreamInputFinished) p_SherpaOnnxOnlineStreamInputFinished;
static __typeof__(&SherpaOnnxIsOnlineStreamReady) p_SherpaOnnxIsOnlineStreamReady;
static __typeof__(&SherpaOnnxDecodeOnlineStream) p_SherpaOnnxDecodeOnlineStream;
static __typeof__(&SherpaOnnxGetOnlineStreamResultAsJson) p_SherpaOnnxGetOnlineStreamResultAsJson;
static __typeof__(&SherpaOnnxDestroyOnlineStreamResultJson) p_SherpaOnnxDestroyOnlineStreamResultJson;
static __typeof__(&SherpaOnnxDestroyOnlineStream) p_SherpaOnnxDestroyOnlineStream;
static __typeof__(&SherpaOnnxDestroyOnlineRecognizer) p_SherpaOnnxDestroyOnlineRecognizer;
static const SherpaOnnxOnlineRecognizer *net;
static const SherpaOnnxOnlineStream *stream;
static float block[16000];
static int count;
int32_t vl_zip_open(int32_t threads) {
    void *lib=dlopen("@executable_path/../engine/vendor/sherpa_onnx/lib/libsherpa-onnx-c-api.dylib",RTLD_NOW|RTLD_LOCAL);
    if(!lib)return 0;
#define LOAD(sym) p_##sym = dlsym(lib,#sym); if(!p_##sym)return 0;
    LOAD(SherpaOnnxCreateOnlineRecognizer)
    LOAD(SherpaOnnxCreateOnlineStream)
    LOAD(SherpaOnnxOnlineStreamAcceptWaveform)
    LOAD(SherpaOnnxOnlineStreamInputFinished)
    LOAD(SherpaOnnxIsOnlineStreamReady)
    LOAD(SherpaOnnxDecodeOnlineStream)
    LOAD(SherpaOnnxGetOnlineStreamResultAsJson)
    LOAD(SherpaOnnxDestroyOnlineStreamResultJson)
    LOAD(SherpaOnnxDestroyOnlineStream)
    LOAD(SherpaOnnxDestroyOnlineRecognizer)
#undef LOAD
    SherpaOnnxOnlineRecognizerConfig c={0};
    c.feat_config.sample_rate=16000; c.feat_config.feature_dim=80;
    c.model_config.transducer.encoder="asr/encoder.int8.onnx";
    c.model_config.transducer.decoder="asr/decoder.int8.onnx";
    c.model_config.transducer.joiner="asr/joiner.int8.onnx";
    c.model_config.tokens="asr/tokens.txt"; c.model_config.num_threads=threads;
    c.model_config.model_type="zipformer2"; c.model_config.provider="cpu";
    c.decoding_method="greedy_search";
    net=p_SherpaOnnxCreateOnlineRecognizer(&c);
    if (!net) return 0;
    puts("{\"ready\":true}");fflush(stdout);return 1;
}
int32_t vl_zip_packet(void) {
    uint32_t hdr[2];
    size_t n=fread(hdr,1,sizeof hdr,stdin);
    if (!n && feof(stdin)) return 0;
    if (n!=sizeof hdr || hdr[0]>sizeof block || (hdr[0]%4) || !hdr[1]) return -1;
    if (fread(block,1,hdr[0],stdin)!=hdr[0]) return -1;
    count=hdr[0]/4;
    return hdr[1];
}
int32_t vl_zip_accept(int32_t rate) {
    if (!stream) stream=p_SherpaOnnxCreateOnlineStream(net);
    if (!stream) return 0;
    if(count)p_SherpaOnnxOnlineStreamAcceptWaveform(stream,rate,block,count);
    return 1;
}
void vl_zip_finish(int32_t rate,int32_t n) {
    static const float quiet[24000]={0};
    if(n>0 && n<=24000)p_SherpaOnnxOnlineStreamAcceptWaveform(stream,rate,quiet,n);
    p_SherpaOnnxOnlineStreamInputFinished(stream);
}
int32_t vl_zip_decode(void) {
    while(p_SherpaOnnxIsOnlineStreamReady(net,stream))p_SherpaOnnxDecodeOnlineStream(net,stream);
    const char *s=p_SherpaOnnxGetOnlineStreamResultAsJson(net,stream);
    if(!s)return 0;
    puts(s);fflush(stdout);
    p_SherpaOnnxDestroyOnlineStreamResultJson(s);
    return 1;
}
void vl_zip_clear(int32_t report) {
    if(stream)p_SherpaOnnxDestroyOnlineStream(stream);
    stream=NULL;
    if(report){puts("{\"text\":\"\"}");fflush(stdout);}
}
void vl_zip_close(void) {
    vl_zip_clear(0);
    if (net)p_SherpaOnnxDestroyOnlineRecognizer(net);
}
