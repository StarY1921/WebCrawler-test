import {mediaDesk,browserHub} from './media.js'
const $=id=>document.getElementById(id)
function button(text,fn,title=''){
 const b=document.createElement('button');b.textContent=text;b.onclick=fn;b.title=title;return b
}
const encode=s=>btoa(unescape(encodeURIComponent(s)))
const decode=s=>new TextDecoder().decode(Uint8Array.from(atob(s),c=>c.charCodeAt(0)))
function normalize(s){
 s=s.trim()
 if(/^https?:\/\//i.test(s))return new URL(s).href
 if(/^[\w.-]+\.[a-z]{2,}(\/|$)/i.test(s))return new URL('https://'+s).href
 return 'https://www.bing.com/search?q='+encodeURIComponent(s)
}
export function navigation({request,go,run,notify,bridge}){
 let serial=0,active=0,lastClosed='',picked=''
 const tabs=new Map(),marks=JSON.parse(localStorage.marks||'[]'),recent=JSON.parse(localStorage.recent||'[]')
 const send=(op,data='',id=active)=>bridge.postMessage('tab:'+id+':'+op+':'+data)
 const current=()=>tabs.get(active)
 const page=()=>document.body.dataset.page
 const context={tabs,current,activate,close,create,request,notify,send,display,layout,bridge,begin}
 const files=mediaDesk(context,addFile)
 const hub=browserHub(context)
 window.addEventListener('historyclear',()=>{recent.length=0;display()})
 const onSite=()=>page()==='browser'&&current()?.url
 const pinned=()=>!active||!['home','browser','media'].includes(page())
 function pageChanged(next,fromTab){
   if(!fromTab&&next!=='browser')active=0
   document.body.classList.remove('cinema')
   files.show(next==='media'?current():null)
   $('address').blur()
   display()
 }
 $('plus').onclick=()=>create('')
 $('side').onclick=()=>{
   if(current()?.file){$('mediaThink').click();return}
   if(!onSite()){
     if(page()!=='home')go('home')
     $('demand').focus()
     return
   }
   const hidden=$('panes').classList.toggle('collapsed')
   $('side').setAttribute('aria-expanded',!hidden)
   requestAnimationFrame(layout)
 }
 function layout(){
   const r=$('viewport').getBoundingClientRect()
   if(document.querySelector('dialog[open]')||!current()?.url||!r.width){send('hide');return}
   const bounds=[r.x,r.y,r.width,r.height,innerWidth,innerHeight].map(Math.round)
   if(hub.split&&hub.split!==active&&tabs.get(hub.split)?.url)bounds.push(hub.split)
   send('show',bounds.join(','))
 }
 new ResizeObserver(layout).observe($('viewport'))
 new MutationObserver(layout).observe(document.body,{subtree:true,attributes:true,attributeFilter:['open']})
 function display(){
   const name=({factory:'采集任务',archive:'资料与研究'})[page()]||'新标签页'
   const home=button('✦　'+name,()=>activate(0),'STARRY 首页')
   home.className='tab homeTab'+(pinned()?' active':'')
   hub.save();$('tabs').replaceChildren(home)
   for(const [id,t] of tabs){
     const item=document.createElement('div')
     item.className='tab'+(id===active?' active':'')
     const b=button((t.group?t.group+' · ':'')+(t.title||t.url||'新标签页'),()=>activate(id),t.url)
     b.onauxclick=e=>{if(e.button===1)close(id)}
     item.append(b,button('×',()=>close(id),'关闭标签'))
     $('tabs').append(item)
   }
   $('tabs').querySelector('.active')?.scrollIntoView({block:'nearest',inline:'nearest'})
   for(const id of ['bookmark','back','forward','reload'])$(id).disabled=!onSite()
   $('side').setAttribute('aria-expanded',!!onSite()&&!$('panes').classList.contains('collapsed'))
   if(document.activeElement!==$('address'))$('address').value=current()?.file?current().title:current()?.url||''
   $('bookmark').textContent=marks.includes(current()?.url)?'★':'☆'
   $('browserState').textContent=current()?.state||'仅读取公开网址，不传递登录态'
   $('history').replaceChildren()
   for(const u of [...new Set([...marks,...recent])])$('history').append(button((marks.includes(u)?'★ ':'')+u,()=>navigate(u),u))
   layout()
 }
 function activate(id){
   active=id
   go(current()?.file?'media':current()?.url?'browser':'home',undefined,true)
   if(!current()?.url&&!current()?.file)$('address').focus()
 }
 function close(id){
   const t=tabs.get(id)
   if(!t)return
   tabs.delete(id)
   if(t.file)files.dispose(t)
   else{lastClosed=t.url||lastClosed;send('close','',id)}
   if(hub.split===id)hub.split=0
   if(id===active)activate([...tabs.keys()].pop()||0);else display()
 }
 function addFile(t){
   if(tabs.size>=10){notify('最多打开 10 个标签');return false}
   tabs.set(++serial,t);activate(serial);return true
 }
 function create(url,group=''){
   if(tabs.size>=10){alert('最多打开 10 个网页标签，请先关闭一个。');return}
   const id=++serial;tabs.set(id,{url,group,title:'',state:url?'正在加载…':''})
   send('create','',id);activate(id)
 }
 function navigate(url){
   if(!current()||current().file)return create(url)
   Object.assign(current(),{url,loaded:false,state:'正在加载…'})
   if(current().ready)send('go',encode(url))
   activate(active)
 }
 function key(k){
   if(k==='O')$('openFiles').click()
   if(k==='H'||k==='J')hub.open(k)
   if(k==='T')create('')
   if(k==='W'&&active)close(active)
   if(k==='L'){$('address').focus();$('address').select()}
   if(k==='K')$('menu').click()
 }
 bridge.addEventListener('message',({data})=>{
   if(typeof data!=='string'||!data.startsWith('tab:'))return
   const [,num,op,raw]=data.split(':'),id=Number(num),t=tabs.get(id),v=decode(raw)
   if(op.startsWith('media'))return files.receive(op.slice(5),v)
   if(op==='download')return hub.download(id,v)
   if(!t)return
   if(op==='read'){
     const [seq,url,text]=v.split('\n')
     const job=reads.get(seq)
     if(job&&job.id===id)job.finish(url,text)
     return
   }
   if(op==='ready'){t.ready=true;if(t.url)send('go',encode(t.url),id)}
   if(op==='new'&&id===active&&onSite())return create(v)
   if(op==='key')return key(v)
   if(op==='url'&&/^https?:/.test(v)){hub.resume();t.url=v}
   if(op==='title')t.title=v.slice(0,60)
   if(op==='loaded'||op==='failed'){
     t.loaded=op==='loaded';t.state=t.loaded?'读取已显示的正文 · 先在本机整理':'网页加载失败，请检查网址或网络'
     if(t.loaded&&/^https?:/.test(t.url)){
       const u=new URL(t.url);u.hash=u.search=''
       recent.unshift(u.href);recent.splice(20);localStorage.recent=JSON.stringify(recent)
     }
   }
   if(op==='selection'){
     picked=JSON.parse(v)||''
     if(!picked){$('browserState').textContent='先在网页中选中文字';return}
     $('excerpt').textContent=picked;$('analysisResult').textContent='';$('analysis').showModal()
   }
   display()
 })
 $('location').onsubmit=e=>{
   e.preventDefault()
   const text=$('address').value.trim()
   if(!text)return
   if(current()?.file&&/^(帮我|请)?(总结|分析|比较|对比|整理)/.test(text)){
     $('need').value=text;begin(true);return
   }
   if(onSite()&&/^(帮我|请)?(总结|分析|读懂|对比|比较|整理|采集|提取|抓取).*(当前页|这个网页|本页|这些标签|所有标签|打开的网页)/.test(text)){
     $('need').value=text
     const multiple=/标签|打开的网页/.test(text)
     if(/采集|抓取|提取/.test(text))$(multiple?'captureAll':'capture').click()
     else begin(multiple)
     return
   }
   if(/^(帮我|请帮|搜集|收集|采集|抓取|研究|找一下|提取)/.test(text)){
     $('demand').value=text;run(false);return
   }
   try{navigate(normalize(text))}catch{$('browserState').textContent='请检查网址'}
 }
 for(const id of ['back','forward','reload'])$(id).onclick=()=>send(id)
 $('bookmark').onclick=()=>{
   const url=current()?.url;if(!url)return
   const i=marks.indexOf(url);if(i<0)marks.unshift(url);else marks.splice(i,1)
   localStorage.marks=JSON.stringify(marks);display()
 }
 $('visit').onclick=()=>{go('browser');const v=$('demand').value.trim();if(v)create(normalize(v));else $('address').focus()}
 $('capture').onclick=()=>{if(current()?.url)run(false,[current().url]);else $('address').focus()}
 $('readArticle').onclick=()=>{
   if(!current()?.url){$('address').focus();return}
   $('need').value='提取正文';run(false,[current().url])
 }
 $('captureAll').onclick=()=>{
   const urls=[...tabs.values()].map(t=>t.url).filter(Boolean)
   if(urls.length&&confirm('重新读取这些公开网页？\n'+urls.join('\n')))run(false,urls)
 }
 const reads=new Map()
 let seq=0,snapshot='',report='',approval='',question='',choices=[]
 const panel=$('digest')
 function read(id){
   const tab=tabs.get(id),expected=tab.url,key=String(++seq)
   if(tab.file)return Promise.resolve({local:true,title:tab.title,text:tab.text})
   return new Promise((resolve,reject)=>{
     const timer=setTimeout(()=>{reads.delete(key);reject(Error('读取超时，请刷新后重试。'))},6500)
     reads.set(key,{id,finish(url,text){
       clearTimeout(timer);reads.delete(key)
       if(!url||tab.url!==expected||(expected!=='proof'&&new URL(expected).href!==new URL(url).href)){
         reject(Error('页面已改变，请重新选择。'));return
       }
       try{resolve({url,title:tab.title,text:JSON.parse(text)||''})}catch{reject(Error('无法读取此页面'))}
     }})
     send('read',key,id)
   })
 }
 const note=text=>$('digestNote').textContent=text
 let generation=0
 function discard(){
   if(approval)request('discard',{token:approval}).catch(()=>{})
   approval='';$('approve').hidden=true
 }
 panel.onclose=()=>{generation++;discard();$('sources').replaceChildren();$('insight').textContent=''}
 function action(id,fn){
   $(id).onclick=async()=>{
     const rev=generation
     $(id).disabled=true
     try{await fn(rev)}catch(e){if(rev===generation)note(e.message)}
     finally{$(id).disabled=false}
   }
 }
 async function gather(rev){
   const ids=choices.filter(c=>c.checked).map(c=>c.tabId)
   if(!ids.length||ids.length>8)throw Error('请选择 1–8 个已加载的网页。')
   note('正在本机提取正文…')
   const pages=await Promise.all(ids.map(read))
   if(rev!==generation)return
   const data=await request('digest',{pages,question})
   if(rev!==generation)return
   snapshot=report=data.token
   $('digestTitle').textContent=data.rows.length===1?'资料摘录':data.rows.length+' 份资料对读'
   $('sources').replaceChildren(...data.rows.map((r,i)=>{
     const block=document.createElement('div'),title=document.createElement('b'),source=document.createElement('small'),body=document.createElement('p')
     title.textContent='['+(i+1)+']  '+r.title;source.textContent=r.link||r.source;body.textContent=r.detail
     block.append(title,source,body);return block
   }))
   $('focusQuestion').textContent=question
   $('gather').hidden=true;$('digestTools').hidden=false
   note('已整理并去重。可直接导出摘录，或用 AI 生成带引用的分析。')
 }
 function begin(multiple){
   if(!current()?.loaded){$('browserState').textContent='请先打开网页并等待加载完成';return}
   generation++;discard();$('insight').textContent=''
   question=$('need').value.trim()||(multiple?'比较各页的共同点和差异，说明仍需核实的内容。':'概括本页主题、关键事实和需要核实的信息。')
   $('digestTitle').textContent='选择研究资料'
   request('topics').then(data=>$('names').replaceChildren(...data.topics.map(t=>new Option(t,t)))).catch(()=>{})
   $('brain').value=$('mode').value==='cloud'?'cloud':'local'
   $('digestTools').hidden=true;$('gather').hidden=false
   choices=[]
   const entries=[...tabs].filter(([id,t])=>t.loaded&&(multiple||id===active))
   $('sources').replaceChildren(...entries.map(([id,t])=>{
     const label=document.createElement('label'),box=document.createElement('input')
     box.type='checkbox';box.checked=id===active;box.tabId=id;choices.push(box)
     label.append(box,t.title||t.url);label.title=t.url;return label
   }))
   note('选择网页或已提取文字的文件，最多 8 份。先在本机整理。')
   panel.showModal()
   if(!multiple)return $('gather').onclick()
 }
 $('understand').onclick=()=>begin(false)
 $('compareTabs').onclick=()=>begin(true)
 action('gather',gather)
 $('brain').onchange=()=>{discard();$('insight').textContent='';report=snapshot}
 action('think',async rev=>{
   discard();report=snapshot;$('insight').textContent=''
   if(question.length>250)throw Error('请将研究问题缩短到 250 字以内。')
   const profile=$('brain').value
   const data=await request('prepare',{snapshot,question,profile,useSaved:true})
   if(rev!==generation||profile!==$('brain').value){await request('discard',{token:data.token});return}
   approval=data.token;$('insight').textContent=data.preview;$('approve').hidden=false
   note('请核对上方内容，确认后才会发送。')
 })
 action('approve',async rev=>{
   const token=approval;approval='';$('approve').hidden=true
   note('正在分析…')
   $('think').disabled=$('brain').disabled=$('writeReport').disabled=true
   let data
   try{data=await request('answer',{token,approved:true})}
   finally{$('think').disabled=$('brain').disabled=$('writeReport').disabled=false}
   if(rev!==generation)return
   report=token;$('insight').textContent=data.text;note('报告将包含分析与原文摘录，请核对引用。')
 })
 action('fileDigest',async rev=>{
   const data=await request('fileDigest',{snapshot,topic:$('collection').value})
   if(rev===generation)note('已收录 '+data.count+' 页，可在「资料与研究」查看。')
 })
 action('writeReport',async rev=>{
   const data=await request('report',{token:report})
   if(rev===generation)note('已保存到程序目录下的 '+data.file)
 })
 $('selection').onclick=()=>send('select')
 $('browserOptions').onclick=()=>$('options').click()
 $('browserModel').onclick=()=>$('settings').click()
 async function settings(){
   const mode=$('provider').value,d=await request('model',{mode})
   $('server').value=d.endpoint||(mode==='local'?'http://127.0.0.1:11434/v1':'')
   $('engine').value=d.model;$('secret').value=''
   $('modelState').textContent=d.managed?'已识别本机模型，首次使用自动加载。闲置 10 分钟后释放，手动启动的服务继续运行。':d.saved?'已加密保存。重新保存时请再次填写密钥。':'支持 OpenAI 兼容服务。本机模式需要已运行的模型服务。'
 }
 $('settings').onclick=()=>{$('provider').value=$('mode').value==='cloud'?'cloud':'local';$('models').showModal();settings()}
 $('models').onclose=()=>$('searchKey').value=$('secret').value=''
 $('provider').onchange=settings
 for(const [id,op] of [['testModel','testModel'],['saveModel','configure']])$(id).onclick=async()=>{
   const mode=$('provider').value
   if(op==='testModel'&&mode==='cloud'&&!confirm('向已保存服务发送测试请求？'))return
   try{
     if(op==='testModel'){
       const saved=await request('model',{mode})
       if($('server').value!==saved.endpoint||$('engine').value!==saved.model||$('secret').value){
         $('modelState').textContent='连接信息已修改，请先保存再测试。';return
       }
     }
     const data=await request(op,{mode,endpoint:$('server').value,model:$('engine').value,key:$('secret').value,approved:true})
     $('secret').value='';$('mode').value=mode;$('mode').dispatchEvent(new Event('change'));$('modelState').textContent=data.text||'已保存，下一次采集将使用此模型。'
   }catch(e){$('modelState').textContent=e.message}
 }
 $('explain').onclick=async()=>{
   const mode=$('mode').value
   if(mode==='auto'){$('analysisResult').textContent='请先在模型设置中配置服务。';return}
   if(mode==='cloud'&&!confirm('将上方选文发送至外部模型？'))return
   try{$('analysisResult').textContent=(await request('explain',{mode,text:picked,approved:true})).text}
   catch(e){$('analysisResult').textContent=e.message}
 }
 const actions={'新建研究':()=>go('home'),'打开浏览器':()=>go('browser'),'新建标签页':()=>{go('browser');create('')},'恢复关闭的标签':()=>{go('browser');create(lastClosed)},'采集当前网页':()=>$('capture').click(),'任务进度':()=>go('factory'),'资料与研究':()=>go('archive'),'高级工具':()=>$('advanced').click(),'模型设置':()=>$('settings').click()}
 $('filter').oninput=()=>{
   $('commandsList').replaceChildren(...Object.entries(actions).filter(([name])=>name.includes($('filter').value.trim())).map(([n,f])=>button(n,()=>{$('palette').close();f()})))
 }
 $('filter').onkeydown=e=>{if(e.key==='Enter')$('commandsList').firstChild?.click()}
 $('menu').onclick=()=>{if(document.querySelector('dialog[open]'))return;$('filter').value='';$('filter').oninput();$('palette').showModal()}
 document.addEventListener('keydown',e=>{
   if(e.ctrlKey&&['t','w','l','o','j','h'].includes(e.key.toLowerCase())&&!document.querySelector('dialog[open]')){
     e.preventDefault();if(e.shiftKey&&e.key.toLowerCase()==='t'&&lastClosed)create(lastClosed);else key(e.key.toUpperCase())
   }
 })
 $('saveSearch').onclick=async()=>{
   try{await request('configure',{mode:'web',key:$('searchKey').value});$('modelState').textContent=$('searchKey').value?'全网搜索已配置':'全网搜索已停用'}
   catch(e){$('modelState').textContent=e.message}
   finally{$('searchKey').value=''}
 }
 return {create,layout,pageChanged,verifyMedia:files.verify,async verify(){
   create('proof')
   for(let i=0;i<65&&!current()?.loaded;i++)await new Promise(r=>setTimeout(r,100))
   if(!current()?.loaded||current().title!=='STARRY TEST')return false
   await begin(false)
   if(!$('sources').textContent.includes('visible evidence')||$('sources').textContent.includes('private'))return false
   await $('writeReport').onclick()
   if(!$('digestNote').textContent.includes('.html'))return false
   panel.close()
   const first=active
   create('proof','测试')
   for(let i=0;i<65&&!current()?.loaded;i++)await new Promise(r=>setTimeout(r,100))
   if(!current()?.loaded)return false
   hub.split=first;layout()
   await new Promise(r=>setTimeout(r,200))
   close(active);hub.split=0;layout()
   create('')
   if(page()!=='home'||document.activeElement!==$('address'))return false
   close(active)
   return active===first&&current()?.loaded&&onSite()
 }}
}
