"""Only the server constructs RPC commands and chooses which tools Pi can use."""

import asyncio
import json
import os
import signal
import time
from pathlib import Path

import qwenpi as pi
from geoext.pilink import INTERNAL, REMOTE
from geoext.pilink import TOOLS as GEO

DRAFT = {"read_draft", "write_draft"}
TOOLS = {"geo": GEO, "chat": set(), "draft": DRAFT}


def command(mode, effort, folder, uid, backend="lora"):
    if backend not in ("lora", "fastflow"):
        raise ValueError("未注册的网页后端")
    cmd, env = pi.pi_command("geo" if mode == "geo" else "chat", effort, backend=backend)
    cmd.remove("--no-session")
    cmd += ["--mode", "rpc", "--session-dir", str(folder), "--session-id", uid]
    if mode == "geo":
        cmd[cmd.index("--append-system-prompt") + 1] += (
            "网页自动展示工具返回的预览与跳转链接，文本里无需输出链接和本地路径。"
        )
    elif mode == "draft":
        cmd.remove("--no-tools")
        env["PI_WEB_DRAFT"] = str(folder / "draft.txt")
        cmd += [
            "-e",
            str(Path(__file__).with_name("draft.ts")),
            "--no-builtin-tools",
            "--tools",
            ",".join(sorted(DRAFT)),
            "--append-system-prompt",
            (
                "你在浏览器内协助用户编写单文件草稿。每次先用 read_draft 读取最新内容，"
                "如用户要求编写或修改，用 write_draft 写回完整代码。仅解释时不修改。"
                "不能运行代码。用中文简要说明更改和验证局限，不重复整段草稿。"
            ),
        ]
    else:
        cmd += [
            "--append-system-prompt",
            "此会话是自由对话。没有工具或本地数据访问权限。",
        ]
    return cmd, env


def read_result(event):
    result = event.get("result", {})
    if event["toolName"] in INTERNAL:
        return {"verified": not event.get("isError", False)}
    data = result.get("structuredContent")
    remote = event["toolName"] in REMOTE
    if not isinstance(data, dict) or ("verified" not in data and not remote):
        try:
            data = json.loads(result["content"][0]["text"])
        except (KeyError, TypeError, IndexError, ValueError):
            data = {}
    if remote:
        # Core MCP has its own envelope. Show only counts and public identifiers.
        evidence = {"verified": not event.get("isError", False)}
        if isinstance(data, dict) and evidence["verified"]:
            for key in ("total", "count", "collection", "corpus", "record_id"):
                if isinstance(data.get(key), (str, int)):
                    evidence[key] = data[key]
            if isinstance(data.get("items"), list):
                evidence["count"] = len(data["items"])
        return evidence
    if not isinstance(data, dict) or data.get("verified") is not True:
        return {
            "verified": False,
            "error": str(data.get("error", "参数或工具校验未通过"))[:210]
            if isinstance(data, dict)
            else "调用失败",
        }
    # No local paths, arbitrary model-produced links, or API URLs are forwarded.
    keys = (
        "resources",
        "cached",
        "candidates",
        "bbox",
        "acquired_at",
        "platform",
        "references",
        "error",
        "change",
        "match",
        "water",
        "skill",
        "known_status",
        "top3",
        "top14_by_date",
        "memory_total_GiB",
        "memory_available_GiB",
        "swap_used_GiB",
        "gpu_busy_percent",
        "pixels",
        "area_m2",
        "area_km2",
        "hectares",
        "distance_km",
        "km",
        "time",
        "verified",
        "dataset",
        "version",
        "total",
        "offset",
        "series",
        "source_counts",
        "ndvi_peak_support",
        "views",
        "selected_class_percent",
        "sample_id",
        "scene",
        "selected_date",
        "parent",
        "min_clear_s2",
        "start",
        "end",
        "notes",
        "items",
        "datasets",
        "run_id",
        "pack",
        "status",
        "model",
        "dates",
        "frames",
        "parents",
        "sites",
        "target",
        "submitted",
        "batch",
        "args",
        "operation",
        "selection",
        "stats",
        "samples",
        "elapsed",
        "metric",
        "nonempty",
        "case",
        "task_batch",
        "matches",
        "query",
        "groups",
        "tasks",
        "display",
        "links",
        "record_id",
        "phase",
        "sensor",
        "registered_run",
        "count",
        "date",
        "name",
        "uri",
        "sha256",
        "by_date",
        "result_available",
        "selected",
        "note",
        "sample",
        "warning",
        "total_detections",
        "instructions",
        "catalogs",
        "scene_index",
        "filters",
        "missing_dates",
        "space_id",
        "mcp_calls",
        "data",
        "selected_score_max",
        "selected_score_min",
        "task_url",
        "source",
        "size",
        "resolution_m",
        "collections",
        "summary",
        "cloud_pct",
        "lowest",
        "candidate_count",
        "key",
        "record_ids",
        "model_name",
        "values",
        "total_matches",
        "selection_id",
    )

    def clean(v):
        if isinstance(v, dict):
            return {
                k: clean(x)
                for k, x in v.items()
                if k not in {"preview", "files", "task_url", "url", "path"}
            }
        if isinstance(v, list):
            return [clean(x) for x in v]
        return v

    return clean({k: data[k] for k in keys if k in data})


