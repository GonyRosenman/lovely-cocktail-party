// AppKit/NSPipe boundary for the Love reducer and an on-demand local ASR worker.
// Only touch the main thread's read-only copy of the current engine event.
#import "realtime.inc"
extern int32_t vl_turn_frame(int32_t,int32_t,int32_t,int32_t,int32_t,int32_t,int32_t,int32_t);
extern int32_t vl_turn_step(int32_t *,size_t,const int32_t *,size_t);
extern int32_t vl_turn_candidate(int32_t,int32_t,int32_t,int32_t,int32_t,int32_t);
extern int32_t vl_turn_bonus(int32_t,int32_t,int32_t,int32_t,int32_t);
extern int32_t vl_turn_pick(int32_t,int32_t,int32_t,int32_t,int32_t);
static int32_t phrase[13],lastMargin,phraseMode;
static NSTask *speechChild;
static NSFileHandle *speechIn,*speechOut;
static NSMutableArray *speechPackets,*turnIds;
static NSData *speechFrame;
static NSString *anchorText;
static int32_t anchorId,anchorEnd;
static NSUInteger phraseGeneration,sequenceNo;
static BOOL phraseReady,phraseBusy;
static dispatch_queue_t speechWriter;
// All observer state and callbacks are confined to the main queue.
static NSUInteger evidenceEpoch,completedTurn;
static BOOL savedVoice(NSString *label){
    if(![label isKindOfClass:NSString.class]||!label.length)return NO;
    for(NSDictionary *p in profiles)if([label isEqual:p[@"label"]])return YES;
    return NO;
}
static void invalidateEvidence(void){
    ++evidenceEpoch;
    anchorText=nil;anchorId=anchorEnd=lastMargin=0;
    if(turnSocket && turnModel)data[@"assistStatus"]=turnModel;
    closeTurnSocket();
    [data removeObjectForKey:@"assistHint"];
    if(phrase[0])phrase[2]=1;
}
static void invalidateGallery(void){
    invalidateEvidence();
    speechFrame=nil;
    [turnIds removeAllObjects];
    [data removeObjectForKey:@"assistText"];
}
static void endAssist(void){
    invalidateGallery();
    ++phraseGeneration;
    closeTurnSocket();
    speechOut.readabilityHandler=nil;
    NSTask *old=speechChild;
    speechChild=nil;
    if(old.running)[old terminate];
    speechIn=nil;speechOut=nil;speechPackets=nil;speechFrame=nil;turnIds=nil;
    anchorText=nil;anchorId=anchorEnd=0;phraseReady=phraseBusy=NO;
    memset(phrase,0,sizeof(phrase));
    [data removeObjectsForKeys:@[@"assistText",@"assistHint"]];
    data[@"assistStatus"]=@"ממתין להאזנה מהמיקרופון";
}
static void assistFailed(void){
    endAssist();
    data[@"assistStatus"]=@"תמלול לא זמין · זיהוי קולי פעיל";
    if(!closing)event(-1);
}
static int32_t localId(NSString *name){
    if(!savedVoice(name))return 0;
    NSUInteger i=[turnIds indexOfObject:name];
    if(i==NSNotFound){
        if(turnIds.count>=128)return 0;
        [turnIds addObject:name];i=turnIds.count-1;
    }
    return (int32_t)i+1;
}
static void flushAssist(void){
    if(!phraseReady||phraseBusy||!speechPackets.count)return;
    phraseBusy=YES;
    NSData *frame=speechPackets.firstObject[@"pcm"];
    NSFileHandle *pipe=speechIn;
    NSUInteger generation=phraseGeneration,index=++sequenceNo;
    dispatch_async(speechWriter,^{@autoreleasepool{
        @try{[pipe writeData:frame];}
        @catch(NSException *e){dispatch_async(dispatch_get_main_queue(),^{if(generation==phraseGeneration)assistFailed();});}
    }});
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,2*NSEC_PER_SEC),dispatch_get_main_queue(),^{
        if(generation==phraseGeneration && index==sequenceNo && phraseBusy)assistFailed();
    });
}
static void receiveAssist(NSDictionary *response){
    if(![response isKindOfClass:NSDictionary.class]){assistFailed();return;}
    if(!phraseReady && [response[@"ready"] isEqual:@YES]){
        phraseReady=YES;
        data[@"assistStatus"]=phraseMode==2?turnModel:@"Purple · תמלול מקומי";
        flushAssist();return;
    }
    if(!phraseBusy||!speechPackets.count||![response[@"text"] isKindOfClass:NSString.class]){assistFailed();return;}
    NSDictionary *p=speechPackets.firstObject;
    [speechPackets removeObjectAtIndex:0];phraseBusy=NO;
    NSString *text=[response[@"text"] stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if(text.length || [p[@"op"] intValue]==2)data[@"assistText"]=text;
    int op=[p[@"op"] intValue];
    if(op==3){anchorText=nil;anchorId=0;data[@"assistText"]=@"";data[@"assistHint"]=@"";closeTurnSocket();}
    if(op==2 && [p[@"epoch"] unsignedIntegerValue]==evidenceEpoch && [p[@"turn"] unsignedIntegerValue]==completedTurn){
        closeTurnSocket();
        data[@"assistHint"]=@"";
        int first=[p[@"a"] intValue],second=[p[@"b"] intValue],votes=[p[@"votes"] intValue];
        int margin=[p[@"margin"] intValue],gap=[p[@"start"] intValue]-anchorEnd;
        int choice=vl_turn_candidate(phraseMode,anchorId,first,second,votes,gap);
        if(choice>0 && choice<=turnIds.count && text.length && text.length<=512 && anchorText.length && anchorText.length<=512 &&
           !speechPackets.count && turnKey.length && savedVoice(turnIds[choice-1])){
            NSUInteger epoch=evidenceEpoch,turn=completedTurn,generation=phraseGeneration;
            NSString *label=turnIds[choice-1];
            data[@"assistStatus"]=@"בודק הקשר של התור האחרון…";
            queryTurn(anchorText,text,^(int reply,int latency){
                BOOL same=!closing && phraseMode==2 && generation==phraseGeneration && epoch==evidenceEpoch && turn==completedTurn && savedVoice(label);
                if(!same)return;
                int plus=vl_turn_bonus(phraseMode,same,reply,latency,votes);
                int pick=vl_turn_pick(choice,first,second,margin,plus);
                data[@"assistStatus"]=reply<0?@"אין תשובת הקשר · התמלול מקומי":[NSString stringWithFormat:@"%@ · %d ms",turnModel,latency];
                data[@"assistHint"]=pick?[NSString stringWithFormat:@"השערה לתור הקודם בלבד · %@ · לא נשמרה בזהות הקול",label]:@"אין מספיק תמיכה לתיקון השיוך";
                if(!closing)event(-1);
            });
        }
        anchorId=[p[@"anchor"] intValue];anchorEnd=[p[@"end"] intValue];
        anchorText=anchorId && phraseMode==2?text:nil;
    }
    flushAssist();
}
static void beginAssist(void){
    endAssist();
    if(!phraseMode)return;
    data[@"assistStatus"]=@"טוען תמלול מקומי…";
    if(!speechWriter)speechWriter=dispatch_queue_create("voice.purple",DISPATCH_QUEUE_SERIAL);
    speechPackets=[NSMutableArray new];turnIds=[NSMutableArray new];
    NSUInteger generation=phraseGeneration;
    NSTask *child=[NSTask new];speechChild=child;
    NSString *folder=[NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:@"optional"];
    child.currentDirectoryURL=[NSURL fileURLWithPath:folder isDirectory:YES];
    child.executableURL=[NSURL fileURLWithPath:[folder stringByAppendingPathComponent:@"VoiceReader"]];
    child.environment=@{@"OMP_NUM_THREADS":@"1",@"VECLIB_MAXIMUM_THREADS":@"1",@"OPENBLAS_NUM_THREADS":@"1"};
    child.qualityOfService=NSQualityOfServiceUtility;
    NSPipe *inPipe=[NSPipe pipe],*outPipe=[NSPipe pipe];
    child.standardInput=inPipe;child.standardOutput=outPipe;child.standardError=NSFileHandle.fileHandleWithNullDevice;
    speechIn=inPipe.fileHandleForWriting;speechOut=outPipe.fileHandleForReading;
    child.terminationHandler=^(NSTask *t){dispatch_async(dispatch_get_main_queue(),^{if(generation==phraseGeneration)assistFailed();});};
    NSMutableData *inbox=[NSMutableData new];
    speechOut.readabilityHandler=^(NSFileHandle *file){
        NSData *part=file.availableData;
        if(!part.length){file.readabilityHandler=nil;return;}
        dispatch_async(dispatch_get_main_queue(),^{
            if(generation!=phraseGeneration)return;
            [inbox appendData:part];
            if(inbox.length>8192){assistFailed();return;}
            for(;;){
                const uint8_t *eol=memchr(inbox.bytes,10,inbox.length);if(!eol)break;
                NSUInteger n=eol-(const uint8_t *)inbox.bytes;
                NSData *line=[inbox subdataWithRange:NSMakeRange(0,n)];
                [inbox replaceBytesInRange:NSMakeRange(0,n+1) withBytes:NULL length:0];
                receiveAssist([NSJSONSerialization JSONObjectWithData:line options:0 error:nil]);
                if(generation!=phraseGeneration)return;
            }
        });
    };
    if(![child launchAndReturnError:nil]){assistFailed();return;}
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,5*NSEC_PER_SEC),dispatch_get_main_queue(),^{
        if(generation==phraseGeneration && !phraseReady)assistFailed();
    });
}
static BOOL blocked(NSDictionary *v){
    for(NSString *key in @[@"withheld_identity",@"freshness_veto",@"pending_profile",@"recent_error"]){
        if(v[key] && v[key]!=NSNull.null)return YES;
    }
    for(NSString *key in @[@"withheld",@"pending",@"check_turn",@"provisional_pair",@"transition",@"pair_applied",@"handoff",@"turn_change"]){
        id flag=v[key];
        if(flag && flag!=NSNull.null && (![flag respondsToSelector:@selector(boolValue)] || [flag boolValue]))return YES;
    }
    return NO;
}
static int acousticKind(NSDictionary *e,NSArray *visible,int hops,BOOL gap){
    NSDictionary *room=e[@"room"],*review=e[@"overlap_review"];
    NSArray *lanes=e[@"lanes"];
    NSString *route=e[@"route"];
    BOOL veto=blocked(e)||blocked(review)||[room[@"original"] intValue]>1||[room[@"estimate"] intValue]>1;
    for(NSDictionary *lane in lanes){
        id name=lane[@"identity"];
        BOOL confirmed=savedVoice(name);
        if(blocked(lane)||(!confirmed && (name && name!=NSNull.null))||
           (lane[@"original_identity"] && lane[@"original_identity"]!=NSNull.null && ![lane[@"original_identity"] isEqual:name])||
           [@[@"expired",@"weak_tail",@"duplicate",@"handoff",@"fresh_pair",@"pending",@"turn",@"transition",@"disagreement"] containsObject:lane[@"reason"]?:@""] ||
           (!confirmed && ![lane[@"reason"] isEqual:@"ambiguous"]))veto=YES;
    }
    int kind=[route isEqual:@"quiet"]?3:[route isEqual:@"single"]?1:0;
    if(!e[@"active"]||!lanes || (visible.count==1 && visible.firstObject!=lanes.firstObject))veto=YES;
    return vl_turn_frame(kind,[e[@"active"] intValue],[(e[@"raw_active"]?:e[@"active"]) intValue],
                         (int)lanes.count,(int)visible.count,veto,hops,gap||[e[@"gap"] boolValue]);
}
static void observeAssist(NSDictionary *e,NSArray *visible){
    NSData *frame=speechFrame;speechFrame=nil;
    if(!speechChild||frame.length<8)return;
    const uint32_t *header=frame.bytes;
    int hops=(int)((frame.length-8)/16000);
    int kind=acousticKind(e,visible,hops,header[1]!=0);
    if(kind<0||kind==2)invalidateEvidence();
    NSDictionary *l=kind==1 && phraseMode==2?visible.firstObject:nil;
    NSArray *list=l[@"nearest"];
    NSDictionary *a=list.firstObject,*b=list.count>=2?list[1]:nil;
    int score=(int)llround([a[@"similarity_pct"] doubleValue]*100);
    int diff=score-(int)llround([b[@"similarity_pct"] doubleValue]*100);
    int32_t f[9]={phraseMode,kind,hops,(int)header[1],
        [l[@"check_turn"] boolValue]?0:localId(l[@"identity"]),localId(a[@"id"]),localId(b[@"id"]),score,diff};
    if(f[1]==1)lastMargin=diff;
    int op=vl_turn_step(phrase,13,f,9);
    if(!op)return;
    if(op==3||op==2){++completedTurn;if(turnSocket)data[@"assistStatus"]=turnModel;closeTurnSocket();data[@"assistHint"]=@"";}
    if(speechPackets.count>=8){assistFailed();return;}
    int end=(int)header[0]*250;
    NSMutableData *packet=[frame mutableCopy];
    uint32_t *words=packet.mutableBytes;words[0]=(uint32_t)frame.length-8;words[1]=op;
    [speechPackets addObject:@{@"pcm":packet,@"op":@(op),@"epoch":@(evidenceEpoch),@"turn":@(completedTurn),@"start":@(end-phrase[12]*250),
        @"end":@(end-500),@"anchor":@(phrase[8]),@"a":@(phrase[9]),@"b":@(phrase[10]),
        @"votes":@(phrase[11]),@"margin":@(lastMargin)}];
    flushAssist();
}
static void selectAssist(int mode){
    if(mode==2){
        NSString *model=NSProcessInfo.processInfo.environment[@"VOICELAB_REALTIME_MODEL"]?:@"gpt-realtime-2.1";
        if(![model hasPrefix:@"gpt-realtime"] || model.length>80 || [model rangeOfCharacterFromSet:[[NSCharacterSet characterSetWithCharactersInString:@"abcdefghijklmnopqrstuvwxyz0123456789.-"] invertedSet]].location!=NSNotFound)return;
        NSAlert *ask=[NSAlert new];
        ask.messageText=[@"עזרת הקשר · " stringByAppendingString:model];
        ask.informativeText=@"רק כשיש ספק בין שני דוברים, הטקסט של שני קטעי שיחה יישלח ל־OpenAI. הטקסט עשוי לכלול מידע אישי. השמע והחתימות יישארו במק. ייתכן חיוב API. המפתח נשאר בזיכרון עד כיבוי ההקשר או עצירת ההאזנה. יש לקבל את הסכמת המשתתפים.";
        [ask addButtonWithTitle:@"אישור שליחת טקסט"];[ask addButtonWithTitle:@"ביטול"];
        NSSecureTextField *secret=[[NSSecureTextField alloc]initWithFrame:NSMakeRect(0,0,360,28)];
        secret.placeholderString=@"OpenAI API key";ask.accessoryView=secret;
        if([ask runModal]!=NSAlertFirstButtonReturn)return;
        NSString *key=[secret.stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
        if(!key.length||[key rangeOfCharacterFromSet:NSCharacterSet.whitespaceAndNewlineCharacterSet].location!=NSNotFound){data[@"assistStatus"]=@"נדרש מפתח API";data[@"note"]=data[@"assistStatus"];return;}
        turnModel=model;turnKey=key;
    }else{turnKey=nil;turnModel=nil;}
    phraseMode=mode;data[@"assistMode"]=@(mode);endAssist();
    if(streaming && mode && !state[1] && !testPath)beginAssist();
    if(streaming && state[1] && mode)data[@"assistStatus"]=@"תמלול זמין במיקרופון בלבד";
}
