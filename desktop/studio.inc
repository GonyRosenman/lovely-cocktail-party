// Native transport, playback and source selection. Inference and plotting
// use the same data structure as the live view, without opening a microphone.
extern int32_t vl_mix(const float *,size_t,const float *,size_t,float,float,uint64_t,float *,size_t);
static AVAudioPlayer *replay;
static NSTimer *playTick;
static NSArray *playRows;
static BOOL frozenBeforeReplay;
static NSDictionary *savedScreen;
static NSTask *labTask;
static void message(NSString *m){vl_notice((const uint8_t*)m.UTF8String,strlen(m.UTF8String));event(-1);}
#include "timeline.inc"
static void stopReplay(void){
    [playTick invalidate];playTick=nil;[replay stop];replay=nil;playRows=nil;cues=nil;railBins=nil;reviewDir=nil;scrubbing=NO;meter=nil;meterVersion++;setLoop(-1);
    if(savedScreen){
        [data addEntriesFromDictionary:savedScreen];savedScreen=nil;hold=frozenBeforeReplay;
        data[@"review"]=@NO;
        if(!closing){event(-1);[view scrollPoint:restoreScroll];}
    }
}
static void playArchive(NSString *folder,BOOL autoplay){
    stopReplay();[player stop];
    NSURL *url=[NSURL fileURLWithPath:[folder stringByAppendingPathComponent:@"input.wav"]];
    replay=[[AVAudioPlayer alloc]initWithContentsOfURL:url error:nil];
    if(!replay){message(@"לא ניתן לנגן את ההקלטה שנבחרה.");return;}
    NSString *s=[NSString stringWithContentsOfFile:[folder stringByAppendingPathComponent:@"events.jsonl"] encoding:NSUTF8StringEncoding error:nil];
    NSMutableArray *rows=[NSMutableArray new];
    [s enumerateLinesUsingBlock:^(NSString *line,BOOL *stop){
        id v=[NSJSONSerialization JSONObjectWithData:[line dataUsingEncoding:NSUTF8StringEncoding] options:NSJSONReadingMutableContainers error:nil];
        if([v isKindOfClass:NSDictionary.class] && v[@"record_ms"]){
            [v removeObjectForKey:@"recent_embedding_f32"];
            for(NSMutableDictionary *l in v[@"lanes"])[l removeObjectForKey:@"embedding_f32"];
            [rows addObject:v];
        }
    }];
    playRows=rows;reviewDir=folder;restoreScroll=scroll.contentView.bounds.origin;markedAt=-1;data[@"reviewNote"]=@"";
    savedScreen=@{@"e":data[@"e"]?:@{},@"d":data[@"d"]?:@{},@"log":data[@"log"]?:@[]};
    frozenBeforeReplay=hold;data[@"review"]=@YES;data[@"duration"]=@(replay.duration*1000);
    data[@"title"]=folder.lastPathComponent;
    indexCues();loadMeter(folder);
    if(testPath)replay.volume=0;
    [view scrollPoint:NSZeroPoint];
    if(autoplay){[replay play];renderReplay();}
    else{
        NSDictionary *first=cues.firstObject;
        for(NSDictionary *cue in cues)if([cue[@"mask"]intValue]&3){first=cue;break;}
        for(NSDictionary *cue in cues)if([cue[@"mask"]intValue]&8){first=cue;break;}
        jump([first[@"ms"]doubleValue],YES);
    }
    playTick=[NSTimer scheduledTimerWithTimeInterval:.065 repeats:YES block:^(NSTimer *timer){
        if(loopB>loopA&&[data[@"playing"]boolValue]&&(!replay.playing||replay.currentTime*1000>=loopB)){
            replay.currentTime=loopA/1000.;if(!replay.playing)[replay play];renderReplay();
        }
        else if(replay.playing)renderReplay();
        else if([data[@"playing"]boolValue]){jump(replay.duration*1000,YES);}
    }];
}
static void recordings(void){
    NSArray *dirs=[[NSFileManager.defaultManager contentsOfDirectoryAtPath:archiveRoot error:nil]sortedArrayUsingSelector:@selector(compare:)];
    NSPopUpButton *menu=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(0,0,385,30) pullsDown:NO];
    for(NSString *name in dirs.reverseObjectEnumerator){
        NSString *dir=[archiveRoot stringByAppendingPathComponent:name];
        if(![NSFileManager.defaultManager fileExistsAtPath:[dir stringByAppendingPathComponent:@"input.wav"]])continue;
        NSData *raw=[NSData dataWithContentsOfFile:[dir stringByAppendingPathComponent:@"session.json"]];
        NSDictionary *info=raw?[NSJSONSerialization JSONObjectWithData:raw options:0 error:nil]:nil;
        [menu addItemWithTitle:[NSString stringWithFormat:@"%@   ·   %@   ·   %.1fs",name,info[@"source"]?:@"—",[info[@"samples"]doubleValue]/16000.]];
        menu.lastItem.representedObject=dir;
    }
    if(!menu.numberOfItems){message(@"עוד אין הקלטות. אפשר להתחיל עם דוגמה.");return;}
    NSAlert *a=[NSAlert new];a.messageText=@"האזנה חוזרת";a.informativeText=@"מפת החתימות וההחלטות יוצגו לפי זמן ההקלטה המקורי.";
    right(a);a.accessoryView=menu;[a addButtonWithTitle:@"נגינה"];[a addButtonWithTitle:@"ביטול"];
    [a beginSheetModalForWindow:window completionHandler:^(NSModalResponse r){if(r==NSAlertFirstButtonReturn)playArchive(menu.selectedItem.representedObject,YES);}];
}
static NSData *readSource(NSURL *url){
    AVURLAsset *asset=[AVURLAsset URLAssetWithURL:url options:nil];
    AVAssetTrack *track=[asset tracksWithMediaType:AVMediaTypeAudio].firstObject;
    if(!track)return nil;
    AVAssetReader *reader=[[AVAssetReader alloc]initWithAsset:asset error:nil];
    AVAssetReaderTrackOutput *out=[[AVAssetReaderTrackOutput alloc]initWithTrack:track outputSettings:@{AVFormatIDKey:@(kAudioFormatLinearPCM),AVSampleRateKey:@16000,AVNumberOfChannelsKey:@1,AVLinearPCMBitDepthKey:@32,AVLinearPCMIsFloatKey:@YES,AVLinearPCMIsBigEndianKey:@NO,AVLinearPCMIsNonInterleaved:@NO}];
    if(![reader canAddOutput:out])return nil;
    [reader addOutput:out];if(![reader startReading])return nil;
    NSMutableData *pcm=[NSMutableData new];CMSampleBufferRef b;
    while(pcm.length<16000*4*60 && (b=[out copyNextSampleBuffer])){
        CMBlockBufferRef block=CMSampleBufferGetDataBuffer(b);
        if(block){
            size_t n=CMBlockBufferGetDataLength(block),old=pcm.length;
            pcm.length=old+n;CMBlockBufferCopyDataBytes(block,0,n,(uint8_t*)pcm.mutableBytes+old);
        }
        CFRelease(b);
    }
    [reader cancelReading];return pcm;
}
static NSData *mixedData(NSData *left,NSData *right,float a,float b,int delay){
    if(!left.length||!right.length)return nil;
    NSUInteger n=((MAX(left.length/4,right.length/4+delay)+3999)/4000)*4000;
    NSMutableData *out=[NSMutableData dataWithLength:n*4];
    if(!vl_mix(left.bytes,left.length/4,right.bytes,right.length/4,a,b,delay,out.mutableBytes,n))return nil;
    FILE *tmp=tmpfile();if(!tmp)return nil;
    NSMutableData *wav=[NSMutableData dataWithLength:44+n*2];
    BOOL ok=wavHeader(tmp,0)&&writePCM(tmp,out.bytes,n);
    rewind(tmp);ok=ok&&fread(wav.mutableBytes,1,wav.length,tmp)==wav.length;fclose(tmp);
    return ok?wav:nil;
}
static void mixer(NSArray *sources){
    NSAlert *a=[NSAlert new];a.messageText=@"מיקסר לשני קולות";
    a.informativeText=@"שליטה בעוצמה ובהשהיה של שני קבצים. ניתן לבחור שני קובצי שמע או וידאו מקומיים, עד דקה מכל אחד. המיקס יוקלט כתרגיל נפרד.";
    right(a);[a addButtonWithTitle:@"הרצת מיקס"];[a addButtonWithTitle:@"בחירת שני קבצים"];[a addButtonWithTitle:@"ביטול"];
    NSView *v=[[NSView alloc]initWithFrame:NSMakeRect(0,0,385,148)];
    NSMutableArray *sliders=[NSMutableArray new];
    for(int i=0;i<3;i++){
        NSString *name=i==2?@"השהיית קול B עד 3 שניות":[NSString stringWithFormat:@"%@  ·  %@",i?@"B":@"A",[sources[i]lastPathComponent]];
        NSTextField *label=[NSTextField labelWithString:name];label.frame=NSMakeRect(173,107-i*48,210,24);label.alignment=NSTextAlignmentRight;[v addSubview:label];
        NSSlider *slider=[NSSlider sliderWithValue:i==2?0:.75 minValue:0 maxValue:i==2?3:1 target:nil action:nil];
        slider.frame=NSMakeRect(2,108-i*48,164,23);[v addSubview:slider];[sliders addObject:slider];
    }
    a.accessoryView=v;
    [a beginSheetModalForWindow:window completionHandler:^(NSModalResponse r){
        if(r==NSAlertSecondButtonReturn){
            NSOpenPanel *o=[NSOpenPanel openPanel];o.allowsMultipleSelection=YES;o.allowedContentTypes=@[UTTypeAudio,UTTypeMovie];
            [o beginSheetModalForWindow:window completionHandler:^(NSModalResponse pick){
                if(pick==NSModalResponseOK && o.URLs.count==2)mixer(o.URLs);
                else if(pick==NSModalResponseOK)message(@"יש לבחור שני קבצים יחד.");
            }];return;
        }
        if(r!=NSAlertFirstButtonReturn)return;
        float ga=[sliders[0]floatValue],gb=[sliders[1]floatValue];int shift=[sliders[2]floatValue]*16000;
        mixSettings=[@{@"gain_a":@(ga),@"gain_b":@(gb),@"delay_samples":@(shift)}mutableCopy];
        mixWave=mixedData(readSource(sources[0]),readSource(sources[1]),ga,gb,shift);
        if(!mixWave){message(@"לא ניתן לקרוא את הקבצים. נסו קובצי WAV מקומיים.");return;}
        event(4);
    }];
}
static void laboratory(void){
    if(labTask.running){[labTask terminate];message(@"הניסוי נעצר.");return;}
    if(streaming||state[2]==2||state[2]==3){message(@"אפשר להתחיל ניסוי אחרי עצירת ההאזנה.");return;}
    NSTask *p=[NSTask new];labTask=p;p.executableURL=[NSURL fileURLWithPath:pythonPath];
    p.arguments=@[@"-E",@"-s",@"-B",resource(@"engine/resource_guard.py"),@"--seconds",@"300",@"--",pythonPath,@"-E",@"-s",@"-B",resource(@"engine/lab.py"),@"--small",@"--output",[archiveRoot stringByAppendingPathComponent:@"lab.json"]];
    p.standardOutput=NSFileHandle.fileHandleWithNullDevice;p.qualityOfService=NSQualityOfServiceBackground;
    p.terminationHandler=^(NSTask *done){dispatch_async(dispatch_get_main_queue(),^{
        data[@"experiment"]=@NO;
        if(!closing)message(done.terminationStatus?@"הניסוי הופסק.":@"27 התרחישים הושלמו. התוצאות בקובץ lab.json בתיקיית ההקלטות.");
    });};
    if([p launchAndReturnError:nil]){data[@"experiment"]=@YES;message(@"27 תרחישי מרחק וחפיפה רצים ברקע על דוגמאות ציבוריות.");}
    else message(@"לא ניתן להפעיל את הניסוי.");
}
static void studioAction(int code){
    switch(code){
        case 39:{
            if(![data[@"showMap"] boolValue]){
                NSData *json=[NSData dataWithContentsOfFile:resource(@"review.json")];
                NSDictionary *m=json?[NSJSONSerialization JSONObjectWithData:json options:0 error:nil]:nil;
                if(!m[@"batches"]){message(@"לא נמצא קובץ המפה.");return;}
                data[@"plan"]=m;
            }
            data[@"showMap"]=@(![data[@"showMap"]boolValue]);[view scrollPoint:NSZeroPoint];break;
        }
        case 30:[NSWorkspace.sharedWorkspace openURL:[NSURL fileURLWithPath:archiveRoot]];break;
        case 31:markRecord(@"review",@"");message(@"הרגע סומן ביומן ההקלטה.");break;
        case 32:recordings();break;
        case 33:mixer(@[[NSURL fileURLWithPath:resource(@"a.wav")],[NSURL fileURLWithPath:resource(@"b.wav")]]);break;
        case 34:laboratory();break;
        case 35:stopReplay();break;
        case 36:if(replay.playing)[replay pause];else {if(replay.currentTime>=replay.duration-.001)replay.currentTime=0;[replay play];}renderReplay();break;
        case 40:if(lastDir)playArchive(lastDir,NO);else recordings();break;
        case 41:case 42:case 43:case 44:case 45:case 46:case 47:reviewAction(code);break;
        case 37:case 38:setLoop(-1);replay.currentTime=fmax(0,fmin(replay.duration-.01,replay.currentTime+(code==37?-3:3)));renderReplay();break;
    }
}
