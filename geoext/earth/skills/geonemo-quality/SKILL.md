---
name: geonemo-quality
description: 按传感器和任务筛选有版本的影像，复用选集，查看云影和曝光。
---

# 影像质量

sample_catalog 的 quality_summary 列出云量已测数和参考低云数。只读筛查用 sample_search，可给 order_by。生成质量图或批量选图用 sample_quality，model 是排序方法。按任务和可用波段选择 optical（整幅清晰地表比例）、radar（VV 有效率）或 visual（RGB 非纯黑白比例）。均从高到低。仅用目录支持的方法。测试集不参加批选。

条件取交集。max_cloud 或 min_cloud 是有效像元中厚云加薄云的百分比上限或下限，max_shadow 限云影。min_clear 是整幅去无效、云、云影后的百分比下限。min_valid 限光学有效率，min_radar 限雷达有效率。max_clipped 限 RGB 纯黑白比例，min_sharpness 限同源图的拉普拉斯方差。值未知时不能通过对应条件。低云未给数值时可用 max_cloud=5 和 min_clear=90。评测可用 labeled=true。不能按真值内容或模型得分选图。云量是模型估计。

sample_quality 的 limit 为 1 至 48，默认 12。要对全部合格图处理可设 48，若仍有截断须说明。用 earth_result 确认成功和 selection，后续同批任务的 target 用完整质量任务号。只取一张可用任务号加 :1。没有匹配时说明原因，不放宽条件。比较水体提取要复用相同选集。清晰光学且有绿光和近红外可用 ndwi，多云时优先考虑有覆盖的 SAR vv，文字概念分割用 sam3 和英文提示。RGB 曝光不能当云量。不要把云影显示层当作水体标注。

多时相库用 scene 限定同址样本，date 是所展示的 S2 日期。pastis 的 radar 检查所配的升轨有效覆盖，S1 升降轨各自有采集日期。cloudsen 的批选只用验证集，按 OCM 质量选择。验证模型时用 sample_profile 查看专家标注与预测的差异。更多时序字段见 geonemo-samples。
