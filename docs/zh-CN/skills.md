# 模型与样本工具参考

[English](../skills.md) | **简体中文**

[首页](../../README.zh-CN.md) · [Pi 与 MCP](agent.md) · [样本库](data.md) · [提问示例](../../examples/README.zh-CN.md)

五个 `earth_*` 模型工具使用本地港区的 Sentinel-2 五景数据。`sample_*` 工具使用已登记的样本集和对应版本。下方各节链接到 Pi 实际读取的 Skill。参数类型和默认值见[模型接口](../../geoext/earth/contracts.py)和[样本接口](../../geoext/samples/contracts.py)。

## 定位切片与复用任务

用 `earth_sites` 查找已登记的位置，例如 `r6528_c9344`。行列号对应切片左上角。`target` 可传位置编号，也可传成功的模型任务号以复用其位置。在 DINOv3 任务号后加 `:1` 可定位首个匹配结果，观测日期需另行指定。

先用 `earth_result` 检查任务状态，只引用成功任务的测量值。要复用同一位置的掩膜，按工具要求把分割任务的完整编号传给 `prompt` 或 `region`。距离和向量只在各自的特征空间中有意义。

### DINOv3

[`earth_dinov3` Skill](../../geoext/earth/skills/geonemo-dinov3/SKILL.md) · 在 910 张切片中检索，查询图会重新编码。`date` 填实际拍摄日期。`scope=same_site` 查同一位置的另外四期，默认的 `other_sites` 查其他地点，`all` 查整库并排除查询图。`k` 默认为 5，范围为 1 至 12。余弦分数衡量特征相似程度。

这组 MCP 参数用于查找同一位置最相似的三期影像。

```json
{"target":"r6528_c9344","date":"2026-10-04","scope":"same_site","k":3}
```

### SAM 2.1

[`earth_sam` Skill](../../geoext/earth/skills/geonemo-sam/SKILL.md) · `prompt` 可传整数像素框 `x1,y1,x2,y2`、适用于稳定独立岛状目标的 `island_box` 或上一次分割的任务号。传任务号时，系统按所选日期从同址非空掩膜中提取包围框。省略 `dates` 时运行全部五期。面积按每个 10 米像元约 100 平方米估算。

### SAM 3

[`earth_sam3` Skill](../../geoext/earth/skills/geonemo-sam3/SKILL.md) · 除上述框提示外，还可用 `island` 这样的简短英文概念。纯文本测试只传英文提示词。文本阈值为 0.30，空结果表示在该阈值下未检出实例。面积按实例并集计算。使用前先[导入授权快照](setup.md#sam-3)。

### OlmoEarth

[`earth_olmoearth` Skill](../../geoext/earth/skills/geonemo-olmoearth/SKILL.md) · `mode` 取 `per_date` 时，1.3 Base 输出五期 10 米网格特征。`joint` 融合五期，`nano` 使用 1.2 的 40 米网格。`region` 可选 `full`、像素框、`island_box` 或同址分割任务号。逐期查询使用首个有效区域的平均特征，缺少区域时均值为空。判断地物变化时应对照原图。

### TESSERA

[`earth_tessera` Skill](../../geoext/earth/skills/geonemo-tessera/SKILL.md) · `region` 选项同上。v2 Nano 融合十月五次观测。使用掩膜时，取掩膜并集与有效像元的交集。输出一组联合特征及相对于区域均值的余弦相似度图。年度数据另见[年度产品小窗](experiments.md#年度产品小窗)。

## 影像质量筛选

[`geonemo-quality` Skill](../../geoext/earth/skills/geonemo-quality/SKILL.md) · 先用 `sample_catalog` 确认集合支持的筛选方式。用 `sample_search` 浏览并通过 `order_by` 排序，或用 `sample_quality` 保存选集并通过 `model` 选择排序方法。

| 方法 | 降序排列的依据 | 筛选参数 |
|---|---|---|
| `optical` | 整幅图像中的可见地表比例 | `min_cloud`、`max_cloud`、`max_shadow`、`min_clear`、`min_valid` |
| `radar` | VV 有效覆盖比例 | `min_radar` |
| `visual` | RGB 图像中非纯黑白像元的占比 | `max_clipped`、`min_sharpness`（同源可比图像的拉普拉斯方差） |

样本须满足全部指定条件，未知值无法通过相应筛选。评估时依据质量指标和是否有标注来选图，避免按标注内容或模型得分筛选。默认取 12 张，最多 48 张，批选排除测试集。检查 `selection` 并确认是否有其他合格样本超出上限。

下面的 `sample_quality` 请求最多选三张带标注的低云影像。

```json
{"dataset":"floodplus","model":"optical","labeled":true,"max_cloud":5,"min_clear":90,"limit":3}
```

## 基准样本与同址时序

[`geonemo-samples` Skill](../../geoext/earth/skills/geonemo-samples/SKILL.md) · 用 `sample_catalog` 查明数据集支持的操作。在同一集合、同一版本内使用已登记的编号。多种方法复用输入时，`target` 传完整选集任务号。加 `:1` 可取第一张。

| 工具 | 参数和结果 |
|---|---|
| `sample_search` | 将 `split`、`label`、`region`、`labeled`、`scene` 和 `sample_id` 取交集。分页 `offset` 从 0 开始，`limit` 最多 48 |
| `sample_rank` | 选择 `dinov3` 或 `remoteclip`。传单个样本、带排名的任务引用，或传 `validation` 在训练图库中查询验证样本。默认 `k=5` |
| `sample_screen` | 按源场景留一，从每对正负样本中选择一张。黄框来自标注 |
| `sample_water` | 光学用 `ndwi`，雷达用 `vv`。仅凭水体掩膜无法判断新增洪水 |
| `sample_segment` | 英文概念提示用 `sam3`。明确像素框或从预测提取的 `upstream_box` 可用 `sam` 或 `sam3`。标注只用于评估。单次上限 12 张，引用质量选集且图像不超过 512 × 512 时可处理 48 张 |
| `sample_profile` | 查询 `pastis` 或 `cloudsen` 的一个地点。起止日期 `start`、`end` 使用 `YYYY-MM-DD`，包含两端。`limit=0` 只返回汇总 |

在 `sample_profile` 的输出中，`source_counts` 是筛选前的完整观测数，`summary.count` 是符合条件的期数，分页只影响 `observations`。单图模型使用 `views` 内的编号。PASTIS-R 中的 `S1A` 与 `S1D` 表示雷达升轨和降轨，日期可能与 `S2` 不同。`min_clear` 只筛选 S2。CloudSEN12+ 使用云量估计筛选，用专家标注评估。这两个集合都没有水体标注。
