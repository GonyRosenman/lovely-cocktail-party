// The headless transport implements only the clock semantics used by the UI.
@interface VLFileClock:NSObject
@property(nonatomic) NSTimeInterval currentTime,duration;
@property(nonatomic,getter=isPlaying) BOOL playing;
@end
@implementation VLFileClock
-(BOOL)play{self.playing=YES;return YES;}
-(void)pause{self.playing=NO;}
-(void)stop{self.playing=NO;}
@end
// A file-only path for the same Love screen, AppKit text, symbols and drawing
// commands. No application, window, event loop, player or recording device.
static NSString *renderPath;
static double drawCost[120];
static int costIndex;
static NSDictionary *drawStats(void){
    if(!costIndex)return @{};
    double values[120];memcpy(values,drawCost,sizeof(values));
    for(int i=1;i<costIndex;i++)for(int j=i;j>0&&values[j]<values[j-1];j--){
        double t=values[j];values[j]=values[j-1];values[j-1]=t;
    }
    return @{@"p50_ms":@(values[costIndex/2]),@"p95_ms":@(values[(costIndex-1)*95/100]),@"frames":@(costIndex)};
}
static void saveBitmap(NSString *name,BOOL film){
    NSInteger width=renderWidth,height=film?1016:renderHeight;
    NSBitmapImageRep *bitmap=[[NSBitmapImageRep alloc]initWithBitmapDataPlanes:NULL pixelsWide:width pixelsHigh:height bitsPerSample:8 samplesPerPixel:4 hasAlpha:YES isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:0 bitsPerPixel:0];
    NSGraphicsContext *context=[NSGraphicsContext graphicsContextWithBitmapImageRep:bitmap];
    CGContextRef cg=context.CGContext;
    [NSGraphicsContext saveGraphicsState];
    CGContextTranslateCTM(cg,0,height);CGContextScaleCTM(cg,1,-1);
    NSGraphicsContext.currentContext=[NSGraphicsContext graphicsContextWithCGContext:cg flipped:YES];
    [color(0x0d0d1a)setFill];NSRectFill(NSMakeRect(0,0,width,height));
    double begun=now();
    for(DrawOp paint in draws)paint();
    if(film&&state[2]==3&&costIndex<120)drawCost[costIndex++]=(now()-begun)*1000.;
    [NSGraphicsContext restoreGraphicsState];
    if(film&&[NSProcessInfo.processInfo.arguments containsObject:@"--measure"])return;
    NSData *bytes=[bitmap representationUsingType:film?NSBitmapImageFileTypeJPEG:NSBitmapImageFileTypePNG properties:@{NSImageCompressionFactor:@.97}];
    if(![bytes writeToFile:[renderPath stringByAppendingPathComponent:name] atomically:YES])exit(6);
}
static void take(NSString *name){
    event(-1);saveBitmap([name stringByAppendingString:@".png"],NO);
}
static void frame(int i){@autoreleasepool{saveBitmap([NSString stringWithFormat:@"frame%04d.jpg",i],YES);}}
// Exercise the Love buttons and confirmation events without any AppKit
// sheets or writes. A cancelled sheet must emit no engine command.
static BOOL verifyRemovalPaths(void){
    NSArray *old=profiles;
    profiles=@[@{@"label":@"Rina",@"n":@2},@{@"label":@"דובר 01",@"n":@1,@"anonymous":@YES}];
    refreshProfiles();
    for(int action=0;action<2;action++){
        int code=action?24:25;
        testPrompt=nil;testCommand=nil;
        event(action?600:800);
        if(testCommand||[testPrompt[@"code"]intValue]!=code||![testPrompt[@"key"]isEqual:@"Rina"])return NO;
        data[@"dialog"]=@{@"key":testPrompt[@"key"],@"value":@"",@"target":@""};
        event(code);[data removeObjectForKey:@"dialog"];
        if(![testCommand[@"op"]isEqual:(action?@"delete":@"clear_name")]||![testCommand[@"old"]isEqual:@"Rina"])return NO;
        testPrompt=nil;testCommand=nil;
    }
    event(801);
    if(testPrompt||testCommand)return NO;
    profiles=old;refreshProfiles();
    return YES;
}
static int drawOffline(NSString *dir,BOOL film){
    if(!dir.isAbsolutePath)return 3;
    renderPath=dir;renderWidth=1120;
    NSData *raw=[NSData dataWithContentsOfFile:[dir stringByAppendingPathComponent:@"events.json"]];
    NSData *pcm=[NSData dataWithContentsOfFile:[dir stringByAppendingPathComponent:@"input.f32"]];
    NSDictionary *fixture=raw?[NSJSONSerialization JSONObjectWithData:raw options:0 error:nil]:nil;
    NSArray *all=fixture[@"messages"];
    if(!all.count||pcm.length<16000*all.count)return 4;
    draws=[NSMutableArray new];logRows=[NSMutableArray new];seen=[NSMutableSet new];
    data=[@{@"sensitivity":@50,@"consensus":@YES,@"conference":@YES,@"profiles":@[],@"tracks":@[]}mutableCopy];
    int count=0,sequence=0;
    state[2]=1;if(!verifyRemovalPaths())return 19;take(@"idle");
    if(film)for(int i=0;i<24;i++)frame(count++);
    renderWidth=880;take(@"narrow");
    state[2]=6;take(@"recovery");renderWidth=1120;
    profiles=fixture[@"profiles"]?:@[];refreshProfiles();state[2]=3;state[1]=[fixture[@"demo"]boolValue];
    BOOL solo=NO,pair=NO,warn=NO;
    for(NSDictionary *m in all)@autoreleasepool{
        frameTime=levelTime=sequence*.25;
        memmove(levels,levels+32,sizeof(float)*160);
        if(vl_levels(((const float*)pcm.bytes)+4000*sequence++,4000,levels+160,32)!=1)return 5;
        sentAt=now();received(m);
        if(!solo&&[field(@"active.count")intValue]==1&&field(@"active.0.nearest.0.similarity_pct")){
            take(@"solo");solo=YES;
        }
        if([field(@"active.count")intValue]==2&&field(@"active.0.identity")&&field(@"active.1.identity"))take(@"named");
        if(!pair&&[field(@"active.count")intValue]==2){
            take(@"pair");state[0]=1;take(@"inspect");state[0]=0;renderWidth=880;take(@"pair-small");
            renderWidth=1120;reduceMotion=YES;take(@"reduced");frameTime+=1;take(@"reduced-again");frameTime-=1;reduceMotion=NO;
            pair=YES;event(-1);
        }
        if(!warn&&([field(@"active.0.check_turn")boolValue]||[field(@"active.1.check_turn")boolValue])){
            take(@"warning");warn=YES;
        }
        if([field(@"e.active")intValue]==2&&!pair)take(@"estimated");
        if(film)for(int i=0;i<6;i++){frameTime=levelTime+i/24.;frame(count++);}
    }
    state[2]=4;take(@"finished");
    if(film)for(int i=0;i<24;i++)frame(count++);
    data[@"review"]=@YES;
    playRows=[[logRows reverseObjectEnumerator]allObjects];reviewDir=dir;
    data[@"duration"]=@(all.count*250);data[@"title"]=state[1]?@"דוגמה מקומית":dir.lastPathComponent;
    indexCues();meter=readMeter(dir);
    double target=0,last=-1;int overlaps=0;
    for(NSDictionary *d in cues){
        double ms=[d[@"ms"]doubleValue];
        if(ms<=last)return 9;
        last=ms;
        if([d[@"mask"]intValue]&1){overlaps++;target=ms;}
        positionReplay(ms,NO);
        if(![field(@"cursor")intValue])return 10;
    }
    positionReplay(target,NO);take(@"replay");
    renderWidth=880;take(@"replay-small");renderWidth=1120;
    if(film&&cues.count>0){
        positionReplay([cues.firstObject[@"ms"]doubleValue],NO);event(-1);
        for(int i=0;i<24;i++)frame(count++);
    }
    if(film)for(int i=0;i<84;i++)@autoreleasepool{
        positionReplay(i<42?target:MIN([data[@"duration"]doubleValue],target+(i-42)*1000./24),i>=42);
        event(-1);frame(count++);
    }
    VLFileClock *clock=[VLFileClock new];clock.duration=all.count*.25;
    replay=(id)clock;
    jump(target,YES);event(47);
    if(loopB<=loopA||!replay.playing||fabs(replay.currentTime*1000-loopA)>.01)return 11;
    take(@"loop");event(47);
    if(replay.playing||loopB!=0)return 12;
    event(36);if(!replay.playing)return 13;event(36);
    if(!seekAtPoint(NSMakePoint(NSMidX(railRect),NSMidY(railRect)),renderWidth)||fabs(replay.currentTime-.5*clock.duration)>.0001)return 14;
    scrubbing=NO;
    if(seekAtPoint(NSMakePoint(NSMinX(railRect),0),renderWidth))return 15;
    jump(0,YES);
    for(NSDictionary *c in cues){
        if([c[@"ms"]doubleValue]>0)event(45);
        if(fabs(replay.currentTime*1000-[c[@"ms"]doubleValue])>.05)return 16;
    }
    if(cues.count>1){
        event(44);
        if(fabs(replay.currentTime*1000-[cues[cues.count-2][@"ms"]doubleValue])>.05)return 17;
        double expected=[field(@"strip.0.ms")doubleValue];event(41);
        if(fabs(replay.currentTime*1000-expected)>.05)return 18;
    }
    replay=nil;
    NSArray *copy=[cues copy];
    NSUInteger meterBytes=meter.length/sizeof(float);
    meter=nil;playRows=@[];reviewDir=nil;cues=@[];railBins=nil;data[@"moments"]=@0;
    positionReplay(0,NO);take(@"empty");
    NSDictionary *summary=@{@"removalPathsVerified":@YES,@"events":@(all.count),@"moments":copy,@"overlapStarts":@(overlaps),@"frames":@(count),@"offscreenPaint":drawStats(),@"clockVerified":@YES,@"meterBins":@(meterBytes),@"pair":@(pair),@"solo":@(solo),@"warning":@(warn)};
    return [jsonData(summary)writeToFile:[dir stringByAppendingPathComponent:@"render.json"]atomically:YES]?0:7;
}

