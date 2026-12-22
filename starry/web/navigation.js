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
 const onSite=()=>page()==='browser'&&current()?.url
 const pinned=()=>!active||!['home','browser'].includes(page())
 function pageChanged(next,fromTab){
   if(!fromTab&&next!=='browser')active=0
   $('address').blur()
   display()
 }
 $('plus').onclick=()=>create('')
 $('side').onclick=()=>{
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
   send('show',[r.x,r.y,r.width,r.height,innerWidth,innerHeight].map(Math.round).join(','))
 }
 new ResizeObserver(layout).observe($('viewport'))
 new MutationObserver(layout).observe(document.body,{subtree:true,attributes:true,attributeFilter:['open']})
 function display(){
   const name=({factory:'采集任务',archive:'资料与研究'})[page()]||'新标签页'
   const home=button('✦　'+name,()=>activate(0),'STARRY 首页')
   home.className='tab homeTab'+(pinned()?' active':'')
   $('tabs').replaceChildren(home)
   for(const [id,t] of tabs){
     const item=document.createElement('div')
     item.className='tab'+(id===active?' active':'')
     const b=button(t.title||t.url||'新标签页',()=>activate(id),t.url)
     b.onauxclick=e=>{if(e.button===1)close(id)}
     item.append(b,button('×',()=>close(id),'关闭标签'))
     $('tabs').append(item)
   }
   $('tabs').querySelector('.active')?.scrollIntoView({block:'nearest',inline:'nearest'})
   for(const id of ['bookmark','back','forward','reload'])$(id).disabled=!onSite()
   $('side').setAttribute('aria-expanded',!!onSite()&&!$('panes').classList.contains('collapsed'))
   if(document.activeElement!==$('address'))$('address').value=current()?.url||''
   $('bookmark').textContent=marks.includes(current()?.url)?'★':'☆'
   $('browserState').textContent=current()?.state||'仅读取公开网址，不传递登录态'
   $('history').replaceChildren()
   for(const u of [...new Set([...marks,...recent])])$('history').append(button((marks.includes(u)?'★ ':'')+u,()=>navigate(u),u))
   layout()
 }
 function activate(id){
   active=id
   go(current()?.url?'browser':'home',undefined,true)
   if(!current()?.url)$('address').focus()
 }
 function close(id){
   lastClosed=tabs.get(id)?.url||'';send('close','',id);tabs.delete(id)
   if(id===active)activate([...tabs.keys()].pop()||0);else display()
 }
 function create(url){
   if(tabs.size>=10){alert('最多打开 10 个网页标签，请先关闭一个。');return}
   const id=++serial;tabs.set(id,{url,title:'',state:url?'正在加载…':''})
   send('create','',id);activate(id)
 }
 function navigate(url){
   if(!current())return create(url)
   Object.assign(current(),{url,state:'正在加载…'})
   if(current().ready)send('go',encode(url))
   activate(active)
 }
 function key(k){
   if(k==='T')create('')
   if(k==='W'&&active)close(active)
   if(k==='L'){$('address').focus();$('address').select()}
   if(k==='K')$('menu').click()
 }
 bridge.addEventListener('message',({data})=>{
   if(typeof data!=='string'||!data.startsWith('tab:'))return
   const [,num,op,raw]=data.split(':'),id=Number(num),t=tabs.get(id),v=decode(raw)
   if(!t)return
   if(op==='ready'){t.ready=true;if(t.url)send('go',encode(t.url),id)}
   if(op==='new'&&id===active&&onSite())return create(v)
   if(op==='key')return key(v)
   if(op==='url'&&/^https?:/.test(v))t.url=v
   if(op==='title')t.title=v.slice(0,60)
   if(op==='loaded'||op==='failed'){
     t.loaded=op==='loaded';t.state=t.loaded?'公开页面 · 不使用浏览器登录态':'网页加载失败，请检查网址或网络'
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
 $('selection').onclick=()=>send('select')
 $('browserOptions').onclick=()=>$('options').click()
 $('browserModel').onclick=()=>$('settings').click()
 async function settings(){
   const mode=$('provider').value,d=await request('model',{mode})
   $('server').value=d.endpoint||(mode==='local'?'http://127.0.0.1:11434/v1':'')
   $('engine').value=d.model;$('secret').value=''
   $('modelState').textContent=d.saved?'已加密保存。重新保存时请再次填写密钥。':'支持 OpenAI 兼容服务。本机模式需要已运行的模型服务。'
 }
 $('settings').onclick=()=>{$('provider').value=$('mode').value==='cloud'?'cloud':'local';$('models').showModal();settings()}
 $('models').onclose=()=>$('searchKey').value=$('secret').value=''
 $('provider').onchange=settings
 for(const [id,op] of [['testModel','testModel'],['saveModel','configure']])$(id).onclick=async()=>{
   const mode=$('provider').value
   if(op==='testModel'&&mode==='cloud'&&!confirm('向已保存服务发送测试请求？'))return
   try{
     const data=await request(op,{mode,endpoint:$('server').value,model:$('engine').value,key:$('secret').value,approved:true})
     $('secret').value='';$('mode').value=mode;$('modelState').textContent=data.text||'已保存，下一次采集将使用此模型。'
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
   if(e.ctrlKey&&['t','w','l'].includes(e.key.toLowerCase())&&!document.querySelector('dialog[open]')){
     e.preventDefault();if(e.shiftKey&&e.key.toLowerCase()==='t'&&lastClosed)create(lastClosed);else key(e.key.toUpperCase())
   }
 })
 $('saveSearch').onclick=async()=>{
   try{await request('configure',{mode:'web',key:$('searchKey').value});$('modelState').textContent=$('searchKey').value?'全网搜索已配置':'全网搜索已停用'}
   catch(e){$('modelState').textContent=e.message}
   finally{$('searchKey').value=''}
 }
 return {create,layout,pageChanged,async verify(){
   create('proof')
   for(let i=0;i<65&&!current()?.loaded;i++)await new Promise(r=>setTimeout(r,100))
   if(!current()?.loaded||current().title!=='STARRY TEST')return false
   const first=active
   create('')
   if(page()!=='home'||document.activeElement!==$('address'))return false
   close(active)
   return active===first&&current()?.loaded&&onSite()
 }}
}
