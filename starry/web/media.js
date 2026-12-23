const $=id=>document.getElementById(id)
function node(tag,text,action){
 const el=document.createElement(tag)
 if(text!==undefined)el.textContent=text
 if(action)el.onclick=action
 return el
}
const button=(name,fn)=>node('button',name,fn)
const wait=n=>new Promise(resolve=>setTimeout(resolve,n))
function clock(s){
 return [Math.floor(s/3600),Math.floor(s/60)%60,Math.floor(s%60)].map(n=>String(n).padStart(2,'0')).join(':')
}
function encode(bytes){
 let s=''
 for(let i=0;i<bytes.length;i+=32768)s+=String.fromCharCode(...bytes.subarray(i,i+32768))
 return btoa(s)
}
function safeURL(text){
 try{
   const u=new URL(text)
   if(!['https:','http:'].includes(u.protocol)||u.username||u.password)return ''
   u.search=u.hash='';return u.href
 }catch{return ''}
}
export function browserHub({tabs,current,activate,close,create,send,display,layout,notify}){
 const panel=$('hub'),previous=JSON.parse(localStorage.sessionTabs||'[]'),downloads=new Map()
 let suspended=false
 let filter='',started=false
 function save(){
   if(suspended)return
   const list=[...tabs.values()].map(t=>({url:safeURL(t.url),group:t.group||''})).filter(t=>t.url)
   if(list.length)started=true
   if(started)localStorage.sessionTabs=JSON.stringify(list)
 }
 function render(){
   const names=new Set([...tabs.values()].map(t=>t.group).filter(Boolean))
   if(!names.has(filter))filter=''
   $('groups').replaceChildren(...['',...names].map(name=>{
     const b=button(name||'全部',()=>{filter=name;render()})
     if(filter===name)b.className='primary'
     return b
   }))
   $('tabRows').replaceChildren()
   for(const [id,t] of tabs){
     if(filter&&filter!==t.group)continue
     const row=node('div'),group=node('input')
     group.placeholder='分组';group.maxLength=12;group.value=t.group||''
     group.onchange=()=>{t.group=group.value.trim();display();render()}
     row.append(button(t.title||t.url||'新标签页',()=>{panel.close();activate(id)}),group)
     if(t.url&&current()?.url&&current()!==t){
       row.append(button(hub.split===id?'取消分屏':'左右分屏',()=>{
         hub.split=hub.split===id?0:id;panel.close();layout()
       }))
     }
     row.append(button('×',()=>{close(id);render()}))
     $('tabRows').append(row)
   }
   $('visits').replaceChildren(...[...new Set(JSON.parse(localStorage.recent||'[]'))].map(url=>button(url,()=>{
     panel.close();create(url)
   })))
   $('restore').disabled=!previous.length
 }
 const hub={split:0,save,resume(){suspended=false},open(key){
   render();panel.showModal()
   if(key)$((key==='J'?'downloads':'visits')).scrollIntoView()
 },download(id,value){
   const [state,bytes,total,name]=value.split('|')
   downloads.set(id,{state,bytes,total,name})
   $('downloads').replaceChildren()
   for(const [n,d] of [...downloads].reverse()){
     const row=node('div'),size=(Number(d.bytes)/1048576).toFixed(1)+' MB'
     const label=d.state==='Completed'?'已完成':d.state==='Interrupted'?'已中断':d.total>0?Math.floor(100*d.bytes/d.total)+'%':'下载中'
     row.append(node('span',d.name+'　'+label+' · '+size))
     if(d.state==='InProgress')row.append(button('取消',()=>send('cancel','',n)))
     $('downloads').append(row)
   }
   if(state==='Completed')notify('下载完成 · '+name)
 }}
 $('hubButton').onclick=()=>hub.open()
 $('restore').onclick=()=>{
   const available=10-tabs.size
   if(!available){notify('请先关闭一些标签');return}
   panel.close()
   for(const t of previous.splice(0,available))if(safeURL(t.url))create(safeURL(t.url),t.group)
 }
 $('clearRecent').onclick=()=>{
   suspended=true;previous.length=0;localStorage.removeItem('sessionTabs')
   localStorage.recent='[]';$('history').replaceChildren()
   window.dispatchEvent(new Event('historyclear'));render()
 }
 return hub
}

