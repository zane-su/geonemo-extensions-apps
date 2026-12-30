# GeoNeMo Extensions & Apps

**让本地 Pi Agent 根据任务选择影像和模型，保留中间结果，在 GeoNeMo 任务中心复核。** 这里汇集了 5 个实验 Pack、带版本与质量记录的样本库、Pi 接入、扩展版 Console 和下游遥感案例。

[架构与源码对照](docs/architecture.md) · [安装与复现](docs/setup.md) · [数据接入](docs/data.md) · [Pi 与 MCP](docs/agent.md) · [应用与提示词](examples/README.md) · [实测记录](docs/validation.md) · [English](README.en.md)

独立社区项目，基于 [NVIDIA GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/)。本仓与 `geonemo-amd-cpu` 分别维护。完整运行需要同机第一仓的运行环境、校验过的 GeoNeMo 源码和本地数据。源码检查仅依赖 Python、Git 与 Bash。

## 两个仓库怎样配合

```mermaid
flowchart TB
  subgraph B["第二仓 · 能力扩展与下游应用"]
    P["Pi Web 或 CLI"] --> A["Pi Agent · 受限工具与 Skill"]
    A --> M["扩展 stdio MCP"]
    M --> E["扩展 API · 18103"]
    E --> W["五个实验 Pack 与样本计算"]
    D["版本化样本库"] --> W
    W --> R["任务记录、父任务、影像与特征"]
    M --> V["场景检索、三项案例与船舶报告"]
    C["扩展 Console · 13102"] --> E
    C --> R
    C --> V
  end
  subgraph A1["第一仓 · geonemo-amd-cpu"]
    H["官方只读 HTTP MCP · 18202"]
    S["GeoNeMo REST · 18102"]
    T["Maritime 专用 stdio MCP"]
    F["五景切片、SAFE、CPU 环境"]
    H --> S
    T --> S
    S --> K["Catalog、Clay 检索、GKB、船舶任务"]
  end
  A --> H
  M --> T
  V --> H
  V --> S
  C --> S
  D -. "显式登记预览" .-> S
  F --> W
```

| 环节 | 第一仓提供 | 第二仓实现 |
|---|---|---|
| 数据 | 五景 Sentinel-2、910 个切片和 Clay 检索条目，选配整景产品 | 基准样本版本、质控、时序、选集与可选 Catalog 登记 |
| 模型 | CPU 运行环境、GeoNeMo 注册接口、Maritime 检测器 | 五个实验 Pack、RemoteCLIP 图文排序、像元特征缓存实验 |
| Agent | 原生只读 HTTP MCP、上游 Skill、限定范围的 Maritime stdio | Pi 工具发现、参数检查、任务引用、独立网页与可选 Qwen 后端 |
| 展示 | 原版 Console 源码、REST、GKB | 单独构建扩展版 Console，汇总推理、样本、案例和船舶任务 |

