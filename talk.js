// Talk: press, say what you want, press Start it. Uses page.html's helpers. The sound goes to ear.py on this computer and nowhere else.
(()=>{
ICON.mic='M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3M5.500 11a6.500 6.500 0 0 0 13 0M12 17.500V21'
const RATE=16000, FRAME=1600   // 0.1 s
let t=null, kept=''            // the talk that is on; what was said before the window was closed by accident
const TAP=`registerProcessor('tap',class extends AudioWorkletProcessor{constructor(){super();this.b=new Float32Array(${FRAME});this.n=0}
process([i]){const c=i[0];if(c)for(const x of c){this.b[this.n++]=x;if(this.n==${FRAME}){this.port.postMessage(this.b.slice());this.n=0}}return true}})`
const WHY={NotAllowedError:'This window may not use your microphone yet. Press the small icon at the top left of the window, turn the microphone on, and press Talk again.',NotFoundError:'No microphone found. Plug one in and press Talk again.'}
const can=a=>a.id=='claude'||a.seen

function talk(){
  hush();end()
  const me=t={text:el('div','said'),say:el('div','small'),ring:el('span','mic'),who:el('div','row'),agent:'claude',tapped:false,bits:[],loud:0,quiet:0,floor:.01,waits:0,line:Promise.resolve(),on:true}
  const top=el('div','top'),b=el('div'),acts=el('div','row acts');b.id='steps'
  me.ring.append(icon('mic'));top.append(me.ring,el('h2','','What do you want done?'),close())
  me.text.contentEditable='plaintext-only';me.text.spellcheck=false;me.text.setAttribute('role','textbox');me.text.setAttribute('aria-label','What you said. Click a word to fix it.');me.text.textContent=kept;me.text.oninput=()=>name(me)
  me.go=btn('Start it','go',()=>start(me),'tick')
  acts.append(me.go,btn('Start over','',()=>{kept='';talk()}))
  b.append(me.text,me.say,me.who);$('d').replaceChildren(top,b,acts);$('dlg').className='short talk';if(!$('dlg').open)$('dlg').showModal()
  name(me);listen(me)}

// "Codex, ..." or "ask Codex to ..." picks the agent, until one is pressed
function name(me){
  const all=S.agents.filter(can),said=me.text.textContent.slice(0,80)
  if(!me.tapped)me.agent=(all.find(a=>new RegExp(`^\\W*(?:(?:hey|okay|ok|so|um|can you|please)\\W+)*(?:(?:ask|tell|have|get|let)\\s+${a.name}\\b|${a.name}\\s*,)`,'i').test(said))||{id:'claude'}).id
  me.who.replaceChildren(...all.length>1?all.map(a=>{const b=btn(a.name,'opt',()=>{me.tapped=true;me.agent=a.id;name(me)});b.prepend(face(a.id,'s'));b.setAttribute('aria-pressed',me.agent==a.id);return b}):[])}

async function listen(me){
  const tell=x=>{if(t==me)me.say.textContent=x}
  tell('Getting ready…')
  try{
    me.mic=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1}})
    if(t!=me)return stop(me)
    me.ctx=new AudioContext({sampleRate:RATE});const url=URL.createObjectURL(new Blob([TAP],{type:'text/javascript'}))
    await me.ctx.audioWorklet.addModule(url);URL.revokeObjectURL(url)
    const tap=new AudioWorkletNode(me.ctx,'tap',{numberOfOutputs:0});tap.port.onmessage=e=>hear(me,e.data);me.ctx.createMediaStreamSource(me.mic).connect(tap)
  }catch(e){me.on=false;stop(me);return tell(WHY[e.name]||'The microphone did not start: '+e.message)}
  if(t!=me)return stop(me)
  me.ring.classList.add('on');tell('I’m listening. Take your time.')
  piece(me,new Int16Array(0))}   // wakes the ear while the first words are said

function hear(me,f){
  if(t!=me||!me.on)return
  const v=Math.sqrt(f.reduce((s,x)=>s+x*x,0)/f.length), loud=v>Math.max(.006,me.floor*2.5)
  me.floor=v<me.floor?v:me.floor*1.02;me.ring.style.setProperty('--v',Math.min(1,v*9))
  me.bits.push(f);loud?(me.loud++,me.quiet=0):me.quiet++
  if(!me.loud)me.bits=me.bits.slice(-5)   // nothing said yet: keep only the last half second, a word may begin softly
  // Cut in a pause, never in a word. Writing a short piece takes as long as a long one, so while it still writes, let the next piece grow.
  else if(me.bits.length>=250||me.quiet>=7&&(!me.waits||me.bits.length>=80))cut(me)}
function cut(me){
  const said=me.loud>1,all=me.bits;me.bits=[];me.loud=me.quiet=0;if(!said)return
  const out=new Int16Array(all.length*FRAME);all.forEach((f,i)=>f.forEach((x,j)=>out[i*FRAME+j]=Math.max(-1,Math.min(1,x))*32767));piece(me,out)}
function piece(me,sound){
  me.waits++;me.text.classList.add('writes')
  me.line=me.line.then(async()=>{
    if(t!=me)return
    const r=await fetch('/api/hear?before='+encodeURIComponent(me.text.textContent.slice(-200)),{method:'POST',headers:{'X-Desk':KEY},body:sound}),j=await r.json()
    if(!r.ok)throw Error(j.error=='reload'?'Close this window and press Talk again.':j.error)
    if(t==me&&j.text){me.text.append((me.text.textContent&&!/\s$/.test(me.text.textContent)?' ':'')+j.text);me.text.scrollTop=1e6;name(me)}
  }).catch(e=>{if(t==me){me.missed=true;oops(e.message)}}).finally(()=>{if(!--me.waits)me.text.classList.remove('writes')})}

async function start(me){
  me.go.disabled=true;if(me.on)cut(me);me.on=false;stop(me);me.missed=false
  if(me.waits)me.say.textContent='Writing down the last words…'
  await me.line
  if(t!=me)return
  const text=me.text.textContent.trim(),again=x=>{me.go.disabled=false;me.say.textContent=x}
  if(me.missed)return again('I missed the last words. Fix it above and press Start it, or press Start over.')
  if(!text)return again('I did not hear any words. Press Start over and try again.')
  try{await api('/api/start',{text,agent:me.agent});me.text.textContent=kept='';$('dlg').close();note(A(me.agent).name+' has it.')}catch{again('It did not start. Press Start it again.')}}

const stop=me=>{me.ring.classList.remove('on');me.mic?.getTracks().forEach(x=>x.stop());if(me.ctx?.state!='closed')me.ctx?.close()}
function end(){if(!t)return;const me=t;t=null;kept=me.text.textContent.trim();stop(me)}
$('dlg').addEventListener('close',end)
window.talk=talk
})()
