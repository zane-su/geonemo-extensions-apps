---
name: geonemo-olmoearth
description: 用 OlmoEarth 对同址五期多光谱窗口编码，生成像元相似度图。
---

# 用 OlmoEarth 对同址五期多光谱窗口编码，生成像元相似度图。

工具 `earth_olmoearth` 仅接受本地 Sentinel-2 数据。target 传 r行号_c列号、成功任务号或 DINOv3 任务号加冒号和从 1 开始的排名。通过 earth_sites、真实切片搜索或已核实的任务取得引用。

mode 为 per_date 时用 v1.3 Base 逐期提取特征。joint 一次融合五期，nano 使用 1.2 的 40 米网格。region 可用 full、像素框、island_box 或同位置 SAM 掩膜任务号。逐期以第一个有支持的区域均值为查询向量，对每期有效格计算余弦。区域缺失时均值为空。多期差异不能直接判为地物变化。

用 earth_result 查询状态。只引用成功结果的数值，读取结果后按用户目标选择其他工具或结束。每次运行都有独立任务号和结果文件。不得把不同模型的特征直接相减。
