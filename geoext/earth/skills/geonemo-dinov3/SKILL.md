---
name: geonemo-dinov3
description: 以已登记的 RGB 切片为参考，按 DINOv3 视觉相似度排序。
---

# 以已登记的 RGB 切片为参考，按 DINOv3 视觉相似度排序。

工具 `earth_dinov3` 仅接受本地 Sentinel-2 数据。target 传 r行号_c列号、成功任务号或 DINOv3 任务号加冒号和从 1 开始的排名。通过 earth_sites、真实切片搜索或已核实的任务取得引用。

date 是参考图的真实日期。scope 用 same_site 比较同址其余四期，用 other_sites 搜索其他位置，用 all 搜索全部并排除自身。k 为上限。在线编码查询图，与已核验的 910 条特征检索。余弦分数不等于识别概率。后续用 ep_任务号:排名 选择某个命中位置。

用 earth_result 查询状态。只引用成功结果的数值，读取结果后按用户目标选择其他工具或结束。每次运行都有独立任务号和结果文件。不得把不同模型的特征直接相减。
