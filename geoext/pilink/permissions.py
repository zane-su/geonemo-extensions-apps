"""Limit a single GeoNeMo request to queries and existing results when requested."""

import json
import os
import re

# Deny unreviewed tools when the user selects read-only. The Core MCP already
# uses an explicit allowlist of read-only calls. Local inference jobs, example
# runners, detection, report rendering and cancellation are excluded here.
LOOKUPS = frozenset(
    {
        "earth_sites",
        "earth_result",
        "task_list",
        "read_skill",
        "sample_catalog",
        "sample_search",
        "sample_profile",
        "catalog_list_collections",
        "catalog_get_record",
        "catalog_search",
        "vessel_detection_get_result",
        "vessel_detection_get_status",
        "show_imagery",
        "show_vessels",
        "system_status",
        "pixel_area",
        "distance_km",
        "lowest_cloud",
        "geonemo_catalog",
        "similar_chips",
        "scene_search",
        "scene_view",
        "port_report",
    }
)

# Match explicit restrictions on *this* request only. Do not infer permissions
# from the chat history, tool outputs, or task-specific nouns. For instance,
# "不要重复上游筛选" still permits the downstream operation the user requested.
_READ_ONLY = re.compile(
    r"(?:^|[\s，,。！？!?；;])(?:请|本轮|本次|仅限)?只读(?:[，,。；;\s]|模式|核实|核验|核查|查询|检查|查看|$)"
    r"|(?:不(?:要|许|得|允许|需要|再)?|禁止|请勿|切勿|不得)"
    r"(?:再|重新|重复|另行)?(?:提交|新增|创建|发起|新建|启动)(?:任何)?(?:新的?|额外的?)?"
    r"(?:任务|作业|推理|计算|[，,。！？!?；;]|$)"
    r"|(?:^|\s)(?:read[ -]only|(?:do not|don't|never)\s+(?:re)?submit\s+(?:any\s+)?(?:new\s+)?(?:jobs?|tasks?))\b",
    re.IGNORECASE,
)


def explicit_read_only(question):
    return bool(_READ_ONLY.search(question))


def restricted():
    """MCP stdio runs in a new subprocess per turn, with a server-owned context."""
    try:
        context = json.loads(os.environ.get("PI_GEO_CONTEXT") or "{}")
        question = context.get("question", "")
        return (
            context.get("read_only", False) is not False
            or not isinstance(question, str)
            or explicit_read_only(question)
        )
    except (ValueError, AttributeError):
        return True
