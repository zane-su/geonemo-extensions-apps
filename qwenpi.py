#!/usr/bin/env python3
"""Pi configuration and local inference clients. Never start or reconfigure a model service."""

import argparse
import http.client
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import qwen4
from geoext.pilink import config
from geoext.settings import BASE, LOCAL, save
from geoext.settings import ROOT as PROJECT

ROOT = LOCAL / "qwen4/pi"
NODE = BASE / "node/bin"
PI = ROOT / "node/node_modules/.bin/pi"
HOST = "127.0.0.1"
ALIAS = "qwen4-pi"
TAG = "qwen4-oga-hipep:35b-a3b"
CTX = 32768


def profile(backend):
    if backend not in ("lora", "fastflow"):
        raise ValueError("Unknown inference backend")
    return ROOT / backend


def workdir(backend):
    return profile(backend) / "work"


def endpoint(backend):
    if backend == "lora":
        return "local-pi", ALIAS, qwen4.parameters().get("lora_port", 8086)
    if backend == "fastflow":
        return "local-fastflow", TAG, qwen4.parameters().get("fastflow_port", 8089)
    raise ValueError("Unknown inference backend")


def key():
    return qwen4.credential(qwen4.key_file("lora", ROOT / "service.key"))


def query(backend, path):
    conn = http.client.HTTPConnection(HOST, endpoint(backend)[2], timeout=3)
    try:
        conn.request(
            "GET", path, headers={"Authorization": "Bearer " + key()} if backend == "lora" else {}
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Model API returned HTTP {response.status}")
        return json.load(response)
    finally:
        conn.close()


def check(backend="lora"):
    if not PI.is_file():
        raise RuntimeError("Install Pi first")
    for stem, body in files(backend).items():
        path = profile(backend) / "agent" / f"{stem}.json"
        if path.is_symlink() or json.loads(path.read_text()) != body:
            raise RuntimeError("Refresh local profiles with qwenpi.py configure")
    if backend == "fastflow":
        for item in query(backend, "/api/ps")["models"]:
            d = item.get("details", {})
            if (
                TAG in (item.get("model"), item.get("name"))
                and d.get("backend") == "oga-hipep"
                and d.get("device") == "gpu"
            ):
                return
        raise RuntimeError("Expected the configured FastFlow GPU model")
    if ALIAS not in {item["id"] for item in query(backend, "/v1/models")["data"]}:
        raise RuntimeError("Expected the qwen4-pi service")
    adapters = query(backend, "/lora-adapters")
    if (
        len(adapters) != 1
        or adapters[0].get("scale") != 1
        or Path(adapters[0]["path"]).name != "Qwen4-35B-A3B-pi-adapted-lora-F16.gguf"
    ):
        raise RuntimeError("Expected the Pi LoRA at scale 1")


def model_spec():
    return {
        "id": ALIAS,
        "name": "Qwen4-35B-A3B Pi (AMD)",
        "contextWindow": CTX,
        "maxTokens": 8192,
        "input": ["text"],
        "reasoning": True,
        "thinkingLevelMap": {
            "minimal": None,
            "low": "low",
            "medium": None,
            "high": "high",
            "xhigh": "xhigh",
            "max": None,
        },
        "samplingParams": {"temperature": 1.0, "top_p": 0.95},
        "compat": {
            "supportsStore": False,
            "supportsDeveloperRole": False,
            "maxTokensField": "max_tokens",
            "thinkingFormat": "chat-template",
            "requiresNonNullAssistantContent": True,
            "chatTemplateKwargs": {
                "enable_thinking": {"$var": "thinking.enabled"},
                "reasoning_effort": {"$var": "thinking.effort", "omitWhenOff": True},
            },
        },
    }


def files(backend):
    name, alias, port = endpoint(backend)
    model = model_spec()
    token = "$QWEN_PI_KEY"
    if backend == "fastflow":
        token = "$FASTFLOW_LOCAL"
        model.update(id=alias, name="Qwen4-35B-A3B · AMD INT4 · FastFlowLM")
        model["thinkingLevelMap"]["off"] = "none"
        compat = model["compat"]
        compat.pop("chatTemplateKwargs", None)
        compat.update(
            thinkingFormat="openai", supportsUsageInStreaming=True, supportsReasoningEffort=True
        )
    provider = {
        "baseUrl": f"http://{HOST}:{port}/v1",
        "api": "openai-completions",
        "apiKey": token,
        "models": [model],
    }
    return {"models": {"providers": {name: provider}}, "mcp": config()}


def configure():
    for backend in ("lora", "fastflow"):
        root = profile(backend)
        for folder in (root / "agent", root / "home", workdir(backend)):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        for stem, body in files(backend).items():
            save(root / "agent" / f"{stem}.json", body)


def pi_command(mode, effort="low", events=False, backend="lora"):
    root = profile(backend)
    provider, model, _ = endpoint(backend)
    env = {
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "PATH": f"{NODE}:/usr/local/bin:/usr/bin:/bin",
        "PI_OFFLINE": "1",
        "HOME": str(root / "home"),
        "PI_CODING_AGENT_DIR": str(root / "agent"),
    }
    if backend == "lora":
        env["QWEN_PI_KEY"] = key()
    else:
        # FLM ignores this nonsecret placeholder. Never forward a llama.cpp key.
        env["FASTFLOW_LOCAL"] = "loopback-only"
    cmd = [
        str(PI),
        "--provider",
        provider,
        "--model",
        model,
        "--thinking",
        effort,
        "--no-approve",
        "--no-extensions",
        "--no-context-files",
        "--no-prompt-templates",
        "--no-skills",
        "--no-session",
    ]
    if mode == "geo":
        from geoext.pilink import CORE_SKILLS, INTERNAL, PACK_SKILLS, REMOTE, SYSTEM

        cmd += [
            "-e",
            "builtin:mcp",
            "-e",
            "builtin:tool-search",
            "--no-builtin-tools",
            "--tools",
            ",".join(["mcp__geonemo__*", *sorted(REMOTE | INTERNAL)]),
            "--skill",
            str(PACK_SKILLS),
            "--skill",
            str(CORE_SKILLS),
            "--append-system-prompt",
            SYSTEM,
        ]
        if backend == "fastflow":
            # FLM constrains Qwen XML fields to their declared order.
            cmd += ["-e", str(PROJECT / "amdflow" / "ordered-tools.mjs")]
        env.update(PI_GEO_CONTEXT="{}", EARTH_BATCH="eg_" + uuid4().hex)
    elif mode == "chat":
        cmd += ["--no-mcp", "--no-tools"]
    else:
        raise ValueError("Expected geo or chat mode")
    if events:
        cmd += ["--mode", "json"]
    return cmd, env


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    cfg = sub.add_parser("configure")
    for backend in ("lora", "vision", "fastflow"):
        cfg.add_argument(f"--{backend}-port", type=int)
        if backend != "fastflow":
            cfg.add_argument(f"--{backend}-key-file", type=Path)
    for cmd in ("check", "ask"):
        parser = sub.add_parser(cmd)
        parser.add_argument("--backend", choices=["lora", "fastflow"], default="lora")
        if cmd == "ask":
            parser.add_argument("--read-only", action="store_true")
            parser.add_argument("--events", action="store_true")
            parser.add_argument("question")
    args = p.parse_args()
    if args.command == "configure":
        data = qwen4.parameters()
        for k, v in vars(args).items():
            if k == "command" or v is None:
                continue
            if k.endswith("_port") and 1024 <= v <= 65535:
                data[k] = v
            elif k.endswith("_key_file"):
                qwen4.credential(v)
                data[k] = str(v.resolve())
            else:
                raise ValueError("Use unprivileged TCP ports")
        LOCAL.mkdir(exist_ok=True)
        save(qwen4.CONFIG, data)
        configure()
        print("Wrote local Pi profiles without credentials")
        return
    check(args.backend)
    if args.command == "ask":
        cmd, env = pi_command("geo", events=args.events, backend=args.backend)
        env["PI_GEO_CONTEXT"] = json.dumps(
            {"question": args.question, "read_only": args.read_only}, ensure_ascii=False
        )
        subprocess.run(
            [*cmd, "-p", "--", args.question], cwd=workdir(args.backend), env=env, check=True
        )
    else:
        print(args.backend, "ready")


if __name__ == "__main__":
    main()
