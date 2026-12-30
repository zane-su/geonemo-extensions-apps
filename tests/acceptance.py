"""Opt-in, full-stack regression test through a real stdio MCP session."""

from __future__ import annotations

import argparse
import asyncio
import json
from time import monotonic
from urllib.request import ProxyHandler, build_opener

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from geoext.settings import AGENT, BASE, ROOT, UI, basic, save

GET = build_opener(ProxyHandler({}))


def fetch(path):
    with GET.open(UI + "/tasks/" + path, timeout=45) as r:
        assert r.status == 200
        if r.headers.get_content_type() == "image/png":
            assert r.read(8) == b"\x89PNG\r\n\x1a\n"
            return True
        return json.load(r)


async def test(s, checks):
    await s.initialize()
    tools = {t.name for t in (await s.list_tools()).tools}
    skills = (await s.list_resources()).resources
    assert len(tools) == 15 and len(skills) == 7
    for r in skills:
        assert (await s.read_resource(r.uri)).contents[0].text.startswith("---")
    report = {"tools": len(tools), "skills": len(skills), "jobs": []}
    destination = BASE / "artifacts" / ("accept-" + "-".join(checks) + ".json")

    async def call(name, **args):
        reply = await s.call_tool(name, args)
        if reply.isError:
            raise ValueError(str(reply.content)[:300])
        result = reply.structuredContent or json.loads(reply.content[0].text)
        if not result.get("verified"):
            raise ValueError(name + ": " + str(result.get("error", "unverified"))[:200])
        return result

    async def job(name, parents=(), **args):
        started = monotonic()
        item = await call(name, **args)
        uid = item["run_id"]
        print("Submitted", name, uid, flush=True)
        while item["status"] not in ("failed", "succeeded"):
            if monotonic() - started > 1250:
                raise TimeoutError(name)
            await asyncio.sleep(1)
            item = await call("earth_result", run_id=uid)
        if item["status"] != "succeeded":
            raise RuntimeError(f"Failed {name} {uid}")
        assert set(item["parents"]) == set(parents)
        feed = fetch("feed")
        row = next(t for t in feed["tasks"] if t["id"] == uid)
        assert row["status"] == "succeeded" and set(row["earth"]["parents"]) == set(parents)
        first = row["earth"]["frames"][0]
        assert fetch(f"earth-files/{uid}/" + first["source"])
        assert fetch(f"earth-files/{uid}/" + first["layer"])
        record = dict(
            id=uid,
            name=name,
            parents=list(parents),
            frames=len(item["frames"]),
            elapsed=item["elapsed"],
            model=item["model"],
            evidence=True,
        )
        for k in ("shape", "metric", "nonempty", "stats", "selection", "gallery"):
            if k in item:
                record[k] = item[k]
        report["jobs"].append(record)
        save(destination, report)
        print("Verified", name, len(item["frames"]), item["elapsed"], flush=True)
        return uid

    samples = (await call("sample_catalog"))["datasets"]
    counts = {r["dataset"]: r["size"] for r in samples}
    assert counts == {d["dataset"]: d["size"] for d in fetch("samples/catalog")["datasets"]}
    report["datasets"] = counts
    if "packs" in checks:
        sites = await call("earth_sites")
        assert len(sites["sites"]) == 182 and len(sites["dates"]) == 5
        target = "r6528_c9344"
        din = await job("earth_dinov3", target=target, date="2026-10-04", scope="same_site", k=3)
        seg = await job("earth_sam", target=target, prompt="island_box")
        await job("earth_olmoearth", [seg], target=seg, region=seg, mode="per_date")
        await job("earth_tessera", [seg], target=seg, region=seg)
        await job("earth_sam3", [din], target=din + ":1", prompt="island_box", dates=["2026-10-14"])
    if "pixels" in checks:
        # Independent reference and gallery sites. This is an opt-in regression fixture.
        source = "r6528_c9344"
        second = "r6400_c9216"
        seg = await job("earth_sam", target=source, prompt="island_box")
        queries = []
        for tool in ("earth_olmoearth", "earth_tessera"):
            uid = await job(tool, [seg], target=seg, region=seg)
            queries.extend(["--query", uid])
            await job(tool, target=second, region="full")
        import subprocess
        import sys

        subprocess.run(
            [sys.executable, "-B", "appctl.py", "pixels", *queries], cwd=ROOT, check=True
        )
    if "samples" in checks:
        key = "floodplus"
        params = dict(dataset=key, max_cloud=5.0, min_clear=90.0, labeled=True, limit=3)
        result = await call("sample_search", **params, order_by="optical")
        assert len(result["items"]) == 3
        selection = await job("sample_quality", **params, model="optical")
        await job("sample_water", [selection], dataset=key, target=selection, model="ndwi")
        await job("sample_water", [selection], dataset=key, target=selection, model="vv")
        await job("sample_rank", target="validation", dataset="eurosat", model="dinov3", k=5)
        await job("sample_screen", dataset="levir", model="remoteclip")
        await job(
            "sample_segment",
            [selection],
            target=selection + ":1",
            dataset=key,
            model="sam3",
            prompt="water",
        )
        for key in ("pastis", "cloudsen"):
            item = (await call("sample_search", dataset=key, limit=1))["items"][0]
            profile = await call("sample_profile", dataset=key, target=item["sample_id"], limit=2)
            report[key] = sorted(profile.keys())
    save(destination, report)
    print("OK", len(tools), len(skills), counts, len(report["jobs"]))


async def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checks", choices=["packs", "samples", "catalog", "pixels"], nargs="+")
    args = p.parse_args()
    cfg = StdioServerParameters(
        command=str(AGENT), args=["-B", "-m", "geoext.earth.mcp"], cwd=str(ROOT), env=basic()
    )
    async with stdio_client(cfg) as (r, w), ClientSession(r, w) as session:
        await test(session, args.checks)


if __name__ == "__main__":
    asyncio.run(main())
