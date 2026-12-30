// AppKit and AVFoundation implementation of the Love extern service Mac.
// The application entry point and event reducer are compiled from main.blood.
#import <AppKit/AppKit.h>
#import <AVFoundation/AVFoundation.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#include <signal.h>
#include <math.h>

extern int32_t vl_event(int32_t,int32_t *,size_t);
extern int32_t vl_timing(float *,size_t,float *,size_t);
extern int32_t vl_levels(const float *,size_t,float *,size_t);
static int32_t state[16];
static void event(int code){vl_event(code,state,16);}
static NSMutableDictionary *data;
static NSMutableArray *logRows;
static NSArray *profiles;
static NSWindow *window;
static NSScrollView *scroll;
static NSString *testPath;
static BOOL closing;
static float levels[192];
static double levelTime;
static NSRect waveRect;
static double now(void){return NSProcessInfo.processInfo.systemUptime;}
#define BYTES(arg) const uint8_t *arg, size_t arg##Len
#define S(arg) ([[NSString alloc] initWithBytes:arg length:arg##Len encoding:NSUTF8StringEncoding] ?: @"")
static id field(NSString *path){
    id v=data;
    for(NSString *p in [path componentsSeparatedByString:@"."]){
        if([v isKindOfClass:NSDictionary.class])v=v[p];
        else if([v isKindOfClass:NSArray.class]){
            if([p isEqual:@"count"])return @([v count]);
            NSUInteger i=p.integerValue;
            v=i<[v count]?v[i]:nil;
        }else return nil;
    }
    return v==NSNull.null?nil:v;
}
int32_t vl_number(BYTES(p),int32_t scale){
    id v=field(S(p));
    if(![v respondsToSelector:@selector(doubleValue)])return 0;
    return (int32_t)llround(fmax(INT32_MIN,fmin(INT32_MAX,[v doubleValue]*scale)));
}
uint64_t vl_read(BYTES(p),int32_t style,uint8_t *out,size_t n){
    id val=field(S(p));
    double v=[val respondsToSelector:@selector(doubleValue)]?[val doubleValue]:0;
    NSString *s=val?[val description]:@"";
    switch(style){
        case 1:s=[NSString stringWithFormat:@"%.1f ms",v];break;
        case 2:s=[NSString stringWithFormat:@"%.1f%%",v];break;
        case 3:s=[NSString stringWithFormat:@"%.1f%%",100*v];break;
        case 4:s=[NSString stringWithFormat:@"%02d:%02d",(int)(v/60000),(int)(v/1000)%60];break;
        case 5:s=[NSString stringWithFormat:@"%.1f dBFS",v];break;
        case 7:s=[NSString stringWithFormat:@"%.2f s",v/1000];break;
        case 9:s=[NSString stringWithFormat:@"%02d:%02d.%02d",(int)(v/60000),(int)(v/1000)%60,(int)(v/10)%100];break;
    }
    if(!val && style && style!=4)s=@"—";
    NSData *d=[s dataUsingEncoding:NSUTF8StringEncoding];
    size_t z=MIN(n,d.length);
    if(z)memcpy(out,d.bytes,z);
    return z;
}

static NSColor *color(int c){
    return [NSColor colorWithSRGBRed:((c>>16)&255)/255. green:((c>>8)&255)/255. blue:(c&255)/255. alpha:1];
}
static void box(NSRect r,int radius,int fill,int border){
    if(r.size.width<1 || r.size.height<1)return;
    NSBezierPath *path=[NSBezierPath bezierPathWithRoundedRect:NSInsetRect(r,border?.5:0,border?.5:0) xRadius:radius yRadius:radius];
    [color(fill) setFill];[path fill];
    if(border){[color(border) setStroke];[path stroke];}
}
static void label(NSString *s,NSRect r,int size,int ink,int style){
    if(!s.length||r.size.width<1)return;
    NSFont *font=style>=7?[NSFont monospacedDigitSystemFontOfSize:size weight:NSFontWeightSemibold]:
        [NSFont systemFontOfSize:size weight:style>=4?NSFontWeightBold:NSFontWeightMedium];
    NSMutableParagraphStyle *paragraph=[NSMutableParagraphStyle new];
    paragraph.alignment=(style==7?NSTextAlignmentLeft:style==8?NSTextAlignmentRight:
         style%4==1?NSTextAlignmentCenter:style%4==2?NSTextAlignmentRight:NSTextAlignmentLeft);
    paragraph.lineBreakMode=NSLineBreakByTruncatingTail;
    if(style>=7)paragraph.baseWritingDirection=NSWritingDirectionLeftToRight;
    NSDictionary *a=@{NSFontAttributeName:font,NSForegroundColorAttributeName:color(ink),NSParagraphStyleAttributeName:paragraph};
    CGFloat h=ceil([s sizeWithAttributes:a].height);
    r.origin.y+=round((r.size.height-h)/2.0);r.size.height=h+2;
    [s drawInRect:r withAttributes:a];
}
static void symbol(NSString *s,NSRect r,int c){
    if(!s.length)return;
    static NSCache *glyphs;
    if(!glyphs){glyphs=[NSCache new];glyphs.countLimit=256;}
    NSString *key=[NSString stringWithFormat:@"%@-%d-%d",s,(int)r.size.height,c];
    NSImage *image=[glyphs objectForKey:key];
    if(!image){
    image=[NSImage imageWithSystemSymbolName:s accessibilityDescription:nil];
    NSImageSymbolConfiguration *cfg=[[NSImageSymbolConfiguration configurationWithPointSize:r.size.height*.84 weight:NSFontWeightMedium] configurationByApplyingConfiguration:[NSImageSymbolConfiguration configurationWithPaletteColors:@[color(c)]]];
    image=[image imageWithSymbolConfiguration:cfg];
    if(!image)return;
    [glyphs setObject:image forKey:key];
    }
    NSSize z=image.size;double q=MIN(r.size.width/z.width,r.size.height/z.height);
    NSRect fit=NSMakeRect(NSMidX(r)-z.width*q/2,NSMidY(r)-z.height*q/2,z.width*q,z.height*q);
    [image drawInRect:fit fromRect:NSZeroRect operation:NSCompositingOperationSourceOver fraction:1 respectFlipped:YES hints:nil];
}

