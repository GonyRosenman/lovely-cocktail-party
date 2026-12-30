'use strict'
const $=id=>document.getElementById(id)
const glyphs={
 wave:'M3 10v4M7 6v12M12 2v20M17 7v10M21 10v4',
 scope:'M2 13h5l3-9 4 16 3-10 2 3h3',
 tune:'M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z',
 mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 11v1a7 7 0 0 0 14 0v-1M12 19v3',
 off:'M9 5a3 3 0 0 1 6 0v6M9 9v3a3 3 0 0 0 5 2M5 11v1a7 7 0 0 0 11 6m3-5v-2M12 19v3M3 3l18 18',
 group:'M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M2 20a7 6 0 0 1 14 0M17 4a4 4 0 0 1 0 8M18 15q4 1 4 5',
 play:'M6 4q0-1 1 0l13 8-13 8q-1 1-1 0z',stop:'M5 5h14v14H5z',
 library:'M4 5v15M9 4v16M14 5l5 15M3 4h2m3-1h2m3 2 2-1',
 shield:'M12 2l8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5zM8 11l3 3 5-5',
 search:'M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0M16 16l5 5',
 restart:'M3 11a9 9 0 1 1 2 7M3 4v7h7',download:'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
 close:'M5 5l14 14M5 19 19 5',edit:'M4 16 16 4a2 2 0 0 1 4 4L8 20l-5 1zM14 6l4 4',
 delete:'M3 6h18M9 6V3h6v3M6 7l1 14h10l1-14M10 10v7M14 10v7',plus:'M12 4v16M4 12h16',
 user:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21a8 6 0 0 1 16 0',
 headphones:'M3 15v-3a9 9 0 0 1 18 0v3M3 14h4v7H5l-2-2zM21 14h-4v7h2l2-2z'
}
function svg(k){return '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="'+glyphs[k]+'"/></svg>'}
function icon(k){return '<i>'+svg(k)+'</i>'}
document.querySelectorAll('[data-icon]').forEach(e=>e.innerHTML=svg(e.dataset.icon))
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const palette=['#c4fa72','#9cbfff','#f7bb84','#c6a4ff','#72ebd2']
const color=i=>palette[(Number(i)||0)%palette.length]
const human=(n,d=1)=>Number(n).toFixed(d)
const timer=ms=>[Math.floor(ms/60000),Math.floor(ms/1000)%60].map(n=>String(n).padStart(2,'0')).join(':')
const routes={overlap:'הפרדה',single:'דובר יחיד',turn:'החלפת דובר',pending:'איסוף שמע',quiet:'שקט'}
const reasons={accepted:'אושר',consistent:'הסכמה רציפה',ambiguous:'פער קטן',disagreement:'מחלוקת בין המודלים',short:'שמע קצר',empty_gallery:'מאגר ריק',duplicate:'זיהוי כפול',weak_tail:'דעיכת דיבור',below_threshold:'מתחת לסף'}
let socket,connected=false,phase='idle',mode='mic',state={tracks:[],profiles:[]},events=[],current=null,frozen=null
let seq=0,waiting=new Map(),backlog=[],lost=0,advanced=false,consensus=true,device='',preview=null,toastTimeout,modalAction=null
let ctx,stream,tap,source,analyser,fft,clip,activeToken=0,lastResponse=0,closeNeeded=false,previewKey=null
const dialog=$('dialog')
const running=()=>phase==='on'
const eventName=t=>t?.label||('קול '+t.number)
function message(s){$('toast').textContent=s;$('toast').hidden=false;clearTimeout(toastTimeout);toastTimeout=setTimeout(()=>$('toast').hidden=true,3800)}
function notice(txt=''){$('notice').textContent=txt;$('notice').hidden=!txt}
function send(obj){if(socket?.readyState===1)socket.send(JSON.stringify(obj))}
function connect(){
 socket=new WebSocket('ws://'+location.host+'/events')
 socket.onmessage=ev=>receive(JSON.parse(ev.data))
 socket.onclose=()=>{
  connected=false;activeToken++;shutdown();phase='idle';current=null;state={tracks:[],profiles:[]}
  if(dialog.open)dialog.close()
  $('status').textContent='מנותק';$('status').classList.remove('ok')
  notice('החיבור המקומי נותק. מנסה להתחבר מחדש…');renderAll()
  if(!closeNeeded)setTimeout(connect,1800)
 }
}
function receive(m){
 if(m.type==='error'){
  if(dialog.open){$('formError').textContent=m.message;$('confirm').disabled=false}
  else {notice(m.message);if(phase==='opening'||phase==='on')finish()}
  return
 }
 if(m.type==='preview'){
  if(previewKey!==m.key || running())return
  preview?.pause();preview=new Audio('data:audio/wav;base64,'+m.audio)
  preview.play().catch(()=>message('לא ניתן לנגן את הדגימה'));return
 }
 if(m.type==='ignored')return
 if(m.type==='ready'){
  connected=true;$('status').textContent='מנוע מקומי';$('status').classList.add('ok');notice()
 }
 if(m.profiles==null)m.profiles=state.profiles
 state=m;mode=m.source
 if(m.type==='started'){
  if(phase!=='opening'){send({op:'stop'});return}
  phase='on';current=null;events=[];frozen=null;seq=lost=0;backlog=[];waiting.clear();lastResponse=performance.now()
  $('hold').textContent='הקפאת נתונים'
  renderAll();startAudio().catch(failed);return
 }
 if(m.type==='event'){
  const e=m.event,start=waiting.get(e.seq);waiting.delete(e.seq)
  e.roundtrip_ms=Math.round(performance.now()-(start||performance.now()))
  e.consensus=!!state.consensus&&e.profiles>=8&&e.profiles<=100;e.dropped=lost;e.input_rate=ctx?.sampleRate||16000
  lastResponse=performance.now();current=e;events.push(e);if(events.length>1200)events.shift()
  if(running())flush()
  renderStage();renderPeople()
  if(advanced&&!frozen)renderStats()
  return
 }
 if(m.type==='stopped'){phase='stopped';current=null}
 if(m.type==='cleared'||m.type==='ready'){phase='idle';current=null;events=[];frozen=null;$('hold').textContent='הקפאת נתונים'}
 if(m.type==='changed'){
  preview?.pause();preview=null;previewKey=null
  if(dialog.open)dialog.close()
  current=null
 }
 if(m.message)message(m.message)
 renderAll()
}
function fmtError(err){
 if(err.name==='NotAllowedError')return 'אין גישה למיקרופון. אפשרו גישה בהגדרות האתר ובפרטיות של macOS, ואז נסו שוב.'
 if(err.name==='NotFoundError'||err.name==='OverconstrainedError')return 'המיקרופון לא נמצא. בחרו התקן אחר בהגדרות השמע.'
 if(err.name==='NotReadableError')return 'המיקרופון תפוס או לא זמין. בדקו את התקן הקלט.'
 return 'לא ניתן להתחיל בהאזנה. פתחו את הקישור בדפדפן עדכני ונסו שוב. '+err.message
}
function failed(error){notice(fmtError(error));finish()}
async function begin(src){
 if(!connected||!['idle','stopped'].includes(phase))return
 const id=++activeToken
 preview?.pause();preview=null;previewKey=null;notice();phase='opening';renderControls()
 try{
  try{ctx=new AudioContext({sampleRate:16000,latencyHint:'interactive'})}catch{ctx=new AudioContext()}
  await ctx.resume()
  if(id!==activeToken)return
  if(src==='mic'){
   if(!navigator.mediaDevices?.getUserMedia||!ctx.audioWorklet)throw new Error('AudioWorklet')
   const constraints={channelCount:1,echoCancellation:false,noiseSuppression:false,autoGainControl:false}
   if(device)constraints.deviceId={exact:device}
   const userStream=await navigator.mediaDevices.getUserMedia({audio:constraints,video:false})
   if(id!==activeToken){userStream.getTracks().forEach(t=>t.stop());return}
   stream=userStream
   await ctx.audioWorklet.addModule('/capture.js')
  }else{
   const bytes=await (await fetch('/sample.wav')).arrayBuffer()
   if(id!==activeToken)return
   const decodeCtx=new OfflineAudioContext(1,192000,16000)
   clip=await decodeCtx.decodeAudioData(bytes)
  }
  if(id!==activeToken)return
  send({op:'begin',source:src,consensus})
 }catch(error){if(id===activeToken)failed(error)}
}
async function startAudio(){
 const id=activeToken
 analyser=ctx.createAnalyser();analyser.fftSize=512;analyser.smoothingTimeConstant=.64
 fft=new Uint8Array(analyser.frequencyBinCount)
 if(mode==='mic'){
  source=ctx.createMediaStreamSource(stream)
  stream.getAudioTracks()[0].onended=()=>{if(id===activeToken){notice('המיקרופון נותק');finish()}}
  tap=new AudioWorkletNode(ctx,'voice-tap',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[1]})
  tap.port.onmessage=ev=>{if(id===activeToken)queueBlock(ev.data)}
  tap.onprocessorerror=()=>{if(id===activeToken)failed(new Error('AudioWorklet'))}
  source.connect(analyser);source.connect(tap);tap.connect(ctx.destination)
 }else{
  source=ctx.createBufferSource();source.buffer=clip;source.connect(analyser);analyser.connect(ctx.destination)
  const x=clip.getChannelData(0),origin=ctx.currentTime
  source.start()
  let j=0
  function pump(){
    if(id!==activeToken)return
    const target=Math.floor((ctx.currentTime-origin)*4)
    while(j<target&&j*4000<x.length){queueBlock(x.slice(j*4000,(j+1)*4000));j++}
    if(j*4000>=x.length && !waiting.size && !backlog.length){finish();return}
    setTimeout(pump,15)
  }
  pump()
 }
}
function queueBlock(block){
 if(!running()||block.length!==4000)return
 backlog.push({block,t:performance.now(),seq:++seq})
 if(backlog.length>4){backlog.shift();backlog[0].gap=true;lost++}
 flush()
}
function flush(){
 if(!backlog.length||waiting.size||!running()||socket.readyState!==1)return
 const batch=backlog.splice(0),end=batch.at(-1)
 const packet=new ArrayBuffer(8+batch.length*16000),h=new DataView(packet)
 h.setUint32(0,end.seq,true);h.setUint32(4,batch[0].gap?1:0,true)
 const x=new Float32Array(packet,8)
 batch.forEach((b,i)=>x.set(b.block,4000*i))
 waiting.set(end.seq,end.t);socket.send(packet)
}
function shutdown(){
 preview?.pause();preview=null;previewKey=null
 stream?.getTracks().forEach(t=>{t.onended=null;t.stop()})
 if(tap){tap.port.onmessage=null;tap.disconnect()}
 if(source){source.disconnect();if(source.stop)try{source.stop()}catch{}}
 if(ctx&&ctx.state!=='closed')ctx.close().catch(()=>{})
 ctx=stream=source=tap=analyser=fft=clip=null;backlog=[];waiting.clear()
}
function finish(){
 activeToken++;shutdown()
 if(phase==='opening'&&!state.running){
  phase=events.length?'stopped':'idle';renderAll();return
 }
 phase='stopping';send({op:'stop'});renderControls()
}
function clearSession(){activeToken++;shutdown();send({op:'clear'})}
function controls(){
 $('listen').onclick=()=>begin('mic');$('example').onclick=()=>begin('demo')
 $('stop').onclick=finish;$('clear').onclick=clearSession;$('leave').onclick=clearSession
 $('simple').onclick=()=>view(false);$('inspect').onclick=()=>view(true)
 $('filter').oninput=()=>renderPeople(true)
 $('manage').onclick=()=>{const f=$('filter');f.hidden=!f.hidden;f.value='';renderPeople(true);if(!f.hidden)f.focus()}
 $('settings').onclick=settings
 $('hold').onclick=()=>{frozen=frozen?null:events.at(-1);renderStats()}
 $('download').onclick=()=>{
  const out=new Blob([JSON.stringify({source:mode,events},null,2)],{type:'application/json'})
  const a=document.createElement('a');a.href=URL.createObjectURL(out);a.download='Lovely Cocktail Party-'+Date.now()+'.json';a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),5000)
 }
 $('close').onclick=$('cancel').onclick=()=>dialog.close()
 $('form').onsubmit=ev=>{ev.preventDefault();if(!modalAction)return;modalAction()}
 window.addEventListener('pagehide',()=>{closeNeeded=true;activeToken++;shutdown();socket.close()})
 window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()})
}
function view(inspect){
 advanced=inspect;document.body.classList.toggle('advanced',inspect)
 $('observability').hidden=!inspect
 $('simple').setAttribute('aria-pressed',!inspect)
 $('inspect').setAttribute('aria-pressed',inspect)
 lastDraw=-1
 if(inspect)renderStats()
}
function renderControls(){
 const busy=!['idle','stopped'].includes(phase)
 $('listen').disabled=$('example').disabled=!connected
 $('listen').hidden=$('example').hidden=busy
 $('stop').hidden=!busy;$('stop').disabled=phase==='stopping'
 $('settings').disabled=busy
 $('clear').hidden=phase!=='stopped'
 $('demoNote').hidden=mode!=='demo'
 $('source').textContent=phase==='opening'?'מתחבר למקור השמע':phase==='stopping'?'מסיים…':running()?(mode==='mic'?'המיקרופון פעיל':'דוגמה בזמן אמת'):phase==='stopped'?'ההאזנה הסתיימה':'המיקרופון כבוי'
 $('signal').querySelector('i').innerHTML=svg(running()?(mode==='mic'?'mic':'play'):'off')
 $('deck').classList.toggle('live',running())
 $('caption').innerHTML=icon('shield')+(mode==='demo'?'דוגמה מקומית מתוך LibriSpeech. המיקרופון כבוי.':running()?'הדגימות זמניות. שמרו חתימה רק בהסכמת הדובר.':phase==='stopped'?'אפשר להקשיב לדגימות לפני שמירה. שיחה חדשה תפנה את הדגימות הזמניות.':'העיבוד במחשב הזה בלבד. שמירת קול דורשת אישור שלך.')
}
function renderStage(){
 const e=current,on=running()
 $('elapsed').textContent=timer((e||events.at(-1))?.audio_ms||0)
 const n=on?(e?.active||0):0
 $('count').textContent=n===1?'קול אחד':n===2?'2 קולות יחד':'0 פעילים'
 const voices=on&&n?e.lanes.filter(l=>l.display):[]
 $('welcome').hidden=!!voices.length;$('now').hidden=!voices.length
 if(!voices.length){
  const text=on?(n?['מזהה קולות…','אוסף דיבור להשוואה']:[e?'מקשיב…':'מתחילים…',e?.route==='turn'?'זוהתה החלפת דובר':'דברו כמה שניות בקול רגיל']):phase==='stopped'?['השיחה הסתיימה',state.tracks.length?'אפשר לשמוע ולשמור את הקולות שזוהו בשיחה למטה.':'לא נאספה דגימה ברורה. נסו לדבר ברצף במשך כמה שניות.']:['מי מדבר עכשיו?','הפעילו את המיקרופון כדי לזהות קולות, גם כששניים מדברים יחד.']
  $('greeting').textContent=text[0];$('hint').textContent=text[1];$('now').innerHTML=''
  return
 }
 const tracks=l=>state.tracks.find(t=>t.key===l.track)
 voices.sort((a,b)=>(tracks(a)?.number??999)-(tracks(b)?.number??999))
 $('now').innerHTML=voices.map((l,j)=>{
  const t=tracks(l),match=l.nearest[0],score=l.session_similarity_pct??match?.similarity_pct
  const title=l.identity|| (t&&!t.label?'קול '+t.number:'לא מזוהה')
  const sub=l.identity?'התאמה לקול שמור':l.session_similarity_pct!=null?'דמיון לקול זמני בשיחה':match?'הקרוב ביותר · '+esc(match.id)+' · לא אושר':t?.ready?'דגימה מוכנה לשמירה':'אין עדיין חתימה להשוואה'
  return '<div class="voice" style="--c:'+color(t?t.number-1:j)+'"><div class="voiceTitle"><b>'+esc(title)+'</b>'+(score!=null?'<strong>'+human(score)+'%</strong>':'')+'</div><small>'+sub+'</small>'+meter(score??0)+'</div>'
 }).join('')
}
function meter(p){return '<div class="meter"><b style="width:'+Math.max(0,Math.min(100,p))+'%"></b></div>'}
function btn(action,index,title,g,style='icon',label=''){
 return '<button class="'+style+'" data-act="'+action+'" data-index="'+index+'" aria-label="'+esc(title)+'" title="'+esc(title)+'">'+(g?icon(g):'')+esc(label)+'</button>'
}
function person(name,c,sub,actions,active){
 return '<div class="person"><div class="personMain"><div class="avatar" style="--c:'+c+'">'+icon(active?'wave':'user')+'</div><div><strong title="'+esc(name)+'">'+esc(name)+'</strong><small>'+sub+'</small></div></div><div class="actions">'+actions+'</div></div>'
}
function empty(g,title,sub){return '<div class="empty">'+icon(g)+'<div><strong>'+title+'</strong><p>'+sub+'</p></div></div>'}
let lastRows='',lastProfiles=null
function renderPeople(force=false){
 const speaking=current?.lanes.filter(l=>l.display).map(l=>l.track)||[]
 const {tracks,profiles}=state
 const signature=JSON.stringify([phase,mode,tracks.map(t=>[t.key,t.label,t.ready,t.split,speaking.includes(t.key)]),$('filter').value])
 if(lastRows===signature&&lastProfiles===profiles&&!force)return
 lastProfiles=profiles
 lastRows=signature
 $('trackN').textContent=tracks.length;$('profileN').textContent=profiles.length
 $('manage').hidden=!profiles.length
 if(!profiles.length){$('filter').hidden=true;$('filter').value=''}
 $('tracks').innerHTML=tracks.map((t,j)=>{
  const name=eventName(t),active=speaking.includes(t.key),sep=t.split?'מופרד מחפיפה':'דיבור נפרד'
  let acts=t.ready&&!running()?btn('preview',j,'האזנה לדגימה של '+name,'headphones'):''
  if(t.ready&&!t.label)acts+=btn('save',j,'שמירת '+name,'plus','sub save','שמירה')
  if(t.ready&&t.label)acts+=btn('improve',j,'הוספת דגימה ל'+name,'plus','sub','חיזוק')
  if(!t.label)acts+=btn('dismiss',j,'הסרת דגימה זמנית','close')
  return person(name,color(t.number-1),(active?'מדבר עכשיו · ':'')+(t.label?'קול שמור':sep),acts,active)
 }).join('')||empty('wave','כאן יופיעו הדוברים','אחרי כמה שניות של דיבור תוכלו לשמור כל קול, גם בלי שם.')
 $('profiles').innerHTML=profiles.map((p,j)=>{
  if(!p.label.toLowerCase().includes($('filter').value.toLowerCase().trim()))return ''
  const tr=tracks.find(t=>t.label===p.label)
  return person(p.label,color(tr?tr.number-1:j),p.n===1?'דגימה אחת':p.n+' דגימות',btn('rename',j,'שינוי שם של '+p.label,'edit')+btn('delete',j,'מחיקת '+p.label,'delete'),tr&&speaking.includes(tr.key))
 }).join('')|| (profiles.length?empty('search','לא נמצאה התאמה','נסו חלק מהשם.'):empty('library','המאגר ריק','כשתשמרו קול, נוכל לזהות אותו גם בשיחות הבאות.'))
}
function renderAll(){renderControls();renderStage();renderPeople(true);if(advanced)renderStats()}
function modal(title,sub,fields,caption,action,danger=false){
 $('dialogTitle').textContent=title;$('explain').textContent=sub
 $('fields').innerHTML=fields;$('formError').textContent=''
 $('confirm').textContent=caption;$('confirm').className=danger?'danger':'primary';$('confirm').disabled=false
 modalAction=action;dialog.showModal()
 if($('name')){$('name').focus();$('name').select()}
}
function commit(obj){$('confirm').disabled=true;send(obj)}
function action(name,j){
 const p=state.profiles[j],t=state.tracks[j]
 const input='<label>שם להצגה<input id="name" maxlength="48" autocomplete="off" placeholder="אפשר להשאיר ריק" dir="auto"></label>'
 const temporary=mode==='demo'?' במצב הדגמה השינויים זמניים.':''
 if(name==='preview'){previewKey=t.key;send({op:'preview',key:t.key});return}
 if(name==='dismiss'){send({op:'dismiss',key:t.key});return}
 if(name==='save'){
  let attach=''
  if(!t.split&&state.profiles.length){
   attach='<label>יעד השמירה<select id="target"><option value="">קול חדש</option>'+state.profiles.map(s=>'<option value="'+esc(s.label)+'">עדכון · '+esc(s.label)+'</option>').join('')+'</select></label>'
  }
  modal('שמירת '+eventName(t),(t.split?'זהו קול שהופרד מחפיפה. מומלץ לבדוק את הדגימה לפני שמירה. ':'')+'תישמר חתימה קולית מקומית בלבד. ללא שם יינתן מספר אוטומטי שאפשר לשנות בהמשך. שמרו בהסכמת הדובר.'+temporary,attach+input,'שמירה',()=>{
   const target=$('target')?.value
   commit(target?{op:'improve',key:t.key,target}:{op:'save',key:t.key,name:$('name').value})
  })
  if($('target'))$('target').onchange=()=>{$('name').parentNode.hidden=!!$('target').value}
 }else if(name==='improve'){
  modal('חיזוק החתימה','להוסיף את הדגימה הנקייה מהשיחה לחתימה של '+t.label+'? יש לאשר רק אם הקול זוהה נכון.'+temporary,'','הוספת דגימה',()=>commit({op:'improve',key:t.key}))
 }else if(name==='rename'){
  modal('שינוי שם','החתימה הקולית נשארת כפי שהיא. השאירו ריק כדי לעבור למספר אוטומטי.'+temporary,input,'עדכון שם',()=>commit({op:'rename',old:p.label,name:$('name').value}))
  $('name').value=p.label;$('name').select()
 }else if(name==='delete'){
  modal('מחיקת חתימה','החתימה של '+p.label+' תימחק מהמאגר. כדי לזהות את הקול שוב יידרש רישום חדש.'+temporary,'','מחיקה',()=>commit({op:'delete',old:p.label}),true)
 }
}
$('people').onclick=ev=>{
 const b=ev.target.closest('[data-act]');if(b)action(b.dataset.act,Number(b.dataset.index))
}
async function settings(){
 const devices=await navigator.mediaDevices?.enumerateDevices().catch(()=>[])||[]
 const options=devices.filter(d=>d.kind==='audioinput'&&d.deviceId&&d.deviceId!=='default').map((d,i)=>'<option value="'+esc(d.deviceId)+'">'+esc(d.label||'התקן '+(i+1))+'</option>').join('')
 modal('הגדרות שמע','רשימת ההתקנים המלאה זמינה אחרי אישור גישה למיקרופון בדפדפן.',
 '<label>מקור שמע<select id="device"><option value="">ברירת המחדל של המחשב</option>'+options+'</select></label><label><input type="checkbox" id="consentLogic" '+(consensus?'checked':'')+'> זיהוי על בסיס הסכמה רציפה</label><p class="tiny">במאגר של 8–100 קולות אפשר לאשר התאמה גם כששני המודלים מסכימים לאורך שלושה חלונות. כבו כדי לדרוש את הסף הרגיל בכל חלון.</p>','אישור',()=>{
 device=$('device').value;consensus=$('consentLogic').checked;dialog.close()
 })
 if(device)$('device').value=device
}
const laneName=l=>l.identity||(l.track_number?'קול '+l.track_number:'לא מזוהה')
const signed=v=>v==null?'—':human(100*v)+'%'
function metrics(e){
 const items=[['הלוך וחזור',e?e.roundtrip_ms+' ms':'—'],['חלון דיבור',e?e.window_ms+' ms':'—'],['עוצמת קלט',e?e.rms_db+' dBFS':'—'],['פעימות שאבדו',e?e.dropped:'—']]
 return items.map(([k,v])=>'<div class="metric"><small>'+k+'</small><bdi>'+v+'</bdi></div>').join('')
}
function line(k,v){return '<div class="line"><span>'+k+'</span><bdi dir="auto">'+v+'</bdi></div>'}
function meterline(k,n,unit='%',limit=100,c=palette[0]){
 return '<div class="meterline" style="--c:'+c+'"><label>'+k+'</label>'+meter(n*100/limit)+'<bdi dir="ltr">'+human(n,n<1?2:1)+unit+'</bdi></div>'
}
function renderStats(){
 const e=frozen||events.at(-1),prev=events.indexOf(e)
 $('hold').disabled=$('download').disabled=!events.length
 $('hold').textContent=frozen?'חזרה לשידור':'הקפאת נתונים'
 $('metrics').innerHTML=metrics(e)
 const t=e?.cpu_wall_ms||{},a=e?.activity||{}
 $('times').innerHTML=[['חלוקה','segment'],['הפרדה','separate'],['חילוץ חתימה','embed'],['חיפוש','search'],['מנוע מלא','total']].map(([name,k],i)=>meterline(name,t[k]||0,' ms',250,color(i))).join('')
 $('activity').innerHTML=meterline('דיבור',(a.speech||0)*100)+meterline('חפיפה',(a.overlap||0)*100,'%',100,color(1))+meterline('חפיפה בסוף',(a.tail_overlap||0)*100,'%',100,color(2))+
 line('מסלול ניתוח',routes[e?.route]||'ממתין')+line('קולות פעילים',e?.active??'—')+line('יחס עוצמה בין ערוצים',e?.route==='overlap'?signed(e.balance):'—')+
 line('מקטעי קלט שאוחדו',e?.hops??'—')+line('משך כולל בשרת',e?human(e.runtime_ms)+' ms':'—')+
 line('הקשר להחלטה הבאה',e?e.keep_ms+' ms':'—')+line('הסכמה לאורך זמן',e?.consensus?'פעילה':'לא פעילה')
 const slice=events.slice(Math.max(0,prev-119),prev+1),costs=slice.map(v=>v.cpu_wall_ms.total).sort((a,b)=>a-b)
 $('percentiles').textContent=costs.length?'זמן במנוע · חציון '+human(costs[Math.floor(costs.length*.5)])+' מ״ש · אחוזון 95 '+human(costs[Math.floor(costs.length*.95)])+' מ״ש · '+costs.filter(v=>v>250).length+' חריגות מתוך '+costs.length:'תקציב של 250 מ״ש לכל פעימה'
 chart(slice)
 $('details').className='grid'
 $('details').innerHTML=e?.lanes.length?e.lanes.map((l,i)=>{
  const ranked=l.nearest.map((p,k)=>meterline(esc(p.id),p.similarity_pct,'%',100,color(k))).join('')
  return '<article class="decision"><strong>ערוץ '+(i+1)+' · '+esc(laneName(l))+'</strong>'+
    line('החלטה',reasons[l.reason]||l.reason)+(l.temporary_status==='ambiguous'?line('קול זמני','ממתין לפער ברור'):'')+(ranked||'<p>עדיין אין קולות במאגר</p>')+
    (ranked?line('CAM++',signed(l.cam))+line('ReDimNet2',signed(l.red))+line('סף אישור',signed(l.threshold))+line('פער בפועל / נדרש',signed(l.margin)+' / '+signed(l.min_margin))+line('המועמד המוביל זהה',l.agree?'כן':'לא'):'')+
    (l.session_similarity_pct==null?'':line('דמיון לקול בשיחה',human(l.session_similarity_pct)+'%'))+line('רצף חלונות',e.streaks?.[i]??'—')+line('מוצג למשתמש',l.display?'כן':'לא')+'</article>'
 }).join(''):'<p>ממתין לדיבור ברור כדי להשוות חתימות.</p>'
 $('logN').textContent=events.length+' אירועים · בחירת זמן מקפיאה את הנתונים'
 const list=(frozen?slice:events).slice(-32).reverse()
 $('events').innerHTML=list.map(v=>'<tr class="'+(v===e?'selected':'')+'"><td><button data-seq="'+v.seq+'">'+human(v.audio_ms/1000,2)+'s</button></td><td>'+routes[v.route]+'</td><td>'+v.active+'</td><td>'+esc(v.lanes.filter(l=>l.display).map(laneName).join(' + ')||'—')+'</td><td>'+v.lanes.map(l=>reasons[l.reason]).join(' · ')+'</td><td dir="ltr">'+human(v.cpu_wall_ms.total)+' ms</td></tr>').join('')
 $('raw').textContent=JSON.stringify(e||{},null,2)
}
$('events').onclick=ev=>{
 const b=ev.target.closest('button');if(!b)return
 frozen=events.find(v=>v.seq===Number(b.dataset.seq));renderStats()
 $('raw').parentNode.open=true
}
function canvas(el){
 const w=el.clientWidth,h=el.clientHeight,dpr=Math.min(2,devicePixelRatio)
 if(el.width!==Math.round(w*dpr)||el.height!==Math.round(h*dpr)){el.width=Math.round(w*dpr);el.height=Math.round(h*dpr)}
 const c=el.getContext('2d');c.setTransform(dpr,0,0,dpr,0,0);c.clearRect(0,0,w,h)
 return {w,h,c}
}
function chart(rows){
 const {w,h,c}=canvas($('chart')),scale=Math.max(320,...rows.map(v=>v.cpu_wall_ms.total))*1.05
 c.strokeStyle='#996b52';c.setLineDash([4,4]);c.beginPath();c.moveTo(0,h-h*250/scale);c.lineTo(w,h-h*250/scale);c.stroke()
 const width=w/Math.max(36,rows.length)
 rows.forEach((r,i)=>{const v=r.cpu_wall_ms.total;c.fillStyle=v>250?'#ff9a92':color(r.active===2?1:0);c.fillRect(w-(rows.length-i)*width,h-v/scale*h,width*.74,v/scale*h)})
}
let lastDraw=-1
function scope(t){
 requestAnimationFrame(scope)
 const animate=running()&&analyser
 if(animate&&t-lastDraw<32)return
 if(!animate&&lastDraw===0)return
 lastDraw=animate?t:0
 const {w,h,c}=canvas($('scope'))
 const grad=c.createLinearGradient(0,0,w,0),pair=current?.active===2
 const bars=pair?[...$('now').children].map(el=>el.style.getPropertyValue('--c')):[]
 const colors=pair?[bars[1]||'#89abff',bars[1]||'#87c2ff','#c5a7ff',bars[0]||'#beed81',bars[0]||'#c4fa72']:['#599d97','#7ee3be','#d3ff8d','#82eac2','#5ca9ad']
 colors.forEach((v,k)=>grad.addColorStop(k/4,v))
 c.lineCap='round';c.strokeStyle=grad
 if(animate)analyser.getByteFrequencyData(fft)
 const steps=Math.floor(w/5)
 for(let i=0;i<steps;i++){
  const u=(i+.5)/steps,x=u*w,y=(u-.5)*2,d=Math.abs(y)
  const edge=Math.min(1,(1-d)*4)
  const a=animate?Math.pow(fft[2+Math.floor(d*119)]/255,1.45):0
  const envelope=Math.exp(-Math.pow((d-.32)*5.2,2))*.57+Math.exp(-Math.pow(d*10,2))*.83+Math.exp(-Math.pow((d-.64)*9,2))*.21
  const shape=animate?a:envelope*(.22+.45*Math.pow(Math.sin(i*.34+2),2)+.32*Math.pow(Math.sin(i*.129),2))
  const dy=Math.max(.4,(h*.47-1)*shape*edge)
  c.globalAlpha=(.15+.85*edge)*(animate?.93:.76)
  c.lineWidth=w<500?2:2.5;c.beginPath();c.moveTo(x,h*.5-dy);c.lineTo(x,h*.5+dy);c.stroke()
 }
 c.globalAlpha=1
}
window.addEventListener('resize',()=>{lastDraw=-1;if(advanced)renderStats()})
setInterval(()=>{
 if(running()&&performance.now()-lastResponse>2800){
  current=null;renderStage();$('greeting').textContent='ממתין לנתוני שמע…'
  if(performance.now()-lastResponse>12000){finish();notice('ההאזנה נעצרה בעקבות נתק בשמע. אפשר להתחיל שוב.')}
 }
},1000)
controls();renderAll();connect();requestAnimationFrame(scope)
