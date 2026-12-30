# 安装与复现

[项目首页](../README.md) · [两个仓库的边界](architecture.md) · [数据接入](data.md) · [Pi 配置](agent.md)

## 1. 先完成基础平台

验证平台使用 Ubuntu 24.04 x86_64、系统 Python 3.12、Bash、Git、curl 和 systemd 用户会话。以普通用户运行。服务与 CPU 推理使用第一仓的解释器，本仓将新增依赖安装到自己的 `local/` 目录。两个仓库可以在同一台机器并存。

```text
work/
├── geonemo-amd-cpu/           第一仓
│   ├── geonemo/               NVIDIA 的固定源码
│   ├── geoctl.py
│   ├── maritimectl.py
│   └── local/geo/             CPU 环境、服务环境及基础数据
└── geonemo-extensions-apps/   本仓
    ├── appctl.py
    ├── geoext/
    └── local/                 安装时生成
```

第一仓的 `docs/setup.md` 给出系统要求、磁盘预算及可选组件。新机器先在第一仓运行以下步骤。已有完整部署只需核对 `status`、`verify` 和已有产品，无需重做初始化。

```bash
cd geonemo-amd-cpu
bash scripts/bootstrap.sh cpu
bash scripts/produce.sh --full
bash scripts/bootstrap.sh services
python3 -B geoctl.py init
python3 -B geoctl.py verify --full
cd ../geonemo-extensions-apps
```

`--full` 生成 5 景 × 182 个位置的切片、RGB 和 Clay 语料。只运行第一仓的 `--smoke` 不足以建立完整映射。第一仓的原版 Console 是可选项。本仓独立构建扩展版。

## 2. 连接与安装

以下命令均在本仓根目录运行。有多个工作区时，明确指定第一仓根目录。应用不会迁移现有数据库或自动更换已绑定的根路径。需要切换基础数据时另建本仓工作目录。

```bash
bash scripts/check.sh basic
python3 -B appctl.py connect ../geonemo-amd-cpu
python3 -B appctl.py doctor
python3 -B appctl.py links
bash scripts/bootstrap.sh agent models console
python3 -B appctl.py stage
```

| 安装组 | 用途 |
|---|---|
| `agent` | 单独的 MCP 1.x 客户端与桥接环境。保留第一仓服务使用的 MCP 2.x 环境 |
| `models` | 等于 `sam sam3 encoders quality scene`。安装分离的 Python 依赖目录，不下载模型权重 |
| `annual` | 另外安装 Zarr 读写依赖。年度窗口和离线像元复用实验需要 |
| `console` | 安装校验过的 Node，复制固定版上游 Console，叠加扩展页面，执行 Vitest、生产构建及第三方声明收集 |
| `pi` | 按锁文件安装 Pi CLI，生成两份独立的本地 Agent 配置。已有模型端点按 [Pi 文档](agent.md) 连接 |

