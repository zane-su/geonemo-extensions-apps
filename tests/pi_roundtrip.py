"""Evaluate two open-ended Pi turns. Only the model selects the tools and arguments."""

import argparse
import json
import os
from urllib.request import ProxyHandler, build_opener

from geoext.settings import BASE, UI, save
from piweb.client import conversation

REQUEST = "从 Sen1Floods11 扩充集中挑出云量不超过5%、可见比例至少90%的2张有标注样本。请实际筛选，再对这批样本用 NDWI 提取水体。返回任务号、入选数和结果。"
FOLLOW = "只读核实刚才的水体任务用了哪些样本、父任务是什么，不要新增任务。"


def feed():
    with build_opener(ProxyHandler({})).open(UI + "/tasks/feed", timeout=35) as reply:
        return {r["id"]: r for r in json.load(reply)["tasks"]}


def summarize(turn):
    rows = [{"name": call["name"], "ok": call["ok"]} for call in turn["tools"]]
    print(turn["backend"], rows, turn["metrics"], flush=True)
    return {"tools": rows, "read_only": turn.get("read_only", False), "metrics": turn["metrics"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=["lora", "fastflow"], default="lora")
    args = parser.parse_args()
    os.umask(0o077)
    report = {"backend": args.backend, "turns": []}
    with conversation(backend=args.backend) as ask:
        before = feed()
        first = ask(REQUEST)
        report["turns"].append(summarize(first))
        after = feed()
        success = {call["name"]: call["result"] for call in first["tools"] if call["ok"]}
        assert "sample_quality" in success and "sample_water" in success, (
            "Pi did not finish both requested operations"
        )
        select = success["sample_quality"]["run_id"]
        water = success["sample_water"]["run_id"]
        assert select not in before and water not in before
        source = after[select]
        target = after[water]
        assert source["source"] == target["source"] == "pi"
        assert source["status"] == target["status"] == "succeeded"
        assert target["earth"]["parents"] == [select]
        assert target["earth"]["args"]["model"] == "ndwi"
        assert len(source["inputs"]) == 2 and source["inputs"] == target["inputs"]
        assert source["earth"]["args"]["dataset"] == "floodplus"
        report.update(samples=source["inputs"], parents_match=True)
        second = ask(FOLLOW)
        report["turns"].append(summarize(second))
        assert second.get("read_only") and any(t["ok"] for t in second["tools"])
        assert select in second["answer"] and water in second["answer"], "Missing task reference"
        assert not {k for k, v in feed().items() if k not in after and v["source"] == "pi"}, (
            "Unexpected new Pi job"
        )
        report["all_calls_succeeded"] = all(
            t["ok"] for turn in report["turns"] for t in turn["tools"]
        )
        report["followup_named_inputs"] = all(uid in second["answer"] for uid in source["inputs"])
        report["read_only_no_new_jobs"] = True
        save(BASE / "artifacts" / f"pi-check-{args.backend}.json", report)
    print("Verified Pi tool decisions, lineage, sample reuse and read-only follow-up")


if __name__ == "__main__":
    main()
