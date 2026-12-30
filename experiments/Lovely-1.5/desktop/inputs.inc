#import <CoreAudio/CoreAudio.h>
extern float vl_quality(const float*,size_t);
static NSMutableArray *captures,*receivers,*micData;

static NSUInteger lastSwitch;
static void writeSelected(BOOL flush){
    if(!micData.count)return;
    for(;;){
        NSUInteger shortest=NSUIntegerMax,longest=0;
        for(NSData *d in micData){shortest=MIN(shortest,d.length);longest=MAX(longest,d.length);}
        if(!longest||(!flush&&shortest<16000&&longest<32000))return;
        NSUInteger n=MIN(16000,longest),best=0;
        float maximum=-1;
        for(NSUInteger i=0;i<micData.count;i++){
            NSMutableData *d=micData[i];if(d.length<n)continue;
            float q=n==16000?vl_quality(d.bytes,4000):0;
            if(chosen.unsignedIntegerValue==i && chosen)q=q*1.4f+(seq-lastSwitch<5?2.f:0.f);
            if(q>maximum){maximum=q;best=i;}
        }
        if(!chosen||chosen.unsignedIntegerValue!=best){
            lastSwitch=seq;chosen=@(best);
            markRecord(@"channel",[chosen stringValue]);
        }
        bySequence[@(seq+1)]=chosen;
        if(seq>32)[bySequence removeObjectForKey:@(seq-32)];
        inputPCM([micData[best] bytes],n);
        for(NSMutableData *d in micData)[d replaceBytesInRange:NSMakeRange(0,MIN(n,d.length)) withBytes:NULL length:0];
    }
}
static void inputChannel(NSUInteger index, NSData *d){
    if(!streaming)return;
    if(micData.count<2){inputPCM(d.bytes,d.length);return;}
    FILE *f=[rawFiles[@(index)] pointerValue];
    if(!f){
        f=createFile([NSString stringWithFormat:@"mic-%lu.wav",(unsigned long)index]);
        if(!f||!wavHeader(f,0)){if(f)fclose(f);diskFailure();return;}
        rawFiles[@(index)]=[NSValue valueWithPointer:f];
        markRecord(@"source_start",[NSString stringWithFormat:@"%lu @ %.3f",(unsigned long)index,now()-startedAt]);
    }
    if(!writePCM(f,d.bytes,d.length/4)){diskFailure();return;}
    [micData[index] appendData:d];writeSelected(NO);
}
static void microphone(void){
    captures=[NSMutableArray new];receivers=[NSMutableArray new];micData=[NSMutableArray new];
    NSMutableArray *selected=[NSMutableArray new],*names=[NSMutableArray new];
    if(!deviceID.length){
        AVCaptureDeviceDiscoverySession *scan=[AVCaptureDeviceDiscoverySession discoverySessionWithDeviceTypes:@[AVCaptureDeviceTypeMicrophone,AVCaptureDeviceTypeExternal] mediaType:AVMediaTypeAudio position:AVCaptureDevicePositionUnspecified];
        for(AVCaptureDevice *d in scan.devices){
            NSString *s=d.localizedName.lowercaseString;
            if(d.transportType==kAudioDeviceTransportTypeVirtual || d.transportType==kAudioDeviceTransportTypeAggregate ||
               [s containsString:@"blackhole"]||[s containsString:@"virtual"]||[s containsString:@"livemind"]||[s containsString:@"loopback"])continue;
            if(d.connected && ![selected containsObject:d])[selected addObject:d];
        }
    }else{
        AVCaptureDevice *d=[deviceID isEqual:@"default"]?[AVCaptureDevice defaultDeviceWithMediaType:AVMediaTypeAudio]:[AVCaptureDevice deviceWithUniqueID:deviceID];
        if(d)[selected addObject:d];
    }
    if(!selected.count){
        dispatch_async(dispatch_get_main_queue(),^{errorMessage(@"לא נמצא מיקרופון פיזי. בחרו התקן בהגדרות.",-5);});return;
    }
    for(AVCaptureDevice *device in selected){
        AVCaptureSession *s=[AVCaptureSession new];
        VLCapture *receiver=[VLCapture new];receiver.generation=captureGeneration;receiver.channel=receivers.count;
        [receivers addObject:receiver];[captures addObject:s];[names addObject:device.localizedName];
        [micData addObject:[NSMutableData data]];
        dispatch_async(captureQ,^{@autoreleasepool{
            AVCaptureDeviceInput *input=[AVCaptureDeviceInput deviceInputWithDevice:device error:nil];
            AVCaptureAudioDataOutput *out=[AVCaptureAudioDataOutput new];
            out.audioSettings=@{AVFormatIDKey:@(kAudioFormatLinearPCM),AVSampleRateKey:@16000,AVNumberOfChannelsKey:@1,AVLinearPCMBitDepthKey:@32,AVLinearPCMIsFloatKey:@YES,AVLinearPCMIsBigEndianKey:@NO,AVLinearPCMIsNonInterleaved:@NO};
            [out setSampleBufferDelegate:receiver queue:captureQ];
            if(input && [s canAddInput:input]){
                [s addInput:input];
                if([s canAddOutput:out]){[s addOutput:out];[s startRunning];}
            }
            if(!s.running)dispatch_async(dispatch_get_main_queue(),^{
                if([captures containsObject:s]){
                    markRecord(@"unavailable",device.localizedName);
                    if(captures.count==1)errorMessage(@"המיקרופון לא זמין. בחרו התקן אחר בהגדרות.",-5);
                }
            });
        }});
    }
    meta[@"devices"]=names;flushMeta();
}