async def rpc(folder, uid, mode, question, effort, emit, refs="", backend="lora", read_only=False):
    cmd, env = command(mode, effort, folder, uid, backend)
    provider = cmd[cmd.index("--provider") + 1]
    model = cmd[cmd.index("--model") + 1]
    if mode == "geo":
        if read_only:
            cmd[cmd.index("--append-system-prompt") + 1] += (
                "本轮只读。可查询数据、任务和已有结果，不能新建、取消或修改作业。"
            )
        env["PI_GEO_CONTEXT"] = json.dumps(
            {"question": question, "refs": refs, "read_only": read_only}, ensure_ascii=False
        )
    start = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        env=env,
        cwd=pi.workdir(backend),
        start_new_session=True,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=16 * 1024 * 1024,
    )
    tools = {}
    answer = ""
    usage = {"input": 0, "output": 0, "cacheRead": 0}
    steps = []
    step_start = start

    async def receive():
        while line := await proc.stdout.readline():
            yield json.loads(line)
        raise RuntimeError("Pi 进程意外结束，请检查模型和扩展。")

    try:
        proc.stdin.write((json.dumps({"type": "prompt", "message": question}) + "\n").encode())
        await proc.stdin.drain()
        async for ev in receive():
            kind = ev["type"]
            if kind == "response" and (
                not ev["success"] or ev.get("data", {}).get("disposition") == "handled"
            ):
                raise RuntimeError("Pi 未启动本次请求，请输入自然语言问题。")
            if kind == "message_update":
                msg = ev["assistantMessageEvent"]
                if msg["type"] == "text_delta":
                    await emit("delta", text=msg["delta"])
            if kind == "message_start" and ev["message"]["role"] == "assistant":
                step_start = time.monotonic()
                await emit("step")
            if kind == "message_end" and ev["message"]["role"] == "assistant":
                msg = ev["message"]
                if msg.get("provider") != provider or msg.get("model") != model:
                    raise RuntimeError("Pi 返回的模型不匹配，已停止本次请求。")
                for key in usage:
                    usage[key] += msg.get("usage", {}).get(key, 0)
                steps.append(
                    {
                        **{k: msg.get("usage", {}).get(k, 0) for k in usage},
                        "stop": msg.get("stopReason"),
                        "seconds": round(time.monotonic() - step_start, 3),
                    }
                )
                answer = "".join(c["text"] for c in msg["content"] if c["type"] == "text")
                if msg.get("stopReason") in {"aborted", "error"}:
                    raise RuntimeError("Pi 推理失败，可稍后重试或新建会话。")
            if kind in ("tool_execution_start", "tool_execution_end"):
                name = ev["toolName"]
                if name not in TOOLS[mode]:
                    raise RuntimeError("工具不在当前模式的许可范围内。")
                key = ev["toolCallId"]
                if kind == "tool_execution_start":
                    tools[key] = {
                        "id": key,
                        "name": name.removeprefix("mcp__geonemo__"),
                        "args": ev.get("args", {}) if name in GEO else {},
                    }
                else:
                    tool = tools[key]
                    data = read_result(ev) if name in GEO else {}
                    tool.update(
                        ok=not ev.get("isError") and data.get("verified", True),
                        result=data,
                        ms=ev.get("durationMs"),
                    )
                await emit("tool", tool=tools[key])
            if kind == "agent_settled":
                if ev.get("aborted") or not answer.strip():
                    raise RuntimeError("Pi 没有返回完整答复，请重试。")
                break
    finally:
        # Terminate Pi and its stdio MCP subprocess even after a browser disconnect.
        if proc.returncode is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                await asyncio.wait_for(proc.wait(), 2)
            except TimeoutError:
                os.killpg(proc.pid, signal.SIGKILL)
                await proc.wait()
            except ProcessLookupError:
                pass
    return {
        "question": question,
        "answer": answer,
        "tools": list(tools.values()),
        "usage": usage,
        "backend": backend,
        "read_only": read_only,
        "provider": provider,
        "model": model,
        "steps": steps,
        "effort": effort,
        "seconds": round(time.monotonic() - start, 2),
    }
