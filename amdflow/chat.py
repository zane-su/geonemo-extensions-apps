"""Same loopback-only, streamed OpenAI request and timer for both engines."""

import hashlib
import http.client
import json
import time

import qwen4
import qwenpi as pi

MODELS = {
    "lora": (pi.endpoint("lora")[2], pi.ALIAS, qwen4.key_file("lora", pi.ROOT / "service.key")),
    "fastflow": (pi.endpoint("fastflow")[2], pi.TAG, None),
}


def verify(backend):
    pi.check(backend)
    # Model processes belong to their external managers. Sample aggregate device counters only.
    return None


def stream(backend, messages, cap=128, *, effort="off", cache=True, tools=None, timeout=300):
    port, model, key = MODELS[backend]
    data = {
        "model": model,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": 0,
        "top_k": 1,
        "max_tokens": cap,
        "chat_template_kwargs": {
            "enable_thinking": effort != "off",
            "reasoning_effort": effort,
        },
    }
    if backend == "fastflow":
        # This catalog entry runs through Qwen3_5VL with Qwen4's template.
        # Its effort selector is the top-level OpenAI field.
        del data["chat_template_kwargs"]
        data["reasoning_effort"] = "none" if effort == "off" else effort
    else:
        data.update(cache_prompt=cache, reasoning_effort=effort)
    if tools:
        data["tools"] = tools
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Authorization"] = "Bearer " + qwen4.credential(key)
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    digest = hashlib.sha256(
        json.dumps(messages, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    first = first_any = last = None
    pieces, reasoning, calls = [], [], {}
    usage, times, finish = {}, {}, None
    done = False
    started = time.perf_counter()
    try:
        conn.request("POST", "/v1/chat/completions", body, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(
                f"HTTP {response.status} {response.read(320).decode(errors='replace')}"
            )
        for line in response:
            if not line.startswith(b"data:"):
                continue
            now = time.perf_counter()
            chunk = line[5:].strip()
            if chunk == b"[DONE]":
                done = True
                break
            if not chunk:
                continue
            event = json.loads(chunk)
            if event.get("error"):
                raise RuntimeError(str(event["error"])[:400])
            usage = event.get("usage") or usage
            times = event.get("timings") or times
            for choice in event.get("choices", []):
                finish = choice.get("finish_reason") or finish
                d = choice.get("delta") or {}
                reason = d.get("reasoning_content") or d.get("reasoning")
                if reason:
                    reasoning.append(reason)
                    first_any = first_any or now
                if d.get("content"):
                    first = first or now
                    first_any = first_any or now
                    last = now
                    pieces.append(d["content"])
                for t in d.get("tool_calls") or ():
                    first_any = first_any or now
                    c = calls.setdefault(
                        t.get("index", 0),
                        {
                            "id": "",
                            "type": "function",
                            "function": {"name": "", "arguments": ""},
                        },
                    )
                    c["id"] += t.get("id") or ""
                    fn = t.get("function") or {}
                    for key_name in ("name", "arguments"):
                        c["function"][key_name] += fn.get(key_name) or ""
        end = time.perf_counter()
    finally:
        conn.close()
    if not first_any or not usage:
        raise RuntimeError(f"Missing delta or usage, finish={finish!r}, usage={usage}")
    nout = usage["completion_tokens"]
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")

    def elapsed(t):
        return round(t - started, 5) if t is not None else None

    stats = {
        "model": model,
        "port": port,
        "messages_sha256": digest,
        "max_tokens": cap,
        "effort": effort,
        "ttft": elapsed(first),
        "first_event": elapsed(first_any),
        "last_content": elapsed(last),
        "wall": elapsed(end),
        "input": usage["prompt_tokens"],
        "output": nout,
        "cached": cached,
        "measured_tg": round((nout - 1) / (end - first_any), 3) if nout > 1 else None,
        "finish": finish,
        "sse_done": done,
        "content_chunks": len(pieces),
        "reasoning_chars": sum(len(x) for x in reasoning),
        "usage": usage,
        "timings": times,
    }
    message = {"role": "assistant", "content": "".join(pieces)}
    if reasoning:
        message["reasoning_content"] = "".join(reasoning)
    if calls:
        message["tool_calls"] = [calls[i] for i in sorted(calls)]
    return message, stats


def user(text):
    return {"role": "user", "content": text}
