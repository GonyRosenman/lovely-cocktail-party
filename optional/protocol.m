// Headless Foundation adapter checks. Never opens a microphone or a connection.
#import <Foundation/Foundation.h>
#include <assert.h>
static double now(void){return NSProcessInfo.processInfo.systemUptime;}
#include "realtime.inc"
int main(void){@autoreleasepool{
  NSDictionary *request=turnRequest(@"איפה זה?",@"בבית");
  NSDictionary *r=request[@"response"];
  assert([r[@"conversation"] isEqual:@"none"]);
  assert([r[@"output_modalities"] isEqual:@[@"text"]]);
  assert([r[@"input"] count]==1);
  NSDictionary *c=r[@"input"][0][@"content"][0];
  assert([c[@"type"] isEqual:@"input_text"]);
  NSArray *pair=[NSJSONSerialization JSONObjectWithData:[c[@"text"] dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
  assert(pair.count==2 && [pair[0] isEqual:@"איפה זה?"] && [pair[1] isEqual:@"בבית"]);
  assert(turnResponse(@{@"type":@"session.created"})==2);
  assert(turnResponse(@{@"type":@"error"})==-1);
  assert(turnResponse(@{@"type":@"response.done"})==-1);
  for(NSString *s in @[@"R",@"N",@"unknown",@"R."]){
    NSDictionary *message=@{@"type":@"message",@"content":@[@{@"type":@"output_text",@"text":s}]};
    NSDictionary *done=@{@"type":@"response.done",@"response":@{@"status":@"completed",@"output":@[message]}};
    int want=[s isEqual:@"R"]?1:[s isEqual:@"N"]?0:-1;
    assert(turnResponse(done)==want);
  }
  NSUInteger old=turnTicket;closeTurnSocket();
  assert(turnTicket!=old);
  puts("text-only protocol, malformed, cancellation and response checks passed");
  return 0;
}}
