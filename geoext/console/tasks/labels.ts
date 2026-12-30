import type { Kind, Source, Status, Task } from "./types";
type Pair = [string,string];
export const labels:Record<Kind | "all",Pair> = {
  benchmark:["Benchmarks","基准评测"],
  all:["All tasks","全部任务"], maritime:["Maritime","Maritime 船舶检测"], change:["Change detection","双时相变化检测"],
  match:["Optical & SAR","光学与 SAR 匹配"], water:["Water levels","水位异常分析"],
  sam:["SAM 2.1","SAM 2.1"],sam3:["SAM 3","SAM 3"],dinov3:["DINOv3","DINOv3"],
  olmoearth:["OlmoEarth","OlmoEarth"],tessera:["TESSERA","TESSERA"],
};
export const sources:Record<Source,Pair> = {
  pi:["Pi Agent","Pi Agent"], qwen:["Qwen Agent · archive","Qwen Agent · 历史"], pack:["Pack · MCP","独立 Pack · MCP"], cli:["Local CLI · Skill","本地命令行 · Skill"],
  api:["GeoNeMo API / MCP","GeoNeMo API / MCP"],
};
export const statuses:Record<Status,Pair> = {
  succeeded:["Completed","已完成"], failed:["Failed","失败"], running:["Running","运行中"], validating:["Validating","校验中"],
  queued:["Queued","排队中"],cancelled:["Cancelled","已取消"],unknown:["Unverified","待核实"],
};
export const phaseNames:Record<string,Pair> = {
  source_validation:["Validating source","校验输入"],preprocessing:["Preprocessing","预处理"],inference:["Inference","模型推理"],
  postprocessing:["Postprocessing","后处理"],persisting:["Saving results","保存结果"],complete:["Complete","完成"],
  cancelling:["Cancellation requested","正在取消"],queued:statuses.queued,running:statuses.running,
};
export const count=(n:number)=>n.toLocaleString("en-US");
export const time=(v?:string,short=false)=>{
  if(!v || !Number.isFinite(Date.parse(v))) return "—";
  const stamp = new Date(Date.parse(v)+28800000).toISOString().replace("T"," ");
  return short ? stamp.slice(5,16) : stamp.slice(0,19);
};
export function duration(n?:number) {
  if (n===undefined || n<0 || !Number.isFinite(n)) return "—";
  if(n<60) return Number(n.toFixed(2))+" s";
  const s = Math.floor(n);
  return (s>=3600?Math.floor(s/3600)+" h ":"")+Math.floor(s/60)%60+" min "+s%60+" s";
}
export function title(task: Task,zh:boolean) {
  if(task.kind==="benchmark" && task.model) return task.model;
  if(task.kind==="maritime") return (task.sea?.sensor==="sentinel-1" || task.inputs[0]?.startsWith("s1-")) ?
    "Sentinel-1 · SAR" : "Sentinel-2 · "+(zh?"光学":"Optical");
  return labels[task.kind][zh?1:0];
}
export function result(task:Task,zh:boolean) {
  const e=task.earth;
  if(e?.stats) {
    const s=e.stats;
    if(s.selected!=null)return (zh?"入选 ":"Selected ")+s.selected+" / "+s.examined;
    if(s.top1_correct!=null)return "Top 1 · "+s.top1_correct+" / "+s.queries;
    if(s.held_out_scenes!=null)return (zh?"正片 ":"Hit ")+s.positive_chips_selected+" / "+s.held_out_scenes;
    if(s.micro_iou!=null)return "IoU "+s.micro_iou.toFixed(3);
    return e.frames.length+(zh?" 张":" images");
  }
  if(e?.metric==="mask") return e.nonempty+" / "+e.frames.length+(zh?" 期有掩膜":" with masks");
  if(e?.metric==="rank") return e.frames.length+(zh?" 张相似图":" matches");
  if(e?.metric==="cosine") return e.frames.length===1?(zh?"五期联合编码":"Five-date fusion"):(zh?"逐期特征图":"Per-date features");
  if(task.sea?.count!=null) return count(task.sea.count)+(zh?" 个候选":" candidates");
  if(task.change) return task.change.pct_of_observable.toFixed(2)+(zh?"% 变化":"% changed");
  if(task.match) return "IoU "+task.match.valid_iou.toFixed(4);
  if(task.water) return "z = "+task.water.height.z.toFixed(4);
  return phaseNames[task.phase]?.[zh?1:0] || "—";
}
