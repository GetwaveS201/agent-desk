// Teams: give a goal, watch a group of agents work on it. Uses page.html's helpers (el, btn, icon, face, api, line, S). page.html calls teams(id), teamTick() and tm.
(()=>{
Object.assign(ICON,{team:'M12 4a2.500 2.500 0 1 0 0 5a2.500 2.500 0 0 0 0-5M5.500 14a2.500 2.500 0 1 0 0 5a2.500 2.500 0 0 0 0-5M18.500 14a2.500 2.500 0 1 0 0 5a2.500 2.500 0 0 0 0-5M10.500 8.500l-4 5.500M13.500 8.500l4 5.500M8 16.500h8',
  up:'M7 11v9H4v-9zM7 11l4-8a2.500 2.500 0 0 1 2.500 2.500V9h5.200a2 2 0 0 1 2 2.300l-1.200 7a2 2 0 0 1-2 1.700H7',down:'M17 13V4h3v9zM17 13l-4 8a2.500 2.500 0 0 1-2.500-2.500V15H5.300a2 2 0 0 1-2-2.300l1.200-7a2 2 0 0 1 2-1.700H17',
  left:'M15 5l-7 7l7 7',bulb:'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.500 10.900c.6.5 1 1.200 1 2.100h5c0-.9.4-1.600 1-2.100A6 6 0 0 0 12 3',plus:'M12 5v14M5 12h14',file:'M6 3h8l5 5v13H6zM14 3v5h5'})
const T={id:null,d:null,tab:'tries',files:[],folder:'',budget:'normal',side:null,busy:false,again:false}
const tm=el('dialog'),tmin=el('div'),tside=el('aside');tm.id='tm';tmin.id='tmin';tside.id='tmside';tside.hidden=true;tm.append(tmin,tside);tm.setAttribute('aria-label','Teams');document.body.append(tm)
const PHASE={plan:'Putting the team together',look:'Looking around',make:'Making new ones',check:'Checking them with fresh eyes',vote:'New against best, side by side',learn:'Learning from this round',final:'A last look before you see it'}
const MOVE={fresh:'From nothing',better:'Better than the best',mix:'Two in one',wild:'Break a rule',today:'Today’s version'}
const OUT={made:'New',checked:'Passed',dropped:'Out',lost:'Lost',close:'Close',best:'Best','was best':'Was best',disliked:'Not for you'}
const PLACE={scout:'Look',maker:'Make',checker:'Check',voter:'Choose',coach:'Learn'}, SIZE={small:'Cheap',medium:'Middle',big:'Strongest'}
const BUD={small:['A little',3],normal:['Normal',10],big:['A lot',25],endless:['Until I stop it',0]}
const tdo=(what,more={})=>api('/api/team/do',{team:T.id,do:what,...more}).then(load,()=>{})
const model=x=>({haiku:'Haiku',sonnet:'Sonnet',opus:'Opus'}[x]||x||'')
const opt=(text,on,fn)=>{const b=btn(text,'opt',fn);b.setAttribute('aria-pressed',!!on);return b}
const p=(cls,text)=>el('p',cls,text)
const big=n=>n>=1e6?(n/1e6).toFixed(1)+' million':n>=1e3?Math.round(n/1e3)+' thousand':n

// ---------------------------------------------------------------- open, close, keep up
function teams(id){T.id=id||null;T.d=null;tside.hidden=true;T.side=null;tmin.replaceChildren();tmin.dataset.k='';if(!tm.open)tm.showModal();id?load():fresh()}
tm.onclose=()=>{T.id=T.d=null;tside.hidden=true}
tm.addEventListener('keydown',e=>{if(e.key=='Escape'&&!tside.hidden){e.preventDefault();side()}})
async function load(){
  if(!T.id||!tm.open)return
  if(T.busy){T.again=true;return}
  T.busy=true
  try{const d=await api('/api/team/'+T.id);if(d.id==T.id){T.d=d;paintTeam()}}catch{}finally{T.busy=false;if(T.again){T.again=false;setTimeout(load,250)}}}
const teamTick=()=>{if(tm.open)T.id?load():paintList()}

// ---------------------------------------------------------------- a new one
const zone=(add)=>{const z=el('div','drop'),i=el('input');i.type='file';i.multiple=true;i.hidden=true;i.onchange=()=>{add([...i.files]);i.value=''}
  z.ondragover=e=>{e.preventDefault();z.classList.add('over')};z.ondragleave=()=>z.classList.remove('over');z.ondrop=e=>{e.preventDefault();z.classList.remove('over');add([...e.dataTransfer.files])}
  z.fill=chips=>z.replaceChildren(...chips,el('span','',chips.length?'Drop more, or':'Drop skills and documents here, or'),btn('Pick files','opt',()=>i.click(),'file'),i);return z}
const chip=(name,skill,off)=>{const c=el('span','chip');if(skill)c.append(el('b','','Skill'));c.append(name);if(off){const x=btn('','',off,'x');x.setAttribute('aria-label','Take away '+name);c.append(x)}return c}
function fresh(){
  const bar=el('div','tbar'),w=el('div','tnew'),t=el('textarea'),z=zone(f=>{T.files.push(...f);files()}),f=el('div','pickrow'),b=el('div','pickrow'),note=p('why',''),list=el('div','tlist')
  bar.append(el('h1','','Teams'),btn('Close','',()=>tm.close(),'x'));list.id='tlist'
  t.placeholder='Say it like you would to a friend. For example: our export takes 40 seconds, make it feel instant. Or: write a video ad that people send to their friends.';t.setAttribute('aria-label','The goal');t.value=T.goal||'';t.oninput=()=>T.goal=t.value
  const files=()=>z.fill(T.files.map(x=>chip(x.name,/skill/i.test(x.name),()=>{T.files=T.files.filter(y=>y!=x);files()})))
  const picks=()=>{
    f.replaceChildren(el('span','','What does it work on?'),opt('Ideas and words',!T.folder,()=>{T.folder='';picks()}),...S.folders.map(k=>opt('The code in '+k,T.folder==k,()=>{T.folder=k;picks()})))
    b.replaceChildren(el('span','','How much of your plan may it use?'),...Object.entries(BUD).map(([k,[n]])=>opt(n,T.budget==k,()=>{T.budget=k;picks()})))
    note.textContent=(T.budget=='endless'?'It goes on until you press Stop. It rests when your plan gets full, so you always have some left.':`About ${BUD[T.budget][1]}% of your week. Then it asks you.`)+(T.folder?` It works in copies of ${T.folder} and may run its own tests on this computer. Your files stay as they are.`:'')+' It never spends money.'}
  files();picks()
  w.append(el('h1','','What should a team solve?'),t,z,f,b,note,btn('Start the team','go',async x=>{
    if(t.value.trim().length<8)return oops('Say what it should solve first.')
    x.disabled=true
    try{const {id}=await api('/api/team/new',{goal:t.value,folder:T.folder,budget:T.budget})
      T.id=id;for(const y of T.files)await up(y)
      await api('/api/team/do',{team:id,do:'start'});T.goal='';T.files=[];teams(id)}catch{T.id=null;x.disabled=false}},'team'),list)
  tmin.replaceChildren(bar,w);paintList();t.focus()}
async function up(f){
  const r=await fetch(`/api/team/file?team=${T.id}&name=${encodeURIComponent(f.name)}`,{method:'POST',headers:{'X-Desk':KEY},body:f}),j=await r.json().catch(()=>({}))
  if(!r.ok)oops(f.name+': '+(j.error||'could not be read'))}
const STATE={draft:'Waits for your yes',on:'Working',rest:'Resting',paused:'Stopped',ask:'Asks you something',done:'Done',trouble:'Needs help'}
function paintList(){
  const l=$('tlist'),k=JSON.stringify(S.teams);if(!l||l.dataset.k==k)return
  l.dataset.k=k;l.replaceChildren(...S.teams.length?[el('h2','','Your teams')]:[],...S.teams.map(t=>{const b=btn('','',()=>teams(t.id)),w=el('div','',t.name);w.append(el('small','',STATE[t.state]+(t.round?`, round ${t.round}`:'')));b.append(t.state=='on'?el('span','spin'):icon({ask:'ask',done:'tick',trouble:'x'}[t.state]||'team'),w);return b}))}

// ---------------------------------------------------------------- one team
function paintTeam(){
  const d=T.d
  if(!tmin.querySelector('.flowbox')){
    const bar=el('div','tbar'),ask=el('div'),box=el('div','flowbox'),two=el('div','two'),l=el('section','pan'),r=el('section','pan');bar.id='tb';ask.id='ta';l.id='tbest';r.id='trest'
    box.append(Object.assign(el('div','fl'),{id:'fl'}),Object.assign(el('div','rounds'),{id:'rd'}));two.append(l,r);tmin.replaceChildren(bar,ask,box,two)}
  part('tb',[d.name,d.state,d.phase,d.round,d.why,d.rooms&&Object.values(d.rooms).map(r=>[r.now?.[0],r.week?.[0]]),d.spent,d.best?.id],top)
  part('ta',[d.state,d.asked,d.said],asking);flow();part('rd',[d.round,d.state,d.tries.filter(x=>/best/.test(x.state)).length],rounds)
  part('tbest',[d.best?.id,d.best?.owner,d.best?.said,d.state],best);rest();if(T.side)sideAgain()}
// draw a part again only when what it shows changed, and never while somebody types in it
function part(id,key,fn){const e=$(id),k=JSON.stringify(key);if(e.dataset.k==k||e.contains(document.activeElement)&&/INPUT|TEXTAREA/.test(document.activeElement.tagName))return;e.dataset.k=k;e.replaceChildren(...fn(T.d).filter(Boolean))}
function top(d){
  const on=d.state=='on'||d.state=='rest',s=el('div','st'),m=el('div','meter')
  s.append(...d.state=='on'?[el('span','spin')]:[],d.state=='on'?(d.round?`Round ${d.round}. `:'')+(PHASE[d.phase]||'Starting'):d.state=='rest'?`Resting until ${new Date(d.rest*1000).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'})}. ${d.why}, the rest is yours.`:STATE[d.state])
  for(const a of S.agents){const r=d.rooms[a.id];if(r?.week)m.append((()=>{const x=el('span',r.week[0]>=d.limits.week||r.now?.[0]>=d.limits.now?'hot':'');x.append(face(a.id),`week ${Math.round(r.week[0])}%`);x.title=`${a.name}: ${Math.round(r.now?.[0]||0)}% of its 5 hours, ${Math.round(r.week[0])}% of its week used`;return x})())}
  s.append(el('span','sp'),m)
  return [btn('','bare',()=>teams(),'left'),el('h1','',d.name),on?btn('Stop','',()=>tdo('stop'),'stop'):d.state!='ask'&&d.state!='draft'?btn(d.state=='trouble'?'Try again':'Go on','go',()=>tdo('go',{more:true}),'bolt'):null,
    d.best&&d.state!='done'&&d.state!='ask'?btn('Take this one','',()=>tdo('finish'),'tick'):null,btn('Close','',()=>tm.close(),'x'),s]}
function asking(d){
  if(d.state=='draft')return [Object.assign(el('div','tasks'),{}).appendChild(p('','Start this team?')).parentNode].map(x=>{x.append(btn('Start','go',()=>tdo('start')),btn('No','',()=>tdo('drop').then(()=>teams())));return x})
  if(d.state!='ask')return []
  const x=el('div','tasks'),done=d.asked=='done?';x.append(p('',done?'The team thinks it is done. Are you happy with it?':'It has nothing better yet. Keep going?'))
  x.append(btn(done?'Yes, I like it':'Keep going','go',()=>tdo(done?'finish':'go',{more:true}),done?'tick':'bolt'),btn(done?'No, keep going':'Stop here','',()=>tdo(done?'go':'finish',{more:true})));return [x]}
const rounds=d=>d.round?[el('span','',''),...Array.from({length:d.round},(_,i)=>{const s=el('span',d.tries.some(x=>x.round==i+1&&/best/.test(x.state))?'up':i+1==d.round&&d.state=='on'?'cur':'');s.title='Round '+(i+1);return s}),`Green = a new best. ${d.tries.length} tried in ${d.round} round${d.round>1?'s':''}.`].slice(1):[]

// the live chart
const nodes=new Map()
const tail=t=>{t=t.replace(/\b(IDEA|RESULT):/g,' ').replace(/\s+/g,' ').trim();return t.length<56?t:'… '+t.slice(-52).replace(/^\S*\s/,'')}   // the newest words, from a whole word on
function flow(){
  const d=T.d,f=$('fl'),by=k=>d.members.filter(m=>m.place==k)
  const cols=[['Lead',[{id:'lead',place:'lead',name:'Lead',job:'Puts the team together'}]],['Look',by('scout')],['Make',by('maker')],['Check',by('checker')],['Choose',by('voter')],['Best so far',['best']]]
  const shape=JSON.stringify([d.id,d.members.map(m=>[m.id,m.name,m.place])])
  if(f.dataset.k!=shape){
    f.dataset.k=shape;nodes.clear()
    const w=document.createElementNS('http://www.w3.org/2000/svg','svg');w.setAttribute('class','wires');w.setAttribute('aria-hidden','true')
    const mk=m=>{const b=btn('',m=='best'?'nd crown':'nd',()=>m=='best'?d.best&&side({try:T.d.best?.id}):side({member:m.id}));nodes.set(m=='best'?m:m.id,b);return b}
    const back=el('div','back');back.append(...by('coach').map(mk))
    f.replaceChildren(w,...cols.map(([n,l])=>{const c=el('div','fc');c.append(el('h3','',n),...l.map(mk));return c}),back)
    f.wires=w;new ResizeObserver(wires).observe(f)}
  const at=d.turns,last=id=>at.filter(x=>x.who==id),run=d.state=='on'
  for(const m of [...cols[0][1],...d.members]){
    const b=nodes.get(m.id),mine=m.id=='lead'?at.filter(x=>x.who=='lead'&&(x.state=='working'||!d.round)):last(m.id),w=run&&mine.filter(x=>x.state=='working').at(-1),x=w||mine.at(-1)
    const t=m.place=='maker'?d.tries.filter(y=>y.round==d.round&&y.who==m.id).at(-1):null, done=mine.filter(y=>y.state=='done').length
    const cls='nd'+(w?' now':t&&t.state=='best'?' good':t&&/dropped|disliked/.test(t.state)?' out':mine.length||d.round&&/lead|scout/.test(m.place)?'':' idle')
    const say=w?(tail(clean(w.say))||'Thinking'):t?t.idea:m.id=='lead'?(d.round?'Built this team':'Starting'):m.place=='voter'&&done?`Compared ${Math.ceil(done/2)}`:m.place=='checker'&&done?`Checked ${done}`:m.place=='coach'&&d.said?d.said:m.place=='scout'&&(done||d.round)?'Notes are in':m.place=='maker'?'Sits this one out':'Waiting'
    const tag=t?(t.state=='best'?'New best':t.state=='dropped'?'Out':t.number!=null?''+ +t.number.toPrecision(3):t.yes!=null?`${t.yes} of ${t.of}`:''):''
    const k=cls+'|'+say+'|'+tag+'|'+(x?.agent||m.agent||'')
    if(b.dataset.k!=k){b.dataset.k=k;b.className=cls;b.title=m.name+(x?`, ${A(x.agent)?.name||''} ${model(x.model)}`:'');const a=x?.agent||m.agent;b.replaceChildren(a&&A(a)?face(a):Object.assign(el('span','face off',m.name[0])),el('b','',m.name),el('i','',say),...tag?[el('span','tag',tag)]:[])}}
  const c=nodes.get('best'),k=d.best?`${d.best.id}${d.best.idea}`:'';if(c.dataset.k!=k||!c.children.length){c.dataset.k=k;c.className='nd crown'+(d.best?'':' idle');c.replaceChildren(el('b','',d.best?(d.best.round?'From round '+d.best.round:'Today’s version'):'Nothing yet'),el('i','',d.best?.idea||'The first good one lands here'))}
  wires()}
function wires(){
  const f=$('fl');if(!f?.wires||!T.d)return
  const d=T.d,o=f.getBoundingClientRect(),box=e=>{const r=e.getBoundingClientRect();return{l:r.left-o.left,r:r.right-o.left,t:r.top-o.top,b:r.bottom-o.top,y:(r.top+r.bottom)/2-o.top,x:(r.left+r.right)/2-o.left}}
  const col=k=>k=='lead'||k=='best'?[k]:d.members.filter(m=>m.place==k).map(m=>m.id),now=id=>nodes.get(id)?.classList.contains('now'),out=[]
  const chain=['lead','scout','maker','checker','voter','best'].map(col).filter(x=>x.length)
  for(let i=1;i<chain.length;i++)for(const a of chain[i-1])for(const b of chain[i]){
    const p=box(nodes.get(a)),q=box(nodes.get(b)),h=(q.l-p.r)/2;out.push([`M${p.r} ${p.y}C${p.r+h} ${p.y} ${q.l-h} ${q.y} ${q.l} ${q.y}`,now(b)?'on':b=='best'&&d.phase=='vote'&&d.state=='on'?'on':''])}
  for(const c of col('coach')){const p=box(nodes.get('best')),q=box(nodes.get(c)),m=box(nodes.get(chain.find(x=>nodes.get(x[0])&&d.members.find(y=>y.id==x[0])?.place=='maker').at(-1)))
    out.push([`M${p.x} ${p.b}C${p.x} ${q.y} ${p.x-60} ${q.y} ${q.r} ${q.y}`,now(c)?'on':''],[`M${q.l} ${q.y}C${m.x+40} ${q.y} ${m.x} ${q.y} ${m.x} ${m.b}`,d.phase=='make'&&d.round>1&&d.state=='on'?'on':''])}
  const k=JSON.stringify(out);if(f.wires.dataset.k==k)return;f.wires.dataset.k=k
  f.wires.replaceChildren(...out.map(([p,c])=>{const e=document.createElementNS('http://www.w3.org/2000/svg','path');e.setAttribute('d',p);if(c)e.setAttribute('class',c);return e}))}

// the best one so far
const thumbs=(x,after)=>[btn('I like it',x.owner>0?'go':'',()=>tdo('verdict',{try:x.id,like:x.owner>0?0:1,text:x.said}).then(after),'up'),btn('Not for me',x.owner<0?'main':'',()=>tdo('verdict',{try:x.id,like:x.owner<0?0:-1,text:x.said}).then(after),'down')]
const res=(x,d)=>el('div','res'+(d.folder?' code':''),x.text)
const why=x=>x.marks?.number!=null?`${T.d.test?.what||'Measured'}: ${+x.marks.number.toFixed(2)}`+(T.d.base!=null?`, was ${+T.d.base.toFixed(2)}`:''):x.why&&x.marks?.votes?'What decided it: '+x.why:x.why
function best(d){
  const x=d.best;if(!x)return [el('h2','','Best so far'),p('why','The first good one shows up here. Then every new one has to beat it.')]
  const r=el('div','row');r.append(...thumbs(x),copy('Copy','',x.text),listen(x.text))
  return [el('h2','',x.idea),p('why',why(x)),res(x,d),r,x.owner?said(x):null]}
const said=x=>{const f=el('form','tell'),i=el('input');i.value=x.said;i.placeholder='Say why, in a few words. It counts more than every vote.';i.setAttribute('aria-label','Why');f.append(i,el('button','main','Save'));f.onsubmit=e=>{e.preventDefault();i.blur();tdo('verdict',{try:x.id,like:x.owner,text:i.value}).then(()=>note('The team will use that.'))};return f}

// the rest: tries, lessons, what wins, files
const TABS={tries:'All tries',learned:'Learned',wins:'What wins',files:'Files'}
function rest(){
  const d=T.d,key={tries:d.tries.map(x=>[x.id,x.state,x.owner,x.yes]),learned:[d.lessons,d.notes,d.said,d.back],wins:[d.arms,d.used,d.ways,d.trust],files:[d.files,d.members.map(m=>m.files)]}[T.tab]
  part('trest',[T.tab,key],()=>{
    const t=el('div','tabs');t.append(...Object.entries(TABS).map(([k,n])=>{const b=btn(n,'',()=>{T.tab=k;rest()});b.setAttribute('aria-selected',T.tab==k);return b}))
    return [t,...{tries,learned,wins,files}[T.tab](d)]})}
const tell=()=>{const f=el('form','tell'),i=el('input');i.placeholder='Tell the team something';i.setAttribute('aria-label','Tell the team something');f.append(i,el('button','main','Send'));f.onsubmit=e=>{e.preventDefault();if(!i.value.trim())return;const v=i.value;i.value='';i.blur();tdo('note',{text:v}).then(()=>note('They read it before their next turn.'))};return f}
const tries=d=>{const l=el('div','trs');l.append(...d.tries.length?[...d.tries].reverse().map(x=>{const b=btn('','tr',()=>side({try:x.id})),w=el('div','',x.idea);w.append(el('br'),el('small','',`Round ${x.round}, ${MOVE[x.move]||x.move}`+(x.number!=null?`, measured ${+x.number.toPrecision(3)}`:'')+(x.yes!=null?`, ${x.yes} of ${x.of} yes`:'')));b.append(x.agent?face(x.agent,'s'):el('span'),w,el('span','o '+x.state,x.owner>0?'You like it':OUT[x.state]||x.state));return b}):[p('why','Nothing yet.')]);return [tell(),l]}
function learned(d){
  const u=(l,i)=>{const e=el('ul','les');e.append(...l.map(x=>{const y=el('li');y.append(icon(i),el('span','',x));return y}));return e},b=d.back
  return [...d.lessons.length?[u(d.lessons,'bulb')]:[p('why','The coach writes here after every round.')],...b?[p('why',`Check in round ${b.round}: the best one against the very first. ${Math.round(b.yes*100)}% want the new one, ${Math.round(b.no*100)}% the old one.`)]:[],...d.notes.length?[Object.assign(el('h3','','What you told them'),{style:'margin:22px 0 10px'}),u(d.notes,'ear')]:[],tell()]}
function wins(d){
  const g=(title,pre,name)=>{const l=Object.entries(d.arms).filter(([k])=>k.startsWith(pre)&&k!=pre).map(([k,[w,o]])=>[name(k.slice(pre.length)),w/(w+o),w+o]).filter(x=>x[0]).sort((a,b)=>b[1]-a[1]);if(!l.length)return []
    const a=el('div','ab');a.append(...l.map(([n,s,c])=>{const r=el('div'),u=el('u');u.style.setProperty('--w',Math.round(s*100)+'%');r.append(el('span','',n),u,el('small','',`${Math.round(s*100)}% of ${Math.round(c)}`));return r}));return [el('h3','',title),a]}
  const w=[...g('Agents','agent:',k=>A(k)?.name),...g('Kinds of tries','move:',k=>k!='today'&&MOVE[k]),...g('Makers','who:',k=>d.members.find(m=>m.id==k)?.name),...d.ways.length>1||d.ways[0]?.id?g('Ways of working','way:',k=>d.ways.some(y=>y.id==k)&&(+k?'New way '+k:'The usual way')):[]]
  const t=Object.entries(d.trust).filter(([,x])=>x[1]);
  return [p('why','The team tests itself too. What wins more often gets more turns.'),...w,...d.ways.filter(x=>x.text).map(x=>p('why',`New way ${x.id}: ${x.text}`)),...t.map(([k,[r,o]])=>p('why',`${d.members.find(m=>m.id==k)?.name} agreed with you ${r} of ${o} times.`)),
    el('h3','','Used so far'),p('why',d.used.map(u=>`${A(u.agent)?.name||u.agent} ${model(u.model)}: ${u.n} turns`).join('. ')+`. ${big(d.all.tokens)} tokens in all.`+(d.share?` Its share: ${Math.max(0,...Object.values(d.spent))} of ${d.share}% of a week.`:''))]}
function files(d){
  const z=zone(async l=>{for(const f of l)await up(f);load()});z.fill([])
  return [p('why','Each file goes to the agents that need it. A skill tells them how to work.'),...Object.entries(d.files).map(([n,f])=>{const w=el('div');w.style.margin='12px 0';w.append(chip(n,f.skill,()=>tdo('file',{name:n})),p('why',f.new?'The team is working out who needs it.':'For '+(d.members.filter(m=>m.files.includes(n)).map(m=>m.name).join(', ')||'nobody yet')));return w}),z]}

// from the side: one agent (who it is, what it said, change it), or one result
async function side(what){
  T.side=what||null;tside.hidden=!what;tside.dataset.k='';if(!what)return
  sideAgain()}
async function sideAgain(){
  const w=T.side,d=T.d;if(!w||!d)return
  if(tside.contains(document.activeElement)&&/INPUT|TEXTAREA/.test(document.activeElement.tagName))return
  if(w.try){
    const y=d.tries.find(x=>x.id==w.try),k=JSON.stringify([w,y?.state,y?.owner,y?.said]);if(tside.dataset.k==k)return
    const x=await api(`/api/team/${d.id}/try/${w.try}`).catch(()=>null);if(!x||T.side!=w)return
    tside.dataset.k=k;const m=x.marks,r=el('div','row'),name=id=>d.members.find(z=>z.id==id)?.name||'';r.append(...thumbs(x),copy('Copy','',x.text))
    tside.replaceChildren(head(x.idea,x.agent),p('why',`Round ${x.round}. ${MOVE[x.move]||x.move}${x.agent?`, by ${name(x.who)} (${A(x.agent)?.name} ${model(x.model)})`:''}. ${OUT[x.state]}. ${why(x)||''}`),res(x,d),r,...x.owner?[said(x)]:[],
      ...m.votes?[el('h3','','Side by side with the best one'),...m.votes.map(v=>vote(name(v.who),v.pick>0?'took this one':v.pick<0?'took the old one':'saw no difference',v.why,v.pick>0))]:[],
      ...m.asks?[el('h3','','What fresh eyes said'),p('',m.tell),...d.asks.map((a,i)=>vote('',a.ask,m.asks[i]?.why,m.asks[i]?.yes)),p('why','Weakest: '+m.weakest)]:[]);return}
  const m=w.member=='lead'?{id:'lead',place:'lead',name:'Lead',job:'Reads your goal and your files, says what "good" means, and puts the team together.'}:w.member=='new'?{id:'new',place:w.place,name:'',job:'',size:w.place=='maker'?'medium':'small',agent:'',files:[]}:d.members.find(x=>x.id==w.member)
  if(!m)return side()
  const mine=d.turns.filter(x=>x.who==m.id),x=mine.at(-1),k=JSON.stringify([m,x?.id,x?.state,x?.say]);if(tside.dataset.k==k)return
  const full=x&&x.state!='working'?await api(`/api/team/${d.id}/turn/${x.id}`).catch(()=>null):null;if(T.side!=w)return
  tside.dataset.k=k;const e={name:m.name,job:m.job,size:m.size,agent:m.agent,files:m.files}
  const last=x?[el('h3','',x.state=='working'?'Working now':x.state=='failed'?'Did not work':'What it said last'),el('div','res',clean(x.state=='working'?x.say||'Thinking':full?.out||'').slice(0,12000)),p('why',`${A(x.agent)?.name} ${model(x.model)}${x.ended?`, ${Math.max(1,Math.round(x.ended-x.started))} seconds`:''}`)]:[]
  if(m.id=='lead')return tside.replaceChildren(head('Lead',x?.agent),p('',m.job),...d.finish?[el('h3','','Done means'),p('',d.finish),el('h3','','It is for'),p('',d.who),el('h3','','What fresh eyes ask'),...d.asks.map(a=>vote('',a.ask,a.must?'A must':'',null)),...d.test?[el('h3','','The real test'),p('',`${d.test.what} (${d.test.better} is better${d.test.target!=null?`, goal ${d.test.target}`:''})`)]:[]]:last)
  const f=el('form'),n=el('input'),j=el('textarea'),who=el('div','row'),st=el('div','row'),fs=el('div','row'),lab=(t,...c)=>{const l=el(c[0].tagName=='DIV'?'div':'label');if(l.tagName=='DIV')l.append(Object.assign(el('b','',t),{style:'font-weight:600;display:block;margin-bottom:8px'}));else l.append(t);l.append(...c);return l}
  n.value=e.name;j.value=e.job;n.oninput=()=>e.name=n.value;j.oninput=()=>e.job=j.value;f.style.cssText='display:grid;gap:18px'
  const pick=()=>{who.replaceChildren(opt('Whoever wins',!e.agent,()=>{e.agent='';pick()}),...S.agents.filter(a=>a.is=='ready'||a.is=='thinking').map(a=>opt(a.name,e.agent==a.id,()=>{e.agent=a.id;pick()})));st.replaceChildren(...Object.entries(SIZE).map(([k,t])=>opt(t,e.size==k,()=>{e.size=k;pick()})))
    fs.replaceChildren(...Object.keys(d.files).map(k=>opt(k,e.files.includes(k),()=>{e.files=e.files.includes(k)?e.files.filter(y=>y!=k):[...e.files,k];pick()})))}
  pick();f.append(lab('Name',n),lab('What it does, and how it thinks',j),lab('Who does it',who),lab('How strong',st),...Object.keys(d.files).length?[lab('Files it gets',fs)]:[],el('button','main','Save'))
  f.onsubmit=q=>{q.preventDefault();document.activeElement.blur();tdo('member',{...m.id=='new'?{place:m.place}:{id:m.id},...e}).then(()=>{note('Saved. It counts from its next turn.');side()})}
  tside.replaceChildren(head(m.name||'A new one: '+PLACE[m.place],x?.agent),...last,...m.id=='new'?[]:[el('h3','','Change it')],f,...m.id=='new'?[]:[(()=>{const r=el('div','row');r.append(btn('Add one like this','',()=>side({member:'new',place:m.place}),'plus'),btn('Take off the team','',()=>tdo('member',{id:m.id,off:true}).then(()=>side()),'x'));return r})()])}
const head=(t,a)=>{const h=el('div','hd');h.append(...a?[face(a)]:[],el('h2','',t),btn('Close','',()=>side(),'x'));return h}
const vote=(who,what,why,ok)=>{const v=el('div','vote'),w=el('div');w.append(el('b','',(who+' '+what).trim()),...why?[el('br'),el('span','small',why)]:[]);const i=icon(ok==null?'ask':ok?'tick':'x');i.style.color=ok==null?'var(--soft)':ok?'var(--doneT)':'var(--askT)';v.append(i,w);return v}
Object.assign(window,{teams,teamTick,tm})
})()
