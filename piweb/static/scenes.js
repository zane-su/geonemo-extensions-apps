// Reusable, local-only viewer of verified GeoNeMo scene observations.
export function sceneViewer(el, svgNode, ask, box, statusInfo, isBusy){
  const $ = id=>document.getElementById(id);
  const isDay=d=>/^\d{4}-\d{2}-\d{2}$/.test(d);
  const coords=r=>"北纬 "+r.lat.toFixed(5)+"° · 西经 "+Math.abs(r.lon).toFixed(5)+"°";
  const short=r=>r.lat.toFixed(4)+"°N  "+Math.abs(r.lon).toFixed(4)+"°W";
  function preview(r,day=r.date){
    if(!isDay(day) || !/^r\d{1,5} c\d{1,5}$/.test(r.chip)) throw new Error("无效切片");
    return "/preview/"+day+"/"+r.chip.replace(" ","_")+"_s128.webp";
  }
  function button(label,action,cls="sc-action"){
    const b=el("button",cls,label);
    b.type="button"; b.onclick=action;
    return b;
  }
  function run(prompt){
    if(isBusy()) return;
    $("dialog").close();
    ask(prompt);
  }
  function photo(r,day=r.date,overlay=true){
    const wrap=el("span","sc-frame"),img=el("img");
    img.alt=r.topic+" · "+day+" · "+r.chip;
    img.width=128;img.height=128;img.src=preview(r,day);
    img.onerror=()=>wrap.replaceChildren(el("span","sc-lost","预览不可用"));
    wrap.append(img);
    if(overlay && day===r.date && Array.isArray(r.shape?.box)){
      const [x,y,right,bottom]=r.shape.box;
      const svg=svgNode("svg",{viewBox:"0 0 128 128","aria-hidden":"true",class:"sc-outline"});
      const a=Math.max(1,x-3),b=Math.max(1,y-3),w=Math.min(right+3,127)-a,h=Math.min(bottom+3,127)-b;
      for(const [color,width] of [["#002224",2.4],["#75f2cb",1.15]]){
        svg.append(svgNode("rect",{x:a,y:b,width:w,height:h,rx:2,fill:"none",
            stroke:color,"stroke-width":width,"stroke-dasharray":"5 2"}));
      }
      wrap.append(svg);
    }
    return wrap;
  }
  function openDetail(r,days){
    const dlg=$("dialog"), panel=$("dialog-content");
    dlg.classList.add("scene-dialog");
    $("dialog-title").textContent=r.topic+" · "+r.chip;
    const top=el("div","sc-inspector"), view=el("div","sc-large"),side=el("div","sc-aside");
    const title=el("strong","sc-date"),caption=el("p"),quote=el("p","sc-quote");
    const download=el("a","sc-action","下载原图");download.download="";
    const actions=el("div","sc-controls");
    const full=button("复核五期",()=>run("请调用同地复核，展示 "+r.chip+" 同一位置全部五期原图，比较可见变化。"));
    const similar=button("以图找相似",()=>run("以 "+title.textContent+" 的 "+r.chip+" 为查询图，在五景中找最相似的 6 张切片，排除原图。"));
    for(const action of [full,similar]){
      action.dataset.ask="true";
      action.disabled=isBusy();
    }
    actions.append(full,similar,download);
    const locate=el("div","sc-source",coords(r));
    side.append(title,locate,el("div","sc-source","Sentinel-2 L2A · 10 m · 128 × 128 px"),caption,quote,actions);
    top.append(view,side);
    const strip=el("div","sc-film"),buttons=[];
    function choose(day){
      const current=day===r.date;
      title.textContent=day;
      view.replaceChildren(photo(r,day,false));
      caption.textContent=current?r.evidence:"同一切片中心的另一日期原图，供目视对照。";
      quote.textContent=current && r.shape?`${r.shape.support} 期可见 · 外围水体占比约 ${Math.round(100*r.shape.ring_water)}%`:
        (current && r.cosine!=null?"图文余弦 "+r.cosine.toFixed(3)+" · 仅用于排序":"");
      download.href=preview(r,day);download.download=day+"_"+r.chip.replace(" ","_")+".webp";
      for(const b of buttons) b.setAttribute("aria-pressed",String(b.dataset.date===day));
    }
    for(const day of days){
      const b=button("",()=>choose(day),"sc-day");
      b.dataset.date=day;b.setAttribute("aria-label",day);
      b.append(photo(r,day,false),el("span","",day.slice(5)));
      buttons.push(b);strip.append(b);
    }
    const details=el("details","sc-ref");
    details.append(el("summary","","查看本次命中的原始产品和引用"),el("div","",r.date+" · "+r.product),el("code","",r.ref));
    panel.replaceChildren(top,el("div","sc-label","同一地点 · 点选日期切换"),strip,details);
    choose(r.date);
    if(!dlg.open)dlg.showModal();
    dlg.scrollTop=0;
    dlg.addEventListener("close",()=>dlg.classList.remove("scene-dialog"),{once:true});
  }
  function card(r,days){
    const b=button("",()=>openDetail(r,days),"sc-card");
    b.setAttribute("aria-label",r.topic+"第"+r.rank+"张，"+r.date+"，放大并比较不同日期");
    const f=photo(r);
    f.append(el("span","sc-number tone-"+r.group,String(r.id).padStart(2,"0")));
    const label=el("span","sc-copy");
    label.append(el("strong","",r.date),el("span","sc-coord",short(r)),el("span","sc-note",r.evidence));
    if(r.distance_km!=null)label.append(el("span","sc-source","距检索中心 "+r.distance_km.toFixed(3)+" km"));
    b.append(f,label);
    if(r.shape) label.append(el("span","sc-shape",r.shape.support+" 期可见"+(r.shape.cross_border?" · 跨图边界":" · 四周环水")));
    b.title="点击放大 · "+r.chip+" · "+coords(r);
    return b;
  }
  function download(rows){
    const data={type:"FeatureCollection",name:"GeoNeMo Sentinel-2",features:rows.map(r=>({
      type:"Feature",geometry:{type:"Point",coordinates:[r.lon,r.lat]},
      properties:{id:r.id,topic:r.topic,rank:r.rank,date:r.date,utc:r.utc,chip:r.chip,
        location:"tile center",source:r.ref,product:r.product,gsd:r.gsd,chip_size:r.size,
        evidence:r.evidence,cosine:r.cosine,visible_dates:r.shape?.support??null,
        distance_km:r.distance_km,ranking_source:r.ranking_source,local_rank:r.local_rank}
    }))};
    const link=el("a"),url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/geo+json"}));
    link.href=url;link.download="geonemo-centers.geojson";link.click();
    setTimeout(()=>URL.revokeObjectURL(url),3000);
  }
  function boundaries(filters={}){
    const output=[];
    if(filters.bbox){
      const [w,s,e,n]=filters.bbox;
      output.push({label:"经纬度范围",color:"#ffd15a",vertices:[[w,s],[e,s],[e,n],[w,n]]});
    }
    if(filters.near){
      // Match the spherical distance used by the query. Project each vertex to the local mosaic.
      const [lon,lat,radius]=filters.near,rad=Math.PI/180;
      const phi=lat*rad,d=radius/6371.0088;
      const vertices=Array.from({length:120},(_,i)=>{
        const t=i*3*rad;
        const y=Math.asin(Math.sin(phi)*Math.cos(d)+Math.cos(phi)*Math.sin(d)*Math.cos(t));
        const dx=Math.atan2(Math.sin(t)*Math.sin(d)*Math.cos(phi),Math.cos(d)-Math.sin(phi)*Math.sin(y));
        return [lon+dx/rad,y/rad];
      });
      output.push({label:"半径 "+radius+" km",color:"#ffab62",vertices,center:[lon,lat]});
    }
    return output;
  }
  function mapView(rows,days,filters){
    const block=el("section","sc-map"), controls=el("div","sc-controls"),map=el("div","sc-map-host");
    const maps=statusInfo?.maps||[];
    const label=el("label","","区域底图");
    const selector=el("select");
    selector.setAttribute("aria-label","区域底图日期");
    for(const d of maps) selector.append(new Option(d.day,d.day));
    selector.value=rows[0].date;
    const my=y=>Math.asinh(Math.tan(y*Math.PI/180));
    const shapes=boundaries(filters);
    function draw(){
      const m=maps.find(x=>x.day===selector.value);
      if(!m||!isDay(m.day)) return;
      const project=([lon,lat])=>[(lon-m.west)/(m.east-m.west)*m.width,
        (my(m.north)-my(Math.max(-85,Math.min(85,lat))))/(my(m.north)-my(m.south))*m.height];
      const groups=new Map();
      for(const r of rows){
        const [x,y]=project([r.lon,r.lat]);
        if(!groups.has(r.chip))groups.set(r.chip,{x,y,points:[]});
        groups.get(r.chip).points.push(r);
      }
      const points=[...groups.values()],xs=points.map(p=>p.x),ys=points.map(p=>p.y);
      for(const shape of shapes){
        for(const [x,y] of shape.vertices.map(project)){
          xs.push(Math.max(0,Math.min(m.width,x)));ys.push(Math.max(0,Math.min(m.height,y)));
        }
      }
      const left=Math.min(...xs),top=Math.min(...ys);
      const spanY=Math.max(...ys)-top+325;
      const width=Math.min(m.width,Math.max(770,Math.max(...xs)-left+400,spanY*1.6));
      const height=Math.min(m.height,Math.max(width/1.6,spanY)), unit=width/700;
      const x0=Math.max(0,Math.min(m.width-width,(left+Math.max(...xs)-width)/2));
      const y0=Math.max(0,Math.min(m.height-height,(top+Math.max(...ys)-height)/2));
      const svg=svgNode("svg",{viewBox:[x0,y0,width,height].join(" "),class:"sc-map-base",
        role:"group","aria-label":"卫星底图及结果中心点"});
      const background=svgNode("image",{href:"/mosaic/"+m.day+".webp",x:0,y:0,width:m.width,height:m.height});
      background.addEventListener("error",()=>map.replaceChildren(el("p","","底图未通过校验，请查看原图卡片。")));
      svg.append(background);
      for(const shape of shapes){
        const line=shape.vertices.map(project).map(p=>p.join(",")).join(" ");
        const roi=svgNode("g",{class:"sc-region",role:"img","aria-label":shape.label});
        roi.append(svgNode("polygon",{points:line,fill:shape.color,"fill-opacity":0.055,
          stroke:"#202132","stroke-opacity":0.85,"stroke-width":3.4*unit}));
        roi.append(svgNode("polygon",{points:line,fill:"none",stroke:shape.color,
          "stroke-dasharray":(8*unit)+" "+(4*unit),"stroke-width":2.4*unit}));
        if(shape.center){
          const [x,y]=project(shape.center);
          const cross=svgNode("g",{transform:"translate("+x+" "+y+") scale("+unit+")",class:"sc-origin"});
          cross.append(svgNode("circle",{r:8,fill:"#1e192f",stroke:"white","stroke-width":1.5}),
            svgNode("path",{d:"M-5 0H5 M0 -5V5",stroke:shape.color,"stroke-width":2.5}));
          roi.append(cross);
        }
        svg.append(roi);
      }
      for(const {x,y,points:matches} of points){
        const r=matches[0];
        const marker=svgNode("g",{transform:"translate("+x+" "+y+") scale("+unit+")",
          tabindex:0,role:"button",class:"sc-marker tone-"+r.group,"aria-label":"查看 "+r.topic+" "+r.chip});
        const dot=svgNode("circle",{r:15,stroke:"white","stroke-width":2});
        const text=svgNode("text",{"text-anchor":"middle",y:5,fill:"white","font-size":14,"font-weight":600});
        text.textContent=r.id;
        const title=svgNode("title",{}); title.textContent=r.chip+" · "+matches.map(m=>m.topic).join(" / ");
        marker.append(title,dot,text);
        marker.onclick=()=>openDetail(r,days);
        marker.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();openDetail(r,days);}};
        svg.append(marker);
      }
      map.replaceChildren(svg);
    }
    selector.onchange=draw;label.append(selector);
    controls.append(label,el("span","sc-source","标号为切片中心 · 同址合并 · 上北"));
    if(shapes.length)controls.append(el("span","sc-source",
      "虚线表示筛选范围（"+shapes.map(s=>s.label).join("、")+"）"+(filters.near?" · 十字为检索中心":"")));
    block.append(controls,map);
    draw();
    return block;
  }
  function catalog(data){
    const panel=el("section","scene-panel sc-catalog");
    const idx=data.scene_index;
    if(idx)panel.append(el("h4","","可检索的真彩色切片"),el("p","",idx.region+" · "+idx.locations+" 处 × "+idx.dates.length+" 期 · "+idx.total+" 张"),
      el("p","sc-source",idx.dates.join("  /  ")),button("按描述找图",()=>{box.placeholder="输入场景、数量或日期…";box.focus();}));
    for(const cat of data.catalogs){
      const h=el("h4","",cat.source+" · "+cat.total+" 条");
      panel.append(h,el("p","sc-source",cat.collection));
      for(const rec of cat.records){
        const row=el("div","sc-record");
        row.append(el("strong","",rec.id),el("span","",[rec.utc?.slice(0,10),rec.sensor,rec.modality,rec.resolution_m?rec.resolution_m+" m":null].filter(Boolean).join(" · ")));
        panel.append(row);
      }
      if(!cat.records.length)panel.append(el("p","sc-source","未找到符合目录筛选条件的记录。"));
    }
    panel.append(el("p","sc-source",data.note));
    return panel;
  }
  function mount(data){
    if(data.display==="image_catalog")return catalog(data);
    const series=data.display==="scene_series";
    const raw=series?[{topic:"同地复核",items:data.items,note:data.note}]:data.groups;
    const sheet=el("section","scene-panel");
    const rows=[];
    const groups=raw.map((g,i)=>({...g,items:g.items.map(r=>{
      const row={...r,topic:g.topic,id:rows.length+1,group:i};
      rows.push(row);return row;
    })}));
    const head=el("div","sc-head"),titles=el("div"),tools=el("div","sc-controls");
    titles.append(el("h4","",series?"同一地点 · "+rows.length+" 期影像":"影像检索 · "+rows.length+" 张"),
        el("span","sc-source","洛杉矶港与长滩周边 · Sentinel-2 · 10 m"));
    const filters=data.filters, applied=[];
    if(filters?.dates?.length)applied.push(filters.dates.join("、"));
    if(filters?.place)applied.push("指定地点 "+filters.place);
    if(filters?.near)applied.push("中心 ("+filters.near.slice(0,2).join(", ")+")，半径 "+filters.near[2]+" km");
    if(filters?.bbox)applied.push("范围 "+filters.bbox.join(", "));
    if(filters?.exclude?.length)applied.push("排除 "+filters.exclude.length+" 个网格");
    if(applied.length)titles.append(el("div","sc-source sc-restrictions",applied.join(" · ")));
    const map=el("div","");
    if(rows.length){
      const toggle=button("查看地图",()=>{
        if(!map.childNodes.length)map.append(mapView(rows,data.dates,filters));
        map.hidden=!map.hidden;
        toggle.textContent=map.hidden?"查看地图":"收起地图";
        toggle.setAttribute("aria-expanded",String(!map.hidden));
      });
      map.hidden=true;
      if(statusInfo?.maps?.length)tools.append(toggle);
      tools.append(button("导出 GeoJSON",()=>download(rows)));
    }
    head.append(titles,tools);sheet.append(head,map);
    if(data.missing_dates?.length)sheet.append(el("div","sc-warning","无影像日期 · "+data.missing_dates.join("、")));
    for(const [i,g] of groups.entries()){
      const group=el("section","sc-group");
      const sub=el("div","sc-head"),topic=el("div","sc-topic tone-"+i);
      topic.append(el("strong","",series?rows[0]?.chip||"同地复核":g.topic));
      if(!series)topic.append(el("span","",g.items.length+" 处"));
      sub.append(topic);
      if(g.checked)sub.append(el("span","sc-source","视觉复核 "+g.checked+" 张"));
      group.append(sub);
      if(g.items.length){
        const grid=el("div","sc-grid");
        for(const r of g.items)grid.append(card(r,data.dates));
        group.append(grid);
      }
      if(g.note) group.append(el("p",g.items.length?"sc-hint":"sc-empty",g.note));
      sheet.append(group);
    }
    sheet.append(el("p","sc-credit",rows.length?"点击切片可放大、对比五期或以图找相似。坐标为切片中心。":"本机可用日期 · "+data.dates.join("、")),
      el("small","sc-credit","含经处理的 Copernicus Sentinel 数据（2026） · 图像解释仅作目视参考"));
    return sheet;
  }
  return mount;
}
