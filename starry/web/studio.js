const groups=[
 ['站点规则',{edit:'规则编辑',template:'模板库',check:'选择器检查',health:'配置体检'}],
 ['采集任务',{run:'运行站点',batch:'批量采集',retry:'补跑',history:'历史记录',download:'视频下载'}],
 ['导入与分享',{import:'导入配置',export:'导出配置',unpack:'导入站点包',pack:'打包站点',templateIn:'导入模板',templateOut:'导出模板',har:'HAR',probe:'接口识别'}],
 ['账号管理',{accounts:'账号列表',login:'手动登录',session:'导入登录态',primary:'设为主账号',cookies:'登录状态',refresh:'刷新登录',forget:'移除账号'}],
 ['计划任务',{tasks:'任务巡检',schedule:'创建计划',unschedule:'移除计划'}],
 ['数据与 AI',{search:'全文检索',dedupe:'重复检测',suggest:'AI 规则建议',expand:'AI 扩展查询'}]
]
const labels=Object.fromEntries('site 站点 file 本机文件 keyword 关键词 max-pages 页数上限 limit 数量上限 format 输出格式 delay 间隔秒数 jitter 随机延迟 concurrency 详情并发 auto-dedupe 跨次去重 no-cache 忽略缓存 dry-run 仅试跑 account 账号名 var 变量（每行一个名称=值） llm-expand 扩展查询 llm-expand-max 扩展数量 llm-profile 模型服务 llm-fields 抽取字段 llm-allow-content 允许发送网页内容 no-llm 禁用模型 extract 提取正文 show 样本数 check-system 核对系统任务 name 名称 kind 任务类型 frequency 执行频率 time 执行时间 weekdays 星期（MON,WED） days_of_month 日期（1,15） interval_hours 间隔小时 max_pages 页数 task 已保存的计划 cookie-file 本人登录态文件 primary 设为主账号 keep-existing 跳过同名站点 fixtures 样本目录 key 新站点标识 filter 网址过滤 url 公开网址 wait 等待秒数 query 查询内容 fields 字段（逗号分隔） rebuild 重建索引 threshold 相似度 max-items 比较上限 profile 模型服务 max-chars 页面字符上限 context 背景 max 数量 qn 清晰度编号 max-size-mb 大小上限MB no-scan 仅直链 index 候选序号 write 保存为新站点（可选）'.match(/\S+ \S+/g).map(s=>s.split(' ')))
const lists={kind:{crawl:'采集',retry:'补跑',refresh:'刷新登录'},frequency:{daily:'每天',weekly:'每周',monthly:'每月',hourly:'间隔小时'},profile:{local:'本机',cloud:'外部 API'},format:Object.fromEntries('csv jsonl sqlite xlsx both all mysql'.split(' ').map(x=>[x,x.toUpperCase()]))}
const hints={edit:'新建或修改规则。保存前自动校验并备份原文件。',template:'选择模板并设置新的站点标识。',health:'离线检查全部站点，无需联网。',run:'留空沿用站点配置。运行结果按配置写入，可从资料与研究导入。',batch:'按住 Ctrl 多选，最多 30 个站点。',login:'在系统浏览器完成登录后，回到这里点击「登录完成」。',session:'只导入自己的登录态，凭据保存在本机。',schedule:'创建 Windows 计划任务，关闭应用后仍会运行。',cookies:'Cookie 值自动遮蔽。',search:'选择 CSV 或 JSONL 建立本地索引。',dedupe:'本地检查重复记录，不覆盖源文件。',export:'导出到 ResearchData/Exports。分享前请核对自定义请求头。',har:'使用自己的 HAR 文件。留空站点标识时仅列出候选。',probe:'识别公开接口。留空站点标识时仅列出候选。',download:'仅保存有权下载的公开、未加密视频。'}
const $=id=>document.getElementById(id)
function el(tag,text='',cls=''){const e=document.createElement(tag);e.textContent=text;e.className=cls;return e}
function msg(text='',err=false){const e=$('feedback');e.textContent=text;e.hidden=!text;e.classList.toggle('error',err);if(text)e.scrollIntoView({block:'nearest'})}
function btn(text,fn,cls=''){const b=el('button',text,cls);b.onclick=async()=>{try{await fn()}catch(e){msg(e.message,true)}};return b}
function input(v='',kind='text'){const e=el('input');e.type=kind;e.value=v??'';return e}
function select(items,empty=''){const e=el('select');if(empty)e.add(new Option(empty,''));for(const [v,t] of Object.entries(items))e.add(new Option(t,v));return e}
function field(name,e){const l=el('label');l.append(el('span',name),e);return l}

