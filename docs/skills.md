# Model and sample tools

**English** | [简体中文](zh-CN/skills.md)

[Home](../README.md) · [Pi and MCP](agent.md) · [Sample library](data.md) · [Example prompts](../examples/README.md)

The five `earth_*` model tools work with the local Sentinel-2 harbor scenes. The `sample_*` tools work with registered datasets and their versions. Each section links to the Chinese Skill that Pi reads at runtime. For exact types and defaults, see the [model schemas](../geoext/earth/contracts.py) and [sample schemas](../geoext/samples/contracts.py).

## Target a patch or reuse a result

Use `earth_sites` to find registered sites such as `r6528_c9344`. The row and column identify the top-left pixel. Pass the site as `target`, or use a successful model job ID to reuse its site. Appending `:1` to a DINOv3 job ID selects the first hit's location. Specify the observation date separately.

Check `earth_result` before using an output. Use only the measurements of successful jobs. For same-site masks, pass the full segmentation job ID as `prompt` or `region` as appropriate. Distances and vectors are specific to each model's feature space.

### DINOv3

[`earth_dinov3` Skill](../geoext/earth/skills/geonemo-dinov3/SKILL.md) · Search the 910-patch gallery with a newly encoded reference image. Supply the actual acquisition `date`. Use `scope=same_site` for the four other dates, `other_sites` for different locations (default), or `all` for the full gallery excluding the query. The result limit `k` defaults to 5 and accepts 1–12. Cosine similarity measures feature agreement.

These MCP arguments request three matches at the same site.

```json
{"target":"r6528_c9344","date":"2026-10-04","scope":"same_site","k":3}
```

### SAM 2.1

[`earth_sam` Skill](../geoext/earth/skills/geonemo-sam/SKILL.md) · Pass an integer pixel box `x1,y1,x2,y2`, `island_box` for a stable isolated island, or a previous segmentation ID as `prompt`. The last option derives boxes from nonempty masks at the same site on each requested date. Omit `dates` for all five dates. Each 10 m pixel contributes a nominal 100 m² to the mask area.

### SAM 3

[`earth_sam3` Skill](../geoext/earth/skills/geonemo-sam3/SKILL.md) · Use the same box options or a short English concept such as `island`. For a text-only test, supply the concept alone. The text threshold is 0.30. An empty result means the model found no instance at that threshold. The area counts the union of instances. [Import the authorized snapshot](setup.md#sam-3) first.

### OlmoEarth

[`earth_olmoearth` Skill](../geoext/earth/skills/geonemo-olmoearth/SKILL.md) · Set `mode` to `per_date` for five 10 m maps from 1.3 Base, `joint` for a combined map, or `nano` for 1.2 on a 40 m grid. Set `region` to `full`, a pixel box, `island_box` or a same-site segmentation ID. Per-date similarity uses the mean feature of the first supported region as a query. Missing regions have no mean. Confirm apparent changes against the source images.

### TESSERA

[`earth_tessera` Skill](../geoext/earth/skills/geonemo-tessera/SKILL.md) · Use the same `region` options. The v2 Nano model fuses five October observations. For mask inputs, it intersects their union with valid pixels. The output is one joint feature map and a cosine similarity map relative to the regional mean. See [annual products](experiments.md#small-windows-from-annual-products) for the separate annual data.

## Quality filters

[`geonemo-quality` Skill](../geoext/earth/skills/geonemo-quality/SKILL.md) · Check `sample_catalog` for supported methods. Use `sample_search` to browse or `sample_quality` to save a selection. Rank with `order_by` for search and `model` for selection.

| Method | Sort descending by | Filters |
|---|---|---|
| `optical` | Visible ground across the whole image | `min_cloud`, `max_cloud`, `max_shadow`, `min_clear`, `min_valid` |
| `radar` | Valid VV coverage | `min_radar` |
| `visual` | RGB pixels that are neither pure black nor pure white | `max_clipped`, `min_sharpness` (variance of the Laplacian for comparable sources) |

Every requested filter must pass. Unknown values fail the corresponding filter. Use quality metrics and label availability to select evaluation inputs. Keep label contents and model scores out of the selection. The default limit is 12, the maximum is 48 and batch selection excludes the test split. Check `selection` and whether the limit truncated the matches.

This `sample_quality` request selects up to three labeled images with low cloud cover.

```json
{"dataset":"floodplus","model":"optical","labeled":true,"max_cloud":5,"min_clear":90,"limit":3}
```

## Benchmark samples and time series

[`geonemo-samples` Skill](../geoext/earth/skills/geonemo-samples/SKILL.md) · Use `sample_catalog` to discover capabilities. Pass registered IDs within a single dataset version. To share inputs across methods, use the full selection job ID as `target`. Append `:1` for the first sample.

| Tool | Inputs and interpretation |
|---|---|
| `sample_search` | Combine `split`, `label`, `region`, `labeled`, `scene` and `sample_id`. Pagination uses a zero-based `offset` and a maximum `limit` of 48 |
| `sample_rank` | Select `dinov3` or `remoteclip`. Pass a sample or a ranked result. With `target=validation`, each validation image queries the training gallery. Default `k=5` |
| `sample_screen` | Hold out each source scene in turn and select one patch per positive/negative pair. Yellow boxes are annotations |
| `sample_water` | Choose `ndwi` for optical data or `vv` for radar. Compare against a baseline before interpreting water as new flooding |
| `sample_segment` | Use `sam3` for an English prompt, or `sam` or `sam3` for an explicit box or `upstream_box` from a prediction. Keep labels for scoring. Limit 12 images, or 48 for a quality selection of images up to 512 × 512 |
| `sample_profile` | Inspect one `pastis` or `cloudsen` site. Use inclusive `start` and `end` dates in `YYYY-MM-DD` format. Set `limit=0` for summary statistics only |

For `sample_profile`, `source_counts` describes the unfiltered archive. `summary.count` reflects matching observations. Pagination affects only `observations`. Use IDs from `views` for single-image models. For PASTIS-R, `S1A` and `S1D` mean ascending and descending radar orbits. Their dates may differ from `S2`. The `min_clear` filter applies only to S2. For CloudSEN12+, use cloud estimates for selection and expert annotations for evaluation. Neither collection provides water labels.