#include "visual.inc"
@interface VLButton : NSButton
@property(nonatomic,copy) NSString *glyph;
@property(nonatomic) int theme;
@property(nonatomic) BOOL hover;
@property(nonatomic,strong) NSTrackingArea *zone;
@end
@implementation VLButton
-(BOOL)isFlipped{return YES;}
-(void)resetCursorRects{[self addCursorRect:self.bounds cursor:NSCursor.pointingHandCursor];}
-(void)updateTrackingAreas{
    [super updateTrackingAreas];if(self.zone)[self removeTrackingArea:self.zone];
    self.zone=[[NSTrackingArea alloc] initWithRect:NSZeroRect options:NSTrackingInVisibleRect|NSTrackingActiveInKeyWindow|NSTrackingMouseEnteredAndExited owner:self userInfo:nil];
    [self addTrackingArea:self.zone];
}
-(void)mouseEntered:(NSEvent*)e{self.hover=YES;self.needsDisplay=YES;}
-(void)mouseExited:(NSEvent*)e{self.hover=NO;self.needsDisplay=YES;}
-(void)drawRect:(NSRect)dirty{
    paintButton(self.bounds,self.theme,self.title,self.glyph,self.hover,self.isHighlighted);
}
-(void)hit:(id)sender{event((int)self.tag);}
@end

typedef void (^DrawOp)(void);
static NSMutableArray<DrawOp>*draws;
static DrawOp waveOp;
static NSMutableDictionary<NSNumber*,VLButton*>*buttons;
static NSMutableSet *seen;
static BOOL scrubbing;
static BOOL seekAtPoint(NSPoint point,CGFloat width);
@interface VLSurface : NSView
@end
@implementation VLSurface
-(BOOL)isFlipped{return YES;}
-(void)mouseDown:(NSEvent*)e{
    if(!seekAtPoint([self convertPoint:e.locationInWindow fromView:nil],self.bounds.size.width))[super mouseDown:e];
}
-(void)mouseUp:(NSEvent*)e{scrubbing=NO;}
-(void)mouseDragged:(NSEvent*)e{if(scrubbing)seekAtPoint([self convertPoint:e.locationInWindow fromView:nil],self.bounds.size.width);}
-(BOOL)isOpaque{return YES;}
-(void)drawRect:(NSRect)r{
    if(waveOp && NSContainsRect(NSInsetRect(waveRect,-2,-2),r)){
        [color(0x151c21) setFill];NSRectFill(r);waveOp();return;
    }
    [color(0x0d0d1a) setFill];NSRectFill(r);
    for(DrawOp paint in draws)paint();
}
@end
static VLSurface *view;
int32_t vl_width(void){return renderWidth?:MAX(880,floor(scroll.contentSize.width));}
void vl_begin(void){railRect=NSZeroRect;waveRect=NSZeroRect;waveOp=nil;[draws removeAllObjects];[seen removeAllObjects];}
void vl_end(int32_t h){
    if(renderWidth){renderHeight=h;return;}
    for(NSNumber *k in buttons.allKeys)if(![seen containsObject:k]){[buttons[k] removeFromSuperview];[buttons removeObjectForKey:k];}
    NSSize sz=NSMakeSize(vl_width(),MAX(h,scroll.contentSize.height));
    if(!NSEqualSizes(view.frame.size,sz))[view setFrameSize:sz];
    view.needsDisplay=YES;
}
void vl_box(int x,int y,int w,int h,int radius,int fill,int stroke){
    [draws addObject:^{box(NSMakeRect(x,y,w,h),radius,fill,stroke);}];
}
void vl_text(int x,int y,int w,int h,int size,int ink,int style,BYTES(value)){
    NSString *s=S(value);[draws addObject:^{label(s,NSMakeRect(x,y,w,h),size,ink,style);}];
}
void vl_symbol(int x,int y,int size,int ink,BYTES(name)){
    NSString *s=S(name);[draws addObject:^{symbol(s,NSMakeRect(x,y,size,size),ink);}];
}
void vl_button(int k,int x,int y,int w,int h,int theme,BYTES(title),BYTES(glyph)){
    if(renderWidth){
        NSString *t=S(title),*g=S(glyph);
        [draws addObject:^{paintButton(NSMakeRect(x,y,w,h),theme,t,g,NO,NO);}];
        return;
    }
    VLButton *button=buttons[@(k)];
    if(!button){
        button=[[VLButton alloc] initWithFrame:NSZeroRect];button.bordered=NO;
        button.tag=k;button.target=button;button.action=@selector(hit:);button.focusRingType=NSFocusRingTypeExterior;
        [view addSubview:button];buttons[@(k)]=button;
    }
    [seen addObject:@(k)];
    button.frame=NSMakeRect(x,y,w,h);button.title=S(title);button.glyph=S(glyph);button.theme=theme;
    NSString *tip=@{@"pencil":@"שינוי שם",@"trash":@"מחיקה",@"headphones":@"האזנה לדגימה",@"xmark":@"הסרת הצעה",@"slider.horizontal.3":@"הגדרות שמע",@"chevron.left":@"הבא",@"chevron.right":@"הקודם"}[button.glyph];
    if(button.title.length)tip=nil;button.toolTip=tip;button.accessibilityLabel=tip?:button.title;
    button.needsDisplay=YES;
}
void vl_wave(int x,int y,int w,int h,int live,int left,int right){
    waveRect=NSMakeRect(x,y,w,h);
    waveOp=^{paintSignal(NSMakeRect(x,y,w,h),live,left,right);};
    [draws addObject:waveOp];
}

