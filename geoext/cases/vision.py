"""Run one bounded two-image comparison on the resident 8060S service."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from time import monotonic

import httpx

import qwen4
from geoext.settings import SRC, save

from . import COLLECTION, SKILLS, check, digest, read
from .measure import checked_revision

sys.path.insert(0, str(SRC / "reference/orchestration/nemo/src"))
from geonemo_agents.providers import (
    MediaAsset,
    OpenAICompatibleProvider,
    ProviderError,
)

SPEC = SKILLS / "geonemo-change-analysis/references/vision-comparison-provider.md"
SPEC_HASH = "4572e0bbf14757e2c09c752b731a3aa960f1405d2a7785227680b71d06efab02"
PROTOCOL = "geonemo-change-vision/v1"
QUESTION = (
    "只比较两幅图最右侧、中线稍下方的狭长暗色水道，避开岸上区域。"
    "水道内可见的颜色和形状在前图、后图有何差异？分别描述，若分不清请明确说明。"
    "只用简短中文，不推断身份、原因、数量、大小或持续性。"
)


def protocol():
    checked_revision()
    raw = SPEC.read_bytes()
    check(digest(raw) == SPEC_HASH, "上游视觉协议需要重新审阅")
    (system,) = re.findall(r"```text\n(.*?)\n```", raw.decode(), re.DOTALL)
    (schema,) = re.findall(r"```jsonschema\n(.*?)\n```", raw.decode(), re.DOTALL)
    return system, json.loads(schema)


def unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ProviderError("模型回复有重复字段")
    return dict(pairs)


class LocalVision(OpenAICompatibleProvider):
    """Constrain decoding as well as checking the response in the upstream client."""

    async def _post(self, payload):
        payload.update(
            response_format={"type": "json_object", "schema": self.schema},
            chat_template_kwargs=qwen4.template_options("off"),
            cache_prompt=False,
            max_tokens=768,
        )
        body = await super()._post(payload)
        try:
            (choice,) = body["choices"]
            if choice.get("finish_reason") != "stop":
                raise ProviderError("视觉输出不完整")
            json.loads(choice["message"]["content"], object_pairs_hook=unique)
            self.usage = {k: int(body["usage"][k]) for k in ("prompt_tokens", "completion_tokens")}
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise ProviderError("模型回复不符合 JSON 协议") from exc
        return body


def evidence(folder, data):
    lineage = read(folder / "lineage.json")
    images = []
    for i, key in enumerate(("before", "after")):
        rec, inspection = lineage["metadata"][i], lineage["inspections"][i]
        source = data[key]
        check(
            source["collection"] == COLLECTION
            and rec["modality"] == "eo"
            and rec["id"] == source["record_id"]
            and rec["asset"] == source["asset_id"]
            and rec["sha256"] == source["sha256"] == inspection["sha256"],
            "视觉输入与定量任务来源不一致",
        )
        png = (folder / (rec["id"] + ".png")).read_bytes()
        check(digest(png) == inspection["png_digest"], "视觉输入摘要不一致")
        images.append(
            MediaAsset(
                collection=COLLECTION,
                record_id=rec["id"],
                content=png,
                file_name="preview.png",
                media_type="image/png",
                sha256=digest(png),
                media_role="preview",
                asset_id=rec["asset"],
                contract_version=source["media_contract_version"],
                georeferencing_method=source["georeferencing_method"],
                metadata={},
            )
        )
    return tuple(images)


async def ask(images, system, context, schema):
    url = f"http://{qwen4.HOST}:{qwen4.PORT}"
    token = qwen4.credential(qwen4.KEY)
    async with httpx.AsyncClient(timeout=35, trust_env=False, follow_redirects=False) as client:
        resp = await client.get(
            url + "/props", headers={"Authorization": f"Bearer {token}"}, timeout=3
        )
        if resp.status_code != 200 or not resp.json().get("modalities", {}).get("vision"):
            raise ProviderError("模型未启用视觉")
        provider = LocalVision(
            url + "/v1", token=token, vision_model=qwen4.MODEL, timeout_seconds=35, client=client
        )
        provider.schema = schema
        reply = await provider.compare_images(
            images, system_prompt=system, context=context, response_schema=schema
        )
        if not reply["answer"].strip():
            raise ProviderError("模型未返回可见性结论")
        return {
            "available": True,
            "reply": reply,
            "provider": provider.vision_revision,
            "usage": provider.usage,
            "validated": True,
            "warnings": [],
        }


def compare(folder, result):
    data = result["data"]
    check(result["status"] == "detected" and not result["truncated"], "没有合适的定量证据")
    # Anchor the question to the right-hand detected region in this fixed window.
    w, s, e, n = data["analysis_bounds_wgs84"]
    candidates = []
    for i, r in enumerate(data["regions"], 1):
        x, y, X, Y = r["bbox_wgs84"]
        u, v = ((x + X) / 2 - w) / (e - w), (n - (y + Y) / 2) / (n - s)
        if u > 0.80 and 0.5 <= v <= 0.65:
            candidates.append(i)
    check(candidates, "本次区域与复核位置不一致")
    system, schema = protocol()
    images = evidence(folder, data)
    context = {
        "protocol_revision": PROTOCOL,
        "question": QUESTION,
        "before_sha256": images[0].sha256,
        "after_sha256": images[1].sha256,
    }
    start = monotonic()
    try:
        out = asyncio.run(asyncio.wait_for(ask(images, system, context, schema), timeout=50))
    except (ProviderError, httpx.HTTPError, TimeoutError, OSError, ValueError) as exc:
        out = {
            "available": False,
            "validated": False,
            "error": type(exc).__name__,
            "warnings": ["本次视觉复核不可用。只采用定量结果，未沿用历史判读。"],
        }
    out.update(
        seconds=round(monotonic() - start, 3),
        model=qwen4.MODEL,
        context=context,
        protocol_sha256=SPEC_HASH,
        model_revision=qwen4.REVISION,
        focused_regions=candidates,
        preview_only=True,
        limitations=["只复核指定部位的颜色与形状。视觉输出不参与面积计算或目标归因。"],
    )
    save(folder / "vision.json", out)
    return out
