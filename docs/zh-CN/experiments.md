# 比较模型与复用像元特征

[English](../experiments.md) | **简体中文**

[首页](../../README.zh-CN.md) · [安装步骤](setup.md) · [模型与注册](architecture.md) · [实测结果](validation.md)

`appctl.py lab` 在 GeoNeMo CLI 中运行单个模型。已有任务结果时，用 `pixels` 建立像元索引，`compare-olmo` 比较两个版本的 OlmoEarth，或用 `coverage` 评估切片检索能覆盖多少船舶候选。任务中心显示在线推理过程，离线分析结果写入扩展目录。

## 怎样选择实验

| 想回答的问题 | 实验方法 | 结果含义 |
|---|---|---|
| 一座小岛在五期影像里有什么差别？ | 在同一 128 × 128 窗口比较 RGB、分割轮廓和特征相似度 | 逐期特征保留日期，联合编码给出跨期的整体特征 |
| 两个版本的 OlmoEarth 找到的区域差多少？ | 固定日期和面积，分别计算与光谱参考区的重叠 | 这个 IoU 衡量与光谱规则的一致性，参考区由程序生成 |
| 本地 TESSERA 和公开年度产品怎样比较？ | 分别检查输入、时段、网格、量化和有效像元 | 两种产品各自使用独立的特征空间 |
| 每天只能复核几十张切片，哪种排序能覆盖更多船舶候选？ | 固定每天的张数，统计入选切片中的候选中心 | 参照物是检测器输出。要算对真实船舶的召回率，另需人工标注 |

## 逐期与联合编码

先按[安装指南](setup.md)安装 `models`，准备 `sam`、`dinov3`、`encoders`、`olmo13`、`eurosat`、`levir` 和完整的 Sentinel-2 产品。要运行 SAM 3 或最后的完整模型测试，还需[导入 SAM 3 权重](setup.md#sam-3)。`--chip 6528,9344` 指定切片左上角在基础网格中的行和列。

```bash
python3 -B appctl.py lab --help
python3 -B appctl.py lab sam
python3 -B appctl.py lab sam3
python3 -B appctl.py lab dinov3
python3 -B appctl.py lab olmoearth --chip 6528,9344 --version 1.2
python3 -B appctl.py lab olmoearth --chip 6528,9344 --version 1.3
python3 -B appctl.py lab olmoearth --chip 6528,9344 --version 1.3 --joint
python3 -B appctl.py lab tessera --chip 6528,9344
python3 -B appctl.py compare-olmo
bash scripts/check.sh models
```

[对照脚本](../../geoext/lab/compare_olmo.py)用首期参考像元的特征作为查询，在后四期分别选出相似度最高的有效像元，再与近红外和 NDWI 生成的连通区域比较。

- 在 10 米网格上分别取 256、512 和 1,024 个像元，观察候选面积对 IoU 的影响。
- 将 Base 降采样到 40 米，再与 Nano 的原生 40 米输出比较，尽量减少网格分辨率的影响。

结果保存在 `local/geo/lab/results/olmoearth-replay.json` 和同名 NPZ 文件中。

## 从任务中心复用像元特征

[像元索引程序](../../geoext/lab/pixel_store.py)从已完成的 OlmoEarth 和 TESSERA 任务读取 `data.npz` 与有效掩膜。换一块查询区域时，可以复用已有特征，省去再次推理的开销。目前索引覆盖本地五期数据的 10 米网格。40 米 Nano、公开年度产品和整张图的向量分开存放。

如果还没有任务，先运行 `python3 -B appctl.py start api console`。以下测试通过 MCP 提交任务，从任务中心读取原图、结果图和父任务。`acceptance packs` 还会用到 SAM 3，单独验证像元复用时可以跳过这行。

```bash
bash scripts/bootstrap.sh annual
bash scripts/check.sh acceptance packs
bash scripts/check.sh acceptance pixels
```

`acceptance pixels` 在 `r6528_c9344` 分割出查询区域，再分别用 OlmoEarth 和 TESSERA 到 `r6400_c9216` 查找相似像元。结果写入 `output/geo-multisensor/pixel-replay.json`。

已有兼容任务时，直接用下面两条命令。把 `FEATURE_ID` 设为以 `ep_` 开头的特征任务号。查询区域首期须有有效像元，同一特征空间里还要有另一个地点。

```bash
python3 -B appctl.py pixels
python3 -B appctl.py pixels --query "${FEATURE_ID:?请提供特征任务号}"
```

| 步骤 | 存储和检查方法 |
|---|---|
| 区分特征空间 | 将模型、版本、时序模式、波段、预处理、步长、输出字段、维数和度量编码进 `space_id` |
| 判断能否复用 | 以空间、格网、位置、源摘要、日期、切片标识生成 `cid`。兼容任务共享数据块，各自保留来源。相同键下出现不同特征内容时停止 |
| 存储 | `local/geo/lab/pixel-pilot/<cid>.zarr` 使用 Zarr v3。特征按 `1 × 64 × 64 × 128` 分块，另存有效掩膜与按 32 × 32 像元池化的向量。逐期有 5 层，联合有 1 层 |
| 索引 | `pixel.sqlite` 包含 `cube`、`layer`、`provenance` 和 R\*Tree `footprint`。按投影位置、日期间隔和空间筛选图层。重建时先完成临时库完整性检查 |
| 复查 | 重新计算区域相似度，与原任务逐像元比较。更换查询区域，跨位置精确排序，比较分块预筛和 FP16 候选库的前十名 |

日常查询直接读 SQLite 和 Zarr。要试用 GiST 空间索引，可以在启用了 PostGIS 的测试会话中运行 [PostGIS 样例](../../geoext/lab/pixel_postgis.sql)。脚本用临时表演示如何从坐标定位像元，结束时回滚。示例网格位于 `EPSG:32611`。

## 年度产品小窗

```bash
bash scripts/bootstrap.sh annual
python3 -B appctl.py annual olmoearth tessera
python3 -B appctl.py lab olmoearth
python3 -B appctl.py lab tessera
```

[取数器](../../geoext/lab/annual.py)把经纬度转换到 UTM 网格，按位置和年份从 Source Cooperative 读取影像窗口。默认坐标为东经 71.8430°、北纬 29.3094°，年份为 2024 和 2025。OlmoEarth 1.3 与 TESSERA v1.1 各自还原量化值、记录来源和摘要。年度数组单独保存，港区检索只使用本地五期数据。

## 用五景船舶候选检验检索覆盖

先在基础平台完成五期 Sentinel-2 船舶检测，再在扩展项目中完成 `stage`、`gallery` 和 `scene`。如果已经跑完一景光学和一景雷达，只想看这两景的报告，请按[整景报告步骤](setup.md#完整-sentinel-2-产品与-maritime)传入相应产品 ID。

```bash
python3 -B appctl.py maritime s2-20261004 s2-20261009 s2-20261014 s2-20261019 s2-20261024
python3 -B appctl.py coverage
```

[覆盖实验](../../geoext/lab/coverage.py)核对五份候选 CSV 的摘要、产品、运行号和坐标，按候选中心所在位置匹配切片。第一期提供查询图或正负样本的特征中心差。后四期每天分别取排名前 18、36、91 和 182 张切片，对照检测分数阈值 0.9 和 0.5 下的候选覆盖数。

倒数排名融合（RRF）合并各编码器的排序，向量计算仍在各自的特征空间内完成。五期影像覆盖相同地点，比较的是跨期检索效果。完整结果保存在 `local/geo/lab/results/harbor-coverage.json`。
