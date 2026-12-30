// Transport for the existing Purple WASM runtime. No outbound network,
// filesystem writes, audio logs, model downloads or shell commands.
import {readFileSync} from 'node:fs'
import {basename,join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {build,files} from './asr/core.js'
const dir=fileURLToPath(new URL('./asr/',import.meta.url))
const log=message=>process.stdout.write(JSON.stringify(message)+'\n')
const net=await build(()=>{},async url=>{
  const file=files.find(([name])=>basename(name)===basename(String(url)))
  if(!file)throw Error('invalid asset')
  return new Response(readFileSync(join(dir,file[0])))
})
log({ready:true})
let data=Buffer.alloc(0)
try{
  for await (const input of process.stdin){
    data=Buffer.concat([data,input])
    while(data.length>=8){
      const size=data.readUInt32LE(0),op=data.readUInt32LE(4)
      if(size>64000 || size%4 || op<1 || op>3)throw Error('invalid frame')
      if(data.length<size+8)break
      const pcm=new Float32Array(data.buffer,data.byteOffset+8,size/4)
      if(op===3){net.reset();log({text:''})}
      else log({text:net.feed(pcm,op===2).slice(0,512)})
      data=data.subarray(size+8)
    }
  }
  if(data.length)throw Error('truncated frame')
}finally{net.dispose()}
