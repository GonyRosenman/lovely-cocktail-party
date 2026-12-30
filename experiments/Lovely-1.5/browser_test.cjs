// Optional end-to-end test for macOS with Chrome and Playwright installed.
// Only the bundled LibriSpeech demonstration enters the virtual microphone.
// Run a disposable server on a port chosen by the OS with a separate database.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const {spawn,execFileSync}=require('node:child_process')
const fs=require('node:fs'),os=require('node:os'),path=require('node:path')
const {once}=require('node:events')
const net=require('node:net')
const python=process.env.PYTHON||'python3'
async function main(){
 const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'voicebrowser-'))
 let browser,server
 try{
  const mic=path.join(tmp,'input.wav')
  execFileSync(python,['-c',`from engines import read,sf,ROOT
import numpy as np,sys
sf.write(sys.argv[1],np.repeat(read(ROOT/'demo/session.flac'),3),48000,subtype='PCM_16')`,mic],{cwd:__dirname})
  const probe=net.createServer().listen(0,'127.0.0.1')
  await once(probe,'listening')
  const port=probe.address().port
  await new Promise(r=>probe.close(r))
  server=spawn(python,['-u','live.py','--port',String(port),'--db',path.join(tmp,'test.sqlite')],{cwd:__dirname,stdio:['ignore','pipe','inherit']})
  const ready=await Promise.race([once(server.stdout,'data'),once(server,'exit').then(()=>{throw new Error('server exited')})])
  assert.match(ready[0].toString(),/VoiceLab/)
  browser=await chromium.launch({channel:'chrome',headless:true,args:['--mute-audio','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--use-file-for-fake-audio-capture='+mic]})
  const p=await browser.newPage({viewport:{width:1280,height:940}})
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  const click=id=>p.click('#'+id,{timeout:5500})
  const wait=fn=>p.waitForFunction(fn,null,{timeout:20000})
  await p.goto('http://127.0.0.1:'+port+'/')
  await click('example'); await click('inspect')
  await wait(()=>[...document.querySelectorAll('#now .voiceTitle b')].map(b=>b.textContent).sort().join('|')==='קול A|קול B')
  console.log('Simultaneous matches',await p.innerText('#now'))
  await click('hold')
  const download=p.waitForEvent('download',{timeout:5000})
  await click('download')
  const log=path.join(tmp,'events.json')
  await (await download).saveAs(log)
  assert.ok(JSON.parse(fs.readFileSync(log)).events.some(e=>e.active===2 && e.lanes.every(l=>l.identity)))
  await wait(()=>document.querySelector('#source').textContent==='ההאזנה הסתיימה')
  await click('simple')
  await p.locator('[data-act="save"]').first().click(); await click('confirm')
  await wait(()=>document.querySelector('#profileN').textContent==='3')
  await click('leave')
  await wait(()=>document.querySelector('#profileN').textContent==='0')
  await click('listen')
  await wait(()=>document.querySelector('#trackN').textContent==='3')
  await click('stop')
  await p.locator('[data-act="preview"]').first().click()
  await p.locator('[data-act="save"]').first().click();await click('confirm')
  await wait(()=>document.querySelector('#profiles').innerText.includes('דובר 01'))
  await p.locator('[data-act="rename"]').first().click()
  await p.fill('#name','בדיקה');await click('confirm')
  await wait(()=>document.querySelector('#profiles').innerText.includes('בדיקה'))
  await p.reload()
  await wait(()=>document.querySelector('#profiles').innerText.includes('בדיקה'))
  await click('listen')
  await wait(()=>document.querySelector('#now .voiceTitle b')?.textContent==='בדיקה')
  console.log('Recognized after reload',await p.innerText('#now'))
  await click('stop')
  await p.locator('[data-act="delete"]').first().click(); await click('confirm')
  await wait(()=>document.querySelector('#profileN').textContent==='0')
  await p.setViewportSize({width:380,height:820})
  assert.equal(await p.evaluate(()=>document.body.scrollWidth-innerWidth),0)
  assert.deepEqual(errors,[])
  console.log('VoiceLab browser test passed')
 }finally{
  if(browser)await browser.close()
  if(server && server.exitCode===null){server.kill('SIGTERM');await once(server,'exit')}
  fs.rmSync(tmp,{recursive:true,force:true})
 }
}
main().catch(e=>{console.error(e);process.exitCode=1})
