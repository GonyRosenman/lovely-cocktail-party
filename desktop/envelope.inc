// Only the app's own fixed-format WAVs are accepted. Map the PCM read-only,
// project to a small meter on the utility queue, and drop stale completions.
extern int32_t vl_envelope(const int16_t *,size_t,float *,size_t);
extern int32_t vl_context_edge(int32_t,int32_t,int32_t);
static NSData *meter;
static NSUInteger meterVersion;
static double loopA,loopB;
static NSData *readMeter(NSString *folder){
    NSString *file=[folder stringByAppendingPathComponent:@"input.wav"];
    NSData *wav=[NSData dataWithContentsOfFile:file options:NSDataReadingMappedIfSafe error:nil];
    if(wav.length<=44)return nil;
    const uint8_t *b=wav.bytes;
    if(memcmp(b,"RIFF",4)||memcmp(b+8,"WAVEfmt ",8)||b[20]!=1||b[22]!=1||b[24]!=128||b[25]!=62||b[34]!=16||memcmp(b+36,"data",4))return nil;
    size_t n=(wav.length-44)/2,count=MIN(n,4096);
    NSMutableData *values=[NSMutableData dataWithLength:sizeof(float)*count];
    return vl_envelope((const int16_t*)(b+44),n,values.mutableBytes,count)?values:nil;
}
static void loadMeter(NSString *folder){
    meter=nil;
    NSUInteger version=++meterVersion;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY,0),^{
        NSData *projection=readMeter(folder);
        dispatch_async(dispatch_get_main_queue(),^{
            if(meterVersion!=version||!replay)return;
            meter=projection;railBins=nil;event(-1);
        });
    });
}
static void setLoop(double ms){
    double total=[data[@"duration"]doubleValue];
    loopA=ms<0?0:vl_context_edge((int)ms,(int)total,0);
    loopB=ms<0?0:vl_context_edge((int)ms,(int)total,1);
    data[@"loop"]=@(loopB>loopA);
}
