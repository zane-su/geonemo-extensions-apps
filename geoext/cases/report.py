"""Standalone, script-free local evidence viewer with the exact measurements and downloads."""

from __future__ import annotations

from base64 import b64encode
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

import numpy as np
import rasterio as rio
from rasterio.warp import transform_bounds

from . import COLLECTION, REV, check, digest
from .products import PAIR_COLORS
from .run import gap_label


def uri(content, mime):
    return "data:" + mime + ";base64," + b64encode(content).decode("ascii")


def button(name, data, label, css=""):
    return f'<a class="{css}" download="{name}" href="{uri(data, "application/octet-stream")}">{escape(label)} ↓</a>'


def buttons(root, *entries):
    return (
        '<div class="buttons">'
        + "".join(button(Path(k).name, (root / k).read_bytes(), label) for k, label in entries)
        + "</div>"
    )


def stats(*values):
    return (
        '<dl class="stats">'
        + "".join(
            f"<div><dt>{label}</dt><dd>{value}<small>{unit}</small></dd></div>"
            for label, value, unit in values
        )
        + "</dl>"
    )


def chips(*values):
    parts = []
    for color, text in values:
        klass = color if not color.startswith("#") else ""
        style = f"--swatch:{color}" if not klass else ""
        parts.append(f'<span><i class="{klass}" style="{style}"></i>{text}</span>')
    return '<div class="key">' + "".join(parts) + "</div>"


def table(head, rows, selected=()):
    text = (
        '<div class="table" role="region" aria-label="'
        + escape(head[0])
        + '" tabindex="0"><table><thead><tr>'
    )
    text += "".join(f'<th scope="col">{escape(x)}</th>' for x in head) + "</tr></thead><tbody>"
    for i, row in enumerate(rows):
        cls = ' class="picked"' if i in selected else ""
        text += f"<tr{cls}>" + "".join(f"<td>{escape(str(col))}</td>" for col in row) + "</tr>"
    return text + "</tbody></table></div>"


def picture(path, title, sub="", kind="", guide=""):
    return f"""<figure><div class="paper {kind}">
    <img src="{uri(path.read_bytes(), "image/png")}" alt="{escape(title)}">{guide}</div>
    <figcaption><b>{escape(title)}</b>{escape(sub)}</figcaption></figure>"""


def focus(real, region, row):
    with rio.open(real / row["file"]) as src:
        x, y, X, Y = transform_bounds("EPSG:4326", src.crs, *region["bbox_wgs84"], densify_pts=21)
        col, start = ~src.transform * (x, Y)
        end, last = ~src.transform * (X, y)
        # A 2 pixel margin surrounds the measured box so that its edges are visible.
        style = (
            f"left:{100 * (col - 2) / src.width:.3f}%;top:{100 * (start - 2) / src.height:.3f}%;"
            f"width:{100 * (end - col + 4) / src.width:.3f}%;height:{100 * (last - start + 4) / src.height:.3f}%"
        )
    return f'<span class="focus" aria-hidden="true" style="{style}"></span>'


def map_masks(path):
    # Vector runs of classified numerical cells. No resampling of radar/optical imagery.
    with rio.open(path) as src:
        array = src.read(1)
    height, width = array.shape
    paths = []
    for code, color in PAIR_COLORS.items():
        commands = []
        for y, row in enumerate(array):
            v = np.flatnonzero(np.diff(np.pad((row == code).astype(int), 1)))
            for x1, x2 in v.reshape((-1, 2)):
                commands.append(f"M{x1} {y}H{x2}v1H{x1}Z")
        if commands:
            paths.append(f'<path fill="rgb{color}" d="{"".join(commands)}"/>')
    return f"""<figure><div class="paper grid">
    <svg role="img" aria-label="有效像素覆盖分类图" viewBox="0 0 {width} {height}" shape-rendering="crispEdges">
    <rect width="{width}" height="{height}" fill="#e5efee"/>{"".join(paths)}</svg></div>
    <figcaption><b>有效掩膜交集</b>等面积网格 · {width} × {height}</figcaption></figure>"""


