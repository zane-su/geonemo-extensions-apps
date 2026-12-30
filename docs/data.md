# 影像、样本版本与质量

[项目首页](../README.md) · [模型接入](architecture.md) · [复现实验](experiments.md)

## 三类输入分开管理

| 输入 | 最小标识 | 落地方式 | 可调用工具 |
|---|---|---|---|
| 洛杉矶港与长滩附近的五期影像 | 产品名、日期、切片左上角行列、尺寸 | 第一仓保存 SAFE 和 Clay。本仓 `stage` 保存 910 张彩色预览、切片数组、元数据与摘要 | `earth_sites`、`similar_chips`、`scene_search`、`scene_view` 以及五个 `earth_*` 模型 |
| 整景或案例窗口 | Catalog 集合、记录与资产 ID | `maritime-amd` 使用第一仓的完整 S1/S2 产品。另一个集合 `amd-examples-v1` 只登记 3 个案例窗口 | 船舶专用目录和检测工具、`geonemo_example` |
| 基准与自定义样本 | `dataset + version + sample_id` | 本仓 `local/geo/lab/registry/` 保存版本、预览、标签、时序、质量和检索特征，按需单独登记到 Catalog | `sample_catalog`、`sample_search`、`sample_profile`、`sample_quality` 和样本推理工具 |

三个入口的 ID 不能互换。把基准数据登记到 Catalog 后，五景 Pack 的地理输入约定仍然有效。用 `sample_segment`、`sample_rank` 运行基准样本，不能直接把任意样本 ID 当成 `earth_sam` 的地理位置。

## 已验证的六个集合

| 集合键 | 样本 | 有效标注 | 划分与来源 | 合适的问题 |
|---|---:|---:|---|---|
| `eurosat` | 100 | 100 | EuroSAT100，60 训练、20 验证、20 测试 | 地物类别检索，比较 DINOv3 与 RemoteCLIP |
| `levir` | 12 | 12 | LEVIR-Ship，6 个源场景各取正、负样本 | 按源场景留一筛选小目标候选 |
| `flood` | 6 | 5 | Sen1Floods11 验证集先导子集 | 研究无效标注与困难影像 |
| `floodplus` | 83 | 81 | 同一验证列表，剔除先导 6 组 | 在同一选集上比较 NDWI、VV 与分割 |
| `pastis` | 160 | 160 | IGNF PASTIS-HD 中的 PASTIS-R 数据，40 地点 × 4 季度，96 训练、32 验证、32 测试 | 读完整光学和升降轨雷达序列，分析作物时序与采样间隔 |
| `cloudsen` | 185 | 185 | CloudSEN12+，37 地点 × 5 期，90 验证、95 测试 | 比较专家掩膜和云量估计，追查误判 |
| 合计 | **546** | **543** | 初期 118 组，加 83、160、185 组 | 单次入库计数，不代表完整公开基准规模 |

`size` 是可浏览样本数。时序库的全部观测另见 `timeseries.observations`，同址各季度或各期预览不能当作互相独立的地点。有效标注指存在可评价信息，不保证每幅有水面、目标或充足的晴空。来源、版本与条款见[外部组件](../THIRD_PARTY.md)。

## 导入、检查和切换版本

[`assets.py`](../geoext/assets.py) 使用[摘要锁](../geoext/lab/pins.json)核对来源清单，并逐文件复查。下载器固定上游仓库修订或指定的验证集文件。[`ingest.py`](../geoext/samples/ingest.py) 校验样本、保留原生数组、生成 PNG，按集合特性计算质量，使用 DINOv3 和 RemoteCLIP 编码，再以最终清单 SHA-256 创建版本目录。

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

版本发布在本机加锁，先完成暂存与校验，再切换活动清单。已发布的历史版本保留。切换后重放旧选集，必须显式指定旧版本，或者先恢复相应活动版本。版本不同会拒绝合并。