static NSTask *worker;
static NSFileHandle *workerIn;
static dispatch_queue_t writeQ,readQ,captureQ;
static NSMutableData *audio;
static NSMutableArray<NSDictionary*> *pending;
static BOOL busy,drop,streaming,hold,authorizationPending;
static unsigned seq,lost;
static double sentAt,startedAt,lastAudio;
static AVAudioPlayer *player;
static AVAudioPCMBuffer *demo;
static NSUInteger position;
static NSTimer *pulse;
static AVCaptureSession *capture;
static NSString *deviceID;
static NSUInteger captureGeneration;
static NSInteger noticeID;
static void stopAudio(void);
static void pump(void);
static NSMutableDictionary *bySequence;
static NSData *mixWave;
#include "recording.inc"
#include "../optional/optional.inc"
static void refreshProfiles(void){
    NSString *filter=data[@"filter"];
    data[@"profiles"]=!filter.length?profiles:[profiles filteredArrayUsingPredicate:[NSPredicate predicateWithBlock:^BOOL(NSDictionary *p,NSDictionary *vars){
        return [p[@"label"] localizedCaseInsensitiveContainsString:filter];
    }]];
}
static void errorMessage(NSString *s,int k){data[@"failure"]=s;event(k);}
static void writePacket(uint8_t kind,NSData *body){
    NSFileHandle *pipe=workerIn;
    if(!pipe||!body)return;
    NSMutableData *packet=[NSMutableData dataWithBytes:&kind length:1];
    uint32_t size=(uint32_t)body.length;
    [packet appendBytes:&size length:4];[packet appendData:body];
    dispatch_async(writeQ,^{@autoreleasepool{
        @try{[pipe writeData:packet];}@catch(NSException *e){ /* termination handler reports exit */ }
    }});
}
static NSDictionary *testPrompt, *testCommand;
void vl_send(BYTES(op),BYTES(key),BYTES(value),BYTES(target),int consensus){
    NSDictionary *cmd=@{@"op":S(op),@"key":S(key),@"old":S(key),@"value":S(value),@"name":S(value),@"source":S(value),@"target":S(target),@"consensus":@(consensus),@"sensitivity":sensitivity?:@50,@"diagnostics":@YES,@"conference":data[@"conference"]?:@YES};
    if(renderWidth){testCommand=cmd;return;}
    if(speechChild && [@[@"clear_name",@"rename",@"delete",@"save",@"improve",@"clear",@"dismiss"] containsObject:cmd[@"op"]])invalidateGallery();
    if(recorded)markRecord(S(op),S(key));
    writePacket(0,[NSJSONSerialization dataWithJSONObject:cmd options:0 error:nil]);
}
void vl_select(int j){
    if(j>=0 && !hold) data[@"log"]=[logRows copy];
    if(j<0)data[@"log"]=logRows;
    hold=j>=0;
    NSArray *rows=data[@"log"];
    NSInteger at=MAX(0,j);
    data[@"d"]=at<rows.count?rows[at]:@{};
    float ms[120],result[3];
    NSUInteger n=0;
    for(NSInteger i=at;i<rows.count && n<120;i++)ms[n++]=[(rows[i][@"runtime_ms"]?:rows[i][@"cpu_wall_ms"][@"total"]) floatValue];
    if(n && vl_timing(ms,n,result,3)){
        data[@"p50"]=@(result[0]);data[@"p95"]=@(result[1]);
        data[@"late"]=[NSString stringWithFormat:@"%d / %lu",(int)result[2],(unsigned long)n];
    }else{
        [data removeObjectsForKeys:@[@"p50",@"p95",@"late"]];
    }
}
static void received(NSDictionary *msg){
    if(closing)return;
    NSString *type=msg[@"type"];
    if([@[@"stopped",@"cleared",@"ready"] containsObject:type])finishRecord();
    if([@[@"clear_name",@"rename",@"delete"] containsObject:msg[@"operation"]?:@""]){
        data[@"filter"]=@"";state[5]=0;
    }
    if(msg[@"profiles"]){if(speechChild)invalidateGallery();profiles=msg[@"profiles"];refreshProfiles();}
    if(msg[@"tracks"])data[@"tracks"]=msg[@"tracks"];
    if([type isEqual:@"started"] || [type isEqual:@"cleared"] || [type isEqual:@"ready"]){
        [logRows removeAllObjects];vl_select(-1);
        data[@"e"]=@{};data[@"active"]=@[];data[@"filter"]=@"";refreshProfiles();
        memset(levels,0,sizeof(levels));seq=lost=0;busy=drop=NO;
    }
    if([type isEqual:@"event"]){
        NSMutableDictionary *e=[msg[@"event"] mutableCopy];
        e[@"roundtrip_ms"]=@((now()-sentAt)*1000.);e[@"dropped"]=@(lost);
        NSMutableArray *visible=[NSMutableArray array];
        for(NSDictionary *l in e[@"lanes"])if([l[@"display"] boolValue])[visible addObject:l];
        [visible sortUsingComparator:^NSComparisonResult(NSDictionary *a,NSDictionary *b){
            return [(a[@"track_number"]?:@1000000) compare:b[@"track_number"]?:@1000000];
        }];
        NSMutableArray *names=[NSMutableArray array];
        for(NSDictionary *l in visible){
            id name=l[@"identity"];
            if(![name isKindOfClass:NSString.class])name=l[@"pending_profile"]?@"בבדיקה":@"קול לא מזוהה";
            if([l[@"check_turn"] boolValue])name=[name stringByAppendingString:@" ?"];
            [names addObject:name];
        }
        e[@"names"]=[names componentsJoinedByString:@" + "];
        if(speechChild)observeAssist(e,visible);
        captureEvent(e);data[@"active"]=visible;data[@"e"]=e;
        [logRows insertObject:e atIndex:0];if(logRows.count>1200)[logRows removeLastObject];
        if(!hold)vl_select(-1);
        busy=NO;pump();
    }
    if([msg[@"input_error"] boolValue]){if(speechChild)invalidateGallery();busy=NO;pump();}
    if([type isEqual:@"changed"]||[type isEqual:@"stopped"])data[@"active"]=@[];
    data[@"msg"]=msg;
    event(-3);
    [data removeObjectForKey:@"msg"];
}
static NSString *resource(NSString *name){
    return [NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:name];
}
static void boot(void){
    if(worker.running)return;
    NSString *engine=resource(@"engine");
    NSString *base=[NSBundle.mainBundle.bundlePath.stringByDeletingLastPathComponent stringByAppendingPathComponent:@"VoiceLab"];
    NSString *checkout=NSBundle.mainBundle.bundlePath.stringByDeletingLastPathComponent;
    if([NSFileManager.defaultManager fileExistsAtPath:[checkout stringByAppendingPathComponent:@"workspace.blood"]] &&
       [NSFileManager.defaultManager fileExistsAtPath:[checkout stringByAppendingPathComponent:@"live_room.py"]])base=checkout;
    NSString *db=[base stringByAppendingPathComponent:@"private/profiles.sqlite"];
    if(![NSFileManager.defaultManager fileExistsAtPath:[base stringByAppendingPathComponent:@"live_room.py"]]){
        NSURL *support=[NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory inDomains:NSUserDomainMask].firstObject;
        db=[support.path stringByAppendingPathComponent:@"VoiceLab/private/profiles.sqlite"];
    }
    if(testPath)db=@":memory:";
    NSString *py=@"/Library/Frameworks/Python.framework/Versions/3.12/bin/python3";
    NSString *venv=[base stringByAppendingPathComponent:@".venv/bin/python"];
    if([NSFileManager.defaultManager isExecutableFileAtPath:venv])py=venv;
    setupArchive(db,py);
    NSTask *proc=[NSTask new];worker=proc;
    proc.executableURL=[NSURL fileURLWithPath:py];
    proc.currentDirectoryURL=[NSURL fileURLWithPath:engine];
    NSMutableDictionary *environment=[NSProcessInfo.processInfo.environment mutableCopy];
    environment[@"VL_NATIVE"]=@"1";
    [environment removeObjectForKey:@"VL_GUARD_PID"];
    proc.environment=environment;
    proc.arguments=@[@"-E",@"-s",@"-B",@"-u",@"live_room.py",db];
    NSPipe *input=[NSPipe pipe],*output=[NSPipe pipe];
    proc.standardInput=input;proc.standardOutput=output;
    workerIn=input.fileHandleForWriting;
    proc.terminationHandler=^(NSTask *p){dispatch_async(dispatch_get_main_queue(),^{
        if(p!=worker||closing)return;
        workerIn=nil;worker=nil;if(archiveDir){recFailed=YES;stopAudio();finishRecord();}
        errorMessage(@"מנוע הזיהוי נעצר. אפשר להפעיל אותו מחדש.",-6);
    });};
    NSError *err=nil;
    if(![proc launchAndReturnError:&err]){
        workerIn=nil;worker=nil;if(archiveDir){recFailed=YES;stopAudio();finishRecord();}
        errorMessage(err.localizedDescription,-6);return;
    }
    NSFileHandle *handle=output.fileHandleForReading;
    dispatch_async(readQ,^{
        NSMutableData *inbox=[NSMutableData new];
        for(;;)@autoreleasepool{
            NSData *part=handle.availableData;
            if(!part.length)break;
            [inbox appendData:part];
            for(;;){
                const uint8_t *p=inbox.bytes;
                const uint8_t *q=memchr(p,10,inbox.length);
                if(!q)break;
                NSUInteger n=q-p;
                NSData *record=[inbox subdataWithRange:NSMakeRange(0,n)];
                [inbox replaceBytesInRange:NSMakeRange(0,n+1) withBytes:NULL length:0];
                NSDictionary *msg=[NSJSONSerialization JSONObjectWithData:record options:0 error:nil];
                if([msg isKindOfClass:NSDictionary.class])dispatch_async(dispatch_get_main_queue(),^{if(proc==worker)received(msg);});
            }
        }
    });
}
static void pump(void){
    if(!streaming || busy || !pending.count)return;
    uint32_t head[2]={[pending.lastObject[@"seq"] unsignedIntValue],drop};
    NSMutableData *packet=[NSMutableData dataWithBytes:head length:8];
    sentAt=[pending.lastObject[@"time"] doubleValue];
    for(NSDictionary *p in pending)[packet appendData:p[@"pcm"]];
    if(speechChild)speechFrame=packet;
    [pending removeAllObjects];busy=YES;drop=NO;writePacket(1,packet);
}
static void inputPCM(const void *ptr,size_t length){
    if(!streaming)return;
    if(!writePCM(recorded,ptr,length/4)){diskFailure();return;}
    lastAudio=now();[audio appendBytes:ptr length:length];
    while(audio.length>=16000){
        NSData *frame=[audio subdataWithRange:NSMakeRange(0,16000)];
        [audio replaceBytesInRange:NSMakeRange(0,16000) withBytes:NULL length:0];
        memmove(levels,levels+32,sizeof(float)*160);
        vl_levels(frame.bytes,4000,levels+160,32);
        levelTime=now();
        [pending addObject:@{@"seq":@(++seq),@"pcm":frame,@"time":@(lastAudio)}];
        if(pending.count>4){[pending removeObjectAtIndex:0];drop=YES;lost++;}
        pump();
    }
}