def source_info(rows):
    fields = []
    for row in rows:
        fields.append(f"""<p><b>{escape(row["id"])}</b> · {escape(row["asset"])} · {escape(row["acquired_at"])}</p>
        <div class="ts">{escape(row["source"])}<br>SHA-256　<code>{row["sha256"]}</code></div>""")
    return "".join(fields)


def change(root, r):
    examples = r["change"]
    demo = examples["official"]
    old = demo["result"]["data"]
    a, b = r["records"][:2]
    d = examples["real"]["data"]
    m, q, g, regions = d["measurement"], d["quality"], d["grid"], d["regions"]
    v = examples["visual"]
    cover = q["source_observable_coverage"]
    prod = r["products"]["change"]
    real = root / "port"
    selected = v.get("focused_regions", [])
    labels = stats(
        ("变化占可观测区", f"{m['changed_fraction_of_observable']:.3%}", ""),
        ("等面积网格变化", f"{m['changed_area_km2'] * 1e6:,.0f}", "m²"),
        ("超阈值 / 可观测", f"{m['changed_pixels']:,} / {q['observable_pixels']:,}", ""),
        ("至少 4 格的区域", len(regions), "处"),
    )
    pictures = []
    for row in (a, b):
        guide = focus(real, regions[selected[0] - 1], row) if selected else ""
        pictures.append(
            picture(
                real / (row["id"] + ".png"),
                row["acquired_at"][:10],
                "Sentinel-2 L2A · RGB",
                guide=guide,
            )
        )
    pictures.append(
        picture(real / "change-out/difference.png", "归一化差异", "亮度越高，归一化差值越大")
    )
    pictures.append(
        picture(real / "change-out/change-mask.png", "变化掩膜", "红色为超阈值网格", "mask")
    )
    visual = f"""<div class="notice"><b>本次视觉复核不可用</b><p>{escape(" ".join(v["warnings"]))}</p></div>"""
    if v["available"]:
        visual = f"""<div class="review"><div class="row"><h3>Qwen4 复核右侧水道</h3>
        <span class="region-ref">R{selected[0]:02d} · {v["seconds"]:.2f} s · Schema 通过</span></div>
        <p>{escape(v["reply"]["answer"])}</p>
        <p class="note">仅根据两幅预览描述局部颜色与形状。分辨率、阴影和暗部对比度都会影响判读，无法凭此确认目标身份、成因或持续时间。</p></div>"""
    details = table(
        ["区域", "网格数", "面积 m²", "平均差异", "最大差异", "西、南、东、北 / °"],
        [
            (
                f"R{i:02d}",
                z["pixel_count"],
                f"{z['area_km2'] * 1e6:,.1f}",
                f"{z['mean_severity']:.3f}",
                f"{z['maximum_severity']:.3f}",
                ", ".join(f"{x:.6f}" for x in z["bbox_wgs84"]),
            )
            for i, z in enumerate(regions, 1)
        ],
        {x - 1 for x in selected},
    )
    files = buttons(
        root,
        ("gis/change.tif", "变化 GeoTIFF"),
        ("gis/regions.geojson", "区域 GeoJSON"),
        ("port/port-change.json", "官方脚本结果"),
        ("port/vision.json", "视觉判读 JSON"),
    )
    vision_source = ""
    if "context" in v:
        ctx = v["context"]
        vision_source = f"""<p>视觉模型 {escape(v["model"])} · {escape(ctx["protocol_revision"])} · {escape(v.get("provider", "本机"))}</p>
        <div class="ts">前图 PNG　<code>{ctx["before_sha256"]}</code><br>后图 PNG　<code>{ctx["after_sha256"]}</code></div>
        <p>复核问题　{escape(ctx["question"])}</p>"""
    evidence = "<br>".join(f"{x['file']}　<code>{x['sha256']}</code>" for x in d["evidence"])
    check(
        all(demo["source_bytes_equal"]) and demo["output_matches_reference"], "变化示例摘要检查失败"
    )
    return f"""<section id="change"><div class="eyebrow">01 / TEMPORAL CHANGE</div>
    <div class="top"><h2>双时相变化检测</h2><span class="tag hot">检出变化</span></div>
    <p class="lead">比较洛杉矶港区相隔 10 天的两次观测。两期共可观测 {q["observable_fraction"]:.2%}，阈值为 {m["threshold"]}。</p>
    {labels}<div class="images">{"".join(pictures)}</div>
    <p class="note">黄框标出右侧水道复核位置。前两幅是原生 128 × 128 预览，后两幅是官方脚本在 {g["width"]} × {g["height"]} 等面积网格上的输出。暗色底图中也可能有不可观测区域。</p>
    {visual}
    <div class="demo demoGrid"><div><h3>官方合成示例 · 16 × 16</h3>
    <p>重建的两幅输入检出 <b>{old["measurement"]["changed_pixels"]} / {old["quality"]["observable_pixels"]} 格</b>，
    变化面积 {old["measurement"]["changed_area_km2"] * 1e6:.0f} m²，形成 {len(old["regions"])} 个区域。两幅输入 TIFF、差异图和掩膜的 SHA-256 均与官方文档一致。</p></div>
    {picture(root / "change/change-out/difference.png", "合成差异图")}
    {picture(root / "change/change-out/change-mask.png", "合成掩膜", kind="mask")}</div>
    {files}<details><summary>查看全部 {len(regions)} 个区域与统计口径</summary>
    <p>按八邻域划分，至少 4 格的区域共 {prod["region_pixels"]} 格。另有 {prod["small_component_pixels"]} 个超阈值网格落在小斑块内，仍计入总变化面积。最大区域约 {regions[0]["area_km2"] * 1e6:,.0f} m²。绿色标出模型复核区域。</p>
    {details}<p>先用 20 m SCL 分类筛选植被、裸地和水体（4、5、6），再排除光学无效值。两景逐波段用各自第 2 和 98 百分位归一化，取 RGB 均值的绝对差，达到阈值即标记。场景整体变亮可能被压低，低对比度噪声也可能增强。</p>
    <p>EPSG:6933，单格 {g["pixel_area_m2"]:.4f} m²。光学波段双线性重采样，有效掩膜用最近邻。共同可观测部分占前图有效区 {cover["before"]:.2%}，占后图有效区 {cover["after"]:.2%}。按地理参考对齐，未独立估计亚像素位移。</p>
    <p>变化栅格编码为 0 低于阈值、1 达到阈值、255 不可观测。区域轮廓使用 WGS84 经纬度，面积沿用官方等面积网格结果。</p></details>
    <details><summary>核对来源、视觉问题与 SHA-256</summary>
    {source_info([a, b])}
    <p>官方脚本 {escape(examples["real"]["provenance"]["implementation"])} · {escape(d["schema_version"])} · {escape(d["status"])} · 区域未截断</p>
    <div class="ts">{evidence}</div>{vision_source}</details>
    </section>"""