```bash
python3 -B appctl.py ingest eurosat
python3 -B appctl.py ingest --versions eurosat
python3 -B appctl.py ingest --check eurosat
python3 -B appctl.py ingest --activate "${EUROSAT_VERSION:?请填完整的64位版本摘要}" eurosat
```

## 接入自己的 RGB 数据

最小入口接受本机清单。执行下列命令会生成 8 张程序化条纹图、生成摘要、导入并校验，内容只用于验证接口。重复生成遇到已有同名目录会退出，避免覆盖。

```bash
python3 -B -m examples.demo_rgb
python3 -B appctl.py ingest toy-rgb
python3 -B appctl.py ingest --check toy-rgb
```

自定义集合以 `local/geo/lab/datasets/<key>/manifest.json` 为入口。键满足 `[a-z][a-z0-9-]{1,30}`，不能与内置集合重名。下面用占位摘要说明格式，可执行示例由 [demo_rgb.py](../examples/demo_rgb.py) 生成。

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

- 必须提供 `name`、`image`、`sha256`。文件留在本集合内，使用相对路径，禁止符号链接。图片必须为 RGB，总像素不超过 4,194,304。
- `split` 可取 `pool`、`train`、`val`、`test`、`paired`，默认 `pool`。名称、类别、地区和场景字段使用 1 至 96 个字母、数字、下划线、点、空格或连字符等受支持字符。
- `boxes_xyxy` 表示左上和右下的像素坐标。空数组表示标注过且无目标，省略表示没有这类标注。只有满足正负配对条件的集合才暴露小目标筛选能力。
- RGB 自定义入口不补造 CRS、SAR、云量与光谱波段。新多传感器数据需要增加读取适配器、网格检查、有效掩膜、标注解释和测试，参见 [multi.py](../geoext/samples/multi.py) 与 [ingest.py](../geoext/samples/ingest.py)。

## 质量条件怎样解释

1. [光学](../geoext/samples/quality_cpu.py)使用 OmniCloudMask 或该集合定义的预处理。云量按有效像元中的云计算，可见比例按全图去除无效、云和云影后的比例计算。云少不保证可见地表多。
2. [筛选](../geoext/samples/quality.py)对条件取交集。缺少指标的样本不能通过对应阈值。雷达按有效覆盖率筛选。纯 RGB 只能检查曝光、清晰度等代理指标。
3. `sample_search` 只查询。批量下游使用 `sample_quality` 生成选集，按 `examined → eligible → selected` 分别报告参评、达标和实际入选数量。质量任务排除测试划分。选集上限为 48。
4. `sample_water` 的光学基线为 NDWI 大于 0，雷达基线为 VV 小于 −17 dB。评估仅使用有效标注。预测和真值并集为空时单图 IoU 不定义。不要把未评估样本记为满分。低云、曝光正常、模型有输出均不能代替精度评估。

在当前 `floodplus` 版本上，83 张中 81 张有有效标注，以 `max_cloud=5`、`min_clear=90` 筛选后有 31 张候选。只取 3 张的实验结果见[验证记录](validation.md)。

## 登记到第一仓 Catalog

```bash
python3 -B appctl.py publish floodplus
python3 -B appctl.py publish --check floodplus
```

不指定集合键时处理全部活动版本。[`publish.py`](../geoext/samples/publish.py) 以 `bench-<集合键>-<版本前12位>` 建立集合，保存完整版本和样本摘要、传感器、划分、质量元数据。存在地理边界时变换为 WGS84，缺失时留空。PNG 放在第一仓受管媒体根目录。原始 NPZ、标签及检索矩阵仍由第二仓管理。

登记通过官方 Python 客户端分批执行，使用幂等键，回读记录并检查预览。发现同名冲突会停止。此命令只更新本机 GeoNeMo 数据目录，不连接代码托管平台，也不会扩大第一仓默认 HTTP MCP 的集合白名单。Pi 仍通过 `sample_*` 查询本地版本。
