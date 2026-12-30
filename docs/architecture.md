# 第一仓和第二仓之间的约定

[返回首页](../README.md) · [部署步骤](setup.md) · [数据与质量](data.md) · [Agent 接口](agent.md)

## 先分清三种来源

| 责任 | 可核对的实现 | 本项目怎样使用 |
|---|---|---|
| NVIDIA GeoNeMo | [固定源码](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81)、[架构](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/index.md)、[Maritime](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime) | 沿用 Part 注册约定、SDK、服务契约、Skill、MCP 和参考 Console。官方案例脚本和船舶报告渲染器从第一仓的上游检出读取 |
| 第一仓 `geonemo-amd-cpu` | 本次验证基线 `003e3707ebce7547dd80711d11aba3eb58dedb4d`。检查其 `geoctl.py`、`maritimectl.py`、`geo/` 和 `docs/architecture.md` | 提供五景生产与 Clay 检索、Milvus CPU、PostgreSQL 服务、Catalog、GKB、原生 MCP、可选 S1/S2 检测和依赖环境 |
| 第二仓 `geonemo-extensions-apps` | [连接与取数](../geoext/platform.py)、[服务](../geoext/service.py)、[数据](../geoext/samples/)、[Pi](../geoext/pilink/)、[视图](../geoext/console/) | 新增 5 个模型 Pack、单机执行队列、版本化样本与质控、图文检索、分析报告、Agent 接入与任务中心 |

早期本机部署把应用和 CPU 平台放在同一工作区。拆分后仍使用官方注册接口，扩展路由由独立进程承载。这样升级或停用扩展时，第一仓的 API 注册表、默认 HTTP MCP 范围和原版 Console 都保持原样。扩展 API 有自己的发现入口，第一仓的 `/v1/discovery` 不会自动列出这 5 个实验 Pack。

## 传入哪些内容

| 连接 | 方向 | 传递的内容 |
|---|---|---|
| `127.0.0.1:18102/v1` | 扩展 → 第一仓 REST | 官方 Catalog 与媒体读写、船舶运行状态和结果、按任务关联已有 GKB 记录 |
| `127.0.0.1:18202/mcp` | Pi 的 `core` 和本地工具 → 第一仓 | 范围限定的 8 个只读工具。五景 Clay 语料 `s2-sample-amd` 与合成目录 `preview-imagery` 分开 |
| `maritimectl.py mcp` | Pi 的船舶桥 → 第一仓 stdio | 仅 `maritime-amd` 集合的目录、检测、状态、结果、报告及受限取消。需要先启用 Maritime |
| `CORE/geonemo` | 第一仓 → 第二仓 | 固定版本的上游源码、已准备的 Skill、Console 原始文件和案例脚本 |
| `CORE/local/geo` | 第一仓 → 第二仓 | CPU 和服务解释器、uv、五景切片及预览、基础 SAFE、选配完整产品、平台检测回执 |
| `127.0.0.1:18103/v1` | 扩展 MCP 和扩展 Console → 第二仓 | 模型发现、样本访问、提交、状态、帧与文件。扩展应用不需要平台数据库密码 |
| `127.0.0.1:13102` 和 `127.0.0.1:17861` | 浏览器 → 扩展 Console 和 Pi Web | 任务与数据浏览、对话、图集和专题报告。第一仓原版 Console 仍可在 `13101` 独立运行 |

`CORE` 表示第一仓根目录。默认是第二仓同级的 `geonemo-amd-cpu`。路径配置只写在本仓忽略的 `local/platform.json`。当前适配需要同一台 Linux 主机上的两个独立目录，连接远端 REST 地址不足以替代本地依赖。代码核验 NVIDIA Git 提交及已跟踪文件差异，第一仓提交号是复现基线。

## 模型如何接入

每个 [`*_part.py`](../geoext/lab/) 实现 `register(registry)`。[`registration.py`](../geoext/earth/registration.py) 声明模块。[`service.py`](../geoext/service.py) 调用官方 `load_parts(..., strict=True)`，只挂载本仓提供的路由和能力。五个模型共用参数校验、任务目录、结果文件检查和一个公共路由。公共路由提供样本与任务接口，不计入模型数。独立管理命令通过 [`parts.yaml`](../geoext/lab/parts.yaml) 注册在官方 CLI 的 `lab` 命令组。

| Pack | 输入与推理实现 | 下游怎样使用 |
|---|---|---|
| [SAM 2.1](../geoext/lab/sam_part.py) | [Hiera Tiny](../geoext/lab/segment.py) 对 RGB 接收像素框、自动生成的岛屿框或上游掩膜包围框 | 逐期掩膜、面积和矢量轮廓。可将任务号用作特征区域 |
| [SAM 3](../geoext/lab/sam3_part.py) | [概念和框提示](../geoext/lab/sam3.py) 分走不同加载路径，保留空掩膜与实例分数 | 五景可限定日期。基准样本用 `sample_segment` 复核目标，禁用真值框作提示 |
| [DINOv3](../geoext/lab/dinov3_part.py) | [SAT-493M 图库](../geoext/lab/harbor.py) 保存 910 条 1024 维 RGB 向量和行序。查询时重编码参考图 | 同址跨期或跨位置检索。命中用 `ep_…:排名` 传给下游，显式指定日期 |
| [OlmoEarth](../geoext/lab/olmoearth_part.py) | [多光谱读取](../geoext/lab/chip.py) 和 [编码](../geoext/lab/encoders.py)。1.3 Base 支持逐期、五期联合，1.2 Nano 提供较粗网格对照 | 128 维特征、有效掩膜、相对查询区域的余弦热图。1.3 输出 10 米网格，Nano 采用 40 米网格 |
| [TESSERA](../geoext/lab/tessera_part.py) | 同址五期 Sentinel-2，固定版本的 v2 Nano 光学编码器 | 10 米网格上的 128 维五期联合特征。使用区域并集复核，不给出逐期变化量 |

