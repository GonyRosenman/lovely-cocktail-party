// Command-line harness for the actual AppKit pipe boundary. No NSApplication,
// microphone, gallery, recording directory, network requests or cloud credentials.
#import <AppKit/AppKit.h>
#include <assert.h>
static NSMutableDictionary *data;
static int32_t state[16];
static BOOL closing,streaming;
static NSString *testPath,*fixtureRoot;
static double now(void){return NSProcessInfo.processInfo.systemUptime;}
static void event(int code){}
#include "optional.inc"
static void waitFor(BOOL (^ready)(void),double max) {
    double deadline=now()+max;
    while(!ready() && now()<deadline)
        [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.01]];
    assert(ready());
}
static int frames=0;
static void pass(const void *samples,BOOL talk) {
    uint32_t h[2]={++frames,0};
    NSMutableData *packet=[NSMutableData dataWithBytes:h length:8];
    [packet appendBytes:samples length:16000];
    speechFrame=packet;
    observeAssist(@{@"active":@(talk?1:0)},talk?@[@{@"identity":@"speaker",@"nearest":@[]}]:@[]);
    waitFor(^BOOL{ return speechPackets.count==0; },2);
    assert(speechChild!=nil);
}
int main(int argc,const char *argv[]){@autoreleasepool{
    assert(argc==3);fixtureRoot=[NSString stringWithUTF8String:argv[1]];
    data=[NSMutableDictionary new];streaming=YES;
    selectAssist(0);assert(!speechChild && !turnSocket);
    selectAssist(1);
    waitFor(^BOOL{ return phraseReady; },5);
    NSData *clip=[NSData dataWithContentsOfFile:[NSString stringWithUTF8String:argv[2]]];
    assert(clip.length>=64000 && clip.length<470000);
    for(NSUInteger i=0;i+16000<=clip.length;i+=16000)pass((const char*)clip.bytes+i,YES);
    float zeros[4000]={0};pass(zeros,NO);pass(zeros,NO);
    assert([data[@"assistText"] length]>0 && !turnSocket && !anchorText);
    NSTask *child=speechChild;
    selectAssist(0);
    waitFor(^BOOL{return !child.running;},2);
    assert(!speechChild && !turnSocket && !data[@"assistText"] && !data[@"assistHint"]);
    selectAssist(1);child=speechChild;selectAssist(0);
    waitFor(^BOOL{return !child.running;},2);
    assert(!speechChild && !phraseReady);
    printf("accepted %d packets, local final, off cleanup and startup cancellation passed\n",frames);
    return 0;
}}
