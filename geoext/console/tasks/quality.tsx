import {useLocalGeo} from "@/components/LocalGeo";

export type Quality = {
  cloud_pct?: number|null; thick_pct?: number|null; thin_pct?: number|null; shadow_pct?: number|null;
  clear_pct?: number; valid_pct?: number; radar_valid_pct?: number;
  brightness:number; sharpness?:number|null; clipped_pct:number; unclipped_pct:number;
};

export function pct(v?:number|null) {
  if(v==null) return "—";
  if(v>0 && v<0.01) return "<0.01%";
  if(v<100 && v>99.99) return ">99.99%";
  return Number(v.toFixed(2))+"%";
}

export function QualityReadout({q,detail=false}:{q:Quality;detail?:boolean}){
  const {tr}=useLocalGeo();
  const optical=q.clear_pct!=null;
  const fields=[
    ...(optical?[[tr("Cloud","估算云量"),pct(q.cloud_pct)],[tr("Shadow","云影"),pct(q.shadow_pct)],
      [tr("Clear","可见地表"),pct(q.clear_pct)],[tr("Valid","光学有效"),pct(q.valid_pct)],
      [tr("SAR valid","VV 有效"),pct(q.radar_valid_pct)]]:[]),
    ...(!optical||detail?[[tr("Clipped","纯黑白"),pct(q.clipped_pct)],[tr("Brightness","亮度"),q.brightness],
      [tr("Sharpness","清晰度"),q.sharpness??"—"]]:[])
  ];
  return <div className="sb-quality" data-quality>
    {fields.map(([k,v])=><span key={k}>{k} <b>{v}</b></span>)}
    {detail&&<small>{optical?tr("OmniCloudMask v4 · Red, green and NIR. Cloud and shadow use valid pixels. Clear coverage uses the entire image.",
      "OmniCloudMask v4 · 红、绿、近红外。云和云影按光学有效区统计，可见地表按整幅统计。"):
      tr("No cloud estimate. Compare exposure and sharpness within a sensor.","未估算云量。曝光和清晰度仅供同源影像比较。")}</small>}
  </div>;
}

export function CloudLegend(){
  const {tr}=useLocalGeo();
  return <div className="sb-legend" data-cloud-legend>
    {[[tr("Thick cloud","厚云"),"#f58d26"],[tr("Thin cloud","薄云"),"#dec0ff"],[tr("Shadow","云影"),"#ea4788"],[tr("Invalid","无效"),"#757c85"]].map(([name,color])=>
      <span key={name}><i style={{background:color}}/>{name}</span>)}
    <span>{tr("Clear pixels retain RGB","可见地表保留原色")}</span>
  </div>;
}

export function Conditions({args}:{args:Record<string,unknown>}){
  const {tr}=useLocalGeo();
  const names:Record<string,string>={
    max_cloud:tr("Cloud ≤ ","云量 ≤ "),min_cloud:tr("Cloud ≥ ","云量 ≥ "),max_shadow:tr("Shadow ≤ ","云影 ≤ "),
    min_clear:tr("Clear ≥ ","可见地表 ≥ "),min_valid:tr("Optical valid ≥ ","光学有效 ≥ "),min_radar:tr("SAR valid ≥ ","VV 有效 ≥ "),
    max_clipped:tr("Clipped ≤ ","纯黑白 ≤ "),min_sharpness:tr("Sharpness ≥ ","清晰度 ≥ ")};
  const values=Object.entries(names).filter(([k])=>args[k]!=null).map(([k,label])=>label+args[k]+(k==="min_sharpness"?"":"%"));
  if(args.labeled!=null) values.push(args.labeled?tr("Labeled","有标注"):tr("Unlabeled","无标注"));
  if(args.region) values.push(String(args.region));
  if(args.limit) values.push(tr("Limit ","最多 ")+args.limit);
  return <p className="tc-note sb-conditions">{values.join(" · ")}</p>;
}