static void inputChannel(NSUInteger index,NSData *d);
@interface VLCapture : NSObject<AVCaptureAudioDataOutputSampleBufferDelegate>
@property(nonatomic) NSUInteger generation,channel;
-(void)consumeSample:(CMSampleBufferRef)sample;
@end
static VLCapture *sink;
@implementation VLCapture
-(void)captureOutput:(AVCaptureOutput*)out didOutputSampleBuffer:(CMSampleBufferRef)sample fromConnection:(AVCaptureConnection*)conn{
    [self consumeSample:sample];
}
-(void)consumeSample:(CMSampleBufferRef)sample{
    @autoreleasepool{
        const AudioStreamBasicDescription *fmt=CMAudioFormatDescriptionGetStreamBasicDescription(CMSampleBufferGetFormatDescription(sample));
        if(!fmt||fmt->mSampleRate!=16000||fmt->mBytesPerFrame!=4||!(fmt->mFormatFlags&kAudioFormatFlagIsFloat))return;
        CMBlockBufferRef buf=CMSampleBufferGetDataBuffer(sample);
        if(!buf)return;
        size_t n=CMBlockBufferGetDataLength(buf);
        NSMutableData *d=[NSMutableData dataWithLength:n];
        if(CMBlockBufferCopyDataBytes(buf,0,n,d.mutableBytes)!=kCMBlockBufferNoErr)return;
        dispatch_async(dispatch_get_main_queue(),^{
            if(self.generation==captureGeneration)inputChannel(self.channel,d);
        });
    }
}
@end
#include "inputs.inc"
static void authorize(void){
    if(testPath){dispatch_async(dispatch_get_main_queue(),^{event(-4);});return;}
    authorizationPending=YES;
    NSUInteger generation=captureGeneration;
    [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL granted){
        dispatch_async(dispatch_get_main_queue(),^{
            if(!authorizationPending || generation!=captureGeneration)return;
            authorizationPending=NO;
            if(granted)event(-4);
            else errorMessage(@"אין הרשאה למיקרופון. בהגדרות המערכת פתחו פרטיות ואבטחה ← מיקרופון ואפשרו גישה ל־Lovely Cocktail Party.",-5);
        });
    }];
}
static void stopAudio(void){
    if(phraseMode==2){turnKey=nil;turnModel=nil;phraseMode=1;data[@"assistMode"]=@1;}
    endAssist();
    if(streaming && micData.count>1)writeSelected(YES);
    streaming=authorizationPending=NO;captureGeneration++;
    [pulse invalidate];pulse=nil;
    [player stop];player=nil;demo=nil;
    [pending removeAllObjects];audio.length=0;
    NSArray *sessions=captures,*delegates=receivers;captures=nil;receivers=nil;sink=nil;micData=nil;
    if(sessions.count)dispatch_async(captureQ,^{for(AVCaptureSession *s in sessions)[s stopRunning];(void)delegates;});
}
// Construct a Core Media buffer only in the isolated device test.
static void testInput(AVAudioPCMBuffer *source, NSUInteger start){
    CMBlockBufferRef block=NULL;CMAudioFormatDescriptionRef f=NULL;CMSampleBufferRef sample=NULL;
    const AudioStreamBasicDescription *asbd=source.format.streamDescription;
    if(CMBlockBufferCreateWithMemoryBlock(kCFAllocatorDefault,NULL,16000,kCFAllocatorDefault,NULL,0,16000,0,&block))return;
    CMBlockBufferReplaceDataBytes(source.floatChannelData[0]+start,block,0,16000);
    if(!CMAudioFormatDescriptionCreate(NULL,asbd,0,NULL,0,NULL,NULL,&f)){
        if(!CMAudioSampleBufferCreateReadyWithPacketDescriptions(NULL,block,f,4000,CMTimeMake(start,16000),NULL,&sample)){
            [sink consumeSample:sample];CFRelease(sample);
        }
        CFRelease(f);
    }
    CFRelease(block);
}
static void startAudio(BOOL example){
    mixerActive=example && mixWave!=nil;
    chosen=nil;lastSwitch=0;bySequence=[NSMutableDictionary new];
    if(!openRecord(example)){mixWave=nil;return;}
    streaming=YES;position=0;
    if(phraseMode && !testPath && !example)beginAssist();
    if(example || testPath){
        if(!example){sink=[VLCapture new];sink.generation=captureGeneration;}
        NSString *path=resource(@"sample.wav");
        if(mixerActive){
            path=[archiveDir stringByAppendingPathComponent:@"mix.wav"];
            if(![mixWave writeToFile:path atomically:YES]){diskFailure();mixWave=nil;return;}
        }
        mixWave=nil;
        NSURL *url=[NSURL fileURLWithPath:path];
        AVAudioFile *f=[[AVAudioFile alloc] initForReading:url commonFormat:AVAudioPCMFormatFloat32 interleaved:NO error:nil];
        if(f){
            demo=[[AVAudioPCMBuffer alloc] initWithPCMFormat:f.processingFormat frameCapacity:(AVAudioFrameCount)f.length];
            [f readIntoBuffer:demo error:nil];
        }
        if(!demo.frameLength){dispatch_async(dispatch_get_main_queue(),^{errorMessage(@"לא ניתן לטעון את הדוגמה.",-5);});return;}
        if(!testPath){player=[[AVAudioPlayer alloc] initWithContentsOfURL:url error:nil];[player play];}
    }else microphone();
    startedAt=lastAudio=now();
    pulse=[NSTimer timerWithTimeInterval:1.0/(testPath?10:24) repeats:YES block:^(NSTimer *timer){
        if(!streaming)return;
        if(example || testPath){
            double end=(now()-startedAt)*16000;
            // Recorded sources may wait for inference instead of dropping a block.
            // Live microphones still use the bounded four-hop input queue.
            if(position+4000<=demo.frameLength && position+4000<=end && !busy && position==4000ull*seq){
                if(example)inputPCM(demo.floatChannelData[0]+position,16000);
                else testInput(demo,position);
                position+=4000;
            }
            if(position+4000>demo.frameLength && seq>=demo.frameLength/4000 && !pending.count && !busy){event(-7);return;}
        }
        if(!example && !testPath && now()-lastAudio>6){errorMessage(@"אין קלט שמע. בדקו את החיבור ובחרו מיקרופון בהגדרות.",-5);return;}
        if(busy && now()-sentAt>(testPath?50:12)){[worker terminate];stopAudio();return;}
        if(!testPath && !reduceMotion && now()-levelTime<.3 && !NSIsEmptyRect(waveRect))[view setNeedsDisplayInRect:waveRect];
    }];
    [NSRunLoop.mainRunLoop addTimer:pulse forMode:NSRunLoopCommonModes];
}