def matching(root, r):
    demo, real = r["match"]["official"], r["match"]["real"]
    geometry = demo["pairs"]["data"]["sets"][0]
    mask = demo["masks"]["data"]
    best = real["selected"]
    d = real["masks"]["data"]
    rows = {row["id"]: row for row in r["records"]}
    a, b = rows[real["eo"]], rows[real["sar"]]
    pixels = r["products"]["match"]
    labels = stats(
        ("有效掩膜 IoU", f"{d['valid_mask_iou']:.4f}", ""),
        ("共同有效面积", f"{d['valid_overlap_area_km2']:.4f}", "km²"),
        ("有效交集 / 并集", f"{d['valid_overlap_pixels']:,} / {d['valid_union_pixels']:,}", ""),
        ("两景采集间隔", gap_label(real["gap_seconds"]), ""),
    )
    figures = (
        picture(
            root / "port" / (a["id"] + ".png"),
            "Sentinel-2 · 光学",
            a["acquired_at"][11:19] + " UTC · L2A RGB",
        )
        + picture(
            root / "port" / (b["id"] + ".png"),
            "Sentinel-1 · 雷达",
            b["acquired_at"][11:19] + " UTC · RTC VV",
        )
        + map_masks(root / "gis/overlap.tif")
    )
    legend = chips(
        ("#107b77", f"共同有效 {pixels['both']:,}"),
        ("#ef9f40", f"仅雷达 {pixels['sar_only']:,}"),
        ("#5790d9", f"仅光学 {pixels['eo_only']:,}"),
        ("#e5efee", f"均无效 {pixels['neither']:,}"),
    )
    options = sorted(real["options"], key=lambda x: x["gap_seconds"])
    table_rows = []
    for item in options:
        eo, sar = rows[item["eo"]], rows[item["sar"]]
        table_rows.append(
            (
                "选中" if eo["id"] == real["eo"] else "候选",
                eo["acquired_at"][:19].replace("T", " "),
                sar["acquired_at"][:19].replace("T", " "),
                f"{item['bbox_iou']:.4f}",
                gap_label(item["gap_seconds"]),
            )
        )
    combinations = table(
        ["顺序", "光学 / UTC", "雷达 / UTC", "边界框 IoU", "间隔"], table_rows, {0}
    )
    files = buttons(
        root,
        ("gis/overlap.tif", "有效重叠 GeoTIFF"),
        ("port/port-pairs.json", "空间候选 JSON"),
        ("port/port-overlap.json", "官方掩膜结果"),
    )
    return f"""<section id="match"><div class="eyebrow">02 / OPTICAL + SAR</div>
    <div class="top"><h2>光学与 SAR 影像匹配</h2><span class="tag">2 组候选 · 同日优先</span></div>
    <p class="lead">选中 {a["acquired_at"][:10]} 的光学与雷达影像，核对两种传感器在同一窗口内可用的范围。</p>
    {labels}<div class="images radar">{figures}</div>{legend}
    <p>窗口按同一地面范围裁剪，目录边界框 IoU 为 {best["minimum_pairwise_iou"]:.1f}。去除无效像素后，交集覆盖了光学有效区的 {d["rasters"][0]["overlap_coverage"]:.2%}、雷达有效区的 {d["rasters"][1]["overlap_coverage"]:.2%}。</p>
    <p class="note">IoU 是交集面积与并集面积之比。此处仅核验影像对能共同观测的区域，未检验亚像素配准精度、云层残留、目标对应或语义相似度。</p>
    <div class="demo"><h3>官方示例 · 两个独立的测试</h3>
    <p><b>目录配对</b>　s1-a 与 s2-a 排名第一。矩形交叠 {geometry["common_area_km2"]:.3f} km²，边界框 IoU 为 {geometry["minimum_pairwise_iou"]:.4f}。三条记录最大覆盖深度为 {demo["hotspots"]["data"]["maximum_depth"]}。</p>
    <p><b>有效掩膜</b>　另一组重建的 10 × 10 栅格交集为 {mask["valid_overlap_pixels"]} 格，并集为 {mask["valid_union_pixels"]} 格，有效 IoU 为 {mask["valid_mask_iou"]:.4f}。这组栅格与上面的目录记录相互独立。</p></div>
    {files}<details><summary>比较两组候选与时间差</summary>
    {combinations}<p>每组要求一景 Sentinel-1 和一景 Sentinel-2，同时检查 SAR 与 EO 模态。目录共同覆盖下限为 50%，边界框 IoU 下限为 0.3。本机在合格候选中按采集间隔排序，只对选中组执行栅格验证。表内采集时间显示到整秒，间隔按完整时间戳计算。</p>
    <p>原始窗口均为 EPSG:32611，原生像元边长 10 m。有效掩膜按最近邻重投影至 EPSG:6933。分类栅格编码为 1 仅光学、2 仅雷达、3 共同有效、255 均无效。</p>
    {source_info([a, b])}
    <p>脚本 {escape(real["pairs"]["provenance"]["implementation"])} 与 {escape(real["masks"]["provenance"]["implementation"])}。固定版本对模态复数键的处理有误，配对额外要求两种传感器，并在输出端逐组校验。</p></details></section>"""


