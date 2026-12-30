import { useState } from "react";
import { useLocalGeo } from "@/components/LocalGeo";
import type { EarthFrame,Task } from "./types";
import { labels,count } from "./labels";

export function Earth({task,rows}:{task:Task;rows:Task[]}) {
  const {tr,zh}=useLocalGeo();
  const [selected,choose]=useState(0);
  const [original,showOriginal]=useState(false);
  const e=task.earth!;
  const current=e.frames[selected];
  const rank=e.metric==="rank";
  const mask=e.metric==="mask";
  const related=rows.filter(r=>r.earth && (r.id===task.id || (task.batch && r.batch===task.batch) ||
    e.parents.includes(r.id) || r.earth.parents.includes(task.id))).reverse();
  const file=(name:string)=>"/tasks/earth-files/"+task.id+"/"+name;
  const month=(f:EarthFrame)=>f.joint?tr("Joint","五期融合"):f.date.slice(5);
  const stat=(f:EarthFrame)=>mask?count(f.area_m2??0)+" m²":rank?f.cosine?.toFixed(4):f.mean?.toFixed(4)??"—";
  const mode=e.args.mode==="nano"?"v1.2 Nano":e.args.mode==="joint"?tr("Joint","联合编码"):
    e.args.mode==="per_date"?tr("Per date","逐期编码"):null;
  const prompt=e.args.prompt||e.args.region;
  const roi=prompt?.startsWith("ep_")?tr("Upstream mask","上游分割掩膜"):prompt==="island_box"?tr("Island proposal","孤立地物光谱框"):
    prompt==="full"?tr("Full window","全窗口"):prompt;
  return <section className="ep">
    {related.length>1 && <nav className="ep-related" aria-label={tr("Related tasks","关联任务")}>
      <span>{tr("Related","关联任务")}</span>
      {related.map(r=><a href={"/tasks?run="+r.id} aria-current={r.id===task.id?"page":undefined}
        key={r.id}>{labels[r.kind][zh?1:0]}{e.parents.includes(r.id)?" · "+tr("input","输入"):""}</a>)}
    </nav>}
    {current && <>
      <div className="tc-facts">
        <div><small>{mask?tr("Estimated area","掩膜估算面积"):rank?tr("Cosine","余弦相似度"):tr("Mean cosine","区域余弦均值")}</small><strong>{stat(current)}</strong></div>
        <div><small>{mask?tr("Pixels","掩膜像元"):rank?tr("Gallery","图库切片"):tr("Valid cells","有效网格")}</small>
        <strong>{count(current.pixels??e.gallery??current.valid??0)}</strong></div>
        <div><small>{mask?tr("Nonempty","有掩膜的日期"):rank?tr("Rank","命中排名"):tr("Region cells","区域网格")}</small>
        <strong>{mask?e.nonempty+" / "+e.frames.length:rank?"# "+(selected+1):count(current.region_cells??0)}</strong></div>
      </div>
      <div className="ep-title"><span>{task.model} {mode && " · "+mode}</span>
        <span>{e.shape?.join(" × ") || roi}</span></div>
      <div className="tc-pair">
        <figure><img src={file((e.reference||current).source)} width={128} height={128} alt={tr("Source RGB","原始真彩色切片")}/>
          <figcaption>{rank?tr("Reference","参考图"):current.joint?tr("First date","首期参考图"):"RGB"} · {(e.reference||current).date}</figcaption>
        </figure>
        <figure><img src={file(current.layer)} width={128} height={128} alt={tr("Model output","模型结果")}/>
          <figcaption>{rank?"#"+(selected+1)+" · "+current.site:mask?tr("Mask","目标掩膜"):tr("Cosine","余弦热图")} · {month(current)}</figcaption>
        </figure>
      </div>
      {e.scale && <div className="ep-scale"><span>{e.scale[0].toFixed(3)}</span><i/><span>{e.scale[1].toFixed(3)}</span>
        <span>{tr("Cosine · P2–P98","余弦 · 2%–98% 分位")}</span></div>}
      {e.frames.length>1 && <>
        <div className="ep-title"><span>{rank?tr("Matches","相似切片"):tr("Observation dates","各期结果")}</span>
          {!rank && <button type="button" aria-pressed={original} onClick={()=>showOriginal(!original)}>
            {original?tr("Show results","看结果图"):tr("Show RGB","看真彩色")}</button>}</div>
        <div className="ep-strip">
          {e.frames.map((f,i)=><button type="button" key={f.chip_id} aria-pressed={selected===i} onClick={()=>choose(i)}>
            <img src={file(original?f.source:f.layer)} width={128} height={128} alt={f.site}/>
            <span>{rank?"#"+(i+1)+" · ":""}{month(f)}</span>
            <strong>{stat(f)}</strong>
          </button>)}
        </div>
      </>}
      <p className="tc-note" aria-live="polite">{current.site} · {current.lat.toFixed(5)}° N, {Math.abs(current.lon).toFixed(5)}° W
        {current.box && " · "+tr("Box ","像素框 ")+current.box.join(", ")}
        {current.instances!=null && " · "+current.instances+tr(" instances"," 个文本提示实例")}
        {e.details && " · "+e.details.step_m+" m · "+roi}</p>
      <p className="tc-note">{mask?tr("Green fill, yellow boundary. Nominal area at 100 m² per pixel. No ground truth.","绿色为分割区域，黄色为边缘。面积按每像元 100 m² 估算，未经真值校准。"):
        rank?tr("DINOv3 retrieval excludes the reference image. Scores are not probabilities.","已排除参考图本身。视觉相似度不能作为地物识别概率。"):
        (current.joint?tr("Five optical dates fused into one grid.","10 月五期光学观测融合为一张特征图。"):
          tr("Reference date ","查询区域基准日期 ")+e.ref_date+" · ")+
          tr("Blue to yellow shows increasing cosine to the reference region. Grey is invalid.","蓝到黄表示与查询区域均值向量的余弦逐渐增大，灰色为无效格。")}</p>
      <div className="ep-files">
        {["summary.json","data.npz","masks.geojson","finding.md"].filter(f=>e.files?.[f]).map(f=>
          <a key={f} download href={file(f)}>{f==="summary.json"?tr("Evidence","来源与参数"):f==="data.npz"?"NPZ":f==="masks.geojson"?"GeoJSON":tr("Draft","结论草稿")} ↓</a>)}
      </div>
    </>}
  </section>;
}