void vl_notice(BYTES(message)){
    NSString *s=S(message);
    data[@"note"]=s;
    NSInteger token=++noticeID;
    if(s.length && state[2]!=6)dispatch_after(dispatch_time(DISPATCH_TIME_NOW,10*NSEC_PER_SEC),dispatch_get_main_queue(),^{
        if(token==noticeID && !closing){data[@"note"]=@"";event(-1);}
    });
}
static void right(NSAlert *a){
    a.messageText=[NSString stringWithFormat:@"⁧%@⁩",a.messageText];
    a.informativeText=[NSString stringWithFormat:@"⁧%@⁩",a.informativeText];
}
static void message(NSString *m);
static void sheet(int code,NSString *key,NSString *title,NSString *body,NSString *btn,int mode,NSString *initial){
    NSAlert *a=[NSAlert new];
    a.messageText=title;a.informativeText=body;right(a);
    NSButton *ok=[a addButtonWithTitle:btn];NSButton *cancel=[a addButtonWithTitle:@"ביטול"];
    if(code==24){ok.hasDestructiveAction=YES;ok.keyEquivalent=@"";cancel.keyEquivalent=@"\r";}
    NSTextField *name=nil;NSPopUpButton *choices=nil;
    if(mode){
        NSView *v=[[NSView alloc] initWithFrame:NSMakeRect(0,0,310,mode==2?78:40)];
        name=[[NSTextField alloc] initWithFrame:NSMakeRect(0,4,310,27)];
        name.alignment=NSTextAlignmentRight;name.stringValue=initial;
        name.placeholderString=code==16?@"שם או חלק ממנו":code==23?@"שם חדש":@"שם להצגה · אפשר להשאיר ריק";
        [v addSubview:name];
        if(mode==2){
            choices=[[NSPopUpButton alloc] initWithFrame:NSMakeRect(0,43,310,29) pullsDown:NO];
            [choices addItemWithTitle:@"קול חדש"];
            for(NSDictionary *p in profiles){
                [choices addItemWithTitle:[@"עדכון · " stringByAppendingString:p[@"label"]]];
                choices.lastItem.representedObject=p[@"label"];
            }
            [v addSubview:choices];
        }
        a.accessoryView=v;a.window.initialFirstResponder=name;
    }
    [a beginSheetModalForWindow:window completionHandler:^(NSModalResponse result){
        if(result!=NSAlertFirstButtonReturn)return;
        if(code==23&&![name.stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet].length){message(@"לא שונה השם. להסרת שם בלבד יש לבחור בפעולה הנפרדת.");return;}
        if(code==16){data[@"filter"]=name.stringValue;refreshProfiles();event(-1);return;}
        data[@"dialog"]=@{@"key":key,@"value":name.stringValue?:@"",@"target":choices.selectedItem.representedObject?:@""};
        event(code);[data removeObjectForKey:@"dialog"];
    }];
    if(testPath)dispatch_after(dispatch_time(DISPATCH_TIME_NOW,300*NSEC_PER_MSEC),dispatch_get_main_queue(),^{
        if(code==23)name.stringValue=@"בדיקה";
        [a.buttons.firstObject performClick:nil];
    });
}
void vl_dialog(int code,BYTES(key),BYTES(title),BYTES(body),BYTES(btn),int mode,BYTES(initial)){
    if(renderWidth){testPrompt=@{@"code":@(code),@"key":S(key),@"button":S(btn)};return;}
    sheet(code,S(key),S(title),S(body),S(btn),mode,S(initial));
}
static void settings(void){
    NSAlert *a=[NSAlert new];
    a.messageText=@"הגדרות שמע";
    a.informativeText=@"במאגר של 8–100 קולות אפשר לאשר זיהוי על סמך הסכמה של שני המודלים לאורך שלושה חלונות רצופים. הרשאת המיקרופון תתבקש רק בהפעלה.";
    right(a);[a addButtonWithTitle:@"אישור"];[a addButtonWithTitle:@"ביטול"];
    NSView *v=[[NSView alloc]initWithFrame:NSMakeRect(0,0,325,219)];
    NSPopUpButton *dev=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(0,145,325,30) pullsDown:NO];
    [dev addItemWithTitle:@"כל המיקרופונים הפיזיים במקביל"];
    [dev addItemWithTitle:@"מיקרופון ברירת המחדל של המחשב"];
    dev.lastItem.representedObject=@"default";
    if([deviceID isEqual:@"default"])[dev selectItemAtIndex:1];
    NSButton *aux=[NSButton checkboxWithTitle:@"שקלול סטטיסטי של רעש רקע" target:nil action:nil];
    aux.frame=NSMakeRect(4,109,317,29);aux.state=sensitivity.intValue>=0;aux.userInterfaceLayoutDirection=NSUserInterfaceLayoutDirectionRightToLeft;[v addSubview:aux];
    NSSlider *slider=[NSSlider sliderWithValue:sensitivity.intValue>=0?sensitivity.intValue:50 minValue:0 maxValue:100 target:nil action:nil];
    slider.frame=NSMakeRect(4,75,317,25);[v addSubview:slider];
    NSTextField *legend=[NSTextField labelWithString:@"פחות משקל לרעש מימין  ·  יותר משקל משמאל"];
    legend.alignment=NSTextAlignmentCenter;legend.frame=NSMakeRect(0,45,325,25);[v addSubview:legend];
    if([AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio]==AVAuthorizationStatusAuthorized){
        AVCaptureDeviceDiscoverySession *devices=[AVCaptureDeviceDiscoverySession discoverySessionWithDeviceTypes:@[AVCaptureDeviceTypeMicrophone,AVCaptureDeviceTypeExternal] mediaType:AVMediaTypeAudio position:AVCaptureDevicePositionUnspecified];
        for(AVCaptureDevice *d in devices.devices){
            NSMenuItem *mi=[[NSMenuItem alloc]initWithTitle:d.localizedName action:nil keyEquivalent:@""];
            mi.representedObject=d.uniqueID;[dev.menu addItem:mi];if([d.uniqueID isEqual:deviceID])[dev selectItem:mi];
        }
    }
    NSButton *rooms=[NSButton checkboxWithTitle:@"אומדן דוברים בחדר ישיבות" target:nil action:nil];
    rooms.frame=NSMakeRect(4,182,317,28);rooms.state=[data[@"conference"] boolValue];rooms.userInterfaceLayoutDirection=NSUserInterfaceLayoutDirectionRightToLeft;
    [v addSubview:rooms];[v addSubview:dev];
    NSButton *con=[NSButton checkboxWithTitle:@"אישור זיהוי על בסיס הסכמה רציפה" target:nil action:nil];
    con.frame=NSMakeRect(4,5,317,28);con.state=[data[@"consensus"] boolValue];
    con.userInterfaceLayoutDirection=NSUserInterfaceLayoutDirectionRightToLeft;
    [v addSubview:con];a.accessoryView=v;
    [a beginSheetModalForWindow:window completionHandler:^(NSModalResponse r){
        if(r==NSAlertFirstButtonReturn){
            data[@"conference"]=@(rooms.state==NSControlStateValueOn);
            [NSUserDefaults.standardUserDefaults setObject:data[@"conference"] forKey:@"conference"];
            sensitivity=aux.state==NSControlStateValueOn?@(slider.intValue):@(-1);
            data[@"sensitivity"]=sensitivity;[NSUserDefaults.standardUserDefaults setObject:sensitivity forKey:@"sensitivity"];
            data[@"consensus"]=@(con.state==NSControlStateValueOn);deviceID=dev.selectedItem.representedObject;
            [NSUserDefaults.standardUserDefaults setObject:data[@"consensus"] forKey:@"consensus"];
            [NSUserDefaults.standardUserDefaults setObject:deviceID forKey:@"micUID"];
            event(-1);
        }
    }];
}
static NSData *jsonData(id obj){return [NSJSONSerialization dataWithJSONObject:obj options:NSJSONWritingPrettyPrinted|NSJSONWritingSortedKeys error:nil];}
static void saveLog(void){
    NSSavePanel *p=[NSSavePanel savePanel];
    p.allowedContentTypes=@[UTTypeJSON];p.nameFieldStringValue=@"Lovely Cocktail Party.json";
    NSData *content=jsonData(@{@"source":state[1]?@"demo":@"mic",@"events":logRows.reverseObjectEnumerator.allObjects});
    [p beginSheetModalForWindow:window completionHandler:^(NSModalResponse r){
        if(r==NSModalResponseOK){
            NSError *err=nil;[content writeToURL:p.URL options:NSDataWritingAtomic error:&err];
            if(err)[window presentError:err];
        }
    }];
}
static void inspect(void){
    NSAlert *a=[NSAlert new];a.messageText=@"נתוני האירוע הנבחר";[a addButtonWithTitle:@"סגירה"];
    NSScrollView *sv=[[NSScrollView alloc]initWithFrame:NSMakeRect(0,0,520,370)];
    sv.hasVerticalScroller=YES;
    NSTextView *txt=[[NSTextView alloc]initWithFrame:sv.bounds];txt.editable=NO;txt.selectable=YES;
    txt.font=[NSFont monospacedSystemFontOfSize:12 weight:NSFontWeightRegular];
    txt.string=[[NSString alloc]initWithData:jsonData(data[@"d"]) encoding:NSUTF8StringEncoding];
    sv.documentView=txt;a.accessoryView=sv;
    [a beginSheetModalForWindow:window completionHandler:nil];
}
#include "studio.inc"
void vl_action(int code){
    if(code>=70 && code<=72){selectAssist(code-70);return;}
    if(code>=30){studioAction(code);return;}
    switch(code){
        case 1:authorize();break;
        case 2:startAudio(NO);break;
        case 3:startAudio(YES);break;
        case 4:stopAudio();break;
        case 6:{
            NSData *sample=[[NSData alloc]initWithBase64EncodedString:field(@"msg.audio") options:0];
            player=[[AVAudioPlayer alloc]initWithData:sample error:nil];if(testPath)player.volume=0;[player play];break;
        }
        case 7:settings();break;
        case 8:saveLog();break;
        case 9:[view scrollPoint:NSZeroPoint];break;
        case 10:inspect();break;
        case 12:sheet(16,@"",@"חיפוש בקולות שמורים",@"השאירו ריק כדי לראות את כל הקולות.",@"חיפוש",1,data[@"filter"]?:@"");break;
        case 13:dispatch_async(dispatch_get_main_queue(),^{boot();});break;
    }
}

