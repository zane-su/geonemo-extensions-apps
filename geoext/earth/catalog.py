"""Public metadata for the loopback GeoNeMo API and scoped MCP server."""

from geoext.samples import LABELS as SAMPLE_LABELS
from geoext.samples.contracts import SCHEMAS as SAMPLE_SCHEMAS

from . import NAMES, RUN, SKILLS
from .contracts import SCHEMAS

URIS = {name: f"skill://geonemo-{name}/SKILL.md" for name in (*NAMES, "samples", "quality")}
LABELS = {
    **SAMPLE_LABELS,
    "earth_sam": "SAM 2.1 · 框选分割",
    "earth_sam3": "SAM 3 · 概念或框选分割",
    "earth_dinov3": "DINOv3 · 视觉相似检索",
    "earth_olmoearth": "OlmoEarth · 多光谱特征",
    "earth_tessera": "TESSERA · 时序融合",
    "earth_result": "GeoNeMo · 核实任务结果",
    "earth_sites": "GeoNeMo · 可用切片和日期",
}


def skill(name):
    return (SKILLS / ("geonemo-" + name) / "SKILL.md").read_text()


def metadata():
    specs = {"earth_" + name: cls.model_json_schema() for name, cls in SCHEMAS.items()}
    for name, props in [
        ("earth_sites", {}),
        ("earth_result", {"run_id": {"type": "string", "pattern": "^" + RUN + "$"}}),
    ]:
        specs[name] = {
            "type": "object",
            "properties": props,
            "required": list(props),
            "additionalProperties": False,
        }
    specs.update({name: cls.model_json_schema() for name, cls in SAMPLE_SCHEMAS.items()})
    entries = []
    for name, schema in specs.items():
        tool = {"name": name, "label": LABELS[name], "inputSchema": schema}
        if name[6:] in NAMES:
            tool.update(uri=URIS[name[6:]], skill=skill(name[6:]), pack=name[6:])
        if name in SAMPLE_LABELS:
            tool.update(uri=URIS["samples"], sample=True)
            if name == "sample_quality":
                tool.update(uri=URIS["quality"], skill=skill("quality"))
            if name == "sample_catalog":
                tool["skill"] = skill("samples")
        entries.append(tool)
    return entries
