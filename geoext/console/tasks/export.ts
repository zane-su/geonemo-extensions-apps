import type { Point, Task } from "./types";

// Keep the detector's raw score type and all matching coordinates, never just the visible top rows.
export function exportPoints(task:Task,rows:Point[],port:boolean,score:number,format:"csv"|"geojson") {
  const source={run_id:task.id,record_id:task.inputs[0],sensor:task.sea!.sensor,
    score_type:task.sea!.sensor==="sentinel-1"?"objectness":"detector_score",calibrated:false};
  const text=format==="csv" ? "\uFEFF"+[Object.keys(source).join(",")+",candidate_id,lon,lat,score",
    ...rows.map(row=>[...Object.values(source),row.id,row.lon,row.lat,row.score].join(","))].join("\r\n")+"\r\n" :
    JSON.stringify({type:"FeatureCollection",filters:{scope:port?"port":"full",min_score:score},features:rows.map(row=>({
      type:"Feature",id:row.id,geometry:{type:"Point",coordinates:[row.lon,row.lat]},
      properties:{...source,candidate_id:row.id,score:row.score}
    }))});
  const blob=new Blob([text],{type:format==="csv"?"text/csv;charset=utf-8":"application/geo+json"});
  const link=document.createElement("a");
  link.href=URL.createObjectURL(blob);
  link.download=[source.record_id,source.run_id,port?"port":"full","ge"+score].join("_")+"."+format;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),5000);
}