static void snapshot(NSString *filename){
    [window displayIfNeeded];
    NSRect rect=view.bounds;
    NSBitmapImageRep *rep=[view bitmapImageRepForCachingDisplayInRect:rect];
    [view cacheDisplayInRect:rect toBitmapImageRep:rep];
    [[rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}]writeToFile:[testPath stringByAppendingPathComponent:filename] atomically:YES];
}
// The optional smoke test uses an in-memory database. It never authorizes input.
static void smoke(void){
    __block int elapsed=0,stage=0,last=-1;
    NSMutableDictionary *report=[NSMutableDictionary new];
    [NSTimer scheduledTimerWithTimeInterval:0.125 repeats:YES block:^(NSTimer *timer){
        if(stage!=last){
            last=stage;
            [jsonData(@{@"step":@(stage),@"events":@(logRows.count)})writeToFile:[testPath stringByAppendingPathComponent:@"stage.json"] atomically:YES];
        }
        if(stage==0 && state[2]==1){
            stage=1;snapshot(@"idle.png");event(39);snapshot(@"map.png");report[@"groups"]=field(@"plan.batches.count")?:@0;event(39);[buttons[@4] performClick:nil];
        }else if(stage==1 && [field(@"active.count") intValue]==2 && field(@"active.0.identity") && field(@"active.1.identity")){
            stage=2;snapshot(@"pair.png");event(2);event(8);snapshot(@"diagnostic.png");
            report[@"pair"]=@YES;report[@"scores"]=field(@"active");
        }else if(stage==2 && state[2]==4){
            stage=3;event(1);snapshot(@"end.png");
            playArchive(lastDir,YES);
            replay.currentTime=10.82;renderReplay();snapshot(@"replay.png");report[@"replay"]=field(@"d.record_ms")?:@0;
            studioAction(36);studioAction(37);report[@"seek"]=data[@"position"]?:@0;stopReplay();report[@"events"]=@(logRows.count);report[@"dropped"]=@(lost);
            report[@"tracks"]=@([data[@"tracks"]count]);event(6);
        }else if(stage==3 && state[2]==1 && profiles.count==0){
            stage=4;[buttons[@3] performClick:nil];
        }else if(stage==4 && [field(@"tracks.0.ready")boolValue] && seq>=10){
            report[@"pcm"]=@YES;stage=5;[buttons[@5] performClick:nil];
        }else if(stage==5 && state[2]==4){
            stage=6;[buttons[@100] performClick:nil];
        }else if(stage==6 && [field(@"profiles.0.label")isEqual:@"דובר 01"] && !window.attachedSheet){
            stage=7;report[@"save"]=@YES;[buttons[@500] performClick:nil];
        }else if(stage==7 && [field(@"profiles.0.label")isEqual:@"בדיקה"] && !window.attachedSheet){
            stage=8;report[@"rename"]=@YES;[buttons[@3] performClick:nil];
        }else if(stage==8 && [field(@"active.0.identity")isEqual:@"בדיקה"]){
            stage=9;report[@"match"]=@YES;[buttons[@5] performClick:nil];
        }else if(stage==9 && state[2]==4){
            stage=10;[buttons[@600] performClick:nil];
        }else if(stage==10 && !profiles.count){
            stage=12;report[@"delete"]=@YES;
            mixSettings=[@{@"gain_a":@0.7,@"gain_b":@0.4,@"delay_samples":@4000} mutableCopy];
            mixWave=mixedData(readSource([NSURL fileURLWithPath:resource(@"a.wav")]),readSource([NSURL fileURLWithPath:resource(@"b.wav")]),.7,.4,4000);
            report[@"mixerBytes"]=@(mixWave.length);
            event(4);
        }else if(stage==12 && state[2]==3){
            stage=13;studioAction(31);
        }else if(stage==13 && state[2]==4){
            report[@"mixEvents"]=@(logRows.count);stage=11;

        }
        if(stage==11 || state[2]==6 || ++elapsed>1280 || (stage==1 && state[2]==4)){
            [timer invalidate];report[@"stage"]=@(stage);report[@"error"]=data[@"failure"]?:@"";
            report[@"phase"]=@(state[2]);report[@"notice"]=data[@"note"]?:@"";
            [jsonData(report)writeToFile:[testPath stringByAppendingPathComponent:@"result.json"] atomically:YES];
            [NSApp terminate:nil];
        }
    }];
}
@interface VLApp : NSObject<NSApplicationDelegate,NSWindowDelegate>
@end
@implementation VLApp
-(void)stopInput:(id)sender{event(5);}
-(void)applicationDidFinishLaunching:(NSNotification*)n{
    data=[NSMutableDictionary new];logRows=[NSMutableArray new];profiles=@[];
    buttons=[NSMutableDictionary new];draws=[NSMutableArray new];seen=[NSMutableSet new];
    pending=[NSMutableArray new];audio=[NSMutableData new];
    writeQ=dispatch_queue_create("voicelab.write",DISPATCH_QUEUE_SERIAL);
    readQ=dispatch_queue_create("voicelab.read",DISPATCH_QUEUE_SERIAL);
    captureQ=dispatch_queue_create("voicelab.capture",DISPATCH_QUEUE_SERIAL);
    data[@"consensus"]=[NSUserDefaults.standardUserDefaults objectForKey:@"consensus"]?:@YES;
    data[@"conference"]=[NSUserDefaults.standardUserDefaults objectForKey:@"conference"]?:@YES;
    deviceID=[NSUserDefaults.standardUserDefaults stringForKey:@"micUID"];
    NSArray *args=NSProcessInfo.processInfo.arguments;
    NSUInteger test=[args indexOfObject:@"--smoke-test"];
    if(test!=NSNotFound && args.count>test+1)testPath=args[test+1];
    NSMenu *menu=[NSMenu new];NSMenuItem *app=[NSMenuItem new];[menu addItem:app];
    app.submenu=[[NSMenu alloc]initWithTitle:@"Lovely Cocktail Party"];
    [app.submenu addItemWithTitle:@"הסתרת Lovely Cocktail Party" action:@selector(hide:) keyEquivalent:@"h"];
    [app.submenu addItemWithTitle:@"סגירת Lovely Cocktail Party" action:@selector(terminate:) keyEquivalent:@"q"];
    NSMenuItem *ed=[NSMenuItem new];[menu addItem:ed];ed.submenu=[[NSMenu alloc]initWithTitle:@"עריכה"];
    [ed.submenu addItemWithTitle:@"ביטול" action:@selector(undo:) keyEquivalent:@"z"];
    [ed.submenu addItemWithTitle:@"גזירה" action:@selector(cut:) keyEquivalent:@"x"];
    [ed.submenu addItemWithTitle:@"העתקה" action:@selector(copy:) keyEquivalent:@"c"];
    [ed.submenu addItemWithTitle:@"הדבקה" action:@selector(paste:) keyEquivalent:@"v"];
    [ed.submenu addItemWithTitle:@"בחירת הכול" action:@selector(selectAll:) keyEquivalent:@"a"];
    NSMenuItem *win=[NSMenuItem new];[menu addItem:win];win.submenu=[[NSMenu alloc]initWithTitle:@"חלון"];
    [win.submenu addItemWithTitle:@"מזעור" action:@selector(performMiniaturize:) keyEquivalent:@"m"];
    [win.submenu addItemWithTitle:@"סגירת חלון" action:@selector(performClose:) keyEquivalent:@"w"];
    NSMenuItem *stop=[win.submenu addItemWithTitle:@"עצירת האזנה" action:@selector(stopInput:) keyEquivalent:@"."];
    stop.target=self;NSApp.mainMenu=menu;
    NSRect available=NSScreen.mainScreen.visibleFrame;
    window=[[NSWindow alloc]initWithContentRect:NSMakeRect(0,0,MIN(1140,available.size.width-40),MIN(820,available.size.height-52)) styleMask:NSWindowStyleMaskTitled|NSWindowStyleMaskClosable|NSWindowStyleMaskMiniaturizable|NSWindowStyleMaskResizable backing:NSBackingStoreBuffered defer:NO];
    window.appearance=[NSAppearance appearanceNamed:NSAppearanceNameDarkAqua];
    window.title=@"Lovely Cocktail Party 1.5";window.backgroundColor=color(0x0d0d1a);
    window.titlebarAppearsTransparent=YES;window.titlebarSeparatorStyle=NSTitlebarSeparatorStyleNone;
    window.contentMinSize=NSMakeSize(900,550);window.releasedWhenClosed=NO;
    scroll=[[NSScrollView alloc]initWithFrame:window.contentView.bounds];
    scroll.hasVerticalScroller=YES;scroll.autohidesScrollers=YES;scroll.drawsBackground=NO;
    view=[[VLSurface alloc]initWithFrame:scroll.contentView.bounds];
    scroll.documentView=view;window.contentView=scroll;window.delegate=self;
    [window center];[window makeKeyAndOrderFront:nil];[NSApp activateIgnoringOtherApps:YES];
    reduceMotion=NSWorkspace.sharedWorkspace.accessibilityDisplayShouldReduceMotion;
    [NSWorkspace.sharedWorkspace.notificationCenter addObserverForName:NSWorkspaceAccessibilityDisplayOptionsDidChangeNotification object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *n){
        reduceMotion=NSWorkspace.sharedWorkspace.accessibilityDisplayShouldReduceMotion;
        view.needsDisplay=YES;
    }];
    [NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskKeyDown handler:^NSEvent*(NSEvent *e){
        if(e.window!=window||window.attachedSheet||![data[@"review"]boolValue]||(e.modifierFlags&(NSEventModifierFlagCommand|NSEventModifierFlagOption|NSEventModifierFlagControl)))return e;
        int k=e.keyCode==123?44:e.keyCode==124?45:e.keyCode==49?36:e.keyCode==53?35:e.keyCode==37?47:0;
        if(!k)return e;
        if(!e.isARepeat||k==44||k==45)event(k);
        return nil;
    }];
    event(0);boot();if(testPath)smoke();
}
-(void)windowDidResize:(NSNotification*)notification{if(view)event(-1);}
-(BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication*)sender{return YES;}
-(void)applicationWillTerminate:(NSNotification*)n{
    closing=YES;if(labTask.running)[labTask terminate];stopReplay();stopAudio();finishRecord();[workerIn closeFile];if(worker.running)[worker terminate];
}
@end
// CLI verification deliberately precedes NSApplication construction.
static int runHeadless(NSString *path){
    testPath=path;
    if(!path.isAbsolutePath)return 3;
    archiveRoot=[path stringByAppendingPathComponent:@"Recordings"];
    if(![NSFileManager.defaultManager createDirectoryAtPath:archiveRoot withIntermediateDirectories:YES attributes:@{NSFilePosixPermissions:@0700} error:nil])return 4;
    data=[@{@"consensus":@YES,@"conference":@YES} mutableCopy];sensitivity=@50;
    pending=[NSMutableArray new];audio=[NSMutableData new];
    NSMutableDictionary *report=[NSMutableDictionary new];
    NSData *a=readSource([NSURL fileURLWithPath:resource(@"a.wav")]);
    NSData *b=readSource([NSURL fileURLWithPath:resource(@"b.wav")]);
    if(a.length<128000||b.length<128000)return 5;
    NSData *mix=mixedData(a,b,.7,.4,4000);
    report[@"mixerBytes"]=@(mix.length);
            // Isolated, injected parallel channel test. No microphone access.
            if(openRecord(NO)){
                bySequence=[NSMutableDictionary new];chosen=nil;seq=0;lost=0;lastSwitch=0;busy=YES;
                micData=[NSMutableArray arrayWithObjects:[NSMutableData data],[NSMutableData data],nil];
                streaming=YES;startedAt=now();
                NSData *quiet=[NSMutableData dataWithLength:16000];
                NSData *loud=readSource([NSURL fileURLWithPath:resource(@"b.wav")]);
                for(int frame=0;frame<8;frame++){
                    NSData *part=[loud subdataWithRange:NSMakeRange(16000*frame,16000)];
                    inputChannel(0,frame<6?quiet:part);inputChannel(1,frame<6?part:quiet);
                    if(!frame)report[@"firstMic"]=chosen;
                    [pending removeAllObjects];
                }
                report[@"lastMic"]=chosen;stopAudio();finishRecord();
            }
            NSString *localVideo=[testPath stringByAppendingPathComponent:@"clip.mov"];
            if([NSFileManager.defaultManager fileExistsAtPath:localVideo])report[@"videoPCM"]=@(readSource([NSURL fileURLWithPath:localVideo]).length);
    if(![jsonData(report)writeToFile:[path stringByAppendingPathComponent:@"native.json"] atomically:YES])return 6;
    return ([report[@"firstMic"]intValue]==1&&[report[@"lastMic"]intValue]==0&&mix.length==88044&&seq==8&&!recFailed)?0:7;
}
#include "render.inc"
int32_t vl_run(void){
    @autoreleasepool{
        signal(SIGPIPE,SIG_IGN);
        NSArray *args=NSProcessInfo.processInfo.arguments;
        if([args containsObject:@"--verify-replay"]){
            NSUInteger i=[args indexOfObject:@"--verify-replay"];
            return i+1<args.count?verifyTimeline(args[i+1]):3;
        }
        if([args containsObject:@"--render-test"]){
            NSUInteger i=[args indexOfObject:@"--render-test"];
            return i+1<args.count?drawOffline(args[i+1],[args containsObject:@"--frames"]):3;
        }
        if([args containsObject:@"--headless-test"]){
            NSUInteger i=[args indexOfObject:@"--headless-test"];
            return i+1<args.count?runHeadless(args[i+1]):3;
        }
        [NSApplication sharedApplication];[NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        VLApp *delegate=[VLApp new];NSApp.delegate=delegate;
        [NSApp run];(void)delegate;
    }
    return 0;
}
