# 扩展服务如何连接 GeoNeMo

[English](../architecture.md) | **简体中文**

[返回首页](../../README.zh-CN.md) · [部署步骤](setup.md) · [数据与质量](data.md) · [Agent 接口](agent.md)

[GeoNeMo AMD CPU](https://github.com/zane-su/geonemo-amd-cpu/blob/main/README.zh-CN.md) 管理影像目录、Clay 检索、地理知识库（GKB）和 Maritime 检测。扩展项目运行独立的 API 和 Console，负责样本版本、五个模型、Pi 接入和任务展示。

两个项目安装在同一台机器上。API 传递查询与任务状态，本地文件提供模型运行环境和原始像元。因而只连接一个远程 REST 地址，无法运行这里的多光谱推理。

```mermaid
flowchart TB
  subgraph Ext["GeoNeMo Extensions & Apps"]
    Pi["Pi Web 或 CLI"] --> Agent["Pi Agent 和 Skill"]
    Agent --> Tools["扩展 MCP · stdio"]
    Tools --> API["扩展 API · 18103"]
    API --> Jobs["模型与样本任务"]
    Samples["样本库与质控"] --> Jobs
    Jobs --> Files["任务记录、影像与特征"]
    Tools --> Reports["图文检索、专题分析与船舶报告"]
    UI["扩展 Console · 13102"] --> API
    UI --> Files
    UI --> Reports
  end
  subgraph Core["GeoNeMo AMD CPU"]
    Reads["只读 MCP · 18202"] --> REST["Toolkit REST · 18102"]
    Maritime["Maritime MCP · stdio"] --> REST
    REST --> Services["Catalog、Clay 检索、GKB 与检测器"]
    Local["切片、SAFE 与 Python 环境"]
  end
  Agent --> Reads
  Tools --> Maritime
  Reports --> Reads
  Reports --> REST
  UI --> REST
  Samples -. "按需登记预览" .-> REST
  Local --> Jobs
```

## 代码来自哪里

| 来源 | 负责内容 |
|---|---|
| [NVIDIA GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81) | 按上游[架构](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/index.md)复用 Part 注册机制、SDK、Skill、MCP、参考 Console、示例脚本和 [Maritime](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime) 报告渲染器 |
| [基础平台 `003e370`](https://github.com/zane-su/geonemo-amd-cpu/tree/003e3707ebce7547dd80711d11aba3eb58dedb4d) | 测试时使用的 CPU 平台版本。提供五景切片、Clay 向量、Milvus、PostgreSQL、Catalog、GKB 和可选的 S1/S2 整景检测 |
| 扩展项目 | [连接与取数](../../geoext/platform.py)、[推理队列](../../geoext/service.py)、[样本和质控](../../geoext/samples)、[Pi 适配器](../../geoext/pilink)、[任务页面](../../geoext/console)，以及下表中的模型 |

`CORE` 表示基础平台根目录，默认是 `../geonemo-amd-cpu`。`appctl.py connect` 将路径保存到 `local/platform.json`。加载时会检查上游 NVIDIA 提交和已跟踪文件的改动。查看五个模型的注册情况，请访问扩展 API 的 `/v1/discovery`。

| 接口或目录 | 谁使用 | 传递什么 |
|---|---|---|
| `127.0.0.1:18102/v1` | 扩展服务、任务中心 | 目录与媒体、检测状态和结果、已有 GKB 记录 |
| `127.0.0.1:18202/mcp` | Pi 的 `core` 连接与本地工具 | 八个只读工具。五景语料为 `s2-sample-amd`，开发样例目录为 `preview-imagery` |
| `maritimectl.py mcp` | Pi 的船舶工具 | 针对 `maritime-amd` 集合的产品、检测、状态、结果、报告和受限取消操作 |
| `CORE/geonemo` | 扩展安装器和案例程序 | 已检出的上游源码、Skill、Console 及案例脚本 |
| `CORE/local/geo` | 模型与报告程序 | CPU 与服务解释器、uv、切片、预览、完整产品和检测记录 |
| `127.0.0.1:18103/v1` | 扩展 MCP、扩展 Console | 发现模型、检索样本、提交任务、读取状态与文件 |
| `127.0.0.1:13102` 和 `127.0.0.1:17861` | 本机浏览器 | 扩展 Console 和 Pi Web。基础平台的原版 Console 使用 `13101` |

## 模型如何接入

每个 [`*_part.py`](../../geoext/lab) 实现一次 `register(registry)`。[`registration.py`](../../geoext/earth/registration.py) 列出模型模块，[`service.py`](../../geoext/service.py) 用上游 `load_parts(..., strict=True)` 加载它们。五个模型共用参数校验、作业目录和文件检查，样本及任务查询走公共路由。独立 CLI 通过 [`parts.yaml`](../../geoext/lab/parts.yaml) 把模型命令注册到 `lab` 组。

| Pack | 输入与计算 | 如何复用结果 |
|---|---|---|
| [SAM 2.1](../../geoext/lab/sam_part.py) | [Hiera Tiny](../../geoext/lab/segment.py) 读取 RGB 和像素框。框可由光谱规则生成，也可取自上一步的掩膜 | 按日期输出掩膜、面积和矢量轮廓。用任务号指定下一步提取特征的区域 |
| [SAM 3](../../geoext/lab/sam3_part.py) | 按[概念和框提示](../../geoext/lab/sam3.py)选择推理方式，可限定日期。保留空掩膜和实例分数 | 基准样本通过 `sample_segment` 调用，标注框只用于评估 |
| [DINOv3](../../geoext/lab/dinov3_part.py) | [SAT-493M 图库](../../geoext/lab/harbor.py) 保存 910 条 1,024 维向量及对应切片。查询时重新编码参考图 | 同址跨期或跨地点排序，用 `ep_…:排名` 引用命中位置，另传观测日期 |
| [OlmoEarth](../../geoext/lab/olmoearth_part.py) | [多光谱读取](../../geoext/lab/chip.py)和[编码](../../geoext/lab/encoders.py)。1.3 Base 按 10 米网格逐期或联合编码，1.2 Nano 使用 40 米网格 | 输出 128 维特征、有效掩膜和相对查询区域的余弦相似度图 |
| [TESSERA](../../geoext/lab/tessera_part.py) | v2 Nano 融合同址五期 Sentinel-2 光学数据 | 在 10 米网格上输出一组 128 维联合特征，用区域并集查询。保留逐期信息的任务可选 OlmoEarth |

**按描述找图**　[RemoteCLIP](../../geoext/scene) 通过 `retrieval_list_corpora` 和 `retrieval_list_artifacts` 核对 910 张切片的日期、行列、原产品、像元尺度和中心位置。在本机用 NumPy 对 512 维向量做精确余弦排序，再由视觉服务复核候选。Clay、DINOv3 和 RemoteCLIP 分别建库。跨模型比较时使用排名或检索指标。

**从切片查看整景船舶**　用日期和产品名找到原景。[Maritime 适配器](../../geoext/pilink/maritime.py)核对传感器与来源，通过基础平台发起检测或读取现有结果，核对分页与 CPU 作业输出。[官方渲染器](../../geoext/maritime/render.py)生成报告，扩展程序按统一的港区范围导出[港区叠图与候选表](../../geoext/maritime/export.py)。港区计数取自整景候选的坐标。

## 两种水体方法如何共用选集

用户想比较光学和雷达水体掩膜时，Pi 可以先保存一个有版本的低云选集，再将同一任务号交给两种方法。选择哪种模型、是否继续计算，由 Pi 根据问题和每次调用结果决定。

```mermaid
sequenceDiagram
  participant P as Pi
  participant M as 扩展 MCP
  participant E as 扩展 API
  participant W as CPU 执行进程
  participant C as 任务中心
  P->>M: 查询集合、质量字段和可用方法
  M->>E: sample_catalog
  E-->>M: 传感器、版本和数据划分
  M-->>P: 可用筛选条件
  P->>M: sample_quality
  M->>E: 提交筛选条件
  E->>W: 固定版本后选图
  W-->>E: 入选样本与质量图
  E-->>M: 筛选任务号
  M-->>P: 可复用的选集
  loop NDWI 与 VV 分别计算
    P->>M: sample_water 引用同一任务号
    M->>E: 核对父任务、版本和输入
    E->>W: 执行水体提取
    W-->>E: 保存掩膜与统计
    E-->>M: 子任务与评估结果
    M-->>P: 工具结果
  end
  C->>E: 读取任务和关联文件
  E-->>C: 原图、质量图、掩膜和指标
```

## 任务中心如何聚合

[扩展服务](../../geoext/earth/api.py) 在 `local/geo/lab/runs/ep_…/` 保存 `task.json`、`result.json` 和结果文件。单机队列最多接纳 10 项，依次启动 CPU 子进程。每项超时为 1,200 秒。如果执行进程中断，下一次查看未完成任务时会显示失败状态。

[扩展 Console](../../geoext/console_build.py) 从上游副本构建。[`/tasks/feed`](../../geoext/console/tasks/feed/route.ts) 汇总扩展任务、[船舶任务](../../geoext/console/tasks/ships.ts)和[专题分析](../../geoext/console/tasks/cases.ts)。`skipped` 提示有记录读取失败，`gkbComplete` 标记[GKB 关联](../../geoext/console/tasks/services.ts)是否完整。只有任务号准确匹配的已有记录才会显示在 GKB 关联中。

| 标识 | 说明 |
|---|---|
| `ep_…` | 扩展任务号。`/tasks?run=<ID>` 可直达详情 |
| `eg_…` 或 `batch` | 同一批调用。判断数据依赖要看 `parents` |
| UUID | Maritime 的检测任务号 |
| 时间批次与分析类型 | 变化、匹配和潮位分析的报告索引 |

样本预览和时序位于 `/tasks/samples`，图文检索结果显示在 Pi 对话与图集。独立 `lab` 命令、年度产品和像元缓存保存为本地实验文件。

## 数据写入位置

| 操作 | 写入内容 |
|---|---|
| `connect`、`bootstrap.sh`、`stage`、`fetch`、`ingest`、`gallery`、`scene` | 扩展目录的 `local/`。如果已有切片与基础平台的内容不同，`stage` 会停止 |
| `appctl.py publish` | 基础平台的 `local/geo/data/media/bench-…` 保存 PNG，Catalog 保存元数据。原始数组和登记回执留在扩展目录 |
| `appctl.py examples --prepare` | 案例窗口和潮位数据写入扩展目录，基础平台媒体目录增加示例图像，Catalog 增加 `amd-examples-v1` |
| Maritime 检测 | 基础平台保存检测作业、状态与候选。扩展目录保存关联信息和图件 |
| 模型、样本和 Pi | 扩展目录保存输入、图层、选集、结果、会话和配置 |
| `pixels`、`coverage`、`maritime` | 实验摘要与报告写入扩展目录。像元缓存使用 SQLite 和 Zarr |

`appctl.py stop` 只停止本目录启动的扩展服务。基础平台和语言模型各自管理启停。
