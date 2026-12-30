import {sceneViewer} from "/scenes.js";
import {marked} from "/marked.js";

const $ = selector => document.querySelector(selector);
const $$ = selector => Array.from(document.querySelectorAll(selector));
function el(tag,cls,text) {
  const n = document.createElement(tag);
  if (cls) n.className=cls;
  if (text != null) n.textContent=text;
  return n;
}
const paths={
  plus:'M12 5v14M5 12h14',close:'M6 6l12 12M6 18L18 6',up:'M12 20V4M5 11l7-7 7 7',
  external:'M6 18L18 6M6 6h12v12', down:'M6 9l6 6 6-6',
  stop:'M6 6h12v12H6z', check:'M4 13l5 5L20 6',
  layers:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  message:'M20 12a8.5 8.5 0 0 1-12 8l-5 1 1-5A8.5 8.5 0 1 1 20 12Z',
  sidebar:'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2zM9 3v18',
  code:'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
  globe:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M3 12h18M12 3C6 9 6 15 12 21 18 15 18 9 12 3',
  search:'M17 10.5A6.5 6.5 0 1 1 4 10.5a6.5 6.5 0 1 1 13 0M15.5 15.5L21 21',
  cpu:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3',
  sliders:'M3 7h4m4 0h10M3 17h10m4 0h4M7 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0M13 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  spark:'M10 4q1 7 8 8-7 1-8 8-1-7-8-8 7-1 8-8M19 2v6M16 5h6',
  copy:'M9 9h12v12H9zM15 5V3H3v12h2',trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7'
};
function svgChild(tag,attrs){
  const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs)) n.setAttribute(k,v);
  return n;
}
function icon(name){
  const s=svgChild('svg',{viewBox:'0 0 24 24',class:'icon','aria-hidden':true});
  s.append(svgChild('path',{d:paths[name]}));return s;
}
$$('[data-icon]').forEach(n=>n.prepend(icon(n.dataset.icon)));
for(let i=0;i<19;i++){
  const a=i*6;
  $('#terrain').append(svgChild('path',{d:'M-5 '+(28+a)+' C75 '+(4+a*1.4)+' 45 '+(159-a*.24)+' 138 '+(96+a*.67)+' S230 '+(41+a*1.5)+' 277 '+(13+a*.67),fill:'none',stroke:'#62ad92','stroke-width':.9}));
}
const local = (dest)=>location.protocol+'//'+location.hostname+':'+dest;
function link(n,dest){n.href=local(dest);n.target='_blank';n.rel='noopener noreferrer';n.append(icon('external'));return n}
$$('[data-to]').forEach(n=>link(n,n.dataset.to));
function random(bytes){return Array.from(crypto.getRandomValues(new Uint8Array(bytes)),n=>n.toString(16).padStart(2,'0')).join('')}
const client=localStorage.getItem('pi-browser')||random(32);
localStorage.setItem('pi-browser',client);
const modes={
  geo:{
    icon:'globe', title:['今天想','探索什么？'],description:'检索影像，组合遥感模型，在任务中心查看结果。',
    hint:'描述你想查找的影像，或粘贴任务编号…',tools:'技能与工具',
    intro:'Pi 按问题选择工具。推理任务会提交到本机任务中心，停止对话不会撤回已提交的作业。',
    actions:[
      ['筛选低云样本','Sen1Floods11 · 影像质量','请实际查询本机 GeoNeMo 数据目录，找到 Sen1Floods11 扩展验证集，再检索有有效标注、云量不超过 5%、可见地表至少 90% 的样本。请给出匹配总数和两个示例的编号、云量与可见地表比例。检索只取两条。','quality'],
      ['查看样本分布','基准库 · 数据集概览','请查询本地基准样本库，按数据集列出样本数、有效标注数和数据划分，最后给出样本总数。','catalog'],
      ['回溯分割结果','TESSERA · SAM 2.1','只读查询任务中心中最近一条成功且有分割父任务的 TESSERA 记录。核实上游模型、联合区域有效格数和 10 月 9 日分割面积。没有符合条件的任务就说明缺少什么。','tessera']
    ]
  },
  chat:{
    icon:'message',title:['今天想','聊点什么？'],description:'和本地 Qwen4 对话。此模式不读取样本库，也不调用工具。',
    hint:'输入问题，或粘贴想整理的文本…',tools:'自由对话',intro:'当前模式只使用会话上下文。查询本机数据请切换到 GeoNeMo。',
    actions:[
      ['解析概念','影像分析','通俗解释 SAR 与光学影像各自的优势和局限。'],
      ['设计实验','模型评估','怎么设计实验来比较两种遥感切片检索模型？请给出评估指标。'],
      ['梳理思路','流程规划','帮我整理一个洪涝遥感监测的数据准备清单。']
    ]
  },
  draft:{
    icon:'code',title:['一起','写点代码'],description:'Pi 可以读取和更新这份草稿。请先检查修改，再复制到项目。',
    hint:'描述你希望 Pi 如何编写或修改这份代码…',tools:'2 个工具',intro:'工具只读写当前会话的一份文本草稿。没有主机文件、终端或代码执行权限。',
    actions:[
      ['修复 IoU 函数','Python · 生成示例草稿','先读草稿，修正 IoU 分母漏算的假阴性。并集为空时返回 None。请写回草稿，并简短说明。',null,'def iou(tp, fp, fn):\n    return tp / (tp + fp)\n'],
      ['生成 NDWI 函数','Python · NumPy','在草稿中编写一个用 NumPy 根据绿光和近红外数组计算 NDWI 的函数，分母为零时返回 NaN。'],
      ['检查草稿','仅阅读 · 给出建议','请读草稿，指出可能的错误和边界情况，先不要修改。']
    ]
  }
};
const capabilities={groups:{},maps:[],skills:[]};
const names={read_skill:"读取 Skill",tool_search:"查找工具",read_mcp_resource:"读取 MCP 资源",list_mcp_resources:"列出 MCP 资源",sample_catalog:'数据目录',sample_search:'样本检索',earth_result:'任务结果',earth_sites:'观测点位',read_draft:'读取草稿',write_draft:'更新草稿'};
const qi=$('#question'), editor=$('#editor'), draft=$('#draft'), thread=$('#thread'), main=$('#page'), dialog=$('#info');
let uid,mode,turns=[],historyList=[],active=null,status={},noticeTimer,opening=false;
let draftSaved='',backend='lora';
const engines={
  lora:{title:'Pi LoRA',device:'Vulkan',desc:'GGUF · Pi 适配器',short:'Pi'},
  fastflow:{title:'FastFlowLM',device:'HIP EP 0.5.7',desc:'AMD INT4 · 原版模型',short:'HIP'}
};
const scenePanel=sceneViewer(el,svgChild,prompt=>{if(!active){qi.value=prompt;sync();qi.focus()}},qi,capabilities,()=>!!active);
const otherExamples=[
  ['海岛时序分析','语义检索 · 掩膜 · 联合特征','从五景中按画面检索一个独立小岛。对同一位置用光谱候选框提取五期掩膜，以掩膜为区域，做一张五期联合编码的像元特征相似度热图。自己选模型，展示影像、面积与任务。','sam'],
  ['低云水体提取','质量筛选 · 分割评估','从 Sen1Floods11 扩展验证集里按质量挑出可见地表比例最高的4组低云样本。根据质量结果自主选取合适的方法提取水体，给我筛选依据、IoU 和图。','quality'],
  ['跨日期检索','以图搜图 · 概念分割','以 10 月 4 日 r6528 c9344 的光学图为参考，用 DINOv3 找同一位置其余四期，取最相似那一期的切片交给 SAM 3，用英文 island 纯文本分割，只做命中的那一天。','dinov3']
];
let examplesAlt=false;
$('#cycle').onclick=()=>{examplesAlt=!examplesAlt;resetMode()};
$('#dialog .head button').onclick=()=>$('#dialog').close();
async function discover(){
  const res=await fetch('/api/capabilities');
  if(!res.ok)throw new Error("能力列表尚未加载");
  Object.assign(capabilities,await res.json());
  Object.assign(names,...Object.values(capabilities.groups));
}
function notice(text){
  clearTimeout(noticeTimer);$('#notice').textContent=text;$('#notice').hidden=false;
  noticeTimer=setTimeout(()=>$('#notice').hidden=true,4300);
}
function show(title,...nodes){
  $('.head h2').textContent=title;$('.body').replaceChildren(...nodes);dialog.showModal();
}
$('.head button').onclick=()=>dialog.close();
dialog.onclick=e=>{if(e.target===dialog)dialog.close()};
$('#tools').onclick=()=>{
  if(mode==='geo'){
    const nodes=[el('p','',modes.geo.intro)];
    for(const [group,items] of Object.entries({...capabilities.groups,Skill:Object.fromEntries(capabilities.skills.map(n=>[n,'']))})){
      const detail=el('details','abilities');
      detail.append(el('summary','',group+' · '+Object.keys(items).length));
      for(const [name,title] of Object.entries(items)){
        const row=el('div');row.append(el('span','',title),el('code','',name.replace('mcp__core__','')));detail.append(row);
      }
      nodes.push(detail);
    }
    show("GeoNeMo 技能与工具",...nodes);return;
  }
  const tools=Object.keys(names).filter(k=>mode==='geo'? !k.endsWith('draft'):mode==='draft'&&k.endsWith('draft'));
  show('当前会话权限',el('p','',modes[mode].intro),...tools.map(k=>{
    const n=el('div');n.append(el('strong','',names[k]),el('code','',k));return n;
  }));
};
function online(id){return !!(id==='fastflow'?status.fastflow:status.model)}
function showEngine(){
  const engine=engines[backend],btn=$('#status');
  btn.className=online(backend)?'online':'offline';
  btn.title=engine.title+' · '+(online(backend)?'在线':'离线')+' · 点击切换后端';
  btn.dataset.short=engine.short;
  $('.modelName span').textContent='· '+engine.title;
  $('.machine small').textContent='本地推理 · '+engine.device;
}
async function refresh(){
  try{const res=await fetch('/api/status'); status=await res.json()}catch{status={}}
  showEngine();
}
$('#status').onclick=async()=>{
  await refresh();
  if(dialog.open)return;
  const choices=Object.entries(engines).map(([id,engine])=>{
    const btn=el('button','engineChoice'),label=el('span'),selected=id===backend;
    btn.dataset.backend=id;
    btn.setAttribute('aria-pressed',String(selected));
    label.append(el('strong','',engine.title+' · '+engine.device),el('small','',engine.desc));
    btn.append(label,el('span','state',!online(id)?'离线':selected?'当前使用':turns.length?'新对话':'选用'));
    btn.disabled=selected||!online(id)||!!active||opening;
    btn.onclick=()=>{
      if(active||opening||!online(id))return;
      if(turns.length){
        if(!canLeave())return;
        newSession(mode,true,id);
      }else{backend=id;showEngine()}
      dialog.close();qi.focus();
    };
    return btn;
  });
  show('推理后端',el('p','engineIntro','Qwen4-35B-A3B · 32K 上下文 · Radeon 8060S'),...choices,
    el('p','engineFoot','GeoNeMo '+(status.geo?'在线':'离线')+' · 共用技能与工具，影像由 GeoNeMo 分析。'),
    el('p','engineFoot',active?'本轮结束后可切换后端。':turns.length?'切换会新建对话。当前对话保留在历史记录中，继续使用原后端。':'发送第一条消息后，对话将绑定所选后端。'),
    el('p','engineFoot','对话保存在 AMD 主机，仅当前浏览器可访问。删除对话会一并删除对应的 Pi 会话和草稿。'));
};
function closeSide(){document.body.classList.remove('expanded')}
$('#toggle').onclick=()=>document.body.classList.toggle(matchMedia('(max-width:950px)').matches?'expanded':'folded');
$('#shade').onclick=$('#closeSide').onclick=closeSide;
document.addEventListener('keydown',ev=>{if(ev.key==='Escape')closeSide()});
async function post(op,params={},signal){
  const r=await fetch('/api/'+op,{method:'POST',body:JSON.stringify({client,...params}),headers:{'Content-Type':'application/json'},signal});
  if(!r.ok)throw new Error((await r.text()).slice(0,150)||'服务不可用');
  return op==='chat'?r:await r.json();
}
async function list(){
  try{historyList=await post('list');drawHistory()}catch(e){notice(e.message)}
}
function drawHistory(){
  document.body.classList.toggle('hasHistory',historyList.length>0);
  const box=$('#history');box.replaceChildren();
  for(const item of historyList){
    if(!item.title.toLowerCase().includes($('#filter').value.trim().toLowerCase()))continue;
    const row=el('div','entry'+(item.id===uid?' current':''));
    const btn=el('button');btn.append(icon(modes[item.mode].icon),el('span','',item.title));btn.title=item.title;
    if(item.backend==='fastflow'){btn.append(el('small','hipTag','HIP'));btn.title+=' · FastFlowLM'}
    btn.onclick=()=>openSession(item.id);
    const del=el('button','iconButton');del.append(icon('trash'));del.setAttribute('aria-label','删除对话');
    del.onclick=()=>{
      if(active||opening)return notice('请先结束当前请求。');
      const ok=el('button','','删除对话');
      ok.onclick=async()=>{
        dialog.close();
        try{await post('delete',{id:item.id});if(item.id===uid)newSession(mode,true);await list()}
        catch(e){notice(e.message)}
      };
      show('删除这段对话？',el('p','',item.title),el('p','','同时删除主机上的对应 Pi 会话与草稿，此操作无法撤销。'),ok);
    };
    row.append(btn,del);box.append(row);
  }
  if(!box.children.length)box.append(el('p','',historyList.length?'没有匹配的标题':'暂无对话'));
}
$('#filterToggle').onclick=()=>{
  const f=$('#filter');f.hidden=!f.hidden;if(f.hidden){f.value='';drawHistory()}else f.focus();
};
$('#filter').oninput=drawHistory;
// Render a small, inert Markdown subset. Neither model HTML nor arbitrary URLs
// are added to the DOM. Only validated MCP references below can produce links.
function render(root,tokens){
  function nested(tag,t) {
    const child=el(tag);
    if(t.tokens)render(child,t.tokens);else child.textContent=t.text||'';
    root.append(child);
  }
  for(const t of tokens){
    switch(t.type){
      case 'space':break;
      case 'heading':nested('h3',t);break;
      case 'paragraph':nested('p',t);break;
      case 'blockquote':case 'strong':case 'em':case 'del':nested(t.type,t);break;
      case 'codespan':root.append(el('code','',t.text));break;
      case 'code':root.append(el('pre','',t.text));break;
      case 'br':case 'hr':root.append(el(t.type));break;
      case 'list':{
        const list=el(t.ordered?'ol':'ul');if(t.ordered)list.start=t.start;
        for(const it of t.items){const li=el('li');render(li,it.tokens);list.append(li)}
        root.append(list);break;
      }
      case 'table':{
        const box=el('div','scroll'),table=el('table');
        for(const [i,row] of [t.header,...t.rows].entries()){
          const tr=el('tr');for(const cell of row){const c=el(i?'td':'th');render(c,cell.tokens);tr.append(c)}
          table.append(tr);
        }
        box.append(table);root.append(box);break;
      }
      default:
        if(t.tokens)render(root,t.tokens);else root.append(document.createTextNode(t.text??t.raw??''));
    }
  }
}
async function copy(value){
  try{
    if(navigator.clipboard)await navigator.clipboard.writeText(value);
    else{
      const n=el('textarea');n.readOnly=true;n.value=value;document.body.append(n);n.select();
      const copied=document.execCommand('copy');n.remove();if(!copied)throw new Error();
    }
    notice('已复制');
  }catch{notice('浏览器未允许复制，请选中文字后手动复制。')}
}
$('#copyDraft').onclick=()=>copy(draft.value);
function newBlock(question){
  const row=el('article','turn'),author=el('div','author'),logo=el('img');
  logo.src='/pi.svg';logo.alt='';author.append(logo,'Pi Agent');
  row.append(el('div','question',question),author,el('div','calls'),el('div','reply'),el('div','sources'));
  thread.append(row);return row;
}
function callRow(tool){
  const d=el('details','call'),summary=el('summary');
  const state=tool.ok===false?'未成功':tool.ok===true?'完成':'调用中';
  summary.append(icon(tool.ok?'check':tool.ok===false?'close':'sliders'),
     names[tool.name]||tool.name,el('small','',tool.name+' · '+state),icon('down'));
  d.append(summary,el('pre','',JSON.stringify({工具:tool.name,参数:tool.args,结果:tool.result},null,2)));
  return d;
}
function addSources(box,tools){
  const seen=new Set();
  const history=el('div','sources');
  // The task list may be read before the details. Prefer the completed
  // result and its images over a link-only summary of the same task.
  const rank=t=>t.name==='task_list'?2:t.ok&&t.result?.verified&&t.result?.status==='succeeded'&&t.result?.frames?.length?0:1;
  function add(id,title,label,src,dest,action,frames=[],stats,target=box){
    if(seen.has(id))return;
    seen.add(id);
    const card=el('div','source');
    const data=el('div'),description=el('small','',label);
    data.append(el('strong','',title));
    if(stats) {
      const facts=[];
      for(const [key,label] of [['examined','参评'],['eligible','符合'],['selected','入选'],['gallery','检索库'],['k','近邻'],['images','处理'],['scored','评分'],['nonempty','非空'],['instances','实例'],['held_out_scenes','留一组数'],['positive_chips_selected','选中正片']]){
        if(Number.isFinite(stats[key]))facts.push(label+' '+stats[key]);
      }
      if(stats.empty_union>0)facts.push('预测和标注均为空 '+stats.empty_union);
      if(stats.no_valid_labels>0)facts.push('无有效标注 '+stats.no_valid_labels);
      if(Number.isFinite(stats.micro_iou))facts.push('微平均 IoU '+stats.micro_iou.toFixed(4));
      if(facts.length)data.append(el('small','facts',facts.join(' · ')));
    }
    if(src){
      const enlarge=el('button'),img=el('img');img.src='/image/'+src;img.alt=title;
      enlarge.append(img);enlarge.title='点击放大';img.onerror=()=>enlarge.hidden=true;
      let date='';
      enlarge.onclick=()=>show(title+' '+date,img.cloneNode(),description.cloneNode(true),link(el('a','',action),dest));
      if(frames.length){
        const select=el('select');select.setAttribute('aria-label',title+' 结果图层');
        frames.forEach((f,i)=>{
          const name=f.joint||f.date==='joint'?'联合区域':f.date||f.sample_id||f.id||'图层 '+(i+1);
          select.add(new Option(name,String(i)));
        });
        const update=()=>{
          const i=select.selectedIndex, f=frames[i];
          date=select.options[i].text;
          const metric=typeof f.area_m2==='number'?f.area_m2.toLocaleString('en-US')+' 平方米':
            typeof f.iou==='number'?'IoU '+f.iou.toFixed(4):
            f.status==='empty_union'?'有效区域内预测和标注均为空，不计单图 IoU':
            f.status==='no_valid_labels'?'无有效标注，无法计算 IoU':
            typeof f.quality?.clear_pct==='number'?'可见地表 '+f.quality.clear_pct.toFixed(2)+'%':
            typeof f.cosine==='number'?'相似度 '+f.cosine.toFixed(4):
            typeof f.region_cells==='number'?f.region_cells.toLocaleString('en-US')+' 个有效格':label;
          description.textContent=(frames.length===1?date+' · ':'')+metric;
          enlarge.hidden=false;img.src='/image/run/'+id+'/'+i;img.alt=title+' '+date;
        };
        if(frames.length>1)data.append(select);
        select.onchange=update;update();
      }
      card.append(enlarge);
    }
    data.append(description,link(el('a','',action),dest));
    card.append(data);target.append(card);
  }
  for(const tool of [...tools].sort((a,b)=>rank(a)-rank(b))){
    const r=tool.result;
    if(!r?.verified||(!tool.ok&&r.status!=='failed'))continue;
    if(r.status==='failed')box.append(el('p','failure','任务失败，请在任务中心查看原因。'));
    if(['scene_gallery','scene_series','image_catalog'].includes(r.display)){
      const panel=scenePanel(r);box.append(panel);
    }
    if(tool.name==='similar_chips'){
      for(const m of r.matches||[]){
        if(!/^r\d+ c\d+$/.test(m.chip)||!/^\d{4}-\d\d-\d\d$/.test(m.date))continue;
        const src='/preview/'+m.date+'/'+m.chip.replace(' ','_')+'_s128.webp';
        const card=el('div','source'),img=el('img');img.src=src;img.alt=m.chip;
        const b=el('button'); b.append(img);b.onclick=()=>show(m.chip,img.cloneNode(),el('p','',m.date));
        const detail=el('div');detail.append(el('strong','',m.rank+' · '+m.chip),el('small','',m.date+' · '+m.score));
        card.append(b,detail);box.append(card);
      }
    }
    const task=id=>/^(ep_[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}|[0-9]{8}T[0-9]{12}Z-(?:all|change|water|match)_(?:change|water|match))$/.test(id);
    if(task(r.run_id)&&!r.run_id.startsWith("ep_"))add(r.run_id,r.record_id||'Maritime',r.status||'查看记录',null,'13102/tasks?run='+r.run_id,'打开任务');
    if(r.task_batch){
      for(const k of (r.case==='all'?['change','match','water']:[r.case])){
        const id=r.task_batch+'_'+k;
        if(task(id))add(id,({change:'变化检测',match:'光学与 SAR 匹配',water:'水位异常'})[k],'案例报告',null,'13102/tasks?run='+id,'打开任务');
      }
    }
    if(tool.name==='task_list')for(const t of r.tasks||[]){
      if(task(t.id))add(t.id,t.model||t.kind,t.status+' · '+t.created.slice(0,10),null,'13102/tasks?run='+t.id,'打开任务',[],null,history);
    }
    if(r.display==='maritime_imagery')for(const item of r.items||[]){
      if(!/^\/maritime\/previews\/s[12]-\d{8}\/(?:port|full)\.webp$/.test(item.image))continue;
      const a=el('a','source',item.record_id),img=el('img');img.src=item.image;img.alt=item.record_id;
      a.prepend(img);a.href=item.image;a.target='_blank';a.rel='noopener';box.append(a);
    }
    if(r.links)for(const [k,path] of Object.entries(r.links)){
      if(!/^\/maritime\/[A-Za-z0-9_/-]+(?:\.[a-z]+)?$/.test(path))continue;
      const name=({map:'交互地图',csv:'导出 CSV',geojson:'导出 GeoJSON',report:'检测报告',overview:'整景叠图',port:'港口叠图'})[k]||k;
      box.append(link(el('a','source',name),'17861'+path));
    }
    if(tool.name==='sample_profile' && /^[a-f0-9]{64}$/.test(r.version)){
      const id=r.sample_id;
      if(/^[a-z][a-z0-9-]{1,30}_[0-9]{3,7}$/.test(id)&&id.startsWith(r.dataset+'_')){
        const numbers=['S2','S1A','S1D'].flatMap(k=>{
          const n=r.series?.[k]?.summary?.count;
          const total=r.source_counts?.[k];
          return Number.isInteger(n)?[k+' '+n+(total>n?'/'+total:'')+' 期']:[];
        });
        add('profile-'+id,'同址时序 · '+id,numbers.join(' · '),'sample/'+r.version+'/'+id,
          '13102/tasks/samples?dataset='+encodeURIComponent(r.dataset)+'&id='+id,'查看完整时序');
      }
    }
    if(tool.name==='sample_search' && /^[a-f0-9]{64}$/.test(r.version)){
      for(const s of r.items||[]){
        const id=s.sample_id;
        if(!/^[a-z][a-z0-9-]{1,30}_[0-9]{3,7}$/.test(id)||!id.startsWith(r.dataset+'_'))continue;
        const q=s.quality;
        const label=typeof q?.cloud_pct==='number'&&typeof q.clear_pct==='number'?
          '云量 '+Number(q.cloud_pct.toFixed(2))+'% · 可见 '+Number(q.clear_pct.toFixed(2))+'%':s.name;
        add(id,id,label,'sample/'+r.version+'/'+id,'13102/tasks/samples?dataset='+encodeURIComponent(r.dataset)+'&id='+id,'样本详情');
      }
    }
    if(/^ep_[a-f0-9]{32}$/.test(r.run_id)){
      const frame=r.frames?.length||0;
      const label=r.status==='succeeded'?(frame?frame+' 个结果图层':'任务已完成'):r.status;
      add(r.run_id,r.model||r.pack,label,frame&&r.status==='succeeded'?'run/'+r.run_id+'/0':null,'13102/tasks?run='+r.run_id,'打开任务',r.frames,r.stats);
    }
    if(tool.name==='sample_catalog'&&!tools.some(t=>(t.name==='sample_search'||t.result?.run_id)&&t.ok)){
      for(const d of r.datasets||[]){
        add(d.dataset,d.title,d.size+' 个样本 · '+d.labeled+' 个有效标注',null,'13102/tasks/samples?dataset='+encodeURIComponent(d.dataset),'浏览样本');
      }
    }
  }
  if(history.childElementCount){
    if(!box.querySelector('.source'))box.append(...history.children);
    else{
      const more=el('details','otherTasks');
      more.append(el('summary','','任务列表中的其他记录（'+history.childElementCount+'）'),history);
      box.append(more);
    }
  }
}
function showCache(turn,total,cached) {
  const fmt=n=>n.toLocaleString('zh-CN');
  const body=el('tbody'),table=el('table','cacheSteps'),head=el('thead'),titles=el('tr');
  for(const title of ['轮次','输入','已复用','命中率','输出'])titles.append(el('th','',title));
  head.append(titles);table.append(head,body);
  for(const [i,s] of turn.steps.entries()){
    const used=s.cacheRead||0,count=used+(s.input||0),tr=el('tr');
    for(const value of [i+1,fmt(count),fmt(used),count?(100*used/count).toFixed(1)+'%':'—',fmt(s.output||0)]){
      tr.append(el('td','',value));
    }
    body.append(tr);
  }
  const summary=engines[turn.backend||'lora'].title+' · '+turn.steps.length+' 轮推理';
  const counts='累计输入 '+fmt(total)+' 个 token，复用 '+fmt(cached)+' 个，新增 '+fmt(total-cached)+' 个。';
  show('缓存明细',el('strong','',summary),el('p','',counts),table,
       el('small','','每行代表一次模型请求。输入包含已复用的历史和工具结果，同一段历史会在后续请求中重复计入。'));
}
function finish(row,turn){
  const calls=row.querySelector('.calls'),reply=row.querySelector('.reply');
  calls.replaceChildren(...turn.tools.map(callRow));reply.replaceChildren();
  try{render(reply,marked.lexer(turn.answer,{gfm:true,breaks:true}))}catch{reply.textContent=turn.answer}
  try{addSources(row.querySelector('.sources'),turn.tools)}catch{row.querySelector('.sources').append(link(el('a','source','查看完整结果'),'13102/tasks'))}
  const meta=el('div','meta'),c=el('button','','复制');
  c.prepend(icon('copy'));c.onclick=()=>copy(turn.answer);
  const cached=turn.usage.cacheRead||0,total=cached+(turn.usage.input||0);
  meta.append(el('span','',engines[turn.backend||'lora'].title),el('span','',turn.seconds+' 秒'),el('span','',turn.tools.length+' 次工具调用'),el('span','','输出 '+turn.usage.output+' tokens'));
  if(turn.read_only)meta.prepend(el('span','readTag','只读'));
  if(total){
    const detailed=Array.isArray(turn.steps)&&turn.steps.length>0;
    const hit=el(detailed?'button':'span','cacheHit','缓存命中 '+(100*cached/total).toFixed(1)+'%');
    hit.title='本轮各次模型输入累计复用 '+cached+' / '+total+' tokens';
    if(detailed){
      hit.append(icon('down'));
      hit.setAttribute('aria-haspopup','dialog');
      hit.setAttribute('aria-label',hit.textContent+'，查看缓存明细');
      hit.onclick=()=>showCache(turn,total,cached);
    }
    meta.append(hit);
  }
  meta.append(c);
  row.append(meta);
}
function resetMode(){
  showEngine();
  $('#readOnly').hidden=mode!=='geo';
  $('#readOnly').setAttribute('aria-pressed','false');
  const cfg=modes[mode];$('#cycle').hidden=mode!=='geo';
  $$('#modes button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
  $('h1').replaceChildren(cfg.title[0],el('span','',cfg.title[1]));
  $('#intro p').textContent=cfg.description;
  qi.placeholder=cfg.hint;
  $('#tools').replaceChildren(icon('sliders'),cfg.tools);
  editor.hidden=mode!=='draft';editor.open=mode==='draft';
  const cards=$('#cards');cards.replaceChildren();
  for(const [title,sub,prompt,image,code] of (mode==="geo"&&examplesAlt?otherExamples:cfg.actions)){
    const card=el('button','example');card.title=prompt;
    const illustration = capabilities.illustrations?.[image];
    if(illustration){
      const img=el('img');img.src=illustration;img.alt='';img.onerror=()=>img.remove();card.append(img);
    }
    const label=el('strong','',title);label.append(icon('external'));
    card.append(label,el('small','',sub));
    card.onclick=()=>{
      if(code&&draft.value.trim()&&!confirm('用示例代码替换当前草稿？'))return;
      if(code)draft.value=code;
      qi.value=prompt;sync();qi.focus();
    };
    cards.append(card);
  }
  drawHistory();closeSide();sync();
}
const readOnlySelected=()=>mode==='geo' && $('#readOnly').getAttribute('aria-pressed')==='true';
$('#readOnly').onclick=()=>{
  $('#readOnly').setAttribute('aria-pressed',String(!readOnlySelected()));
  sync();
};
function sync(){
  const talking=!!turns.length||!!active;
  document.body.classList.toggle('talking',talking);
  $('#intro').hidden=$('#examples').hidden=talking;
  $('#send').disabled=!active&&!qi.value.trim();
  qi.readOnly=draft.readOnly=$('#effort').disabled=!!active;
  $('#readOnly').disabled=!!active;
  $('#hint').textContent=readOnlySelected()?'本轮只读 · 不能新建或取消作业':'按 Enter 发送，Shift + Enter 换行';
  $('#send').replaceChildren(icon(active?'stop':'up'));
  $('#send').title=active?'停止生成':'发送';
  $('#send').setAttribute('aria-label',$('#send').title);
}
function canLeave(){
  if(active||opening){notice('请先结束当前请求。');return false}
  return (!qi.value.trim()&&draftSaved===draft.value)||confirm('切换后会丢弃未发送的内容，继续吗？');
}
function newSession(next,force=false,chosen='lora'){
  if(!force&&!canLeave())return;
  backend=chosen;
  uid=random(16);mode=next;turns=[];qi.value=draftSaved=draft.value='';
  thread.replaceChildren();sessionStorage.removeItem('pi-current');resetMode();
  main.scrollTop=0;
}
async function openSession(id){
  if(!canLeave())return;
  opening=true;
  try{
    const r=await post('open',{id});
    uid=id;mode=r.mode;backend=r.backend||'lora';turns=r.turns;thread.replaceChildren();
    qi.value='';draftSaved=draft.value=r.draft||'';
    $('#effort').value=turns.at(-1)?.effort||'low';
    resetMode();for(const t of turns)finish(newBlock(t.question),t);
    sessionStorage.setItem('pi-current',uid);
    main.scrollTop=main.scrollHeight;
  }catch(e){sessionStorage.removeItem('pi-current');notice(e.message)}
  finally{opening=false}
}
$('#newChat').onclick=()=>newSession(mode);
$$('#modes button').forEach(b=>b.onclick=()=>{if(mode!==b.dataset.mode)newSession(b.dataset.mode,false,backend)});
async function send(){
  if(active){active.abort();return}
  const question=qi.value.trim();
  if(!question||opening)return;
  active=new AbortController();
  const start=Date.now(), calls=new Map();
  qi.value='';sync();if(mode==='draft')editor.open=false;
  const row=newBlock(question),label=el('div','busy','正在连接 Pi…');
  const reply=row.querySelector('.reply'),callBox=row.querySelector('.calls');
  row.append(label);main.scrollTop=main.scrollHeight;
  let phase='准备会话',done=false,follow=true;
  const checkScroll=()=>{follow=main.scrollHeight-main.scrollTop-main.clientHeight<110};
  main.addEventListener('scroll',checkScroll);
  const timer=setInterval(()=>label.textContent=phase+' · '+Math.floor((Date.now()-start)/1000)+' 秒',500);
  try{
    const res=await post('chat',{mode,backend,question,id:uid,revision:turns.length,read_only:readOnlySelected(),effort:$('#effort').value,draft:draft.value},active.signal);
    const reader=res.body.getReader(),decoder=new TextDecoder();
    let buffer='';
    while(!done){
      const part=await reader.read();if(part.done)break;
      buffer+=decoder.decode(part.value,{stream:true});
      const lines=buffer.split('\n');buffer=lines.pop();
      for(const line of lines){
        if(!line)continue;
        const ev=JSON.parse(line);
        if(ev.type==='error')throw new Error(ev.message);
        if(ev.type==='accepted')phase='Pi 已接收';
        if(ev.type==='step'){reply.textContent='';phase='正在思考'}
        if(ev.type==='tool'){
          const t=ev.tool;calls.set(t.id,t);
          phase=t.ok===undefined?'正在调用'+names[t.name]:'整理工具结果';
          callBox.replaceChildren(...Array.from(calls.values(),callRow));
        }
        if(ev.type==='delta'){phase='生成回答';reply.append(document.createTextNode(ev.text))}
        if(ev.type==='done'){
          done=true;label.remove();turns.push(ev.turn);finish(row,ev.turn);
          $('#readOnly').setAttribute('aria-pressed','false');
          sessionStorage.setItem('pi-current',uid);
          if(mode==='draft'){draftSaved=draft.value=ev.draft;editor.open=true}
          list();
        }
      }
      if(follow)main.scrollTop=main.scrollHeight;
    }
    if(!done)throw new Error('连接中断，可重新打开会话核对是否已保存。');
  }catch(e){
    if(!done){row.remove();qi.value=question;if(mode==='draft')editor.open=true}
    notice(active.signal.aborted?'已停止生成，问题保留在输入框。':e.message);
  }finally{
    clearInterval(timer);active=null;main.removeEventListener('scroll',checkScroll);
    sync();if(follow&&turns.length) main.scrollTop=main.scrollHeight;
  }
}
qi.oninput=sync;
qi.onkeydown=ev=>{
  if(ev.key==='Enter'&&!ev.shiftKey&&!ev.isComposing&&ev.keyCode!==229&&!active&&!matchMedia('(pointer:coarse)').matches){
    ev.preventDefault();send();
  }
};
$('#send').onclick=send;
const last=sessionStorage.getItem('pi-current');
try{await discover()}catch(e){notice(e.message)}
newSession('geo',true);refresh();list();
if(location.pathname==='/scenes'){
  try{
    const response=await fetch('/scene-result.json'), entry=await response.json();
    const gallery=entry.event.result;
    if(!gallery.verified||gallery.display!=='scene_gallery')throw new Error();
    const box=el('section','wrap');box.append(el('h2','','归档影像图集 · '+entry.at.slice(0,10)),scenePanel(gallery));
    $('#examples').hidden=true;main.append(box);
  }catch{notice('暂无已核验的图集，可直接发起检索。')}
}else if(last)openSession(last);
setInterval(()=>{if(!document.hidden&&!active)refresh()},45000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!active){refresh();list()}});