可分组安装。只使用一个场景的 SAM 2.1 时参见[最小示例](../README.md#本地开始)。`stage` 校验五景与位置，复制切片数组、元数据与 RGB，生成光谱辅助信息。重跑时若已发布文件内容不同会中止。不要手动拼接不同批次的数据。

## 3. 准备模型与数据

先确认[第三方使用条件](../THIRD_PARTY.md)。命令按组取数。依赖和权重需要各自准备，不能从本仓 ZIP 还原。

```bash
python3 -B appctl.py fetch scene dinov3 sam olmo13 encoders quality
python3 -B appctl.py scene
python3 -B appctl.py gallery
python3 -B appctl.py basemap
python3 -B appctl.py fetch eurosat levir flood floodplus pastis cloudsen
python3 -B appctl.py ingest
python3 -B appctl.py check
```

- `scene` 编码 RemoteCLIP，`gallery` 建 DINOv3 图库，`basemap` 从第一仓 SAFE 生成 5 张底图并逐像素回查 910 张 RGB。图文检索还需要可用的本地视觉端点。
- `ingest` 在 CPU 上生成 PNG、NPZ、向量、质量与版本清单，所需时间随硬件变化。初次可只跑 `ingest eurosat`。全部集合需要两种检索权重和 OmniCloudMask。Sen1Floods11 扩充集需要先准备 `flood`。质控依赖与 DINOv3 共用的库由 `models` 准备。
- 验证机上 6 组原始样本约 2.0 GiB，激活版本约 1.1 GiB，`lab/weights` 约 5.3 GiB。还要预留 RemoteCLIP、依赖缓存、构建、模型临时内存、原平台数据和作业输出空间。这些数值不是最低配置。
- `publish` 是可选的跨仓写操作。先看[登记边界](data.md#登记到第一仓-catalog)。MCP 查询本地样本不要求写 Catalog。

### SAM 3

需要自行取得有权使用的 [Meta SAM 3 快照](https://huggingface.co/facebook/sam3/tree/3c879f39826c281e95690f02c7821c4de09afae7)。将环境变量 `SAM3_DIR` 设为该快照的本机目录。导入只复制 [pins.json](../geoext/lab/pins.json) 中列出的 9 个文件，核对每项大小及 SHA-256。没有授权或暂时不需要 SAM 3 时跳过这组，其他模型仍可单独使用。

```bash
python3 -B appctl.py fetch --sam3-dir "${SAM3_DIR:?请指定本地 SAM 3 快照}" sam3
python3 -B appctl.py fetch --check sam3
```

### 完整 Sentinel-2 产品与 Maritime

OlmoEarth 和 TESSERA 的五期推理会读取 10、20、60 米波段和 SCL。基础 Clay 输入中缺少所需的部分波段。当前代码复用第一仓 Maritime 准备的完整产品目录。仅做多光谱推理无需启用船舶服务。下面第一组在第一仓执行。

```bash
python3 -B maritimectl.py prepare
python3 -B maritimectl.py check
```

若还要跑船舶检测，第一仓的 `enable` 会切换本工作区的 API 配置并登记产品。请在平台无冲突作业时运行。新建检测会用到较大的 CPU 和内存资源。

```bash
python3 -B maritimectl.py enable
python3 -B maritimectl.py health
python3 -B maritimectl.py run s2-20261024
python3 -B maritimectl.py run s1-20261020
```

回到第二仓，按已完成的记录生成浏览图与报告。只完成一个产品时仅传对应的 ID。报告构建会在第二仓暂存所需的原分辨率波段。

```bash
python3 -B appctl.py maritime s2-20261024 s1-20261020
```

## 4. 启动、查看与停止

```bash
python3 -B appctl.py start api console
python3 -B appctl.py status
curl --fail --silent --show-error http://127.0.0.1:18103/v1/discovery
curl --fail --silent --show-error http://127.0.0.1:13102/tasks/feed
```

| 页面或服务 | 入口 |
|---|---|
| 任务、原图、模型层、关联任务 | [任务中心](http://127.0.0.1:13102/tasks) |
| 样本与时间序列 | [样本库](http://127.0.0.1:13102/tasks/samples) |
| 模型说明、参数与 Skill | [扩展能力](http://127.0.0.1:13102/skills-tools) · [扩展目录 JSON](http://127.0.0.1:18103/v1/earth-packs/catalog) |
| 启用 Pi 后 | [对话](http://127.0.0.1:17861/) · [图集](http://127.0.0.1:17861/scenes) · [船舶复核](http://127.0.0.1:17861/maritime/) · [分析报告](http://127.0.0.1:17861/examples) |

应用服务由当前目录对应的 systemd 用户单元启动。查看 `local/geo/logs/` 和单个任务目录中的 `worker.log`。无 systemd 时可分别在终端运行 `python3 -B appctl.py serve api`、`serve console`、`serve pi`，用对应终端管理前台进程。重建 Console 后需重启其单元。

```bash
python3 -B appctl.py stop
```

这只停止本仓管理的服务。存在排队或执行中作业时会拒绝停止扩展 API。第一仓的停服与配置还原请参照第一仓说明。

## 5. 三项案例和可选实验

```bash
python3 -B appctl.py examples --prepare --example match
python3 -B appctl.py examples --example all
bash scripts/check.sh cases
```

首次 `--prepare` 在本地生成或核对输入，准备官方锁定脚本依赖，并通过第一仓 Catalog 登记 3 个窗口。取数需要对应 Sentinel 来源及 NOAA 访问。数据源变动导致摘要不一致时停止。禁用视觉端点也可运行数值分析，使用 `--require-vision` 强制要求双图复核成功。具体输入和判读限制见[案例](../examples/README.md)。

```bash
bash scripts/bootstrap.sh annual
python3 -B appctl.py annual olmoearth tessera
python3 -B appctl.py lab --help
python3 -B appctl.py pixels
```

`annual` 读取公开年度产品指定小窗，默认年份为 2024 和 2025。`pixels` 需要先运行成功的 10 米特征任务，参见[离线实验](experiments.md)。

## 6. 离线、缓存与诊断

已有合法缓存时可按组复用。将 `GEO_CACHE` 设为旧部署的 `local/geo` 目录。此入口只接受匹配锁定清单的指定文件，不导入历史任务、聊天、密钥、代码环境或数据库。SAM 3 单独走授权导入。

```bash
CPU_OFFLINE=1 python3 -B appctl.py fetch --from-geo "${GEO_CACHE:?请指定缓存根目录}" \
  scene dinov3 sam olmo13 encoders quality eurosat levir flood floodplus pastis cloudsen
python3 -B appctl.py fetch --check scene dinov3 sam olmo13 encoders quality eurosat levir flood floodplus pastis cloudsen
```

`CPU_OFFLINE=1` 可限制本仓安装器与取数步骤使用已缓存资源。首次安装需要对应的 uv 缓存、Node 包、npm 缓存与上游源码。回环服务仍能通信。不要把此变量视为操作系统级网络隔离。

| 现象 | 核对方法 |
|---|---|
| 找不到平台或提交不匹配 | 运行 `doctor`，检查第一仓路径、固定上游版本及本地改动。不要通过重置工作区绕过检查 |
| 页面能打开，某模型不可用 | `/v1/discovery` 是轻量就绪检查。核对权重、图库、完整产品和任务的 `worker.log`。只运行 `bootstrap` 不会取得模型 |
| 样本页面为空 | 先在本仓完成 `ingest` 和 `check`。基础 Catalog 有数据不代表本仓已有版本化样本 |
| 没有对话或推理后端未就绪 | 检查 [Pi 配置](agent.md)、Pi 依赖、服务端口、密钥文件权限与模型别名 |
| 启动失败或 403 | 核对服务是否属于同一工作目录、端口是否冲突、是否使用本机地址。POST 要求项目 `default` 和受支持的客户端标记 |
| 在第一仓原网页看不到扩展任务 | 打开 `13102/tasks`。原版 Console 的构建产物保持独立 |
