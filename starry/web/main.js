const $=id=>document.getElementById(id), all=s=>Array.from(document.querySelectorAll(s))
const bridge=window.chrome.webview, pending=new Map()
let serial=0, scene=null, page='home', phase=-1, selected=-1, busy=false, sample=false
let result=null, audio=null, sound=false, timer, dirty=30
let mode=Number(localStorage.quality??(matchMedia('(prefers-reduced-motion: reduce)').matches?2:0))
const tags=['request','extract','dedup','preview','save']
const steps=['请求页面','字段提取','记录去重','结果预览','专题写入']
const phases=[]
function request(op,fields={}){
  return new Promise((resolve,reject)=>{
    const id=++serial
    pending.set(id,{resolve,reject})
    bridge.postMessage({op,id,...fields})
  })
}
bridge.addEventListener('message',({data})=>{
  const target=pending.get(data.id)
  if(!target)return
  if(data.phase){phases.push(tags.indexOf(data.phase));return}
  pending.delete(data.id)
  if(data.error)target.reject(new Error(data.error));else target.resolve(data.result)
})
function notify(text){
  clearTimeout(timer);$('notice').textContent=text;$('notice').hidden=false
  timer=setTimeout(()=>$('notice').hidden=true,3900)
}
function tone(freq=630){
  if(!sound)return
  audio??=new AudioContext()
  const a=audio.createOscillator(),v=audio.createGain()
  a.frequency.value=freq;v.gain.setValueAtTime(.035,audio.currentTime)
  v.gain.exponentialRampToValueAtTime(.0001,audio.currentTime+.09)
  a.connect(v).connect(audio.destination);a.start();a.stop(audio.currentTime+.1)
}
function icon(id,path){
  $(id).innerHTML='<svg viewBox="0 0 24 24"><path d="'+path+'"/></svg>'
}
function toggleSound(){
  sound=!sound
  icon('sound','M3 9H7L12 5V19L7 15H3Z '+(sound?'M15 8Q20 12 15 16M18 5Q26 12 18 19':'M16 9L22 15M22 9L16 15'))
  tone()
}
sound=true;toggleSound();$('sound').onclick=toggleSound
function quality(){
  scene?.mode(mode);dirty=45
  document.body.classList.toggle('still',mode===2)
  icon('motion',['M12 2L21 7V17L12 22L3 17V7ZM3 7L12 12L21 7M12 12V22','M4 20L17 7M5 19Q0 4 21 3Q21 23 5 19Z','M7 4V20M16 4V20'][mode])
  $('motion').title=['完整动效 · 点击省电','省电模式 · 点击静态','静态模式 · 点击恢复动效'][mode]
  $('perf').textContent=['3D　/　AUTO','3D　/　ECO','静态模式'][mode]
}
$('motion').onclick=()=>{mode=(mode+1)%3;localStorage.quality=mode;quality();notify($('motion').title)}
const view={light:'day',cutAt:0}
const lights=['day','dusk','night']
function illuminate(light){
  bridge.postMessage('theme:'+light)
  view.light=document.body.dataset.light=light
  $('light').textContent=['白昼','日暮','夜航'][lights.indexOf(light)]
  dirty=40
}
$('light').onclick=()=>{
  illuminate(lights[(lights.indexOf(view.light)+1)%3])
  localStorage.light=view.light
}
function syncView(){
  all('[data-tool]').forEach(b=>b.setAttribute('aria-pressed',!!view[b.dataset.tool]))
  document.body.classList.toggle('clean',!!view.clean)
  $('cutAt').hidden=!view.cut;dirty=50
}
function setTools(visible){
  $('engineering').hidden=!visible
  $('views').setAttribute('aria-expanded',String(visible))
  $('views').textContent=visible?'视图 −':'视图 ＋'
}
$('views').onclick=()=>setTools($('engineering').hidden)
function resetView(){
  setTools(false)
  for(const b of all('[data-tool]'))view[b.dataset.tool]=false
  view.cutAt=0;$('cutAt').value=0
  scene?.reset();syncView()
}
$('reset').onclick=$('restore').onclick=resetView
$('cutAt').oninput=e=>{view.cutAt=Number(e.target.value);dirty=8}
all('[data-tool]').forEach(b=>b.onclick=()=>{
  setTools(true);view[b.dataset.tool]=!view[b.dataset.tool];syncView();tone(540)
})
syncView()
illuminate(lights.includes(localStorage.light)?localStorage.light:'day')
async function go(next,preferred){
  page=next;document.body.dataset.page=next
  for(const id of ['home','factory','archive'])$(id).hidden=id!==next
  all('nav [data-page]').forEach(b=>b.classList.toggle('active',b.dataset.page===next))
  resetView();selected=-1;tone()
  if(next==='archive')await library(preferred||$('topic').value)
}
let reportToken='',answerToken=''
const watches=new Map(),checking=new Set()
$('options').onclick=()=>$('configBox').showModal()
$('configBox').onclose=()=>{
  const settings=[]
  if($('pages').value!=='1')settings.push($('pages').value+' 页')
  if($('render').checked)settings.push('动态')
  $('options').textContent=settings.join(' · ')||'采集选项'
}
$('done').onclick=()=>$('configBox').close()
$('loadFile').onclick=()=>$('file').click()
$('file').onchange=async()=>{
  const file=$('file').files[0]
  $('file').value=''
  if(!file||busy)return
  if(file.size>2097152){notify('请选择 2 MB 以内的文件');return}
  busy=true;controls()
  try{
    const bytes=new Uint8Array(await file.arrayBuffer())
    let binary=''
    for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192))
    result=await request('import',{name:file.name,content:btoa(binary)})
    sample=false;busy=false;stage(3)
    $('job').textContent='本地导入　/　'+result.count+' 条'
    $('dest').value=$('topic').value||'我的研究'
    if(!document.querySelector('dialog[open]'))preview()
  }catch(e){notify(e.message)}
  finally{busy=false;controls()}
}
async function exportReport(id,button){
  button.disabled=true
  let note
  try{note='已保存到程序目录下的 '+(await request('report',{token:id})).file}
  catch(e){note=e.message}
  finally{button.disabled=false}
  if(box.open)$('reportPath').textContent=note
  else notify(note)
}
$('export').onclick=()=>exportReport(reportToken,$('export'))
$('answerReport').onclick=()=>exportReport(answerToken,$('answerReport'))
function monitorState(topic){
  $('watchText').textContent=topic+(checking.has(topic)?'　/　复查中…':'')
  $('watch').textContent=watches.has(topic)?'停止自动监控':'开启自动监控'
  $('refresh').disabled=checking.has(topic)
}
async function refresh(topic){
  if(checking.has(topic))return
  checking.add(topic)
  if(topic===$('topic').value)monitorState(topic)
  let note
  try{
    const data=await request('refresh',{topic})
    note=topic+'　/　已更新 '+data.updated+' 份，失败 '+data.failed+' 份'
    if(page==='archive'&&topic===$('topic').value&&!box.open){
      await search()
      if(topic===$('topic').value)showChanges(true)
    }
  }catch(e){note=e.message}
  finally{checking.delete(topic)}
  if($('watchBox').open&&topic===$('topic').value){
    monitorState(topic);$('watchText').textContent=note
  }else notify(note)
}
$('monitor').onclick=()=>{monitorState($('topic').value);$('watchBox').showModal()}
$('refresh').onclick=()=>refresh($('topic').value)
$('watch').onclick=()=>{
  const topic=$('topic').value
  if(watches.has(topic)){clearInterval(watches.get(topic));watches.delete(topic)}
  else watches.set(topic,setInterval(()=>refresh(topic),900000))
  monitorState(topic)
  $('monitor').textContent=watches.has(topic)?'监控中':'监控'
}
all('button[data-page]').forEach(b=>b.onclick=()=>go(b.dataset.page))

