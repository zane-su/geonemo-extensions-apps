# 影像、样本版本与质量

[English](../data.md) | **简体中文**

[项目首页](../../README.zh-CN.md) · [模型接入](architecture.md) · [复现实验](experiments.md)

## 先选数据入口

想用 SAM 分割港区的五期切片，用 `earth_sam` 和位置编号。要给 Sen1Floods11 的一张图做分割，用 `sample_segment` 和样本编号。把样本登记到 Catalog 后，推理时仍然使用样本编号。

| 输入 | 如何定位 | 数据放在哪里 | 常用工具 |
|---|---|---|---|
| 洛杉矶港与长滩港的五期影像 | 产品名、日期、切片左上角行列和尺寸 | 基础平台保存 SAFE 和 Clay 向量。扩展项目用 `stage` 导入 910 张彩色预览、切片数组、元数据和摘要 | `earth_sites`、`similar_chips`、`scene_search`、`scene_view` 和五个 `earth_*` 模型 |
| 整景产品或案例窗口 | Catalog 集合、记录与资产 ID | `maritime-amd` 包含基础平台的完整 S1/S2 产品。`amd-examples-v1` 登记三个案例窗口 | 船舶目录与检测工具、`geonemo_example` |
| 基准样本和自定义样本 | `dataset + version + sample_id` | 扩展项目的 `local/geo/lab/registry/` 存放版本、预览、标签、时序、质量和检索特征。可另行登记到 Catalog | `sample_catalog`、`sample_search`、`sample_profile`、`sample_quality` 和样本推理工具 |

## 已验证的六个集合

| 集合键 | 样本 | 有效标注 | 划分与来源 | 合适的问题 |
|---|---:|---:|---|---|
| `eurosat` | 100 | 100 | EuroSAT100，60 训练、20 验证、20 测试 | 地物类别检索，比较 DINOv3 与 RemoteCLIP |
| `levir` | 12 | 12 | LEVIR-Ship，6 个源场景各取正、负样本 | 按源场景留一筛选小目标候选 |
| `flood` | 6 | 5 | Sen1Floods11 验证集先导子集 | 研究无效标注与困难影像 |
| `floodplus` | 83 | 81 | 同一验证列表，剔除先导 6 组 | 在同一选集上比较 NDWI、VV 与分割 |
| `pastis` | 160 | 160 | IGNF PASTIS-HD 中的 PASTIS-R 数据，40 地点 × 4 季度，96 训练、32 验证、32 测试 | 读完整光学和升降轨雷达序列，分析作物时序与采样间隔 |
| `cloudsen` | 185 | 185 | CloudSEN12+，37 地点 × 5 期，90 验证、95 测试 | 比较专家掩膜和云量估计，追查误判 |
| 合计 | **546** | **543** | 六组本地子集 | 按可浏览样本计数 |

`size` 表示可浏览的样本数。时序数据的完整观测次数见 `timeseries.observations`。例如，PASTIS-R 的 160 张预览来自 40 个地点。有效标注表示能参与评估，标注区域内可能没有水体或目标。各集合的来源、版本和使用条款见[第三方来源](THIRD_PARTY.md)。

## 导入、检查和切换版本

[`assets.py`](../../geoext/assets.py) 按指定的上游版本或验证集清单下载文件，并对照[校验清单](../../geoext/lab/pins.json)逐项核实摘要。[`ingest.py`](../../geoext/samples/ingest.py) 保留原生数组，生成 PNG 预览，计算质量指标、DINOv3 和 RemoteCLIP 向量。最终清单的 SHA-256 就是版本号。

```text
local/geo/lab/
├── datasets/<来源目录>/           原始样本和 sources.json 或 manifest.json
├── weights/<模型>/                校验过的本地模型
├── registry/
│   ├── active.json                各数据集的活动版本
│   ├── <集合键>/<完整版本摘要>/
│   │   ├── manifest.json          行、分组、能力、质量、编码器和文件摘要
│   │   ├── <样本ID>.npz           原生数值、按数据集携带标签与波段
│   │   ├── <样本ID>.png           展示图
│   │   ├── series_*.json          仅适用时序集合
│   │   └── <编码器>.npy           该集合的有序特征库
│   └── receipts/                  可选 Catalog 登记回执
└── runs/ep_…/                     任务记录、输入来源和结果
```

导入时，程序持有本机文件锁，在暂存目录校验文件后切换活动版本。旧版本仍保留在磁盘上。下面以 EuroSAT 为例。最后一条命令用于切换版本，先把 `EUROSAT_VERSION` 设为 `--versions` 列出的完整摘要。重放旧选集时，请指定原版本或将它重新设为活动版本。同一选集中的样本必须来自同一版本。

