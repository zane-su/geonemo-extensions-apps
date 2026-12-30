---
name: geonemo-tessera
description: 用 TESSERA v2 Nano 融合同址五期光学观测，查看区域特征。
---

# 用 TESSERA v2 Nano 融合同址五期光学观测，查看区域特征。

工具 `earth_tessera` 仅接受本地 Sentinel-2 数据。target 传 r行号_c列号、成功任务号或 DINOv3 任务号加冒号和从 1 开始的排名。通过 earth_sites、真实切片搜索或已核实的任务取得引用。

region 接受 full、像素框、island_box 或同位置 SAM 掩膜任务号，融合时用有效区域与掩膜并集的交集。输出一张像元级时序特征图和相对区域均值向量的余弦热图。只覆盖十月五天，不得解释为年度产品或逐期变化。

用 earth_result 查询状态。只引用成功结果的数值，读取结果后按用户目标选择其他工具或结束。每次运行都有独立任务号和结果文件。不得把不同模型的特征直接相减。