function list(id,rows){
  $(id).replaceChildren()
  if(id==='records')network(rows.slice(0,8))
  for(const row of rows){
    const d=document.createElement('details'),s=document.createElement('summary'),p=document.createElement('p')
    const source=document.createElement('small');source.textContent=row.source.slice(0,24)
    s.append(source,document.createTextNode(row.title));p.textContent=[row.date,row.detail,row.link].filter(Boolean).join('\n')
    d.append(s,p);$(id).append(d)
  }
}
function network(rows){
  const root=$('network')
  $('map').hidden=!rows.length
  root.replaceChildren()
  let scale=1,dx=0,dy=0,drag=null
  function element(type,props,txt=''){
    const el=document.createElementNS('http://www.w3.org/2000/svg',type)
    for(const [key,val] of Object.entries(props))el.setAttribute(key,val)
    el.textContent=txt;root.append(el);return el
  }
  function refresh(){
    root.setAttribute('viewBox',[210-210/scale+dx,130-130/scale+dy,420/scale,260/scale].join(' '))
  }
  const buttons=all('#zoom button')
  const zoom=k=>{scale=Math.max(1,Math.min(3,scale+k));if(scale===1)dx=dy=0;refresh()}
  buttons[0].onclick=()=>zoom(-.4);buttons[1].onclick=()=>zoom(.4)
  root.onwheel=e=>{e.preventDefault();zoom(-Math.sign(e.deltaY)*.2)}
  root.onpointerdown=e=>{if(e.target===root){drag=[e.clientX,e.clientY,dx,dy];root.setPointerCapture(e.pointerId)}}
  root.onpointermove=e=>{if(drag){dx=drag[2]+(drag[0]-e.clientX)/scale;dy=drag[3]+(drag[1]-e.clientY)/scale;refresh()}}
  root.onlostpointercapture=()=>drag=null
  refresh()
  const names=[...new Set(rows.map(r=>r.source))]
  const y=(i,count)=>130+(i-(count-1)/2)*Math.min(48,232/count)
  names.forEach((name,i)=>{
    const pos=y(i,names.length)
    element('rect',{x:8,y:pos-12,width:120,height:24,fill:'#181d21'})
    element('text',{x:14,y:pos+4,fill:'white'},name.slice(0,9))
  })
  rows.forEach((r,i)=>{
    const a=y(names.indexOf(r.source),names.length),b=y(i,rows.length)
    const path=element('path',{d:'M128 '+a+'C170 '+a+' 176 '+b+' 217 '+b,stroke:'#666e72',fill:'none'})
    element('circle',{cx:217,cy:b,r:5,fill:'#ffda13',stroke:'#15191c'})
    const label=element('text',{x:228,y:b+4,tabindex:0,role:'button'},'['+(i+1)+'] '+r.title.slice(0,13))
    label.onclick=()=>{
      const d=$('records').children[i];d.open=true;d.scrollIntoView({block:'nearest'})
      path.animate([{strokeWidth:5},{strokeWidth:1}],{duration:mode===2?0:580})
    }
    label.onkeydown=e=>{if(e.key==='Enter')label.onclick()}
  })
}
let historyRows=[],matched=[],scope
function showChanges(active){
  list('records',active?historyRows:matched)
  $('map').hidden=active||!matched.length
  $('shelf').classList.toggle('history',active)
  $('changes').textContent=active?'返回记录':'来源变化'
}
$('changes').onclick=()=>showChanges(!$('shelf').classList.contains('history'))
async function search(){
  $('monitor').disabled=$('export').disabled=$('changes').disabled=$('ask').disabled=true
  historyRows=[];matched=[];showChanges(false)
  const topic=$('topic').value
  if(!topic){$('summary').textContent='当前资料库为空。试跑公开网址并收录，或导入 CSV、JSON 或 JSONL 文件。';list('records',[]);return}
  const query=$('query').value
  const data=await request('search',{topic,query})
  if(topic!==$('topic').value)return
  scope={topic,query}
  reportToken=data.token
  $('export').disabled=!data.rows.length
  $('monitor').disabled=!data.watchable&&!watches.has(topic)
  $('monitor').textContent=watches.has(topic)?'监控中':'监控'
  matched=data.rows;historyRows=data.history
  $('changes').disabled=!data.sources
  $('ask').disabled=!matched.length
  $('summary').textContent=data.sources+' 份资料　 /　 '+data.count+' 条记录　 /　 展示 '+data.rows.length+' 条匹配记录（最多 48 条）'
  showChanges(false)
}
async function library(preferred){
  try{
    const data=await request('topics')
    for(const id of ['topic','names'])$(id).replaceChildren(...data.topics.map(t=>new Option(t,t)))
    if(!data.topics.length){
      const option=new Option('暂无专题','')
      $('topic').add(option);$('topic').disabled=true
    }else $('topic').disabled=false
    if(data.topics.includes(preferred))$('topic').value=preferred
    await search()
  }catch(e){notify(e.message)}
}
$('find').onsubmit=e=>{e.preventDefault();search().catch(e=>notify(e.message))}
$('topic').onchange=()=>search().catch(e=>notify(e.message))
const box=$('researchBox')
let token='',session=0
function editQuestion(){
  session++;token=''
  $('answerReport').hidden=true;$('reportPath').textContent=''
  $('review').hidden=false
  $('sendOnce').hidden=$('revise').hidden=true
  $('evidence').textContent=''
  $('apiKey').value=''
  $('question').focus()
}
$('ask').onclick=()=>{
  $('scope').textContent=scope.topic+'　/　'+(scope.query||'全部记录')+'　/　取当前匹配的前 '+Math.min(8,matched.length)+' 条'
  $('question').value=''
  box.showModal();editQuestion()
}
$('profile').onchange=()=>{
  const cloud=$('profile').value==='cloud'
  $('endpoint').value=cloud?'':'http://127.0.0.1:11434/v1'
  $('apiKey').value=$('model').value=''
  $('apiKey').required=cloud
  $('apiKey').placeholder=cloud?'本次密钥':'密钥（本机可留空）'
}
function discard(){
  if(token)request('discard',{token}).catch(()=>{})
  editQuestion()
}
box.onclose=discard
$('revise').onclick=discard
$('review').onsubmit=async e=>{
  e.preventDefault()
  const id=++session
  $('review').hidden=true
  $('evidence').textContent='正在整理证据…'
  const fields={...scope,key:$('apiKey').value}
  for(const k of ['question','model','profile','endpoint'])fields[k]=$(k).value
  $('apiKey').value=''
  try{
    const data=await request('prepare',fields)
    if(id!==session||!box.open){request('discard',{token:data.token}).catch(()=>{});return}
    token=data.token
    $('evidence').textContent=data.preview
    $('sendOnce').hidden=$('revise').hidden=false
    $('evidence').focus()
  }catch(err){
    if(id===session){editQuestion();$('evidence').textContent=err.message}
  }
}
$('sendOnce').onclick=async()=>{
  const id=session
  $('sendOnce').hidden=$('revise').hidden=true
  $('evidence').textContent='已发送，正在等待模型回答…'
  try{
    const data=await request('answer',{token,approved:true})
    if(id===session){$('evidence').textContent=data.text;answerToken=token;$('answerReport').hidden=false}
  }catch(err){
    if(id===session)$('evidence').textContent=err.message
  }finally{
    if(id===session){token='';$('revise').hidden=false;$('evidence').scrollTop=0}
  }
}
steps.forEach((title,i)=>{
  const btn=document.createElement('button')
  btn.innerHTML='<b>0'+(i+1)+'</b>'+title+'<span>待命</span>'
  btn.onclick=()=>{
    selected=selected===i?-1:i;scene?.select(selected);tone(500+i*80);dirty=50
    notify(['读取一份列表页，公开网址遵守 robots.txt','识别列表结构并提取所需字段','对照记录内容，统计重复项','查看本轮试跑结果','确认后写入本机专题库'][i])
    if(i===3&&result)preview()
  }
  $('steps').append(btn)
})
function stage(n,fail=false){
  phase=n;scene?.step(n,fail);dirty=45
  Array.from($('steps').children).forEach((b,i)=>{
    b.className=i===n?(fail?'error':'current'):''
    b.lastChild.textContent=i>n?'待命':i===n&&fail?'失败':i===n&&busy?'处理中':
      i===2&&result?result.duplicates+' 重复':i===3&&result?result.count+' 条':'完成'
  })
}
let replay=false
async function drain(){
  if(replay)return
  replay=true
  while(phases.length){
    const n=phases.shift();stage(n);tone(400+90*n)
    await new Promise(ok=>setTimeout(ok,mode===2?0:245))
  }
  replay=false
}
setInterval(()=>{if(phases.length)drain()},60)
function preview(){
  if(!result)return
  $('count').textContent=result.count+' 条记录'
  $('rule').textContent=result.note+'　 /　 重复 '+result.duplicates+' 条'+(result.count>50?'　 /　 预览前 50 条':'')
  list('results',result.rows)
  $('commit').hidden=sample||phase===4
  $('drawer').showModal()
}
function controls(){
  $('inspect').disabled=busy||!result
  $('loadFile').disabled=$('demo').disabled=$('options').disabled=busy
  $('entry').querySelector('button').disabled=busy
}
async function run(demo){
  if(busy||replay)return
  const url=$('address').value.trim(),demand=$('demand').value.trim()
  if(!demo&&!url&&!demand){$('address').focus();notify('输入公开列表页网址，或选择离线演示');return}
  sample=demo;busy=true;result=null;controls();stage(-1);go('factory')
  $('job').textContent=demo?'正在解析本地 quotes.html':'正在读取公开列表页…'
  $('status').textContent='采集中'
  try{
    result=await request(demo?'demo':'trial',{url,demand,pages:Number($('pages').value),render:$('render').checked})
    await drain()
    while(replay)await new Promise(ok=>setTimeout(ok,30))
    busy=false;stage(3)
    $('job').textContent=(demo?'离线演示':'采集完成')+'　 /　 '+result.count+' 条　 /　 '+(demo?'未写入':'等待确认收录')
    $('status').textContent='采集完成'
    if(page==='factory'&&!document.querySelector('dialog[open]'))preview()
    if(!demo){const info=await request('topics');$('names').replaceChildren(...info.topics.map(t=>new Option(t,t)))}
  }catch(e){
    phases.length=0;busy=false;stage(Math.max(phase,0),true)
    $('job').textContent=e.message;$('status').textContent='采集失败'
  }finally{controls()}
}
$('entry').onsubmit=e=>{e.preventDefault();run(false)}
$('demo').onclick=()=>run(true);$('inspect').onclick=preview
$('commit').onsubmit=async e=>{
  e.preventDefault()
  if(busy)return
  const topic=$('dest').value.trim()
  busy=true
  try{
    await request('save',{topic})
    $('drawer').close();phase=4;stage(4);$('job').textContent='已收录到 '+topic
    $('status').textContent='资料已保存';$('query').value='';await go('archive',topic);notify('已收录到 '+topic)
  }catch(err){$('rule').textContent=err.message}
  finally{busy=false;controls()}
}
all('.close').forEach(btn=>btn.onclick=()=>btn.closest('dialog').close())

