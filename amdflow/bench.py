"""Paired, serial evaluation. Each timed input begins with a new identifier."""

import argparse
import json
import os
import random
import statistics
import time

from . import OUTPUT
from .chat import MODELS, stream, user, verify
from .observe import monitor

SIZES = {"short": 0, "long": 110, "8k": 392, "16k": 780, "32k": 1490, "decode": 110}
TESTS = (*SIZES, "recall")
QUERY = (
    "请从编号 1 开始写出 80 条不同的遥感影像质量控制建议，每条都写完整的一句话。只输出编号列表。"
)


def workload(case, repeat, seed):
    prefix = chr(65 + (seed + repeat) % 26) + case + " 样本组。"
    if case == "recall":
        rng = random.Random(271828 + seed * 100 + repeat)
        fraction = (0.5, 0.1, 0.9, 0.3, 0.7)[repeat % 5]
        answer = f"{rng.getrandbits(32):08x}"
        rows = [
            f"记录{i:05d}，地类{rng.choice(('稻田', '水库', '滩涂', '港区', '草原', '林地', '铁路', '城区'))}，云量{rng.randrange(100)}%，校验码{rng.getrandbits(32):08x}。"
            for i in range(1090)
        ]
        rows.insert(int(len(rows) * fraction), f"记录ZQ917，地类湿地，云量8%，校验码{answer}。")
        return (
            prefix + "\n".join(rows) + "\n只返回编号 ZQ917 的校验码，不要说明。",
            48,
            answer,
        )
    records = "".join(
        f"分区{j}：水体{100 + j}，云{j % 7}，有效观测{2100 - j}。\n"
        for j in range(SIZES.get(case, 0))
    )
    return prefix + records + QUERY, (512 if case == "decode" else 128), None


def summarize(rows):
    out = {}
    for row in rows:
        name, case = row["backend"], row["case"]
        group = [r for r in rows if r["backend"] == name and r["case"] == case]
        summary = {"n": len(group), "passed": sum(r["ok"] for r in group)}
        for k in (
            "input",
            "output",
            "cached",
            "ttft",
            "wall",
            "measured_tg",
            "first_event",
        ):
            vals = [g[k] for g in group if g[k] is not None]
            if len(vals) == len(group):
                summary[k] = round(statistics.median(vals), 4)
        summary["min_ttft"] = min(g["ttft"] for g in group if g["ttft"] is not None)
        summary["max_ttft"] = max(g["ttft"] for g in group if g["ttft"] is not None)
        out.setdefault(name, {})[case] = summary
    return out


def execute(backends, cases, runs, label, seed):
    pids = {b: verify(b) for b in backends}
    folder = OUTPUT / "bench"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (label + ".json")
    if path.exists():
        raise FileExistsError(path)
    rows, warmup = [], []
    info = {
        "backends": backends,
        "pids": pids,
        "seed": seed,
        "runs": runs,
        "rows": rows,
        "warmup": warmup,
        "started": time.strftime("%FT%T%z"),
        "command": "python3 -B -m amdflow.bench",
        "cases": cases,
        "settings": "serial, warm, greedy, thinking off, fresh user prefix, stream",
    }
    for i in range(-1, runs):
        for ix, case in enumerate(cases if i >= 0 else ["warm"]):
            prompt, cap, expected = workload(case, i, seed)
            start = (i + ix) % len(backends)
            for b in backends[start:] + backends[:start]:
                with monitor(
                    folder / f"{label}-{i}-{case}-{b}-memory.json",
                    pids[b],
                    interval=0.45,
                ):
                    message, row = stream(b, [user(prompt)], cap, cache=False)
                answer = message["content"].strip()
                success = (
                    bool(answer)
                    and not row["reasoning_chars"]
                    and row["sse_done"]
                    and (answer == expected if expected is not None else row["output"] == cap)
                )
                row.update(
                    backend=b,
                    case=case,
                    iteration=i,
                    ok=success,
                    start=answer[:90],
                    expected=expected,
                )
                (warmup if i < 0 else rows).append(row)
                print(
                    i,
                    case,
                    b,
                    row["input"],
                    row["output"],
                    "cached",
                    row["cached"],
                    row["ttft"],
                    row["wall"],
                    row["measured_tg"],
                    success,
                    flush=True,
                )
                info["stats"] = summarize(rows)
                path.with_suffix(".tmp").write_text(
                    json.dumps(info, ensure_ascii=False, indent=2) + "\n"
                )
                path.with_suffix(".tmp").replace(path)
    print(path, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backends", nargs="+", choices=MODELS, default=["lora", "fastflow"])
    p.add_argument("--cases", nargs="+", choices=TESTS, default=list(TESTS))
    p.add_argument("--runs", type=int, choices=range(1, 15), default=3)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--label", default=time.strftime("paired-%Y%m%d-%H%M%S"))
    a = p.parse_args()
    if not a.label.replace("-", "_").isidentifier():
        p.error("label 必须是字母起始的文件名")
    execute(a.backends, a.cases, a.runs, a.label, a.seed)