def graph(rows, assessment, residual=False):
    seq = [float(x["residual" if residual else "v"]) for x in rows]
    avg, sd = assessment["mean"], assessment["sample_standard_deviation"]
    low, high = avg - 2 * sd, avg + 2 * sd
    minimum, maximum, step = (0.05, 0.55, 0.1) if residual else (0.5, 2.6, 0.5)
    check(
        minimum < min(seq) and maximum > max(seq) and minimum < low < high < maximum, "图表范围不足"
    )

    def x(i):
        return 48 + 504 * i / (len(rows) - 1)

    def y(v):
        return 16 + 180 * (maximum - v) / (maximum - minimum)

    def curve(values, attrs):
        points = " ".join(f"{x(i):.2f},{y(v):.2f}" for i, v in enumerate(values))
        return f'<polyline points="{points}" fill="none" {attrs}/>'

    parts = [
        f'<rect x="48" y="{y(high)}" width="504" height="{y(low) - y(high)}" rx="2" fill="#dff3ec"/>'
    ]
    for k in range(1, 6):
        mark = k * step
        parts.append(f'<path d="M48 {y(mark)}h504" stroke="#cbdedb" stroke-width="1"/>')
        parts.append(f'<text x="38" y="{y(mark) + 5}" text-anchor="end">{mark:.1f}</text>')
    parts.append(
        f'<path d="M48 {y(avg)}h504" stroke="#348978" stroke-dasharray="5 5" stroke-width="1.5"/>'
    )
    if not residual:
        parts.append(
            curve(
                [float(z["prediction"]) for z in rows],
                'stroke="#748795" stroke-width="1.9" stroke-dasharray="5 4"',
            )
        )
    parts.append(curve(seq, 'stroke="#006962" stroke-width="2.7" stroke-linejoin="round"'))
    for i, (v, t) in enumerate(zip(seq, rows, strict=True)):
        now = i == len(seq) - 1
        if i % 6 == 0:
            parts.append(f'<text x="{x(i)}" y="222" text-anchor="middle">{t["t"][5:10]}</text>')
        parts.append(f"""<circle class="point" cx="{x(i)}" cy="{y(v)}" r="{5.5 if now else 3.4}"
            fill="{"#c5452c" if now else "#006962"}" stroke="white" stroke-width="1.2">
            <title>{escape(t["t"])} UTC · {v:.3f} m</title></circle>""")
    parts.append(f'<text x="564" y="{y(seq[-1]) + 5}" class="now">{seq[-1]:.3f}</text>')
    name = "观测减预报潮位" if residual else "实测水位与预报潮位"
    return f"""<svg class="chart" viewBox="0 0 620 236" role="img" aria-label="{name}，每日十八时，单位米">
    <title>{name} / m</title>{"".join(parts)}</svg>"""