RemoteCLIP 是[场景检索能力](../geoext/scene/)和样本排序器。先通过核心 MCP 的 `retrieval_list_corpora` 与分页 `retrieval_list_artifacts` 核实 910 个条目，以日期、行列、原产品、像素尺度和中心经纬度逐项对齐，再在第二仓对 512 维特征做 NumPy 精确余弦排序。图文规划与候选判读使用另行配置的视觉服务。拆仓版不向第一仓导入第二个向量语料。Clay 和 DINOv3 即使维度相等，也不能直接比较分数或拼成同一图库。

Maritime 仍由第一仓执行。第二仓的[桥接代码](../geoext/pilink/maritime.py)核实传感器、目录和来源摘要，调用官方工具，核对分页结果与 CPU Worker 输出，调用[官方渲染器](../geoext/maritime/render.py)生成报告，再按同一坐标范围导出[港区叠图与候选表](../geoext/maritime/export.py)。查到一张切片时，可以据日期和产品回到整景，船舶计数来自整景结果及空间过滤。

## 如何从问题追到图像

```mermaid
sequenceDiagram
  participant U as 使用者
  participant P as Pi Agent
  participant M as 扩展 MCP
  participant E as 扩展 API
  participant W as CPU Worker
  participant C as 任务中心
  U->>P: 比较同一批低云样本上的水体结果
  P->>M: 查集合、版本和可用方法
  M->>E: 读取样本目录
  E-->>P: 返回传感器、质量字段、划分
  P->>M: 按条件筛选
  M->>E: 提交 sample_quality
  E->>W: 固定数据版本和入选样本
  W-->>P: 返回筛选任务号与选集
  loop 针对选定的每种方法
    P->>M: target 引用同一筛选任务号
    M->>E: 提交 sample_water
    E->>W: 校验父任务、数据版本与输入
    W-->>P: 返回子任务、统计和预览
  end
  C->>E: 查询任务、来源、父关系和文件
  C-->>U: 展示原图、质量、掩膜和可评估指标
```

图中是一条可以复核的调用实例。工具层每次只执行一个操作。模型可以只检索、改变参数、选别的模型或结束。只读限制、任务依赖与输入范围通过代码检查，不能仅靠系统提示词。指定案例的内部算法以及验收脚本有确定步骤。

## 任务中心如何聚合

- [扩展服务](../geoext/earth/api.py) 在本仓 `local/geo/lab/runs/ep_…/` 写入 `task.json`、输入参数、`result.json`、结果帧与数据。单机队列最多同时接纳 10 项，由一个执行线程依次启动隔离 CPU 进程。单项超时 1200 秒。进程中断后查阅未完任务会标记失败。
- [扩展 Console](../geoext/console_build.py) 在临时副本中叠加页面，使用官方锁文件构建。[`/tasks/feed`](../geoext/console/tasks/feed/route.ts) 汇总扩展任务、[船舶任务](../geoext/console/tasks/ships.ts)及[案例回执](../geoext/console/tasks/cases.ts)。`skipped` 表示读取异常，`gkbComplete` 提示 GKB 关联是否完整。
- `ep_…` 是扩展任务号，`eg_…` 是调用批次，Maritime 沿用 UUID，案例按时间批次与分析类型定位。`batch` 表示相关调用，`parents` 才表示输入依赖。`/tasks?run=<ID>` 可直达单项，`/tasks/samples` 提供样本预览和时序浏览。
- [GKB 关联](../geoext/console/tasks/services.ts)按已有记录中精确匹配的任务号建立。临时视图、报告和 MCP 返回都不会自动写入 GKB。图文检索在 Pi 对话与图集呈现，独立 `lab`、年度产品和离线缓存实验不会自动进入任务列表。

## 写入边界

| 操作 | 持久写入 |
|---|---|
| `connect`、`bootstrap.sh`、`stage`、`fetch`、`ingest`、`gallery`、`scene` | 第二仓 `local/`，从第一仓读取运行环境与需要的数据。已发布切片不同会中止 |
| `appctl.py publish` | 第一仓 `local/geo/data/media/bench-…` 内的 PNG，与官方 Catalog 中的元数据。第二仓保留原始数组及登记回执 |
| `appctl.py examples --prepare` | 第二仓保存窗口与潮位数据，第一仓媒体根增加示例影像，Catalog 新增 `amd-examples-v1`。只读查询通过临时、仅限这个集合的 stdio MCP |
| 请求实际检测 | 第一仓的 Maritime 控制器、CPU 作业、检测结果与运行状态。Pi 侧只保存关联信息，图件及导出在第二仓 |
| 运行实验 Pack 或基准任务 | 第二仓的任务、图层、选集和结果。Pi Web 对话、配置与工作目录也在第二仓 `local/` |
| `pixels`、`coverage`、`maritime` | 第二仓的离线结果与报告。像元缓存使用独立 SQLite 和 Zarr，不修改平台数据库结构 |

第一仓的系统服务、默认权限、上游源码以及模型服务的启停都由各自的管理入口负责。扩展仓的 `stop` 仅停止本目录创建的扩展服务。
