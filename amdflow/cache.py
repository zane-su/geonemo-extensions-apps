"""Separate exact replay, appended history, edited prefix, interleaving and tool calls."""

import argparse
import json
import os
import random
import secrets
import time

from . import OUTPUT
from .chat import MODELS, stream, user, verify

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_test_code",
            "description": "按记录编号获取本次临时校验码",
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
                "additionalProperties": False,
            },
        },
    }
]


def records(n, seed, name):
    rng = random.Random(seed)
    samples = [
        f"记录{i:04d}，水体{rng.randrange(5500)}，云量{rng.randrange(90)}%。\n" for i in range(n)
    ]
    keys = [f"{rng.getrandbits(28):07x}" for _ in range(3)]
    for index, code in enumerate(keys):
        samples.insert(int(n * (0.16 + 0.32 * index)), f"标记P{index}，校验码{code}。\n")
    return f"{name} 第{seed}组，历史遥感记录如下。\n" + "".join(samples), keys


def evaluate(backend, kind, messages, effort, rows, expected=None, tools=None):
    reply, r = stream(
        backend,
        messages,
        768 if effort != "off" or tools else 60,
        effort=effort,
        tools=tools,
    )
    r.update(
        backend=backend,
        case=kind,
        expected=expected,
        answer=reply["content"].strip()[:128],
        ok=reply["content"].strip() == expected if expected is not None else None,
    )
    rows.append(r)
    print(
        backend,
        effort,
        kind,
        r["input"],
        r["cached"],
        r["first_event"],
        r["wall"],
        r["output"],
        r["finish"],
        r["ok"],
        flush=True,
    )
    return reply


def followup(backend, effort, rows, seed, n):
    prefix, codes = records(n, seed, "Alpha")

    def request(i):
        return f"只输出标记P{i}的校验码，不要其他文字。"

    history = [user(prefix + request(0))]
    first = evaluate(backend, "first", history, effort, rows, codes[0])
    history += [first, user(request(1))]
    second = evaluate(backend, "follow", history, effort, rows, codes[1])
    history += [second, user(request(2))]
    evaluate(backend, "follow2", history, effort, rows, codes[2])
    retry = evaluate(backend, "exact_retry", history, effort, rows, codes[2])
    # Change both prefix and target; stale cache should return a different answer.
    fresh = f"{random.Random(seed + 1000).getrandbits(28):07x}"
    edit = [
        user(history[0]["content"].replace("Alpha", "Beta").replace(codes[2], fresh)),
        *history[1:],
    ]
    evaluate(backend, "edited", edit, effort, rows, fresh)
    evaluate(
        backend,
        "return_to_A",
        history + [retry, user(request(0))],
        effort,
        rows,
        codes[0],
    )


def interleave(backend, effort, rows, seed, n):
    states = {}
    for k, name in enumerate(("Mango", "Peach")):
        prompt, codes = records(n, seed + k + 200, name)
        messages = [user(prompt + "只输出标记P0的校验码，不要其他文字。")]
        reply = evaluate(backend, name + "_start", messages, effort, rows, codes[0])
        states[name] = (messages + [reply], codes)
    for name, (messages, codes) in states.items():
        evaluate(
            backend,
            name + "_resume",
            messages + [user("只输出标记P2的校验码，不要其他文字。")],
            effort,
            rows,
            codes[2],
        )


def callback(backend, effort, rows, seed, n):
    record = f"河口-{seed}号"
    prompt, _ = records(n, seed + 32, "Delta")
    messages = [
        user(
            prompt + f"以上是历史数据。请仅调用一次 read_test_code，查询编号“{record}”。"
            "拿到工具返回后仅回复本次临时校验码。若无记录只回复“无数据”，禁止重试。"
        )
    ]
    reply = evaluate(backend, "call", messages, effort, rows, tools=TOOLS)
    calls = reply.get("tool_calls") or []
    rows[-1]["calls"] = calls
    rows[-1]["ok"] = False
    if len(calls) != 1:
        return
    call = calls[0]
    fn = call["function"]
    rows[-1]["ok"] = bool(
        call.get("id")
        and fn["name"] == "read_test_code"
        and json.loads(fn["arguments"]) == {"id": record}
    )
    if not rows[-1]["ok"]:
        return
    expected = secrets.token_hex(5)
    for label, result, target in [
        ("tool_return", {"code": expected}, expected),
        ("tool_missing", {"found": False, "code": None}, "无数据"),
    ]:
        msgs = messages + [
            reply,
            {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)},
        ]
        evaluate(backend, label, msgs, effort, rows, target, TOOLS)


def run(a):
    folder = OUTPUT / "cache"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (a.label + ".json")
    if path.exists():
        raise FileExistsError(path)
    rows = []
    info = {
        "rows": rows,
        "n": a.n,
        "seed": a.seed,
        "pids": {b: verify(b) for b in a.backends},
        "started": time.strftime("%FT%T%z"),
        "trials": a.trials,
    }
    for i in range(a.trials):
        for effort in a.effort:
            for task in a.cases:
                for b in a.backends if i % 2 == 0 else reversed(a.backends):
                    seed = a.seed + 10 * i + a.effort.index(effort)
                    start = len(rows)
                    try:
                        {"follow": followup, "tool": callback, "alternate": interleave}[task](
                            b, effort, rows, seed, a.n
                        )
                    except (OSError, RuntimeError, ValueError) as exc:
                        print(b, task, str(exc)[:240], flush=True)
                        rows.append(
                            {
                                "backend": b,
                                "error": str(exc)[:360],
                                "effort": effort,
                                "ok": False,
                            }
                        )
                    for r in rows[start:]:
                        r.update(test=task, trial=i)
                    path.with_suffix(".tmp").write_text(
                        json.dumps(info, ensure_ascii=False, indent=2) + "\n"
                    )
                    path.with_suffix(".tmp").replace(path)
    print(path)


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backends", nargs="+", choices=MODELS, default=["lora", "fastflow"])
    p.add_argument(
        "--cases",
        nargs="+",
        choices=["follow", "tool", "alternate"],
        default=["follow", "tool", "alternate"],
    )
    p.add_argument(
        "--effort",
        nargs="+",
        choices=["off", "low", "high", "xhigh"],
        default=["off", "low"],
    )
    p.add_argument("--seed", type=int, default=391)
    p.add_argument("--trials", type=int, default=1)
    p.add_argument("-n", type=int, default=240)
    p.add_argument("--label", default=time.strftime("cache-%Y%m%d-%H%M%S"))
    args = p.parse_args()
    if not args.label.replace("-", "_").isidentifier():
        p.error("invalid label")
    run(args)
