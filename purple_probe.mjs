// Noninteractive adapter to the exact existing Purple feed interface.
// Public FLEURS excerpts only. Keep all provisional and final text in memory.
import {readFileSync} from 'node:fs'
import {resolve,join,basename} from 'node:path'
import {pathToFileURL} from 'node:url'
const [asr,models,folder]=process.argv.slice(2)
const {build,files}=await import(pathToFileURL(resolve(asr,'core.js')).href)
const net=await build(()=>{},async url=>{
  const name=basename(String(url))
  const f=files.find(([key])=>basename(key)===name)
  if(!f)throw Error('unrecognized component')
  return new Response(readFileSync(join(name.endsWith('.wasm')?asr:models,f[0])))
})
const clips=JSON.parse(readFileSync(join(folder,'test.json')))
const notes=[]
for(const clip of clips){
  const buf=readFileSync(join(folder,clip.path))
  const x=new Float32Array(Uint8Array.from(buf).buffer)
  let seen=null,prior='',revisions=0,prevq=false,elapsed=0
  const feed=(x,final)=>{
    const begin=performance.now()
    const result=net.feed(x,final)
    elapsed+=performance.now()-begin
    if(typeof result!=='string')throw Error('feed type changed')
    return result
  }
  net.reset()
  for(let end=0;end<x.length;end+=4000){
    const stop=Math.min(end+4000,x.length)
    const text=feed(x.subarray(end,stop),false)
    if(text&&seen===null)seen=stop/16
    if(prior&&!text.startsWith(prior))revisions++
    prior=text
    if(text.includes('?'))prevq=true
  }
  const out=feed(new Float32Array(0),true)
  notes.push({length_ms:x.length/16,first_partial_ms:seen,final_has_text:!!out,
    annotated_question:clip.question,partial_question:prevq,final_question:out.includes('?'),
    final_punctuation:/[.,?!;:]/.test(out),revisions,changed_on_flush:out!==prior,
    decode_ms:Math.round(elapsed*10)/10})
}
net.dispose()
const first=notes.map(i=>i.first_partial_ms).filter(i=>i!=null).sort((a,b)=>a-b)
const summary={clips:notes.length,first_partial_median_ms:(first[Math.floor(first.length/2)]+first[Math.floor((first.length-1)/2)])/2}
for(const key of ['final_has_text','annotated_question','partial_question','final_question','final_punctuation','changed_on_flush'])summary[key]=notes.filter(i=>i[key]).length
for(const key of ['length_ms','decode_ms'])summary[key]=Math.round(notes.reduce((t,i)=>t+i[key],0))
console.log(JSON.stringify({summary,notes},null,2))
