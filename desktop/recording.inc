// Audio archive is written before bounded inference queues. Each WAV remains
// readable during capture and after an unexpected exit. All paths are local.
#include <sys/stat.h>
#include <sys/mount.h>
static NSString *archiveRoot,*archiveDir,*lastDir,*pythonPath;
static FILE *recorded,*journal,*flags;
static BOOL recFailed;
static NSMutableDictionary *meta;
static NSMutableDictionary<NSNumber*,NSValue*> *rawFiles;
static NSNumber *chosen;
static BOOL mixerActive;
static NSNumber *sensitivity;
static NSMutableDictionary *mixSettings;
static NSString *resource(NSString *name);
static void stopReplay(void);
static void stopAudio(void);
static void errorMessage(NSString *s,int k);
static void auditQueue(void){
    if(!archiveRoot||!pythonPath)return;
    NSTask *p=[NSTask new];p.executableURL=[NSURL fileURLWithPath:pythonPath];
    p.arguments=@[@"-E",@"-s",@"-B",resource(@"engine/review.py"),archiveRoot];
    p.qualityOfService=NSQualityOfServiceUtility;
    [p launchAndReturnError:nil];
}
static FILE *createFile(NSString *name){
    NSString *path=[archiveDir stringByAppendingPathComponent:name];
    FILE *f=fopen(path.fileSystemRepresentation,"w+");
    if(f)fchmod(fileno(f),0600);
    return f;
}
static BOOL lineJSON(FILE *f,id item){
    if(!f)return NO;
    NSData *d=[NSJSONSerialization dataWithJSONObject:item options:0 error:nil];
    return d&&fwrite(d.bytes,1,d.length,f)==d.length&&fputc(10,f)!=EOF&&fflush(f)==0;
}
static BOOL wavHeader(FILE *f,uint32_t bytes){
    if(!f)return NO;
    uint8_t h[44]={'R','I','F','F',0,0,0,0,'W','A','V','E','f','m','t',' ',16,0,0,0,1,0,1,0,128,62,0,0,0,125,0,0,2,0,16,0,'d','a','t','a',0,0,0,0};
    uint32_t size=bytes+36;memcpy(h+4,&size,4);memcpy(h+40,&bytes,4);
    return !fseek(f,0,SEEK_SET)&&fwrite(h,1,44,f)==44&&!fseek(f,0,SEEK_END);
}
static BOOL roomLeft(void){
    struct statfs fs;
    return archiveRoot && !statfs(archiveRoot.fileSystemRepresentation,&fs) && (uint64_t)fs.f_bavail*fs.f_bsize>100ull*1024*1024;
}
static BOOL writePCM(FILE *f,const float *p,size_t n){
    if(!f||ftell(f)>4000000000L||!roomLeft())return NO;
    int16_t chunk[4096];
    while(n){
        size_t z=MIN(n,4096);
        for(size_t i=0;i<z;i++)chunk[i]=(int16_t)lrintf(fmaxf(-1,fminf(.99996948f,p[i]))*32768.f);
        if(fwrite(chunk,2,z,f)!=z)return NO;
        p+=z;n-=z;
    }
    return wavHeader(f,(uint32_t)(ftell(f)-44));
}
static void diskFailure(void){
    if(recFailed)return;
    recFailed=YES;
    dispatch_async(dispatch_get_main_queue(),^{
        errorMessage(@"ההקלטה נעצרה. בדקו מקום פנוי והרשאת כתיבה לתיקיית ההקלטות.",-5);
    });
}
static void flushMeta(void){
    if(archiveDir && ![[NSJSONSerialization dataWithJSONObject:meta options:NSJSONWritingPrettyPrinted error:nil]writeToFile:[archiveDir stringByAppendingPathComponent:@"session.json"] atomically:YES])diskFailure();
}
static void finishRecord(void){
    if(!archiveDir)return;
    if(recorded){
        meta[@"samples"]=@((ftell(recorded)-44)/2);
        fclose(recorded);recorded=NULL;
    }
    for(NSValue *v in rawFiles.allValues)fclose(v.pointerValue);
    [rawFiles removeAllObjects];
    if(journal){fclose(journal);journal=NULL;}
    if(flags){fclose(flags);flags=NULL;}
    meta[@"status"]=recFailed?@"partial":@"complete";meta[@"dropped"]=@(lost);
    meta[@"end"]=@(NSDate.date.timeIntervalSince1970);
    flushMeta();lastDir=archiveDir;archiveDir=nil;meta=nil;
    data[@"recording"]=@NO;
    auditQueue();
}
static BOOL openRecord(BOOL example){
    finishRecord();recFailed=NO;
    if(!roomLeft()){diskFailure();return NO;}
    NSDateFormatter *df=[NSDateFormatter new];df.locale=[NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];df.dateFormat=@"yyyy-MM-dd_HH-mm-ss";
    NSString *sid=[NSString stringWithFormat:@"%@_%@",[df stringFromDate:NSDate.date],[NSUUID.UUID.UUIDString substringToIndex:8]];
    NSString *dir=[archiveRoot stringByAppendingPathComponent:sid];
    if(![NSFileManager.defaultManager createDirectoryAtPath:dir withIntermediateDirectories:NO attributes:@{NSFilePosixPermissions:@0700} error:nil]){diskFailure();return NO;}
    archiveDir=dir;
    meta=[@{@"format":@2,@"source":example?(mixerActive?@"mixer":@"demo"):@"mic",@"start":@(NSDate.date.timeIntervalSince1970),@"sample_rate":@16000,@"id":sid,@"sensitivity":sensitivity,@"status":@"open",@"pid":@(NSProcessInfo.processInfo.processIdentifier),@"mix":mixerActive?mixSettings:@{},@"consensus":data[@"consensus"]} mutableCopy];
    rawFiles=[NSMutableDictionary new];
    recorded=createFile(@"input.wav");journal=createFile(@"events.jsonl");flags=createFile(@"marks.jsonl");
    if(!journal||!flags||!wavHeader(recorded,0)){diskFailure();finishRecord();return NO;}
    meta[@"conference"]=@(!example && [data[@"conference"]boolValue]);
    if(testPath)meta[@"injected"]=@YES;
    flushMeta();data[@"recording"]=@YES;
    return !recFailed;
}
static void markRecord(NSString *kind,NSString *text){
    if(!flags||!recorded)return;
    if(!lineJSON(flags,@{@"at_ms":@((ftell(recorded)-44)/32),@"kind":kind,@"note":text?:@""}))diskFailure();
}
static void captureEvent(NSMutableDictionary *e){
    if(!journal)return;
    e[@"record_ms"]=@([e[@"seq"]integerValue]*250);
    e[@"mic"]=bySequence[e[@"seq"]]?:chosen?:@0;
    if(!lineJSON(journal,e))diskFailure();
}
static void setupArchive(NSString *db,NSString *py){
    pythonPath=py;
    archiveRoot=[(testPath?:db.stringByDeletingLastPathComponent) stringByAppendingPathComponent:@"Recordings"];
    [NSFileManager.defaultManager createDirectoryAtPath:archiveRoot withIntermediateDirectories:YES attributes:@{NSFilePosixPermissions:@0700} error:nil];
    sensitivity=[NSUserDefaults.standardUserDefaults objectForKey:@"sensitivity"]?:@50;
    data[@"sensitivity"]=sensitivity;
    auditQueue();
}