// The dial and its follower settle independently, including across the 0° seam.
const choices=[['观测站','home'],['采集工厂','factory'],['资料与研究','archive'],['专题问答','ask'],['采集选项','options'],['导入文件','import']]
const pi=Math.PI,cell=pi/3,dial=$('dial')
function point(a,r){return [Math.sin(a)*r,-Math.cos(a)*r]}
function svg(tag,props,text=''){
  const el=document.createElementNS('http://www.w3.org/2000/svg',tag)
  for(const [k,v] of Object.entries(props))el.setAttribute(k,v)
  el.textContent=text;$('ring').append(el);return el
}
for(let r of [145,163,177,290,305,315])svg('circle',{r,fill:'none',stroke:'#ffffff38','stroke-dasharray':r===305?'1 6':'none'})
for(let i=0;i<180;i++){
  const a=i*pi/90
  svg('path',{d:'M'+point(a,166)+'L'+point(a,i%5?171:178),stroke:i%5?'#ffffff60':'white'})
}
const icons=[
  'M-10 -8L8 10M-9 -7Q-10 10 7 9M1 -2L8 -9M5 -10L9 -6M-6 4L-10 11H2',
  'M-11 10V-1L-3 -7V-1L5 -7V0H10V10ZM-6 5H-2M2 5H6',
  'M-10 -7H10V10H-10ZM-12 -11H12V-7H-12ZM-4 0H4',
  'M0 -11L3 -3L11 0L3 3L0 11L-3 3L-11 0L-3 -3Z',
  'M-10 -10H10V10H-10ZM-6 -5L-1 0L-6 5M1 5H6',
  'M0 -6L-11 -9V7L0 10L11 7V-9L0 -6V10'
]
for(let j=0;j<16;j++){
  const coords=Array.from({length:151},(_,i)=>{
    const t=i*2*pi/150
    return point(t,283+j*2.8+Math.sin(t*5+j*.2)*6+Math.sin(t*8)*3)
  })
  svg('polyline',{points:coords.join(' '),stroke:'#fafcf726',fill:'none','stroke-width':.7})
}
for(let j=0;j<120;j++){
  let t=j*pi/60
  svg('path',{d:'M'+point(t,284)+' L'+point(t,j%10?289:300),stroke:j%10?'#fff6':'#ffdd15'})
}
const sectors=choices.map(([name,code],i)=>{
  const a=i*cell,l=a-.50,r=a+.50
  const d='M'+point(l,186)+' A186 186 0 0 1 '+point(r,186)+' L'+point(r,277)+' A277 277 0 0 0 '+point(l,277)+'Z'
  const plate=svg('path',{d,fill:'#374049',stroke:'#71808c','data-index':i})
  const [x,y]=point(a,231);const glyph=svg("path",{d:icons[i],transform:"translate("+x+" "+(y-19)+")",fill:"none","stroke-width":2})
  const label=svg('text',{x,y:y+8},name),sub=svg('text',{x,y:y+26,class:'code'},'0'+(i+1)+' / '+code.toUpperCase())
  return {plate,label,sub,glyph}
})
const pointer=svg('path',{d:'M-11 -147L0 -177L11 -147Z',fill:'#ffdd15'})
const follower=svg('path',{d:'M-55 -304 Q0 -314 55 -304',stroke:'#ffdd15','stroke-width':4,fill:'none'})
let target=0,pos=0,v=0,lag=0,lv=0,picked=-1,drag=null
function pick(index){
  target=index
  const n=((Math.round(index)%6)+6)%6
  if(picked===n)return
  picked=n;tone(450+n*80)
  sectors.forEach(({plate,label,sub,glyph},i)=>{
    glyph.setAttribute('stroke',i===n?'black':'white')
    const step=i*cell
    plate.style.transform=i===n?'translate('+Math.sin(step)*7+'px,'+-Math.cos(step)*7+'px)':'none'
    plate.setAttribute('fill',i===n?'#ffdd15':'#35404a')
    label.setAttribute('fill',i===n?'black':'white');sub.setAttribute('fill',i===n?'black':'#ccd4db')
  })
  $('hub').querySelector('strong').textContent=choices[n][0]
}
function showDial(){
  if(dial.open){dial.close();return}
  pick(Math.max(0,choices.findIndex(item=>item[1]===page)))
  pos=target-.85;lag=target-1.8;lv=v=0;dial.showModal()
}
$('menu').onclick=showDial
async function enter(){
  dial.close()
  const key=choices[picked][1]
  if(picked<3)return go(key)
  if(key==='options'){$('options').click();return}
  if(key==='import'){$('loadFile').click();return}
  await go('archive')
  if($('ask').disabled)notify('请先采集或导入资料，再提问')
  else $('ask').click()
}
$('hub').onclick=enter
const angle=e=>{
  const r=$('ring').getBoundingClientRect()
  return Math.atan2(e.clientX-r.x-r.width/2,r.y+r.height/2-e.clientY)
}
$('ring').onpointerdown=e=>{
  drag=angle(e);$('ring').setPointerCapture(e.pointerId)
  pick(drag/cell+6*Math.round((target-drag/cell)/6))
}
$('ring').onpointermove=e=>{
  if(drag===null)return
  const a=angle(e)
  pick(target+Math.atan2(Math.sin(a-drag),Math.cos(a-drag))/cell);drag=a
}
$('ring').onlostpointercapture=()=>{drag=null;pick(Math.round(target))}
dial.onwheel=e=>pick(Math.round(target)+Math.sign(e.deltaY))
document.addEventListener('keydown',e=>{
  if(e.target.matches?.('input:not([type=range]),select,textarea')||document.querySelector('dialog[open]:not(#dial)')||e.ctrlKey||e.altKey)return
  if(e.key.toLowerCase()==='t'){showDial();return}
  if(!dial.open){
    if(page!=='archive'&&!e.repeat){
      if(['r','Escape'].includes(e.key))resetView()
      const index='l c v g x'.split(' ').indexOf(e.key.toLowerCase())
      if(index>=0)all('[data-tool]')[index].click()
    }
    return
  }
  if(e.key==='Enter'){e.preventDefault();enter()}
  if(e.key==='ArrowRight')pick(Math.round(target)+1)
  if(e.key==='ArrowLeft')pick(Math.round(target)-1)
})
function spin(dt){
  for(let i=0;i<4;i++){
    v+=(400*(target-pos)-29*v)*dt/4;pos+=v*dt/4
    lv+=(245*(pos-lag)-22*lv)*dt/4;lag+=lv*dt/4
  }
  if(mode===2)pos=lag=target
  pointer.setAttribute('transform','rotate('+pos*60+')')
  follower.setAttribute('transform','rotate('+lag*60+')')
}
function clock(){document.querySelector('time').textContent=new Date().toLocaleTimeString('zh-CN',{hour12:false})}
clock();setInterval(clock,1000)
for(const k of ['resize','pointermove','wheel'])addEventListener(k,()=>dirty=35)
let last=0,time=0,frames=0,period=0,fps=0
function frame(t){
  requestAnimationFrame(frame)
  if(document.hidden||t-last<(mode===1?31:14))return
  const dt=Math.min(.05,(t-last)/1000);last=t
  if(dial.open){spin(dt);frames=0;period=t;return}
  if(mode!==2)time+=dt
  if(!scene||mode===2&&dirty--<=0)return
  scene.draw(time,mode===2?.6:dt,page,view)
  if(page!=='archive'&&mode!==2){
    frames++
    if(t-period>=1000){
      fps=Math.round(frames*1000/(t-period))
      $('perf').textContent=(mode===1?'ECO':'WEBGL')+'　/　'+fps+' FPS'
      period=t;frames=0
    }
  }else {period=t;frames=0;if(page==='archive')$('perf').textContent='LOCAL / SQLite'}
}
window.verify=async name=>{
  if(dial.open)dial.close()
  if(name==='home'){
    for(let i=0;!scene&&i<24;i++)await new Promise(resolve=>setTimeout(resolve,50))
    if(!scene)return
  }
  else if(name==='options')$('options').click()
  else if(name==='import'){
    const transfer=new DataTransfer()
    transfer.items.add(new File(['title,source\n轨道校准,测试站\n'],'test.csv'))
    $('file').files=transfer.files
    await $('file').onchange()
    if(result?.count!==1||!$('drawer').open)return
  }
  else if(name==='saved'){
    $('dest').value='轨道测试'
    await $('commit').onsubmit({preventDefault(){}})
    if(page!=='archive'||matched.length!==1||matched[0].title!=='轨道校准')return
    await exportReport(reportToken,$('export'))
    if(!$('notice').textContent.includes('.html'))return
  }
  else if(name==='cut'){view.cut=view.overview=true;view.split=view.line=false;syncView()}
  else if(name==='dusk'){$('configBox').close();illuminate('dusk')}
  else if(name==='night'){illuminate('night')}
  else if(name==='line'){setTools(true);illuminate('day');view.line=view.split=true;syncView()}
  else if(name==='dial')showDial()
  else if(name==='review'){
    await library('星际通信 · 本机测试')
    illuminate('night')
    $('ask').click()
    if(!box.open)return
    $('model').value='offline-check'
    $('question').value='哪些记录涉及深空观测？'
    await $('review').onsubmit({preventDefault(){}})
    if(!token)return
  }
  else if(name==='sample') {await run(true);if(result?.count!==5||!$('drawer').open)return}
  else {if($('drawer').open)$('drawer').close();await go(name)}
  if(name==='archive'&&!scene)return
  document.body.dataset.proof=name+' / '+(scene?'webgl':'fallback')+' / '+fps
}
go('home');controls();quality()
bridge.postMessage('ready')
import('./scene.js').then(module=>{
  scene=module.build($('stage'));scene.step(phase);quality()
  if(mode!==2&&page==='home')document.body.classList.add('bootScan')
}).catch(e=>{
  $('viewTools').hidden=$('locator').hidden=true
  $('perf').textContent='2D　/　兼容模式'
  notify('三维渲染不可用，仍可采集和查阅资料')
  console.error(e)
})
requestAnimationFrame(frame)
