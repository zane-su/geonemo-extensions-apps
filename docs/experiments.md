# 下游实验的输入、对照和复用

[首页](../README.md) · [安装步骤](setup.md) · [模型与注册](architecture.md) · [实测结果](validation.md)

`appctl.py lab` 是带实验模型的独立 GeoNeMo CLI。`appctl.py pixels`、`compare-olmo` 和 `coverage` 处理已完成的结果。它们提供可以复算的对照，不是自动触发的后台任务。在线模型作业和样本任务可以在任务中心追踪，离线实验另存到本仓。

## 输入相同，比较方式不同

| 数据 | 可以做的比较 | 不能得出的结论 |
|---|---|---|
| 五期 128 × 128 的同址窗口 | RGB 检索、逐期框分割、逐期特征相似度、联合编码 | 仅凭相似度或掩膜无法确定目标身份、类别或变化原因 |
| OlmoEarth 1.3 Base 与 1.2 Nano | 在相同日期和面积预算下各自检索，比较与光谱参考区域的重合 | 参考区域缺少独立人工标注，IoU 不能当作验证集精度 |
| TESSERA 本地 v2 Nano 与公开年度产品 | 分开检查输入、时段、网格、量化和有效像元 | 年度产品与本地五期联合输入不能视为同一个模型空间 |
| 船舶候选与切片检索 | 在相同复核预算下，找到的切片覆盖了多少检测器候选 | 不能据此推算实船总数或独立检测召回率 |

## 逐期与联合编码

先按[准备说明](setup.md)安装 `models` 并获取 `sam`、`sam3`、`dinov3`、`encoders`、`olmo13`、`eurosat`、`levir` 和需要的完整产品。SAM 3 与对应的完整测试需要自行取得权重。命令中 `--chip` 依次填写基础网格行、列。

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

[对照脚本](../geoext/lab/compare_olmo.py)从首期的参考像元提取查询向量，在后四期各自取相似度最高的有效位置。光谱参考来自近红外与 NDWI 的连通区域。程序在 10 米网格上比较 256、512、1024 个像元三档面积，另将 Base 降采样至 40 米，与 Nano 的 40 米输出对照。结果位于 `local/geo/lab/results/olmoearth-replay.json` 及同名 NPZ。改变面积预算会显著影响结果。

## 从任务中心复用像元特征

[像元缓存](../geoext/lab/pixel_store.py)是可复现实验。它从本目录的成功任务读取 `data.npz` 和有效掩膜，不重新推理。支持本地五期 OlmoEarth、TESSERA 的 10 米输出。40 米 Nano、公开年度产品和图像级向量不在扫描范围内。

```bash
bash scripts/bootstrap.sh annual
bash scripts/check.sh acceptance packs
bash scripts/check.sh acceptance pixels
```

最后一项自动为两个地点创建任务，首个地点使用分割区域，第二个地点作为候选，执行跨位置查询并写出 `output/geo-multisensor/pixel-replay.json`。如果已有兼容任务，也可以分开建立索引和查询。`FEATURE_ID` 必须对应首期区域非空的特征任务，同一特征空间中还要有另一个地点。

```bash
python3 -B appctl.py pixels
python3 -B appctl.py pixels --query "${FEATURE_ID:?请提供特征任务号}"
```

| 步骤 | 落盘方式和检查 |
|---|---|
| 区分特征空间 | 将模型、版本、时序模式、波段、预处理、步长、输出字段、维数和度量编码进 `space_id` |
| 判断能否复用 | 以空间、格网、位置、源摘要、日期、切片标识生成 `cid`。兼容任务共享数据块，各自保留来源。相同键下出现不同特征内容时停止 |
| 存储 | `local/geo/lab/pixel-pilot/<cid>.zarr` 使用 Zarr v3。特征按 `1 × 64 × 64 × 128` 分块，另存有效掩膜与按 32 × 32 像元池化的向量。逐期有 5 层，联合有 1 层 |
| 索引 | `pixel.sqlite` 包含 `cube`、`layer`、`provenance` 和 R*Tree `footprint`。按投影位置、日期间隔和空间筛选图层。重建时先完成临时库完整性检查 |
| 复查 | 重新计算区域相似度，与原任务逐像元比较。更换查询区域，跨位置精确排序，比较分块预筛和 FP16 候选库的前十名 |

[PostGIS 样例](../geoext/lab/pixel_postgis.sql)演示临时表、GiST 空间查找和像素定位。它需要具备 PostGIS 的测试会话，结束时回滚。没有常驻服务、自动入库或面向全域的向量索引。当前网格限定在 `EPSG:32611` 的固定样区。

## 年度产品小窗

```bash
bash scripts/bootstrap.sh annual
python3 -B appctl.py annual olmoearth tessera
python3 -B appctl.py lab olmoearth
python3 -B appctl.py lab tessera
```

[取数器](../geoext/lab/annual.py)按经纬度定位到 UTM 网格，读取 Source Cooperative 的小窗和年份。默认位置为东经 71.8430、北纬 29.3094，年份为 2024 与 2025。OlmoEarth 1.3 与 TESSERA v1.1 分别使用自身的量化还原方式。保留来源与摘要，不会把年度数组和港口窗口混入一个向量库。

## 用五景船舶候选检验检索覆盖

需要第一仓已有五期 Sentinel-2 检测，第二仓已完成 `stage`、`gallery` 和 `scene`。单个船舶案例、仅一景光学与一景 SAR 都不够。若只需要查看整景报告，按[部署步骤](setup.md)选择已有产品即可。

```bash
python3 -B appctl.py maritime s2-20261004 s2-20261009 s2-20261014 s2-20261019 s2-20261024
python3 -B appctl.py coverage
```

[覆盖实验](../geoext/lab/coverage.py)核对五份候选 CSV 摘要、产品、运行号和坐标，把候选中心分配到已有切片。首期建立单图参照或正负样本中心差向量，后四期分别按每天 18、36、91 和 182 张的预算排序。RRF 在排名层融合，不直接混算不同编码器的向量。阈值为 0.9 与 0.5。详见 `local/geo/lab/results/harbor-coverage.json`。各期共享地理位置，属于跨期对照。
