"""Exercise the real Pi MCP boundary, including its per-turn read-only scope."""

import argparse
import asyncio
import json

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from geoext.pilink import ACTIONS, SKILLS
from geoext.pilink.permissions import LOOKUPS
from geoext.settings import AGENT, ROOT, basic


async def check(read_only, products):
    context = {"question": "核对现有记录和任务", "read_only": read_only}
    env = dict(basic(), PI_GEO_CONTEXT=json.dumps(context, ensure_ascii=False))
    cfg = StdioServerParameters(
        command=str(AGENT), args=["-B", "-m", "geoext.pilink.mcp"], cwd=str(ROOT), env=env
    )
    async with stdio_client(cfg) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        tools = {t.name for t in (await session.list_tools()).tools}
        resources = (await session.list_resources()).resources
        assert tools == (set(ACTIONS) & LOOKUPS if read_only else set(ACTIONS))
        assert {str(k.uri) for k in resources} == {f"skill://{key}/SKILL.md" for key in SKILLS}
        print(
            "Read-only" if read_only else "Full",
            len(tools),
            "tools",
            len(resources),
            "skill resources",
        )

        async def call(name, **args):
            reply = await session.call_tool(name, args)
            obj = reply.structuredContent or json.loads(reply.content[0].text)
            if reply.isError or not obj.get("verified"):
                raise RuntimeError(name + " failed. " + str(obj.get("error", ""))[:140])
            print(name, "OK")
            return obj

        if not read_only:
            return
        # Invalid by construction as well as denied by the read-only scope.
        forbidden = await session.call_tool("earth_sam", {"target": "invalid"})
        assert forbidden.isError
        await call("read_skill", skill="geonemo-quality")
        await call("earth_sites")
        await call("sample_catalog")
        await call("port_report")
        await call("task_list", limit=3)
        await call("lowest_cloud")
        if products:
            await call("catalog_list_collections")
        for rid in products:
            sensor = rid[:2]
            await call("read_skill", skill=sensor)
            await call("catalog_search", sensor=sensor)
            item = await call("catalog_get_record", record_id=rid)
            run = item["registered_run"]
            assert run
            await call("show_imagery", record_ids=[rid], scope="port")
            await call("vessel_detection_get_status", run_id=run, wait=False)
            row = await call("vessel_detection_get_result", run_id=run, scope="port", top_k=3)
            if row.get("selection"):
                await call("show_vessels", selection=row["selection"])
            print(rid, "MCP and media connected")


async def main():
    from geoext.maritime import RECORDS

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", choices=RECORDS, action="append", default=[])
    args = parser.parse_args()
    await check(False, [])
    await check(True, args.record)


if __name__ == "__main__":
    asyncio.run(main())