// Check every decision and every jump with a deterministic clock. Only reads
// a fixture file and returns status; it cannot select devices or play media.
static int verifyTimeline(NSString *file){
    if(!file.isAbsolutePath)return 3;
    NSData *raw=[NSData dataWithContentsOfFile:file];
    NSArray *cases=raw?[NSJSONSerialization JSONObjectWithData:raw options:0 error:nil]:nil;
    if(![cases isKindOfClass:NSArray.class]||!cases.count)return 4;
    renderWidth=900;draws=[NSMutableArray new];seen=[NSMutableSet new];data=[NSMutableDictionary new];
    data[@"review"]=@YES;
    int checked=0,jumps=0,overlaps=0,questions=0;
    for(NSDictionary *clip in cases)@autoreleasepool{
        playRows=clip[@"rows"];
        double total=[playRows.lastObject[@"record_ms"]doubleValue];
        if(!playRows.count||total<=0)return 5;
        data[@"duration"]=@(total);
        indexCues();
        VLFileClock *clock=[VLFileClock new];clock.duration=total*.001;replay=(id)clock;
        if(cues.count!=[clip[@"cues"]count])return 6;
        NSInteger k=0;
        for(NSDictionary *item in playRows){
            double at=[item[@"record_ms"]doubleValue];
            positionReplay(at-1,NO);if(data[@"d"]==item)return 7;
            positionReplay(at,NO);if(data[@"d"]!=item)return 8;
            if([data[@"log"]firstObject]!=item)return 9;
            checked++;
        }
        positionReplay(0,NO);
        for(NSDictionary *cue in cues)@autoreleasepool{
            NSInteger mask=[cue[@"mask"]integerValue];double ms=[cue[@"ms"]doubleValue];
            if(![clip[@"cues"][k]isEqual:cue])return 10;
            overlaps+=!!(mask&1);questions+=!!(mask&2);
            event(45);
            if(fabs(clock.currentTime*1000-ms)>.05||[field(@"cursor")integerValue]!=++k)return 11;
            jumps++;
        }
        while(k>1){event(44);if([field(@"cursor")integerValue]!=--k)return 12;jumps++;}
        replay=nil;
    }
    printf("{\"clips\":%ld,\"decisions\":%d,\"jumps\":%d,\"overlapCues\":%d,\"doubtCues\":%d}\n",(long)cases.count,checked,jumps,overlaps,questions);
    return 0;
}
