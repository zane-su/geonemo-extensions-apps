"""Typed local MCP tools for GeoNeMo. No general filesystem, command or network tool."""

import json
import math
import re
import subprocess
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

from geoext import live
from geoext.settings import PLATFORM, basic
from geoext.settings import PY as GEO_PY
from geoext.settings import ROOT as PROJECT

NOTES = PLATFORM / "artifacts/offline.json"
DRM = Path("/sys/class/drm/card0/device")
app = FastMCP("geonemo-local", log_level="WARNING")


def encode(**values):
    return json.dumps(values, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def bounded(numbers, limit):
    return all(math.isfinite(v) and abs(v) <= limit for v in numbers)


@app.tool()
def system_status() -> str:
    """读取这台 AMD 主机此刻的时间、系统可用内存、交换空间和整机 GPU 忙碌率。"""
    fields = dict(
        re.findall(
            r"^(MemAvailable|MemTotal|SwapFree|SwapTotal):\s+(\d+)",
            Path("/proc/meminfo").read_text(),
            re.MULTILINE,
        )
    )
    return encode(
        source="本机 /proc/meminfo 和 amdgpu",
        time=datetime.now().astimezone().isoformat(timespec="seconds"),
        memory_total_GiB=round(int(fields["MemTotal"]) / 2**20, 2),
        memory_available_GiB=round(int(fields["MemAvailable"]) / 2**20, 2),
        swap_used_GiB=round((int(fields["SwapTotal"]) - int(fields["SwapFree"])) / 2**20, 2),
        gpu_busy_percent=int((DRM / "gpu_busy_percent").read_text())
        if (DRM / "gpu_busy_percent").is_file()
        else None,
    )


@app.tool()
def pixel_area(width_px: int, height_px: int, resolution_m: float) -> str:
    """计算矩形影像名义覆盖面积。输入宽和高的像素数、每个正方形像元的边长（米）。"""
    if not (0 < width_px <= 10**8 and 0 < height_px <= 10**8 and 1e-6 <= resolution_m <= 100000):
        return encode(error="宽高须为正整数且不超过一亿，分辨率须在 0.000001 至 100000 米之间。")
    pixels = width_px * height_px
    area = Decimal(pixels) * Decimal(str(resolution_m)) ** 2
    return encode(
        pixels=pixels,
        area_m2=float(area),
        area_km2=float(area / 10**6),
        hectares=float(area / 10000),
        source="正方形像元，宽 × 高 × 分辨率²",
    )


@app.tool()
def distance_km(lon1: float, lat1: float, lon2: float, lat2: float) -> str:
    """用两点的经度和纬度（十进制度）计算球面大圆距离，单位公里。西经和南纬为负。"""
    if not bounded((lon1, lon2), 180) or not bounded((lat1, lat2), 90):
        return encode(error="经度范围为 ±180°，纬度范围为 ±90°。")
    a, b = math.radians(lat1), math.radians(lat2)
    h = (
        math.sin((a - b) / 2) ** 2
        + math.cos(a) * math.cos(b) * math.sin(math.radians(lon1 - lon2) / 2) ** 2
    )
    distance = 2 * 6371.0088 * math.asin(math.sqrt(min(1, max(0, h))))
    return encode(distance_km=round(distance, 4), source="球面近似，半径 6371.0088 km")


async def from_geo(task):
    try:
        return encode(**await live.verified(task))
    except live.QueryError as exc:
        return encode(error=str(exc), source="本机 GeoNeMo MCP", verified=False)


@app.tool()
async def lowest_cloud(bbox: list[float] | None = None, platform: str = "fixture-sat") -> str:
    """实时查询本机 GeoNeMo 的合成目录，返回候选、云量、最低记录及引用。默认旧金山湾的 fixture-sat，bbox 顺序为西、南、东、北。"""
    return await from_geo(live.cloud(bbox, platform))


@app.tool()
async def similar_chips(
    date: str = "2026-10-04", lat: float = 33.673, lon: float = -118.129, k: int = 14
) -> str:
    """以图搜图，或复现官方港口船舶相似案例。以日期纬度经度选最近查询图，排除自身返回 k 张和逐日命中数。默认官方示例 k=14，范围 1 到 14。按场景文字找图用 scene_search。"""
    return await from_geo(live.similar(date, lat, lon, k))


@app.tool()
async def scene_search(
    topics: list[str],
    k: int = 3,
    dates: list[str] | None = None,
    bbox: list[float] | None = None,
    near: list[float] | None = None,
    exclude: list[str] | None = None,
    place: str | None = None,
) -> str:
    """按自然语言检索任意可见场景的本机真实切片。GeoNeMo 向量检索和 Qwen 看图复核，界面自动分组出图。topics 为 1 到 4 个中文目标，或/分别拆成多个，同时出现写成同一个描述。k 为每类地点数 1 到 8，总数最多 16。dates 为 YYYY-MM-DD 列表，默认全期。bbox 为西南东北四数，near 为 [经度,纬度,半径公里]。换一批可在 exclude 列出上轮的 r行号 c列号。用户明确指定地名才传 place。"""
    from geoext.scene.search import search

    return await from_geo(search(topics, k, dates, bbox, near, exclude, place))


@app.tool()
async def scene_view(
    row: int,
    col: int,
    dates: list[str] | None = None,
    focus: str = "同一位置的地物和可见变化",
) -> str:
    """看图、解释指定切片或比较同位置多期影像。取上轮卡片或用户给的精确 row 行号与 col 列号，dates 是 YYYY-MM-DD 列表，默认全期。focus 是观察重点。界面自动显示逐期原图。"""
    from geoext.scene.search import inspect

    return await from_geo(inspect(row, col, dates, focus))


@app.tool()
async def geonemo_catalog(
    collection: str | None = None,
    text: str | None = None,
    filename: str | None = None,
    platform: str | None = None,
    sensor: str | None = None,
    modality: str | None = None,
    product: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    bbox: list[float] | None = None,
) -> str:
    """读 GeoNeMo 官方 imagery-discovery 技能和本机 MCP 影像目录。无参查可用目录、索引、日期和范围。可按起止日期 YYYY-MM-DD、modality 如 eo 或 sar、平台、传感器、产品、bbox 或精确文件名筛选。text 仅匹配目录原文。按画面找图用 scene_search。"""
    from geoext.scene.discovery import discover

    return await from_geo(
        discover(
            collection,
            text,
            filename,
            platform,
            sensor,
            modality,
            product,
            start_date,
            end_date,
            bbox,
        )
    )


@app.tool()
def port_report() -> str:
    """读取第一仓本机 CPU 的港口检索回执，含前三名与逐日命中数。"""
    data = json.loads(NOTES.read_text())
    rows = data["matches"]
    if len(rows) != 14 or sum(data["by_date"].values()) != len(rows):
        return encode(error="本地检索回执不完整。", verified=False)
    return encode(
        source="CPU · Clay v1.5 · offline.json",
        query=data["query"],
        top3=rows[:3],
        top14_by_date=data["by_date"],
        note="负平方 L2 分数越接近 0 越相似。命中数不代表船舶数量。",
    )


@app.tool()
def geonemo_example(case: Literal["change", "match", "water", "all"]) -> str:
    """复算本机 GeoNeMo 官方案例和洛杉矶港实测对照。change 双时相变化检测与 Qwen4 双图复核，match 光学和 SAR 配对及有效重叠，water 水位异常与潮差校核，all 同时执行三项。只支持固定数据。"""
    if case not in ("change", "match", "water", "all"):
        return encode(error="未收录该案例。", verified=False)
    try:
        proc = subprocess.run(
            [GEO_PY, "-B", "-m", "geoext.cases.run", "--agent", "--example", case],
            timeout=105,
            cwd=PROJECT,
            env={**basic(), "EARTH_CLIENT": "pi"},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
        )
        if len(proc.stdout) > 16000:
            raise ValueError
        result = json.loads(proc.stdout)
        expected = ("change", "match", "water") if case == "all" else (case,)
        if (
            result.get("verified") is not True
            or result.get("case") != case
            or not all(isinstance(result.get(name), dict) for name in expected)
            or (case != "water" and not result.get("mcp_calls"))
        ):
            raise ValueError
        return encode(**result)
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        return encode(
            error="本次案例的数据、服务或校验未通过。请在本机用 python3 appctl.py examples 检查。",
            verified=False,
        )


if __name__ == "__main__":
    app.run(transport="stdio")