```bash
python3 -B appctl.py ingest eurosat
python3 -B appctl.py ingest --versions eurosat
python3 -B appctl.py ingest --check eurosat
python3 -B appctl.py ingest --activate "${EUROSAT_VERSION:?请填完整的64位版本摘要}" eurosat
```

## 接入自己的 RGB 数据

先用八张条纹图试一次。第一条命令用 Python 标准库生成图片和清单，目录已存在时会退出。后两条命令要先按[安装指南](setup.md)连接基础平台、安装模型依赖并准备 `dinov3` 和 `scene` 权重。

```bash
python3 -B -m examples.demo_rgb
python3 -B appctl.py ingest toy-rgb
python3 -B appctl.py ingest --check toy-rgb
```

自定义集合以 `local/geo/lab/datasets/<key>/manifest.json` 为入口。键满足 `[a-z][a-z0-9-]{1,30}`，不能与内置集合重名。下面用占位摘要说明格式，可执行示例由 [demo_rgb.py](../../examples/demo_rgb.py) 生成。

```json
{
  "dataset": "my-rgb",
  "samples": [
    {
      "image": "tiles/tile-001.png",
      "name": "tile-001",
      "sha256": "<文件的 SHA-256>",
      "split": "train",
      "label": "harbor",
      "region": "zone-01",
      "scene": "source-01",
      "boxes_xyxy": [[8, 10, 21, 35]]
    }
  ]
}
```

- `name`、`image` 和 `sha256` 必填。`image` 使用集合目录内的相对路径，指向普通文件，路径中不能有符号链接。每张图为 RGB，最多 4,194,304 个像素。
- `split` 可取 `pool`、`train`、`val`、`test` 或 `paired`，默认 `pool`。名称、类别、地区和场景字段长度为 1 至 96 个字符，可使用字母、数字、下划线、点、空格或连字符。
- `boxes_xyxy` 记录左上角和右下角的像素坐标。空数组表示标注过且无目标，省略该字段表示没有框标注。小目标筛选需要配对的正负样本。
- 这个入口只读取 RGB。要接入新的多传感器数据，还需实现波段读取、坐标与网格检查、有效掩膜、标注解析和测试，参见 [multi.py](../../geoext/samples/multi.py) 和 [ingest.py](../../geoext/samples/ingest.py)。

## 怎样选出可比较的影像

在[水体提取实验](validation.md)中，`floodplus` 有 83 张图。要求有有效标注后，81 张参加筛选（`examined`）。其中 31 张符合 `max_cloud=5` 和 `min_clear=90`（`eligible`），取前 3 张（`selected`）交给后续任务。

**云量低，为什么可见地表仍然少？** [光学质控](../../geoext/samples/quality_cpu.py)用 OmniCloudMask 或数据集指定的预处理估算云量。云量以有效像元为分母。可见地表比例以全图为分母，扣除无效像元、云和云影。两者的分母和剔除条件都不同。

- 想先看看有哪些图，用 `sample_search`。要让几种模型复用相同的输入，用 `sample_quality` 生成选集，再把返回的任务号传给下游。每次最多选 48 张，筛选排除测试集。
- [筛选程序](../../geoext/samples/quality.py)要求样本满足所有指定条件。缺少对应指标的样本会被排除。雷达影像按有效覆盖率筛选，纯 RGB 图像可检查曝光和清晰度。
- `sample_water` 用 NDWI > 0 或 VV < −17 dB 提取水体。只对有有效标注的像元评分。预测和真值的并集为空时，单图 IoU 无定义，单独计数。

## 登记到 GeoNeMo Catalog

需要从基础平台浏览样本时，再执行这一步。Pi 的 `sample_*` 工具可以直接查询本地样本库。

```bash
python3 -B appctl.py publish floodplus
python3 -B appctl.py publish --check floodplus
```

省略集合键会处理全部活动版本。[`publish.py`](../../geoext/samples/publish.py) 使用 GeoNeMo Python 客户端分批登记，集合名为 `bench-<集合键>-<版本前12位>`。程序用幂等键处理重复请求，回读记录并检查预览。遇到同名冲突时会停止。

Catalog 保存完整版本号、样本摘要、传感器、划分和质量元数据。地理边界存在时转换成 WGS84，缺失时留空。PNG 写入基础平台的媒体目录，原始 NPZ、标签和检索矩阵留在扩展项目中。基础平台 HTTP MCP 允许查询的集合仍由原配置决定。