export function createStudio(request){
 const api=(action,args={})=>request('studio',{action,...args})
 const dialog=$('studio'),form=$('forms'),bar=$('commands'),out=$('output')
 let data,site='',busy=false,changed=false,ready=false
 const reload=async()=>{data=await api('catalog');if(!Object.hasOwn(data.sites,site))site=Object.keys(data.sites)[0]}
 const leave=()=>!changed||confirm('放弃未保存的修改？')
 dialog.oncancel=e=>{if(!leave())e.preventDefault()}
 dialog.onclose=()=>{changed=false}
 dialog.querySelector('.close').onclick=()=>{if(leave())dialog.close()}
 async function job(tool,fields){
   if(busy)return
   busy=true
   const prev=[...bar.children],areas=[$('modules'),$('subtools'),form]
   areas.forEach(x=>x.inert=true)
   const login=btn('登录完成',()=>api('continue'),'primary');login.hidden=true
   bar.replaceChildren(el('span','执行中…'),login,btn('停止',()=>api('stop')))
   out.hidden=true;msg()
   try{
     await api('start',{tool,fields,approved:true})
     for(;;){
       await new Promise(r=>setTimeout(r,300))
       const info=await api('poll')
       login.hidden=!info.login;out.textContent=info.log;out.hidden=!info.log;out.scrollTop=out.scrollHeight
       if(!info.running){msg(info.ok?'已完成':'未完成，请查看下方记录。',!info.ok);return info}
     }
   }finally{busy=false;areas.forEach(x=>x.inert=false);bar.replaceChildren(...prev)}
 }
 async function show(key){
   if(busy||!leave())return
   form.oninput=null;changed=false;ready=false
   const [title,items]=groups.find(g=>key in g[1])
   $('modules').replaceChildren(...groups.map(([name,map],i)=>btn('0'+(i+1)+'　'+name,()=>show(Object.keys(map)[0]),key in map?'active':'')))
   $('channel').textContent='WORKSPACE　 /　 '+key.toUpperCase()
   $('toolTitle').textContent=title
   $('hint').textContent=hints[key]||'请核对所选对象和本机配置后执行。'
   $('subtools')?.remove()
   const tabs=el('div');tabs.id='subtools';$('hint').before(tabs)
   for(const [id,name] of Object.entries(items))tabs.append(btn(name,()=>show(id),key===id?'active':''))
   form.replaceChildren();bar.replaceChildren();out.hidden=true;msg();$('desk').scrollTop=0
   if(['edit','template'].includes(key)){await editor(key==='template');return}
   const grid=el('div','','grid'),more=el('details'),extra=el('div','','grid'),controls={}
   more.append(el('summary','更多选项 · 去重、账号与模型'),extra);form.append(grid)
   data.tools[key].forEach((k,i)=>{
     let e=input()
     if(k==='site'){e=select(data.sites,key==='history'?'全部站点':'');if(site)e.value=site
       if(key==='batch'){e.multiple=true;e.size=5}else e.onchange=()=>site=e.value}
     else if(k==='task')e=select(data.tasks)
     else if(k==='llm-profile')e=select(lists.profile,'沿用配置')
     else if(k in lists)e=select(lists[k],k==='format'?'沿用配置':'')
     else if(k==='time')e=input('09:00','time')
     else if(['file','fixtures','cookie-file'].includes(k)){
       e=btn('选择…',async()=>{const item=await request('choose',{kind:k==='fixtures'?'folder':'file'});if(item.token){e.value=item.token;e.textContent=item.name}})
     }else if(data.flags.includes(k)){e=input('1','checkbox');e.checked=['keep-existing','check-system'].includes(k)}
     else if(k==='var')e=el('textarea')
     controls[k]=e
     const target=i>=6&&['batch','run'].includes(key)?extra:grid
     target.append(field(labels[k]||k,e))
   })
   if(extra.children.length)form.append(more)
   if(key==='schedule'){
     const update=()=>{for(const [k,f] of Object.entries({weekdays:'weekly',days_of_month:'monthly',interval_hours:'hourly'}))controls[k].parentElement.hidden=controls.frequency.value!==f}
     controls.frequency.onchange=update;update()
   }
   bar.append(btn(items[key]+' →',async()=>{
     const args={}
     for(const [k,e] of Object.entries(controls)){
       if(e.parentElement.hidden)continue
       const v=e.multiple?[...e.selectedOptions].map(x=>x.value):e.type==='checkbox'?e.checked:e.value.trim()
       if(v)args[k]=v
     }
     if(!['health','tasks','history','accounts','cookies','search','dedupe'].includes(key)&&!confirm(items[key]+'　'+(args.site||args.name||args.task||args.url||'')+'\n'+$('hint').textContent+'\n若启用外部模型，会按采集配置发送内容并可能产生费用。'))return
     if((await job(key,args)).ok)await reload()
   },'primary'))
 }
 async function editor(template){
   let source='',revision,rule,raw=false,read
   const pick=select(template?data.templates:data.sites,template?'':'＋ 新建站点')
   if(!template&&site)pick.value=site
   const id=input(),panel=el('div'),yaml=el('textarea','','source')
   const top=el('div','','grid');top.append(field(template?'内置与本地模板':'选择站点',pick),field('站点标识',id));form.append(top,panel)
   form.oninput=e=>{if(e.target!==pick)changed=true}
   function draw(){
     panel.replaceChildren()
     if(raw){panel.append(yaml);return}
     const grid=el('div','','grid'),name=input(rule.name),urls=el('textarea'),pages=input(rule.max_pages,'number'),delay=input(rule.delay,'number'),path=input(rule.output),render=input('1','checkbox')
     render.checked=!!rule.render;urls.value=(rule.start_urls||[]).join('\n')
     grid.append(field('名称',name),field('起始网址 · 每行一个',urls),field('最大页数',pages),field('请求间隔（秒）',delay),field('输出位置',path),field('动态渲染',render))
     panel.append(grid)
     const listing=rule.list||{},container=input(listing.container),next=input(rule.next?.selector),unique=input((rule.unique_by||[]).join(','))
     const rows=el('div'),values=new Map()
     const choose=async(target,mode)=>{
       const info=await job('pick',{url:urls.value.split('\n')[0],mode,container:mode==='unique'?container.value:''})
       if(info.result){target.value=info.result.selector;changed=true}
     }
     function add(key='',value=''){
       const row=el('div','','schema'),k=input(key),s=input(typeof value==='string'?value:value.selector),a=input(value.attr)
       k.placeholder='字段名';s.placeholder='选择器';a.placeholder='属性'
       row.append(k,s,a,btn('点选',()=>choose(s,'unique')),btn('−',()=>{values.delete(row);row.remove();changed=true}))
       rows.append(row);values.set(row,()=>[k.value.trim(),s.value,a.value,key,value])
     }
     for(const [k,v] of Object.entries(listing.fields||{}))add(k,v)
     const line=el('div','','grid');line.append(field('列表容器',container),field('下一页选择器',next),field('去重字段（逗号分隔）',unique))
     panel.append(line,btn('点选容器',()=>choose(container,'pattern')),btn('＋ 字段',()=>{changed=true;add()}),rows)
     read=()=>{
       const copy=structuredClone(rule)
       for(const [k,e] of Object.entries({name,output:path,max_pages:pages,delay})){
         if(e.value)copy[k]=e.type==='number'?Number(e.value):e.value
         else delete copy[k]
       }
       if(urls.value.trim())copy.start_urls=urls.value.split('\n').map(x=>x.trim()).filter(Boolean)
       else delete copy.start_urls
       if(render.checked||'render' in copy)copy.render=render.checked
       if(next.value)copy.next={...copy.next,selector:next.value}
       else if(copy.next?.selector)delete copy.next
       if(unique.value||copy.unique_by)copy.unique_by=unique.value.split(',').map(x=>x.trim()).filter(Boolean)
       const fields=Object.create(null)
       for(const get of values.values()){
         const [k,s,a,old,v]=get()
         if(!k||Object.hasOwn(fields,k))throw Error('字段名不能为空或重复')
         if(k===old&&s===(typeof v==='string'?v:v.selector||'')&&a===(v.attr||'')){fields[k]=v;continue}
         const f=typeof v==='object'?{...v}:{}
         if(s)f.selector=s;else delete f.selector
         if(a)f.attr=a;else delete f.attr
         fields[k]=f
       }
       if(copy.list||container.value||values.size){
         copy.list={...listing,fields}
         if(container.value)copy.list.container=container.value
       }
       return copy
     }
   }
   const payload=()=>({site:id.value.trim(),revision,source,...(raw?{yaml:yaml.value}:{rule:read()})})
   async function load(){
     source=template?'':pick.value
     if(source)site=source
     const result=pick.value?await api(template?'template':'load',{site:pick.value}):{rule:{name:'',max_pages:1,delay:1},revision:data.revision}
     rule=result.rule;revision=result.revision;id.value=source||(template?pick.value+'_copy':'new_site')
     if(template)rule.output='data/'+id.value
     raw=changed=false;draw();ready=true;msg()
   }
   pick.onchange=async()=>{if(!leave()){pick.value=source;return}try{await load()}catch(e){msg(e.message,true)}}
   bar.append(btn('保存规则',async()=>{
     const fields=payload()
     await api('validate',fields)
     if(!confirm('保存站点 '+fields.site+'？原文件会自动备份。'))return
     await api('save',{...fields,approved:true});site=fields.site;changed=false;await reload();await show('edit');msg('已保存 '+site)
   },'primary'),btn('校验',async()=>{await api('validate',payload());msg('配置校验通过')}),btn('表单 / YAML',async()=>{
     const data=await api('format',payload());rule=data.rule;yaml.value=data.yaml;raw=!raw;draw()
   }),btn('自动识别',async()=>{
     if(raw)throw Error('请先切回表单')
     const copy=read()
     const info=await job('detect',{url:copy.start_urls?.[0],render:!!copy.render})
     if(info.result&&confirm('用识别结果替换列表和翻页规则？')){delete copy.next;rule={...copy,...info.result};draw();changed=true}
   }))
   if(!template)bar.append(btn('移除',async()=>{
     if(!source||source!==id.value)throw Error('请先选择已保存的站点')
     if(!confirm('从配置移除 '+source+'？'))return
     await api('delete',{site:source,source,revision,rule:{},approved:true});changed=false;await reload();await show('edit')
   }))
   await load()
 }
 return {ready:()=>ready,open:async()=>{dialog.showModal();if(!busy){await reload();await show('edit',true)}},
   check:async()=>{await show('health');return (await job('health',{})).ok}}
}
