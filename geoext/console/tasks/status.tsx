import { AlertTriangle, CircleCheck, Radar } from "lucide-react";
import { useLocalGeo } from "@/components/LocalGeo";
import { statuses } from "./labels";
import { pending, type Task } from "./types";

export function StatusTag({task}:{task:Task}) {
  const {zh}=useLocalGeo();
  const Icon = task.status==="succeeded" ? CircleCheck : pending(task.status) ? Radar : AlertTriangle;
  return <span className={"tc-state "+task.status}><Icon size={13}/>{statuses[task.status][zh?1:0]}</span>;
}