export function mediaDesk({tabs,current,request,notify,bridge,begin,activate},addFile){
 const jobs=new Map(),screen=$('surface'),tools=$('transport')
 let serial=0,active=null,scaling=false
 function scalingView(enable){
   if(scaling===enable)return
   scaling=enable
   document.body.classList.toggle('cinema',enable)
   bridge.postMessage(enable?'video:on':'video:off')
 }
 function native(op,bytes,arg=0){
   const key=String(++serial)
   return new Promise((resolve,reject)=>{
     const timer=setTimeout(()=>{jobs.delete(key);reject(Error('系统处理超时'))},90000)
     jobs.set(key,value=>{
       clearTimeout(timer)
       if(value==='!error')reject(Error('系统无法处理，请检查文件格式和 Windows 语言包。'))
       else resolve(value)
     })
     bridge.postMessage('media:'+key+':'+op+':'+arg+':'+encode(bytes))
   })
 }
 function receive(key,value){jobs.get(key)?.(value);jobs.delete(key)}
 function status(t,message){t.status=message;if(t===active)$('mediaStatus').textContent=message}
 function action(t,fn){
   return async()=>{
     if(t.busy)return
     t.busy=true
     try{await fn()}catch(e){status(t,e.message)}finally{t.busy=false}
   }
 }
 function chapters(t,items){
   if(t.items!==items){t.outline=null;if(t===active)renderOutline(t)}
   t.items=items
   t.text=items.map(x=>clock(x.time)+' '+x.text).join('\n');t.loaded=!!t.text
   if(t!==active)return
   $('outline').hidden=!items.length
   $('chapters').replaceChildren(...items.slice(0,400).map(x=>button(clock(x.time)+'  '+x.text,()=>{
     t.player.currentTime=x.time;t.player.play().catch(()=>{})
   })))
 }
 function describe(t,text){
   t.text=text.trim();t.loaded=!!t.text
   status(t,t.loaded?t.text.length+' 字 · 可加入研究':'没有识别到文字')
   if(t===active)$('chapters').replaceChildren(node('p',t.text.slice(0,900)))
 }
 async function outline(t){
   const items=t.items,step=Math.max(1,Math.ceil(items.length/10)),starts=[],parts=[]
   for(let i=0;i<items.length;i+=step){
     starts.push(items[i].time)
     parts.push(items.slice(i,i+step).map(c=>c.text).join(' ').slice(0,480))
   }
   const {titles}=await request('chapters',{parts})
   t.outline=titles.map((text,i)=>({time:starts[i],text}))
   if(t===active)renderOutline(t)
   status(t,'本机 AI 章节 · 点击标题跳转')
 }
 function renderOutline(t){
   $('outlineList').replaceChildren(...(t.outline||[]).map(c=>button(clock(c.time)+'　'+c.text,()=>{
     t.player.currentTime=c.time;t.player.play().catch(()=>{})
   })))
 }
 async function transcribe(t){
   if(t.file.size>96*1024*1024||t.player.duration>1200)throw Error('本机转写限 96 MB、20 分钟以内，可加载 SRT 或 VTT 字幕。')
   status(t,'解码音轨…')
   const audio=new OfflineAudioContext(1,1,16000)
   const sound=await audio.decodeAudioData(await t.file.arrayBuffer())
   const samples=sound.getChannelData(0),items=[]
   for(let pos=0;pos<samples.length;pos+=320000){
     if(t.closed)return
     const chunk=samples.subarray(pos,pos+320000)
     const pcm=Int16Array.from(chunk,n=>Math.round(Math.max(-1,Math.min(1,n))*32767))
     status(t,'本机转写 · '+clock(pos/16000)+' / '+clock(sound.duration))
     const {text}=await request('transcribe',{content:encode(new Uint8Array(pcm.buffer))})
     if(text)items.push({time:pos/16000,text})
   }
   if(!items.length)throw Error('未识别出语音，可手动加载字幕。')
   chapters(t,items);status(t,'已按 20 秒分段 · 点击文字定位')
 }
 async function subtitles(t,file){
   if(file.size>2000000)throw Error('字幕请控制在 2 MB 内')
   const cues=[],text=(await file.text()).replace(/\r/g,'')
   const seconds=v=>v.replace(',','.').split(':').reduce((s,n)=>s*60+Number(n),0)
   for(const section of text.split(/\n\s*\n/)){
     const match=section.match(/([\d:.,]+)\s+-->\s+([\d:.,]+).*\n([\s\S]+)/)
     if(!match)continue
     const time=seconds(match[1]),end=seconds(match[2])
     if(end>time&&time>=0&&Number.isFinite(end))cues.push({time,end,text:match[3].trim()})
   }
   if(!cues.length)throw Error('未找到可用字幕')
   const track=t.track||(t.track=t.player.addTextTrack('subtitles','本地字幕'))
   track.mode='showing'
   for(const cue of [...track.cues])track.removeCue(cue)
   for(const c of cues)track.addCue(new VTTCue(c.time,c.end,c.text))
   chapters(t,cues);status(t,cues.length+' 条字幕 · 点击定位')
 }
 function frame(t){
   const img=t.player||t.img
   const w=img.videoWidth||img.naturalWidth,h=img.videoHeight||img.naturalHeight
   if(!w||!h)throw Error('请先等待画面加载')
   const canvas=node('canvas'),scale=Math.min(1,3000/Math.max(w,h))
   canvas.width=w*scale;canvas.height=h*scale
   canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height)
   return canvas
 }
 async function scan(t){
   const png=await new Promise(resolve=>frame(t).toBlob(resolve))
   status(t,'正在识别文字…')
   describe(t,await native('ocr',new Uint8Array(await png.arrayBuffer())))
 }
 function playback(t){
   const v=t.player=node('video')
   v.controls=true;v.src=t.src;v.playsInline=true
   const key='position:'+t.file.name+':'+t.file.size+':'+t.file.lastModified
   v.onloadedmetadata=()=>{
     const last=Number(localStorage.getItem(key))
     if(last>0&&last<v.duration-3)v.currentTime=last
     status(t,clock(v.duration)+' · 本地播放')
   }
   v.onpause=()=>{if(!v.ended)localStorage.setItem(key,String(v.currentTime))}
   v.onerror=()=>status(t,'当前系统无法解码此文件，请尝试其他格式。')
   v.onended=()=>{
     localStorage.removeItem(key)
     const queue=[...tabs].filter(([,item])=>item.player)
     const next=queue[queue.findIndex(([,item])=>item===t)+1]
     if(next&&t===active){activate(next[0]);next[1].player.play().catch(()=>{})}
   }
   const speed=node('select')
   for(const rate of [0.5,0.75,1,1.25,1.5,2,3])speed.add(new Option(rate+'×',rate,false,rate===1))
   speed.onchange=()=>v.playbackRate=Number(speed.value)
   t.controls=[speed,button('无边框全屏',()=>scalingView(true)),button('画中画',action(t,async()=>document.pictureInPictureElement?document.exitPictureInPicture():v.requestPictureInPicture())),
     button('截图',action(t,async()=>{
       const a=node('a');a.href=frame(t).toDataURL();a.download='STARRY-'+Math.floor(v.currentTime)+'.png';a.click()
     })),button('识别画面',action(t,()=>scan(t)))]
   t.view=v
 }
 async function pdf(t,index){
   if(index<0||index>=(t.count||1))return
   status(t,'读取第 '+(index+1)+' 页…')
   const result=await native('pdf',new Uint8Array(await t.file.arrayBuffer()),index)
   const [count,image,...text]=result.split('|')
   t.count=Number(count);t.index=index;t.img.src='data:image/png;base64,'+image
   t.pages.set(index,text.join('|'))
   t.pager.textContent=(index+1)+' / '+count
   describe(t,[...t.pages].sort(([a],[b])=>a-b).filter(([,s])=>s.trim()).map(([i,s])=>'第 '+(i+1)+' 页 '+s).join('\n'))
   status(t,'已读取 '+t.pages.size+' / '+count+' 页 · 仅分析已读取页')
 }
 async function prepare(t){
   const ext=t.ext,file=t.file
   if(/^(mp4|m4v|webm|mkv|mov|mp3|m4a|ogg|wav|flac|aac)$/.test(ext))playback(t)
   else if(/^(png|jpe?g|webp|gif|bmp|pdf)$/.test(ext)){
     const img=t.img=t.view=node('img')
     img.alt=t.title
     let zoom=1
     const resize=step=>{zoom=Math.max(.5,Math.min(4,zoom+step));img.style.width=zoom*100+'%';img.style.maxHeight=zoom*100+'%'}
     t.controls=[button('−',()=>resize(-.25)),button('＋',()=>resize(.25))]
     if(ext==='pdf'){
       t.pages=new Map();t.pager=node('span')
       t.controls.unshift(button('上一页',action(t,()=>pdf(t,t.index-1))),t.pager,button('下一页',action(t,()=>pdf(t,t.index+1))))
       await pdf(t,0)
     }else{
       img.src=t.src
       t.controls.push(button('识别文字',action(t,()=>scan(t))))
       status(t,'本地图片 · 可识别文字')
     }
   }else if(['csv','xlsx'].includes(ext)){
     const data=await request('sheet',{name:t.title,content:encode(new Uint8Array(await file.arrayBuffer()))})
     const table=t.view=node('table')
     for(const row of data.rows){
       const tr=node('tr');tr.append(...row.map(v=>node('td',v)));table.append(tr)
     }
     t.text=data.rows.map(r=>r.join('　')).join('\n');t.loaded=true
     status(t,'预览前 300 行 × 48 列 · 第一张表')
   }else{
     let text=await file.text()
     if(ext==='json')try{text=JSON.stringify(JSON.parse(text),null,2)}catch{}
     t.text=text;t.loaded=!!text.trim();t.view=node('pre',text)
     status(t,text.length+' 字 · 纯文本')
   }
 }
 async function open(files){
   if(document.querySelector('dialog[open]'))return
   let first
   for(const file of files){
     const ext=file.name.split('.').pop().toLowerCase()
     if(['srt','vtt'].includes(ext)&&active?.player){const t=active;await action(t,()=>subtitles(t,file))();continue}
     if(!/^(mp4|m4v|webm|mkv|mov|mp3|m4a|ogg|wav|flac|aac|png|jpe?g|webp|gif|bmp|pdf|txt|md|json|html?|csv|xlsx)$/.test(ext)){notify('暂不支持 '+file.name);continue}
     const cap=ext==='pdf'?22:/^(txt|md|json|html?|csv|xlsx)$/.test(ext)?2:Infinity
     if(file.size>cap*1048576){notify('此格式预览上限 '+cap+' MB');continue}
     const t={file,ext,title:file.name,src:URL.createObjectURL(file),status:'正在打开…',controls:[]}
     if(!addFile(t)){dispose(t);break}
     first??=t
     await action(t,()=>prepare(t))()
     if(active===t)show(t)
   }
   if(first?.player&&!first.closed){
     const entry=[...tabs].find(([,t])=>t===first)
     if(entry){activate(entry[0]);first.player.play().catch(()=>{})}
   }
 }
 function show(t){
   if(scaling)scalingView(false)
   if(active!==t)active?.player?.pause()
   active=t
   if(!t)return
   $('mediaTitle').textContent=t.title;status(t,t.status)
   screen.replaceChildren(t.view||node('p','等待文件加载'))
   screen.className=t.player?'movie':t.img?'picture':'document'
   tools.replaceChildren(...t.controls,button('净览 · Esc',()=>document.body.classList.toggle('cinema')))
   $('subs').hidden=$('transcribe').hidden=!t.player
   $('transcribe').onclick=action(t,()=>transcribe(t))
   $('subs').onclick=()=>$('subPick').click()
   $('outline').hidden=!t.items?.length
   $('outline').onclick=action(t,()=>outline(t))
   renderOutline(t)
   $('mediaThink').onclick=()=>{
     if(!t.loaded){status(t,'请先识别文字、加载字幕或转写语音');return}
     $('need').value=$('localQuestion').value.trim()||'每份资料用一句话概括，保留原文中出现的数字或时间，每行结尾引用对应编号。';begin(true)
   }
   $('queue').replaceChildren(...[...tabs].filter(([,x])=>x.file).map(([id,x])=>{
     const b=button(x.title,()=>activate(id));if(x===t)b.className='selected';return b
   }))
   $('chapters').replaceChildren()
   if(t.items)chapters(t,t.items)
   else if(t.img&&t.text)$('chapters').append(node('p',t.text.slice(0,900)))
 }
 function dispose(t){
   t.closed=true;t.player?.pause();URL.revokeObjectURL(t.src)
   if(active===t){active=null;screen.replaceChildren();tools.replaceChildren()}
   else if(active)show(active)
 }
 $('openFiles').onclick=()=>$('filePick').click()
 $('filePick').onchange=e=>{open([...e.target.files]);e.target.value=''}
 $('subPick').onchange=e=>{
   const t=active,file=e.target.files[0]
   if(t?.player&&file)action(t,()=>subtitles(t,file))()
   e.target.value=''
 }
 document.addEventListener('dragover',e=>{
   if(e.dataTransfer.types.includes('Files')){e.preventDefault();document.body.classList.add('dropping')}
 })
 document.addEventListener('dragleave',e=>{if(!e.relatedTarget)document.body.classList.remove('dropping')})
 document.addEventListener('drop',e=>{
   e.preventDefault();document.body.classList.remove('dropping');open([...e.dataTransfer.files])
 })
 document.addEventListener('keydown',e=>{if(e.key==='Escape'){scalingView(false);document.body.classList.remove('cinema')}})
 request('magpie').then(d=>$('magpie').hidden=!d.available).catch(()=>{})
 $('magpie').onclick=async()=>{
   try{
     const t=active
     if(!t)return
     if(!(await request('magpie',{start:true})).available)throw Error('找不到 Magpie')
     if(active!==t)return
     scalingView(true)
   }catch(e){notify(e.message)}
 }
 return {show,dispose,receive,async verify(){
   const file=new File(['名称,状态\n轨道数据,完成\n地面站,在线'],'观测.csv')
   await open([file])
   return active?.loaded&&screen.querySelectorAll('tr').length===3
 }}
}
