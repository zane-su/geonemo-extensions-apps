"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { Languages } from "lucide-react";

const localeKey = "geonemo.local.language";
const eventName = "geonemo-language-change";
const dict: Record<string, string> = {
  "Task center": "任务中心",
  "Overview": "概览", "Status": "状态", "Telemetry": "遥测", "Skills & Tools": "技能和工具",
  "Data": "数据", "Ingest": "导入", "Catalog": "目录", "Embeddings": "向量检索", "API benchmark": "API 性能",
  "Service plane": "服务", "Knowledge": "知识", "GKB": "GKB 知识库", "Service UIs": "其他入口",
  "External access": "外部访问", "OpenAPI schema": "OpenAPI 接口", "Searchable": "可检索",
  "searchable vectors": "可检索向量", "Parquet fragments": "Parquet 分片",
  "retained / imported vectors": "已保留或导入的向量", "Fixed release": "固定发布", "Fixed selection": "固定选择",
  "overview": "概览", "explore": "探索", "activity": "活动", "configuration": "配置",
  "Dimensions": "维度", "Precision": "精度", "Latitude": "纬度", "Longitude": "经度",
  "Sensing time": "采集时间", "Chip size": "切片边长", "Row": "分片内行号",
  "unreviewed": "未审核", "unknown": "未知", "isolated-development": "隔离开发环境"
};

function locale() {
  try { return localStorage.getItem(localeKey) !== "en"; }
  catch { return true; }
}

function listen(cb: () => void) {
  window.addEventListener(eventName, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(eventName, cb);
    window.removeEventListener("storage", cb);
  };
}

export function useLocalGeo() {
  const zh = useSyncExternalStore(listen, locale, () => false);
  return {
    zh,
    tr: (en: string, chinese?: string) => zh ? (chinese ?? dict[en] ?? en) : en
  };
}

export function LocalLanguage() {
  const {zh} = useLocalGeo();
  useEffect(() => { document.documentElement.lang = zh ? "zh-CN" : "en"; }, [zh]);
  return <button type="button" title="中文 / English" aria-label="中文 / English"
    className="inline-flex items-center gap-1.5 rounded border border-border bg-card px-2.5 py-1.5 text-xs hover:bg-accent"
    onClick={() => {
      try { localStorage.setItem(localeKey, zh ? "en" : "zh"); }
      catch { return; }
      window.dispatchEvent(new Event(eventName));
    }}><Languages size={14}/>{zh ? "English" : "中文"}</button>;
}

// Pi Web and the Console use different loopback ports.
// Static HTML has no trusted browser address until hydration.
export function useAgentUrl() {
  return useSyncExternalStore(listen, () => location.protocol+"//"+location.hostname+":17861/", () => undefined);
}