def water(root, r):
    w = r["water"]
    sample = w["official"]["data"]["assessments"]["water_level"]
    real = w["real"]["data"]["assessments"]
    a, b = real["water_level"], real["tide_residual"]
    rows = w["hourly"]
    mean, sd = a["mean"], a["sample_standard_deviation"]
    normal = a["status"] == "within_baseline"
    status = "在基线范围内" if normal else "偏离基线"
    values = stats(
        ("实测水位", f"{a['value']:.3f}", "m"),
        ("前 30 天均值", f"{mean:.3f}", "m"),
        ("样本标准差", f"{sd:.3f}", "m"),
        ("实测水位 z 分数", f"{a['z_score']:+.3f}", ""),
    )
    legend = chips(
        ("#006962", "实测水位"),
        ("dash", "NOAA 预报"),
        ("#dff3ec", "历史均值 ± 2σ"),
        ("#c5452c", "本次观测"),
    )
    sample_range = f"{sample['mean'] - sample['sample_standard_deviation'] * 2:.1f} 至 {sample['mean'] + sample['sample_standard_deviation'] * 2:.1f}"
    residual_status = "也在基线范围内" if b["status"] == "within_baseline" else "偏离基线"
    files = buttons(
        root,
        ("gis/water.csv", "31 天数据 CSV"),
        ("water/noaa-level.json", "实测与残差 JSON"),
        ("water/official-level.json", "官方示例 JSON"),
    )
    readings = table(
        ("日期 / UTC", "实测 m", "预报 m", "残差 m", "质量标记", "用途"),
        [
            (
                row["t"],
                f"{float(row['v']):.3f}",
                f"{float(row['prediction']):.3f}",
                f"{float(row['residual']):+.3f}",
                row["f"],
                "本次观测" if i == 30 else "历史",
            )
            for i, row in enumerate(rows)
        ],
        {30},
    )
    return f"""<section id="water"><div class="eyebrow">03 / WATER LEVEL</div>
    <div class="top"><h2>水位异常分析</h2><span class="tag">{status}</span></div>
    <p class="lead">NOAA 洛杉矶站 9410660 · {rows[-1]["t"]} UTC · 相对平均较低低潮面（MLLW）</p>
    {values}<div class="cols"><div><h3>每日 18:00 UTC 水位 / m</h3>{legend}{graph(rows, a)}</div>
    <aside class="noteCard"><h3>实测值{status}</h3>
    <p>用 9 月 14 日至 10 月 13 日同一小时的 30 次历史读数建立基线。均值上下两个样本标准差对应 <b>{mean - 2 * sd:.3f} 至 {mean + 2 * sd:.3f} m</b>。</p>
    <p>10 月 14 日同一时刻的天文潮预报为 {float(rows[-1]["prediction"]):.3f} m，实测高出 <b>{b["value"]:.3f} m</b>。将残差与此前 30 天的残差比较，z = {b["z_score"]:+.3f}，{residual_status}。</p></aside></div>
    <div class="demo"><h3>官方合成示例 · 超出阈值</h3>
    <p>三次历史水位为 1.0、1.1、1.2 m。均值 {sample["mean"]:.1f} m，样本标准差 {sample["sample_standard_deviation"]:.1f} m。
    本次 {sample["value"]:.1f} m 高于 {sample_range} m 的基线范围，<b>z = {sample["z_score"]:+.1f}</b>，脚本返回 <b>{escape(sample["status"])}</b>。</p></div>
    <p class="note">异常规则为 |z| ≥ 2。水位来自测站，观测时刻与卫星过境时刻不同。短基线不能代表长期季节变化，统计偏离本身无法确认灾害。水位结果和示例草稿均保留在本地，未写入 GKB。</p>
    {files}<details><summary>查看剔除预报潮位后的残差曲线</summary>
    <div class="cols"><div><h3>实测减预报 / m</h3>{graph(rows, b, True)}</div>
    <p>以相同时刻的实测减 NOAA 预报作为残差。30 天残差均值为 {b["mean"]:.4f} m，样本标准差为 {b["sample_standard_deviation"]:.4f} m。填色带为残差历史均值 ± 2σ。此次补充核对与原始水位独立计算，均使用官方统计脚本。</p></div></details>
    <details><summary>核对 31 天记录与数据来源</summary>
    <p>同站、同一基准、单位和时区，744 组逐小时实测与预报逐条核对。只选取 18:00 UTC 的记录，质量标记均为 0,0。本次观测未计入历史。</p>
    {readings}<p>实测与预报快照 SHA-256</p>
    <div class="ts">实测　<code>{w["sha256"]}</code><br>预报　<code>{w["prediction_sha256"]}</code></div></details></section>"""


