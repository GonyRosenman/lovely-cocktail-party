// Replay positions are in the archive's PCM clock. Never assign the next
// inference to a frame before it was available, or bridge a dropped interval.
extern int32_t vl_cue(int32_t,int32_t,int32_t,int32_t);
static NSArray *cues;
static NSString *reviewDir;
static NSArray *railBins;
static int railWidth;
static NSPoint restoreScroll;
static NSInteger markedAt=-1;
#include "envelope.inc"
static NSUInteger boundary(NSArray *a,NSString *key,double ms){
    NSUInteger lo=0,hi=a.count;
    while(lo<hi){
        NSUInteger m=(lo+hi)/2;
        if([a[m][key] doubleValue]<=ms)lo=m+1;else hi=m;
    }
    return lo;
}
static void indexCues(void){
    NSMutableDictionary *m=[NSMutableDictionary new];
    int prior=0;NSString *last=nil;double prev=-1000;
    for(NSDictionary *row in playRows){
        NSNumber *ms=row[@"record_ms"];
        if(ms.doubleValue-prev>375){prior=0;last=nil;}
        NSMutableArray *ids=[NSMutableArray new];BOOL warn=NO;
        for(NSDictionary *l in row[@"lanes"]){
            if([l[@"check_turn"]boolValue])warn=YES;
            if(![l[@"display"] boolValue])continue;
            id k=[l[@"track"]isKindOfClass:NSString.class]?l[@"track"]:l[@"identity"];
            if([k isKindOfClass:NSString.class] && [k length])[ids addObject:k];
        }
        NSString *key=ids.count==1?ids.firstObject:nil;
        int state=vl_cue([row[@"active"]intValue],warn,last&&key&&![last isEqual:key],prior);
        if(state/4)m[ms]=@(state/4);
        prior=state%4;last=key;prev=ms.doubleValue;
    }
    NSString *json=[NSString stringWithContentsOfFile:[reviewDir stringByAppendingPathComponent:@"marks.jsonl"] encoding:NSUTF8StringEncoding error:nil];
    [json enumerateLinesUsingBlock:^(NSString *line,BOOL *stop){
        NSDictionary *d=[NSJSONSerialization JSONObjectWithData:[line dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
        if(![d isKindOfClass:NSDictionary.class]||![d[@"kind"]isEqual:@"review"])return;
        NSNumber *k=d[@"at_ms"];
        if([k isKindOfClass:NSNumber.class]&&k.doubleValue>=0&&k.doubleValue<=[data[@"duration"]doubleValue]+1)m[k]=@([m[k]intValue]|8);
    }];
    NSMutableArray *out=[NSMutableArray new];
    for(NSNumber *k in [m.allKeys sortedArrayUsingSelector:@selector(compare:)])[out addObject:@{@"ms":k,@"mask":m[k]}];
    cues=out;data[@"moments"]=@(out.count);railBins=nil;
}
static void positionReplay(double t, BOOL playing){
    NSUInteger start=boundary(playRows,@"record_ms",t+.04);
    NSDictionary *row=start?playRows[start-1]:@{};
    if(t-[row[@"record_ms"]doubleValue]>375)row=@{};
    data[@"d"]=row;data[@"e"]=row;data[@"position"]=@(t);data[@"playing"]=@(playing);
    data[@"log"]=[[[playRows subarrayWithRange:NSMakeRange(start-MIN(start,120),MIN(start,120))] reverseObjectEnumerator]allObjects];
    NSInteger n=cues.count,k=boundary(cues,@"ms",t+.04);
    NSInteger first=MAX(0,MIN(k-2,n-3));
    NSMutableArray *strip=[NSMutableArray new];
    for(NSInteger i=first;i<MIN(first+3,n);i++){
        NSMutableDictionary *v=[cues[i]mutableCopy];v[@"selected"]=@(i==k-1);[strip addObject:v];
    }
    data[@"strip"]=strip;data[@"cursor"]=@(k);
    data[@"hasPrev"]=@(k>1||(k>0&&[cues[k-1][@"ms"]doubleValue]<t-.1));
    data[@"hasNext"]=@(k<n);
    data[@"marked"]=@(markedAt>=0&&fabs(markedAt-t)<250);
}
static int traceColor(int bits){
    return bits&8?0x65e6db:bits&2?0xffbd79:bits&1?0x61ddff:0xa79aff;
}
void vl_rail(int x,int y,int w,int h){
    NSRect r=NSMakeRect(x,y,w,h);railRect=r;
    double total=fmax(1,[data[@"duration"]doubleValue]);
    if(!railBins||railWidth!=w){
        NSMutableArray *out=[NSMutableArray new];
        int bars=MAX(1,w/4),idx=-1;double peak=0;int bits=0;
        for(NSDictionary *row in playRows){
            int j=MIN(bars-1,MAX(0,(int)(bars*[row[@"record_ms"]doubleValue]/total)));
            if(j!=idx){
                if(idx>=0)[out addObject:@[@(idx),@(peak),@(bits)]];
                peak=bits=0;idx=j;
            }
            if(row[@"rms_db"])peak=fmax(peak,fmin(1,fmax(0,([row[@"rms_db"]doubleValue]+65)/60.)));
            if([row[@"active"]intValue]>=2)bits|=1;
            for(NSDictionary *l in row[@"lanes"])if([l[@"check_turn"]boolValue])bits|=2;
        }
        if(idx>=0)[out addObject:@[@(idx),@(peak),@(bits)]];
        if(meter.length){
            const float *signal=meter.bytes;size_t n=meter.length/sizeof(float);
            [out removeAllObjects];
            for(int i=0;i<bars;i++){
                double v=0;
                size_t lo=i*n/bars,hi=MAX(lo+1,(i+1)*n/bars);
                for(size_t j=lo;j<hi;j++)v=fmax(v,signal[j]);
                // Tint only intervals with a corresponding analysis decision.
                double ms=(i+.5)*total/bars;
                NSInteger idx=boundary(playRows,@"record_ms",ms);
                NSDictionary *row=idx<playRows.count?playRows[idx]:nil;
                int kind=0;
                if(row&&[row[@"record_ms"]doubleValue]-ms<=250){
                    if([row[@"active"]intValue]>=2)kind|=1;
                    for(NSDictionary *l in row[@"lanes"])if([l[@"check_turn"]boolValue])kind|=2;
                }
                [out addObject:@[@(i),@(v),@(kind)]];
            }
        }
        railBins=out;railWidth=w;
    }
    double fraction=fmin(1,fmax(0,[data[@"position"]doubleValue]/total));
    [draws addObject:^{
        box(r,12,0x0f1020,0x303145);
        if(loopB>loopA){
            [[color(0x9d91ff) colorWithAlphaComponent:.22] setFill];
            NSRectFillUsingOperation(NSMakeRect(x+w*loopA/total,y+3,w*(loopB-loopA)/total,h-6),NSCompositingOperationSourceOver);
        }
        int bars=MAX(1,w/4);
        CGFloat px=x+fraction*w,center=NSMidY(r);
        box(NSMakeRect(x+2,center,w-4,1),0,0x333450,0);
        for(NSArray *b in railBins){
            CGFloat bx=x+([b[0]intValue]+.5)*w/bars,hh=fmax(3,(h-19)*[b[1]doubleValue]);
            NSColor *ink=color(traceColor([b[2]intValue]));
            [[ink colorWithAlphaComponent:bx<px?1:.56]setFill];
            NSRectFillUsingOperation(NSMakeRect(bx-1.5,center-hh/2,3,hh),NSCompositingOperationSourceOver);
        }
        int prev=-100;
        for(NSDictionary *d in cues){
            int cx=x+round(w*[d[@"ms"]doubleValue]/total),mask=[d[@"mask"]intValue];
            if(cx-prev<4 && !(mask&8))continue;
            box(NSMakeRect(cx-2,y+4,5,5),2,traceColor(mask),0);prev=cx;
        }
        box(NSMakeRect(px-1,y,2,h),1,0xffffff,0);
        box(NSMakeRect(px-5,y-1,10,8),3,0xffffff,0);
    }];
}
static void renderReplay(void){
    if(!replay)return;
    double t=replay.currentTime*1000;
    positionReplay(t,replay.playing);event(-1);
}
static void jump(double ms,BOOL stop){
    if(!replay)return;
    if(stop)[replay pause];
    replay.currentTime=fmin(replay.duration,fmax(0,ms*.001));
    renderReplay();
}

static BOOL seekAtPoint(NSPoint point,CGFloat width){
    if(!replay||NSIsEmptyRect(railRect))return NO;
    if(!scrubbing&&!NSPointInRect(point,NSInsetRect(railRect,-3,-4)))return NO;
    scrubbing=YES;setLoop(-1);
    double f=(point.x-NSMinX(railRect))/railRect.size.width;
    jump(f*replay.duration*1000,NO);return YES;
}
static void reviewAction(int code){
    if(!replay)return;
    double t=replay.currentTime*1000;
    if(code==47){
        if(loopB>loopA){setLoop(-1);[replay pause];renderReplay();}
        else{setLoop(t);jump(loopA,YES);[replay play];renderReplay();}
        return;
    }
    setLoop(-1);
    if(code>=41&&code<=43){
        NSArray *strip=data[@"strip"];
        if(code-41<strip.count)jump([strip[code-41][@"ms"]doubleValue],YES);
    }else if(code==44||code==45){
        NSInteger k=code==44?(NSInteger)boundary(cues,@"ms",t-.1)-1:(NSInteger)boundary(cues,@"ms",t+.04);
        if(k>=0&&k<cues.count)jump([cues[k][@"ms"]doubleValue],YES);
    }else if(code==46){
        [replay pause];
        if(markedAt>=0&&fabs(t-markedAt)<250){renderReplay();return;}
        NSString *path=[reviewDir stringByAppendingPathComponent:@"marks.jsonl"];
        FILE *f=fopen(path.fileSystemRepresentation,"a");
        BOOL ok=f&&lineJSON(f,@{@"at_ms":@(llround(t)),@"kind":@"review",@"note":@"playback"});
        if(f)fclose(f);
        if(ok){markedAt=llround(t);indexCues();auditQueue();}
        data[@"reviewNote"]=ok?@"":@"הסימון לא נשמר · בדקו את ההרשאות והמקום הפנוי";
        renderReplay();
    }
}
