"use strict";
// Only structured, locally verified tool events can create cards or navigation.
const MaritimeCards=(()=>{
  const node=(tag,cls="",text)=>{
    const n=document.createElement(tag);
    if(cls)n.className=cls;
    if(text!==undefined)n.textContent=String(text);
    return n;
  };
  const num=n=>Number(n).toLocaleString("zh-CN");
  const area={full:"整景",port:"洛杉矶 · 长滩港区",bbox:"指定范围"};
  const sensor=r=>r.record_id.startsWith("s1")?"Sentinel-1 · SAR":"Sentinel-2 · 光学";
  const coords=p=>Math.abs(p.lat).toFixed(5)+"°"+(p.lat<0?"S":"N")+"  "+Math.abs(p.lon).toFixed(5)+"°"+(p.lon<0?"W":"E");
  function url(path) {
    if(/^\/preview\/\d{4}-\d\d-\d\d\/r\d{1,5}_c\d{1,5}_s128\.webp$/.test(path))return path;
    if(!/^\/maritime\/[A-Za-z0-9_/-]+(?:\.[a-z]+)?$/.test(path))throw Error("不支持的结果地址");
    return path;
  }
  function link(text,path,download=false){
    const a=node("a","sea-link",text);
    a.href=url(path);
    if(download)a.download="";
    else {a.target="_blank";a.rel="noopener noreferrer";}
    return a;
  }
  function button(text,on,title=text){
    const b=node("button","sea-action",text);
    b.type="button";b.title=title;b.setAttribute("aria-label",title);b.onclick=on;
    return b;
  }
  function error(container,text){
    container.replaceChildren(node("p","sea-error",text));
  }
  function frame(){
    const panel=node("section","sea-panel");
    const trace=node("details","sea-trace");
    const title=node("summary");
    const name=node("b","","GeoNeMo Maritime");
    const summary=node("span");
    title.append(name,summary);
    const steps=node("div","sea-steps");
    trace.append(title,steps);
    const overview=node("div","sea-overview");
    const body=node("div","sea-results");
    panel.append(trace,overview,body);
    return {panel,body,trace,steps,summary,overview,maps:new Map(),jobs:new Map(),skills:[],n:0};
  }
  function gallery(r){
    const box=node("section","sea-product");
    box.append(node("h4","",num(r.items.length)+" 景 · "+area[r.scope]));
    const grid=node("div","sea-gallery");
    for(const [i,s] of r.items.entries()){
      const a=link("",s.image);a.className="sea-photo";
      const img=node("img");
      img.src=url(s.image);img.alt=s.date+" "+sensor(s)+" "+area[r.scope];
      img.onerror=()=>error(a,"影像校验失败");
      const meta=node("div");
      meta.append(node("strong","",(i+1)+" · "+s.date),node("small","",sensor(s)),node("small","",
        r.scope==="full"?"原图 "+s.grid.join(" × ")+" px":s.platform+" · "+s.product));
      a.append(img,meta);grid.append(a);
    }
    box.append(grid,node("p","sea-caption","点击查看无标记预览，可按序号追问。日期按 UTC。"));
    return box;
  }
  function taskLink(id){
    const a=node("a","sea-task-link","查看任务 ↗");
    if(/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(id)){
      a.href=location.protocol+"//"+location.hostname+":13102/tasks?run="+id;
      a.target="_blank";a.rel="noopener noreferrer";
    }
    return a;
  }
  function job(box,r){
    if(!box.jobs.has(r.run_id)){
      const row=node("details","sea-job");
      const title=node("summary");
      const body=node("code","",r.run_id);
      const copy=button("复制任务号",async()=>{
        try{
          await navigator.clipboard.writeText(r.run_id);
          copy.textContent="已复制";
        }catch{copy.textContent="请选中编号复制";}
      });
      const line=node("div","sea-ticket");
      line.append(body,taskLink(r.run_id),copy);
      row.append(title,line);
      box.body.append(row);
      box.jobs.set(r.run_id,{title,row});
    }
    const j=box.jobs.get(r.run_id);
    const state={running:"正在推理",queued:"已排队",succeeded:"已完成",failed:"失败",cancelled:"已取消"};
    j.title.textContent=(r.submitted_this_turn?"本轮新任务":"核验已有任务")+" · "+r.record_id+" · "+(state[r.status]||r.status)+" · "+r.run_id.slice(0,8);
    if(!r.result_available)j.row.open=true;
    else j.row.open=false;
  }
  async function submissions(panel,busy,select){
    try{
      const response=await fetch("/maritime/jobs",{cache:"no-store",signal:AbortSignal.timeout(5000)});
      if(!response.ok)throw Error("tasks");
      const {jobs}=await response.json();
      if(!jobs.length)return;
      const group=node("details");
      group.append(node("summary","","Maritime · 最近提交的任务（"+jobs.length+"）"),
        node("p","","这里列出本机提交记录。带入后可以修改问题，发送后才会查询实时状态。"));
      for(const row of jobs){
        const item=node("div","sea-task-row");
        const meta=node("div");
        const when=new Date(row.submitted).toLocaleString("zh-CN",{hour12:false});
        meta.append(node("strong","",row.record_id),node("small",""," · "+when),node("code","",row.run_id));
        const use=button("带入对话",()=>select(row.run_id),"带入对话 "+row.record_id);
        use.disabled=busy;
        meta.append(taskLink(row.run_id));
        item.append(meta,use);group.append(item);
      }
      panel.append(group);
    }catch{
      panel.append(node("p","sea-caption","暂时不能读取已提交的任务编号。"));
    }
  }
  function heading(r){
    const head=node("div","sea-heading");
    const title=node("div");
    title.append(node("span","sea-tag",sensor(r)+"  /  "+r.date+" UTC"));
    title.append(node("h4","",(r.scope==="chip"?"切片 "+r.chip:area[r.scope])+" · 船舶候选"));
    const count=node("div","sea-total");
    count.append(node("b","",num(r.selected)),node("span","","个候选"));
    head.append(title,count);
    const sub=node("div","sea-facts");
    const parts=[r.score_type+(r.strict_min?" > ":" ≥ ")+r.min_score];
    if(r.top_k)parts.push("前 "+r.top_k+" 个");
    if(r.candidate_id)parts.push(r.candidate_id);
    if(r.top_k||r.candidate_id)parts.push("匹配 "+num(r.matched));
    if(r.scope!=="full")parts.push("范围内 "+num(r.candidates_in_scope));
    parts.push("整景 "+num(r.total));
    for(const part of parts)sub.append(node("span","",part));
    const block=node("div","sea-header");
    block.append(head,sub);
    return block;
  }
  function downloads(r,full){
    const links=node("nav","sea-downloads");
    if(r.links.map&&!full)links.append(link("放大复核 ↗",r.links.map));
    if(r.links.report)links.append(link("整景原始报告 ↗",r.links.report));
    links.append(link("CSV ↓",r.links.csv,true),link("GeoJSON ↓",r.links.geojson,true));
    return links;
  }
  function table(r){
    const wrap=node("div","sea-tablewrap");
    if(!r.selected){
      wrap.append(node("p","sea-caption","此筛选没有符合条件的候选。"));
      return wrap;
    }
    const list=node("table","sea-table");
    const header=node("tr");
    for(const text of ["候选编号","分数","WGS84 位置"])header.append(node("th","",text));
    list.append(header);
    for(const p of r.sample){
      const row=node("tr");
      for(const text of [p.id,p.score.toFixed(4),coords(p)])row.append(node("td","",text));
      list.append(row);
    }
    if(r.sample.length<r.selected)wrap.append(node("p","sea-caption","按分数展示前 "+r.sample.length+" 个，下载包含全部筛选结果。"));
    wrap.append(list);
    return wrap;
  }
  function notes(r){
    const d=node("details","sea-notes");
    d.append(node("summary","","分数未经校准，候选数不代表确认船数 · 查看来源与限制"));
    const text=r.record_id.startsWith("s1")?
      "雷达采用原始产品网格，未做轨道、地形和边界噪声校正，不提供船长估计。":
      "云、阴影、尾迹、遮挡和分辨率会影响光学检测。";
    d.append(node("p","",text+" 本机使用 CPU FP32，未验证 CUDA 等价性。"),
      node("p","","任务 "+r.run_id),node("p","","模型 "+r.model+" · "+r.pages+" 页"),
      node("p","","源产品 SHA-256 · "+r.source_checksum));
    if(r.bbox)d.append(node("p","","西、南、东、北 · "+r.bbox.join(" / ")));
    for(const item of r.limitations)d.append(node("code","",item));
    d.append(node("p","","包含经处理的 Copernicus Sentinel 数据（2026）"));
    return d;
  }
  function card(r,full=false){
    const box=node("section","sea-product");
    box.dataset.record=r.record_id;
    box.append(heading(r));
    const content=node("div","sea-content");
    if(!full)content.append(table(r));
    const footer=downloads(r,full);
    box.append(content,footer,notes(r));
    return {box,content,footer,result:r};
  }
  function focusResult(widget){
    widget.box.tabIndex=-1;
    widget.box.focus({preventScroll:true});
    widget.box.scrollIntoView({block:"start"});
  }
  function sourceCard(s,turn,data){
    const panel=SceneCards.mount(data,turn);
    const rows=data.groups.flatMap(g=>g.items);
    if(rows.length===1){
      const [tile]=rows;
      panel.classList.add("sea-origin");
      const title=panel.querySelector(".sc-copy strong");
      if(title)title.append(" · "+tile.chip);
      s.origin={tile,toolbar:panel.querySelector(".sc-head .sc-controls")};
    }
    s.body.append(panel);
  }
  function linkTile(s,widget){
    const origin=s.origin,r=widget.result;
    if(!origin?.toolbar||r.scope!=="chip"||origin.tile.date!==r.date||origin.tile.chip!==r.chip)return;
    if(!origin.jump){
      origin.jump=button("候选图 ↘",()=>focusResult(widget),"查看此切片的船舶候选图");
      origin.jump.className="sc-action sc-jump";
      origin.toolbar.append(origin.jump);
    }else origin.jump.onclick=()=>focusResult(widget);
  }
  function compare(s){
    const rows=Array.from(s.maps.values());
    if(rows.length<2)return;
    const key=r=>JSON.stringify([r.sensor,r.model,r.scope,r.bbox,r.chip,r.candidate_id,r.score_type,r.strict_min||false,r.min_score]);
    const first=rows[0].result;
    const comparable=rows.every(w=>key(w.result)===key(first)) &&
      new Set(rows.map(w=>w.result.record_id)).size===rows.length;
    const box=node("section","sea-product sea-compare");
    const caption=comparable?
      sensor(first)+" · "+(first.chip||area[first.scope])+" · "+first.score_type+
        (first.strict_min?" > ":" ≥ ")+first.min_score:"各组分数类型和筛选条件见对应卡片";
    box.append(node("span","sea-tag",caption),node("h4","",comparable?"逐景候选数":"本轮筛选结果"));
    const list=node("div","sea-compare-list");
    const max=Math.max(1,...rows.map(w=>w.result.matched));
    rows.sort((a,b)=>a.result.date.localeCompare(b.result.date));
    for(const widget of rows){
      const r=widget.result;
      const row=button("",()=>focusResult(widget),"查看 "+r.date+" "+sensor(r)+" 的 "+r.selected+" 个候选");
      row.className="sea-compare-row";
      row.dataset.recordRef=r.record_id;
      const label=node("span","",r.date);
      row.append(label);
      if(comparable){
        const bar=node("meter");
        bar.min=0;bar.max=max;bar.value=r.matched;
        bar.setAttribute("aria-label","达到条件的候选数");
        row.append(bar);
      }else{
        const kind=r.record_id.startsWith("s1")?"SAR":"光学";
        row.append(node("small","",kind+" · "+(r.chip||area[r.scope])+" "+(r.strict_min?">":"≥")+r.min_score));
      }
      const amount=node("strong","",num(r.matched));
      if(r.matched!==r.selected)amount.append(node("small",""," · 取 "+num(r.selected)));
      row.append(amount,node("span","sea-go",widget.mapped?"看图 ↘":"查看 ↘"));
      list.append(row);
    }
    box.append(list,node("p","sea-caption",comparable?
      "按 UTC 日期排列，数量为截取前符合条件的候选数。点击任一行查看详情。":
      "各组独立筛选，跨传感器分数不可直接比较。点击任一行查看详情。"));
    s.overview.replaceChildren(box);
  }
  async function getData(path){
    const res=await fetch(url(path),{cache:"no-store"});
    if(!res.ok)throw Error("missing");
    const data=await res.json();
    if(data.points.length!==data.selected)throw Error("incomplete");
    return data;
  }
  const image=async path=>{
    const img=new Image();
    img.src=url(path);await img.decode();
    return img;
  };
  async function map(r,widget,full=false){
    const {box,content,footer}=widget;
    box.dataset.map="loading";
    const bg=await image(r.image);
    const layer=node("div","sea-layer");
    const stage=node("div","sea-stage");
    const canvas=node("canvas","sea-canvas");
    canvas.setAttribute("aria-label","候选位置，点击空心圆或使用旁边的选择器复核");
    const ctx=canvas.getContext("2d");
    canvas.width=r.window?768:bg.naturalWidth;canvas.height=r.window?768:bg.naturalHeight;
    ctx.imageSmoothingEnabled=!r.window;
    const side=node("div","sea-side");
    const label=node("span","sea-tag","按分数从高到低");
    const select=node("select");
    select.setAttribute("aria-label","选择船舶候选");
    const xy=node("span","sea-coord");
    const detail=node("canvas","sea-detail");detail.width=detail.height=226;
    detail.setAttribute("aria-label","当前候选的局部影像");
    const score=node("strong","sea-score");
    const hint=node("small","sea-caption");
    const shown=node("span","sea-legend",num(r.points.length)+" 个候选");
    const boxOnPort=r.scope==="bbox" && r.port_box && r.bbox;
    if(boxOnPort)shown.append(node("span",""," · 虚线为查询框"));
    const counter=node("b");
    const position=p=>{
      if(r.window && p.pixel){
        const [x,y,n]=r.window;
        return [(p.pixel[0]-x+.5)/n*canvas.width,(p.pixel[1]-y+.5)/n*canvas.height];
      }
      if(r.port_box){
        const [w,s,e,n]=r.port_box;
        return [(p.lon-w)/(e-w)*canvas.width,(n-p.lat)/(n-s)*canvas.height];
      }
      if(!p.pixel)return null;
      return [(p.pixel[0]+.5)/r.grid[0]*canvas.width,(p.pixel[1]+.5)/r.grid[1]*canvas.height];
    };
    let active=0,visible=true;
    const memo=new Map();
    function draw(){
      ctx.drawImage(bg,0,0,canvas.width,canvas.height);
      if(!visible)return;
      const z=Math.max(1,canvas.width/(canvas.clientWidth||490));
      if(boxOnPort){
        const [west,south,east,north]=r.bbox;
        const [x,y]=position({lon:west,lat:north});
        const [right,bottom]=position({lon:east,lat:south});
        ctx.save();
        ctx.fillStyle="#05182750";
        ctx.beginPath();ctx.rect(0,0,canvas.width,canvas.height);
        ctx.rect(x,y,right-x,bottom-y);ctx.fill("evenodd");
        ctx.strokeStyle="#eef8ff";ctx.lineWidth=1.5*z;ctx.setLineDash([6*z,4*z]);
        ctx.strokeRect(x,y,right-x,bottom-y);ctx.restore();
      }
      const ring=(p,current)=>{
        const pos=position(p);if(!pos)return;
        const [x,y]=pos;
        const radius=z*(current?10:r.points.length>600?2.4:4.4);
        ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);
        ctx.strokeStyle="#001421c9";ctx.lineWidth=3*z;ctx.stroke();
        ctx.strokeStyle=current?"#ffbd4f":"#70ffe5";ctx.lineWidth=(current?2.1:1.35)*z;ctx.stroke();
      };
      r.points.forEach((p,i)=>{if(i!==active)ring(p,false)});
      if(r.points.length)ring(r.points[active],true);
    }
    function choose(index){
      if(!r.points.length)return;
      active=(index+r.points.length)%r.points.length;
      const p=r.points[active];
      select.selectedIndex=active;
      counter.textContent=(active+1)+" / "+num(r.selected);
      xy.textContent=coords(p);
      score.textContent="分数 "+p.score.toFixed(5);
      draw();
      const z=detail.getContext("2d");
      z.imageSmoothingEnabled=false;z.clearRect(0,0,226,226);
      const {per_sheet:per,columns:cols,side:n}=r.pixel_window;
      const paint=(img,x,y,size)=>{
        if(p!==r.points[active])return;
        z.drawImage(img,x,y,size,size,0,0,226,226);
        z.beginPath();z.arc(113,113,22,0,Math.PI*2);
        z.lineWidth=4;z.strokeStyle="#0008";z.stroke();
        z.lineWidth=2.4;z.strokeStyle="#ffca58";z.stroke();
      };
      if(p.sprite!==null){
        const sheet=Math.floor(p.sprite/per),idx=p.sprite%per;
        if(!memo.has(sheet))memo.set(sheet,image(r.sheets[sheet]));
        memo.get(sheet).then(img=>paint(img,(idx%cols)*n,Math.floor(idx/cols)*n,n))
          .catch(()=>{hint.textContent="原图窗口加载失败";});
        hint.textContent=n+" × "+n+" 原始像素";
      }else{
        const pos=position(p);
        if(pos)paint(bg,pos[0]*bg.naturalWidth/canvas.width-40,pos[1]*bg.naturalHeight/canvas.height-40,80);
        hint.textContent=pos?"预览放大 · 原图见报告":"未定位到原图像素";
      }
      if(full)history.replaceState(null,"","#"+p.id);
      box.dataset.active=p.id;
    }
    const overlay=button("隐藏标记",()=>{
      visible=!visible;overlay.textContent=visible?"隐藏标记":"显示标记";
      overlay.setAttribute("aria-pressed",String(visible));draw();
    },"切换候选标记");
    overlay.setAttribute("aria-pressed","true");
    const tools=node("div","sea-controls");tools.append(shown,overlay);
    stage.append(canvas,tools);
    layer.append(stage);
    if(r.points.length){
      r.points.forEach((p,i)=>{
        const opt=node("option","",(i+1)+" · "+p.id);
        select.append(opt);
      });
      select.onchange=()=>choose(select.selectedIndex);
      canvas.onclick=e=>{
        if(!visible)return;
        const rect=canvas.getBoundingClientRect();
        let best=19,which=-1;
        r.points.forEach((p,i)=>{
          const coords=position(p);if(!coords)return;
          const [x,y]=coords;
          const d=Math.hypot(e.clientX-rect.left-x*rect.width/canvas.width,e.clientY-rect.top-y*rect.height/canvas.height);
          if(d<best){best=d;which=i;}
        });
        if(which>=0)choose(which);
      };
      const step=node("div","sea-controls");
      step.append(button("‹",()=>choose(active-1),"上一个候选"),counter,button("›",()=>choose(active+1),"下一个候选"));
      const preview=node("div","sea-zoom");preview.append(detail,hint);
      const facts=node("div","sea-details");facts.append(score,xy);
      side.append(label,select,preview,facts,step);layer.append(side);
    }else{
      overlay.disabled=!boxOnPort;
      side.append(node("strong","","未找到符合条件的候选"),node("p","sea-caption","可调整范围或降低分数再查询。"));
      layer.append(side);
    }
    content.replaceChildren(layer);
    footer.replaceWith(downloads(r,full));
    const i=full?r.points.findIndex(p=>"#"+p.id===location.hash):-1;
    if(r.points.length)choose(Math.max(0,i));else draw();
    box.dataset.map="ready";
    const observer=new ResizeObserver(()=>draw());observer.observe(canvas);
  }
  function add(proofs,event,turn,detail){
    if(!turn.sea){turn.sea=frame();proofs.append(turn.sea.panel);}
    const s=turn.sea, r=event.result;
    s.steps.append(detail);
    s.n++;
    if(r.verified && r.skill)s.skills.push({discovery:"查图",s1:"雷达",s2:"光学"}[r.skill]);
    s.summary.textContent=s.skills.join(" / ")+" · Pi 选择 "+s.n+" 次工具";
    if(!r.verified){s.steps.parentElement.open=true;return;}
    if(r.status&&r.run_id)job(s,r);
    if(r.display==="scene_gallery")sourceCard(s,turn,r);
    if(r.display==="maritime_imagery")s.body.append(gallery(r));
    if(r.display==="maritime_results"){
      const widget=card(r);s.maps.set(r.selection,widget);s.body.append(widget.box);compare(s);
    }
    if(r.display==="maritime_map"){
      const widget=s.maps.get(r.selection);
      if(!widget)return;
      getData(r.data).then(data=>{
        if(data.run_id!==r.run_id||data.selected!==r.selected)throw Error("wrong map");
        return map(data,widget).then(()=>{widget.mapped=true;linkTile(s,widget);compare(s);});
      }).catch(()=>widget.content.append(node("p","sea-error","地图未通过核对或未加载，仍可查看候选表。")));
    }
  }
  const root=document.getElementById("sea-root");
  if(root){
    const id=location.pathname.split("/").pop();
    root.append(node("p","sea-caption","正在读取候选与影像…"));
    getData("/maritime/queries/"+id+"/map.json").then(data=>{
      const widget=card(data,true);root.replaceChildren(widget.box);
      document.title=data.date+" · "+data.selected+" 个候选 · Maritime";
      return map(data,widget,true);
    }).catch(()=>error(root,"无法加载这份已校验的结果，请返回对话重新查询。"));
  }
  return {add,submissions};
})();