def render(root, r, archive):
    check(r["revision"] == REV and r["case"] == "all", "缺少完整的固定版本案例")
    css = Path(__file__).with_name("report.css").read_text()
    stamp = datetime.fromisoformat(r["created_utc"]).astimezone(timezone(timedelta(hours=8)))
    down = button(
        "geonemo-examples.zip", archive, f"下载证据包 · {len(archive) / 1024:.0f} KB", "download"
    )
    model = "Qwen4 视觉已复核" if r["change"]["visual"]["validated"] else "仅定量结果"
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="referrer" content="no-referrer">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <title>GeoNeMo · 洛杉矶港区观测与官方示例</title><link rel="icon" href="data:,">
    <style>{css}</style></head><body id="start">
    <header><div class="wrap"><div class="headrow"><div class="brand">
    <svg viewBox="0 0 32 32" fill="none" stroke="#98F1D8" aria-hidden="true" stroke-width="1.6" stroke-linejoin="round">
    <path d="M2 11 16 4 30 11 16 18Z M2 16 16 23 30 16 M2 21 16 28 30 21"/>
    <circle cx="16" cy="11" r="2" fill="#98F1D8"/></svg>GeoNeMo · AMD 本机分析</div>
    <div class="byline"><b>{model}</b><span> / </span>{stamp:%Y-%m-%d %H:%M} UTC+8</div></div>
    <div class="intro"><div><h1>洛杉矶港区观测与官方示例</h1>
    <p>2026 年 10 月 · 1.28 km × 1.28 km 影像窗口 · Sentinel-2、Sentinel-1 与 NOAA 9410660 站</p></div>{down}</div></div></header>
    <nav aria-label="案例目录"><div class="wrap"><div class="row">
    <a href="#change"><span>01</span>双时相变化</a>
    <a href="#match"><span>02</span>光学与 SAR</a>
    <a href="#water"><span>03</span>水位异常</a></div>
    <a class="return" href="#start">回到顶部 ↑</a></div></nav>
    <main class="wrap">{change(root, r)}{matching(root, r)}{water(root, r)}
    <div class="sources"><h3>如何核验这次复算</h3>
    <p>本机使用 GeoNeMo 原版脚本。该版本未附文档引用的四份合成栅格，已在本地重建，四个文件的 SHA-256 均与官方记录一致。变化分析、独立掩膜和水位评估的完整 JSON 与示例相同，目录配对核对了文档列出的全部字段。港区影像和测站观测独立于官方合成示例。</p>
    <p>证据包包含三幅实际观测窗口、官方脚本的输入与返回值、两期预览、判读记录、测站小时数据、GIS 成果与 SHA-256 校验清单。独立复核可读取 results.json、port/lineage.json 和 checksums.json。</p>
    <details><summary>查看处理版本与证据包摘要</summary>
    <div class="ts">GeoNeMo　{REV}<br>Catalog　{COLLECTION} · {len(r["catalog"]["mcp_calls"])} 次只读 MCP 调用<br>
    Sources　<code>{r["lock_sha256"]}</code><br>ZIP SHA-256　<code>{digest(archive)}</code></div></details></div>
    </main><footer><div class="wrap"><p>包含经处理的 Copernicus Sentinel 数据（2026）。雷达数据由 Microsoft Planetary Computer 提供，场景分类来自 Earth Search，水位来自 NOAA CO-OPS。</p>
    <p>所有观测时间均为 UTC。此页可离线查看，复算时采用本地服务与固定数据快照。</p></div></footer></body></html>"""
