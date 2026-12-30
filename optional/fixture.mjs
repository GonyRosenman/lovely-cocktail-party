// Headless OS/ASR integration test for the exact worker shipped by the overlay.
// Only the public Hebrew FLEURS test set is accepted. Text stays in RAM.
import {readFileSync} from 'node:fs'
import {spawn} from 'node:child_process'
import {createInterface} from 'node:readline'
import {once} from 'node:events'
import assert from 'node:assert/strict'
import {join,resolve} from 'node:path'
const dir=resolve(process.argv[2])
const root=resolve('../../work/fresh/hebrew')
const list=JSON.parse(readFileSync(join(root,'test.json')))
const child=()=>spawn('/opt/homebrew/bin/node',['--permission','--allow-fs-read='+dir,'--v8-pool-size=1','--max-old-space-size=80',join(dir,'purple.mjs')],{
   env:{UV_THREADPOOL_SIZE:'1',OMP_NUM_THREADS:'1',NODE_DISABLE_COMPILE_CACHE:'1'},stdio:['pipe','pipe','ignore']})
const start=performance.now()
const p=child()
const iter=createInterface({input:p.stdout})[Symbol.asyncIterator]()
const get=async()=>JSON.parse((await iter.next()).value)
const ready=await get()
assert.equal(ready.ready,true)
const startup=performance.now()-start
const samples=[]
let finals=0,total=0,questions=0
const command=async(op,pcm=Buffer.alloc(0))=>{
  const frame=Buffer.alloc(8)
  frame.writeUInt32LE(pcm.length,0);frame.writeUInt32LE(op,4)
  const t=performance.now()
  p.stdin.write(Buffer.concat([frame,pcm]))
  const {text}=await get()
  if(op<3)samples.push(performance.now()-t)
  assert.equal(typeof text,'string')
  return text
}
for(const item of list){
  assert.match(item.path,/^\d+\.f32$/)
  const pcm=readFileSync(join(root,item.path))
  total+=pcm.length/64000
  let final=''
  for(let pos=0;pos<pcm.length;pos+=16000){
    const part=pcm.subarray(pos,pos+16000)
    final=await command(pos+part.length===pcm.length?2:1,part)
  }
  finals+=Number(!!final)
  questions+=Number(item.question && final.includes('?'))
  assert.equal(await command(3),'')
}
const exited=once(p,'exit')
p.stdin.end()
assert.equal((await exited)[0],0)
assert.equal(finals,list.length)
const failure=child()
const stopped=once(failure,'exit')
failure.stdin.on('error',()=>{})
failure.stdin.end(Buffer.from([0,0,1,0,1,0,0,0]))
assert.notEqual((await stopped)[0],0)
const cancel=child(), cancelled=once(cancel,'exit')
cancel.kill('SIGTERM')
assert.equal((await cancelled)[1],'SIGTERM')
const ordered=samples.toSorted((a,b)=>a-b)
const fmt=x=>Math.round(x*100)/100
console.log(JSON.stringify({clips:list.length,finals,questions,seconds:fmt(total),packets:samples.length,decode_s:fmt(samples.reduce((a,b)=>a+b,0)/1000),startup_ms:fmt(startup),p50_ms:fmt(ordered[Math.floor(ordered.length*.50)]),p95_ms:fmt(ordered[Math.floor(ordered.length*.95)]),max_ms:fmt(ordered.at(-1)),over250:samples.filter(x=>x>250).length,malformed:'rejected',cancelled:true}))