基础平台可单独运行。第二仓不替换第一仓的运行配置，不复制其 PostgreSQL 或 Milvus 数据目录。第二仓的 `publish` 和 `examples --prepare` 会显式向第一仓登记媒体与元数据，详见[写入边界](docs/architecture.md#写入边界)。

## 按任务选择能力

| 想回答的问题 | 能力与工具 | 输出与限制 |
|---|---|---|
| 哪些切片和参考位置相似 | DINOv3 SAT-493M · `earth_dinov3` | 排名、日期和位置引用。相似度不能证明目标身份 |
| 同一处岛屿五期的轮廓如何 | SAM 2.1 Hiera Tiny · `earth_sam` | 框或上游掩膜引导的逐期分割 |
| 能否直接按概念分割 | SAM 3 · `earth_sam3` | 英文概念或框提示。需自行取得有权使用的模型文件 |
| 如何比较区域内外的多光谱特征 | OlmoEarth 1.3 Base · `earth_olmoearth` | 逐期或联合特征、有效区和相似度图。可选 1.2 Nano |
| 五期合起来哪些区域更相似 | TESSERA v2 Nano · `earth_tessera` | 联合特征与热图，不能还原为五张逐期变化图 |
| 找港口、小岛或船舶候选 | RemoteCLIP、可选视觉复核、第一仓 Maritime | 切片检索与整景检测有独立来源和计数口径 |
| 选低云影像做水体、小目标、地物检索或时序分析 | `sample_*` 数据工具 | 6 个集合共 546 个样本，可追溯到版本、选集与原始标注 |

## 本地开始

从本仓根目录执行。第一组不下载依赖，也不需要启动第一仓。

```bash
bash scripts/check.sh basic
bash scripts/check.sh source
python3 -B appctl.py links
```

完整部署时，先按第一仓的说明完成五景生产和服务初始化。两个仓库默认同级，也可以通过 `connect` 指定路径。下面的最小示例使用 SAM 2.1。模型与依赖均单独取得，请先看[外部组件说明](THIRD_PARTY.md)。

```bash
python3 -B appctl.py connect ../geonemo-amd-cpu
python3 -B appctl.py doctor
bash scripts/bootstrap.sh agent sam console
python3 -B appctl.py stage
python3 -B appctl.py fetch sam
python3 -B appctl.py start api console
python3 -B appctl.py status
```

提交一个明确指定的烟雾测试，然后在[任务中心](http://127.0.0.1:13102/tasks)按返回的 `id` 查找原图、掩膜和参数。这个命令实际创建一个 CPU 作业。

```bash
curl --fail --silent --show-error \
  -H 'Content-Type: application/json' -H 'X-Earth-Client: api' \
  -d '{"target":"r6528_c9344","prompt":"island_box","dates":["2026-10-04"]}' \
  http://127.0.0.1:18103/v1/earth-packs/sam/runs
```

[完整安装](docs/setup.md)说明如何增加数据、其余 Pack、图文检索与整景报告。Pi 和大模型可单独启用。接入后可直接向 [Pi Web](http://127.0.0.1:17861/) 提出目标，例如下方问题。

> 在有标注的 Sen1Floods11 扩充集中，挑出 3 张云量不超过 5%、可见地表至少 90% 的样本。比较光学与雷达水体提取，要求两种方法使用同一组选集。列出任务号、可评估样本数和误差最大的样本。证据不足时说明原因。

Pi 按工具返回结果继续规划。仓库中的固定调用序列仅用于可重复的验收和明确指定的案例。任务中心保留真实输入和父任务，便于核对 Agent 的解释。

## 验证范围

在 Ubuntu 24.04、Ryzen AI Max+ 395、128 GB 统一内存的单机上，用两个隔离的工作目录完成了五个 Pack、六组数据重建、任务中心、Pi 和下游案例的联测。地理模型在 CPU 上执行，本地语言及视觉模型通过独立回环服务使用 Radeon 8060S。六组样本的重建版本与原有库逐一匹配。模型效果、失败案例与复现限制见[验收记录](docs/validation.md)和[机器可读摘要](validation/ryzen-ai-max-395.json)。

## 项目范围

- [`geoext/`](geoext/) 包含数据层、模型注册、MCP、专题案例与 Console 组件。
- [`piweb/`](piweb/) 和 [`qwenpi.py`](qwenpi.py) 提供 Pi 的交互与本地模型连接。[双后端测试](amdflow/)只针对已配置的服务。
- [`tests/`](tests/) 覆盖逻辑、MCP、端到端任务、Pi 和浏览器验收。源代码包不含环境、模型、数据、数据库、部署密钥或聊天记录。

原创部分使用 [MIT](LICENSE)。第三方组件、模型及数据各自适用原条款。请阅读 [NOTICE](NOTICE)、[来源说明](THIRD_PARTY.md)、[安全边界](SECURITY.md) 和 [贡献指南](CONTRIBUTING.md)。
