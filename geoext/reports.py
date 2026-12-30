"""Ephemeral read-only Catalog client for the three worked examples."""

from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from .settings import API, BASE, EXAMPLES, PLATFORM, basic, save

TOOLS = ("catalog_list_collections", "catalog_search", "catalog_get_record")


@asynccontextmanager
async def readonly():
    # Leave the original HTTP MCP scope untouched. This server exits with the session.
    with TemporaryDirectory(prefix=".reader-", dir=BASE) as tmp:
        scope = Path(tmp) / "scope.json"
        save(
            scope,
            dict(
                services_endpoint=API,
                project_id="default",
                allowed_collections=[EXAMPLES],
                allowed_datasets=[],
                allowed_gkb_projects=[],
                capabilities=[],
                allowed_tools=list(TOOLS),
            ),
        )
        stdio = StdioServerParameters(
            command=str(PLATFORM / "venv/bin/geonemo-mcp"),
            args=["--scope-file", str(scope)],
            env=dict(basic(), GEONEMO_SERVICES_TOKEN="local"),
        )
        async with stdio_client(stdio) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            yield session


async def call(session, tool, **params):
    if tool not in TOOLS:
        raise ValueError("Unknown example read tool")
    reply = await session.call_tool(tool, params)
    if reply.is_error or not isinstance(reply.structured_content, dict):
        raise RuntimeError(f"Failed to read the example collection with {tool}")
    return reply.structured_content
