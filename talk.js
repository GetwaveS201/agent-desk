// Talk: press, say what you want and see it written while you say it, press Start it. Uses page.html's helpers. The sound goes to ear.py on this computer and nowhere else.
(()=>{
ICON.mic='M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3M5.500 11a6.500 6.500 0 0 0 13 0M12 17.500V21'
const RATE=16000, FRAME=1280   // 0.08 s
const QUIET=120/.08            // so long without a word: the microphone goes off
let t=null, kept=''            // the talk that is on; what was said before the window was closed by accident
const TAP=`registerProcessor('tap',class extends AudioWorkletProcessor{constructor(){super();this.b=new Float32Array(${FRAME});this.n=0}
process([i]){const c=i[0];if(c)for(const x of c){this.b[this.n++]=x;if(this.n==${FRAME}){this.port.postMessage(this.b.slice());this.n=0}}return true}})`
const WHY={NotAllowedError:'This window may not use your microphone yet. Press the small icon at the top left of the window, turn the microphone on, and press Talk again.',NotFoundError:'No microphone found. Plug one in and press Talk again.'}
const can=a=>a.id=='claude'||a.seen
// How the names come out when they are heard wrong. Only what nobody means otherwise: the rest stays word for word
const HEARD={codex:'codecs|code x|kodaks?',antigravity:'(?:anti|into|and to)[- ]?gravity',claude:'claud',muse:'(?<=\\b(?:ask|tell|let) )news|(?<=\\bhave )news(?= (?:look|try|check|test|make|do|go|see|read|write|find|help)\\b)'}
const FILL="(?:(?:hey|okay|ok|so|um|uh|well|can you|could you|please)\\W+)*", ASK='(?:ask|as|tell|have|get|let)', END='(?=[\\s,.?!])'

function talk(){
  hush();end()
  const me=t={text:el('div','said'),say:el('div','small'),ring:el('span','mic'),who:el('div','row'),agent:'claude',tapped:false,bits:[],idle:0,first:true,line:Promise.resolve(),on:true}
  const top=el('div','top'),b=el('div'),acts=el('div','row acts');b.id='steps'
  me.ring.append(icon('mic'));top.append(me.ring,el('h2','','What do you want done?'),close())
  me.text.contentEditable='plaintext-only';me.text.spellcheck=false;me.text.setAttribute('role','textbox');me.text.setAttribute('aria-label','What you said. Click a word to fix it.');me.text.textContent=kept;me.text.oninput=()=>name(me)
  me.go=btn('Start it','go',()=>start(me),'tick')
  acts.append(me.go,btn('Start over','',()=>{kept='';talk()}))
  b.append(me.text,me.say,me.who);$('d').replaceChildren(top,b,acts);$('dlg').className='short talk';if(!$('dlg').open)$('dlg').showModal()
  name(me);listen(me)}

// "Codex, ..." or "ask Codex to ..." picks the agent, until one is pressed. "Muse is broken" does not
function name(me){
  const all=S.agents.filter(can),said=me.text.textContent.slice(0,80)+' ',is=n=>new RegExp(`^\\W*${FILL}(?:${ASK}\\s+${n}\\b|${n}(?:\\s*,|\\s+(?!(?:is|was|has|had|and|or|does|did|can.?t|won.?t|isn.?t|doesn.?t|keeps|needs|should|will)\\b)\\w))`,'i').test(said)
  if(!me.tapped)me.agent=(all.find(a=>is(a.name))||{id:'claude'}).id
  if(me.shown==me.agent)return
  me.shown=me.agent   // only when it changes: a button never goes away under the finger
  me.who.replaceChildren(...all.length>1?all.map(a=>{const b=btn(a.name,'opt',()=>{me.tapped=true;me.agent=a.id;name(me)});b.prepend(face(a.id,'s'));b.setAttribute('aria-pressed',me.agent==a.id);return b}):[])}
function names(x){
  for(const a of S.agents.filter(can))x=x.replace(new RegExp(`\\b(?:${HEARD[a.id]?HEARD[a.id]+'|':''}${a.name})${END}`,'gi'),a.name)
  return x}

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
  me.ring.classList.add('on');me.text.classList.add('live');tell('I’m listening.')
  setTimeout(()=>{if(!me.up&&me.on)tell('I’m listening. Your words show up in a moment. The very first time takes a few minutes.')},3000)
  send(me)}   // wakes the ear while the first words are said

function hear(me,f){
  if(t!=me||!me.on)return
  me.ring.style.setProperty('--v',Math.min(1,Math.sqrt(f.reduce((s,x)=>s+x*x,0)/f.length)*9))
  me.bits.push(f)
  if(me.up&&++me.idle>QUIET){me.last=true;me.on=false;stop(me);me.say.replaceChildren('It was quiet, so the microphone is off. ',btn('Go on','',()=>talk(),'mic'))}
  if(!me.busy)send(me)}
// One small piece at a time, in order. When the ear is slow or still getting ready the sound waits here, and nothing is lost
function send(me){
  me.busy=true
  me.line=me.line.then(async()=>{
    do{
      const part=me.bits.splice(0,4),end=!!me.last&&!me.bits.length,out=new Int16Array(part.length*FRAME)
      part.forEach((f,i)=>f.forEach((x,j)=>out[i*FRAME+j]=Math.max(-1,Math.min(1,x))*32767))
      const r=await fetch('/api/hear?'+(me.called?'':'new=1')+(end?'&end=1':''),{method:'POST',headers:{'X-Desk':KEY},body:out}),j=(me.called=true,await r.json())
      if(!r.ok)throw Error(j.error=='reload'?'Close this window and press Talk again.':j.error)
      if(t!=me)return
      if(!me.up){me.up=true;if(me.on)me.say.textContent='I’m listening.'}
      if(j.text)write(me,j.text)
    }while(me.bits.length)
  }).catch(e=>{if(t==me){me.missed=true;oops(e.message)}}).finally(()=>{me.busy=false})}
function write(me,x){
  const was=me.text.textContent;me.idle=0
  if(me.first&&was&&!/\s$/.test(was))x=' '+x
  me.first=false;me.text.append(x)
  if(document.activeElement!=me.text){const now=me.text.textContent,right=names(now);if(right!=now)me.text.textContent=right}   // never under the owner's own typing
  me.text.scrollTop=1e6;name(me)}

async function start(me){
  me.go.disabled=true;me.missed=false
  if(me.on){me.on=false;me.last=true;stop(me)}
  if(me.up||me.bits.length){await me.line;send(me);await me.line}
  if(t!=me)return
  const text=me.text.textContent.trim(),again=x=>{me.go.disabled=false;me.say.textContent=x}
  if(me.missed)return again('I missed the last words. Fix it above and press Start it, or press Start over.')
  if(!text)return again('I did not hear any words. Press Start over and try again.')
  try{await api('/api/start',{text,agent:me.agent});me.text.textContent=kept='';$('dlg').close();note(A(me.agent).is=='app'?'It waits for '+A(me.agent).name+'. Open '+A(me.agent).name+' and say: look at the desk.':A(me.agent).name+' has it.')}catch{again('It did not start. Press Start it again.')}}

const stop=me=>{me.ring.classList.remove('on');me.text.classList.remove('live');me.mic?.getTracks().forEach(x=>x.stop());if(me.ctx?.state!='closed')me.ctx?.close()}
function end(){if(!t)return;const me=t;t=null;kept=me.text.textContent.trim();stop(me)}
$('dlg').addEventListener('close',end)
window.talk=talk
// The mouse comes onto the desk: get the ear ready, so the first word shows up at once
document.documentElement.addEventListener('mouseenter',()=>{if(S?.talk&&!t)fetch('/api/hear',{method:'POST',headers:{'X-Desk':KEY}}).catch(()=>{})})
})()
