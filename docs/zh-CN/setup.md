# 安装与复现

[English](../setup.md) | **简体中文**

[项目首页](../../README.zh-CN.md) · [架构与接口](architecture.md) · [数据接入](data.md) · [Pi 配置](agent.md) · [测试结果](validation.md)

## 配套版本

| 基础平台 | 扩展与任务中心 | NVIDIA GeoNeMo |
|---|---|---|
| [`geonemo-amd-cpu v0.1.0`](https://github.com/zane-su/geonemo-amd-cpu/tree/v0.1.0) | [`geonemo-extensions-apps v0.1.0`](https://github.com/zane-su/geonemo-extensions-apps/tree/v0.1.0) | [`d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81) |

在同一个空目录下取得两个项目，再按下文顺序安装。已有基础平台时只需克隆扩展仓。

```bash
git clone --branch v0.1.0 https://github.com/zane-su/geonemo-amd-cpu.git
git clone --branch v0.1.0 https://github.com/zane-su/geonemo-extensions-apps.git
```

## 1. 先完成基础平台

以下步骤在 Ubuntu 24.04 x86_64 上验证，使用系统 Python 3.12、Bash、Git、curl 和 systemd 用户会话。请用普通用户操作。两个项目放在同一台机器上，扩展服务复用基础平台的 Python 环境，把新增依赖安装到自己的 `local/` 目录。

```text
work/
├── geonemo-amd-cpu/           基础平台
│   ├── geonemo/               NVIDIA 的固定源码
│   ├── geoctl.py
│   ├── maritimectl.py
│   └── local/geo/             CPU 环境、服务环境及基础数据
└── geonemo-extensions-apps/   扩展项目
    ├── appctl.py
    ├── geoext/
    └── local/                 安装时生成
```

先看[基础平台安装指南](https://github.com/zane-su/geonemo-amd-cpu/blob/main/docs/zh-CN/setup.md)中的系统要求和磁盘用量。已有完整部署时，用 `geoctl.py status` 和 `geoctl.py verify --full` 检查现有服务，然后跳到第 2 步。首次安装时，在上图的 `work/` 目录运行以下命令。

```bash
cd geonemo-amd-cpu
bash scripts/bootstrap.sh cpu
bash scripts/produce.sh --full
bash scripts/bootstrap.sh services
python3 -B geoctl.py init
python3 -B geoctl.py verify --full
cd ../geonemo-extensions-apps
```

扩展服务需要 `--full` 生成的 910 张切片、RGB 预览和 Clay 向量。`--smoke` 只编码其中 16 张。扩展版 Console 独立构建，原版 Console 可选。

## 2. 连接与安装

从这一步开始，除特别说明外都在 `geonemo-extensions-apps/` 运行命令。`connect` 把基础平台路径写入 `local/platform.json`。每个扩展工作目录绑定一套基础数据。要连接另一套数据，请另建工作目录。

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
| `agent` | 单独的 MCP 1.x 客户端与桥接环境。基础服务继续使用 MCP 2.x |
| `models` | 安装 `sam sam3 encoders quality scene` 的 Python 依赖。下一步用 `fetch` 准备权重 |
| `annual` | 另外安装 Zarr 读写依赖。年度窗口和离线像元复用实验需要 |
| `console` | 安装校验过的 Node，复制固定版上游 Console，叠加扩展页面，执行 Vitest、生产构建及第三方声明收集 |
| `pi` | 按锁文件安装 Pi CLI，生成两份独立的本地 Agent 配置。已有模型端点按 [Pi 文档](agent.md) 连接 |

只跑 SAM 2.1 时，可以按[首页示例](../../README.zh-CN.md#快速开始)安装少量依赖。`stage` 核对五景数据和切片位置，复制数组、元数据与 RGB，生成光谱辅助信息。再次运行时若发现已有文件内容与来源不同，会停止导入。

## 3. 准备模型与数据

查看[各模型和数据集的使用条件](THIRD_PARTY.md)后，按需选择下载组。下面的命令准备五景检索、分割、多光谱编码和六组基准样本。SAM 3 的权重需要单独导入。

```bash
python3 -B appctl.py fetch scene dinov3 sam olmo13 encoders quality
python3 -B appctl.py scene
python3 -B appctl.py gallery
python3 -B appctl.py basemap
python3 -B appctl.py fetch eurosat levir flood floodplus pastis cloudsen
python3 -B appctl.py ingest
python3 -B appctl.py check
```

- `scene` 和 `gallery` 分别构建 RemoteCLIP 和 DINOv3 图库。`basemap` 从基础平台的 SAFE 生成 5 张底图，逐像素比对 910 张 RGB 预览。需要模型复核图文检索结果时，先[配置视觉端点](agent.md)。
- `ingest` 用 CPU 生成 PNG、NPZ、检索向量、质量指标与版本清单。可以先试 `ingest eurosat`。导入全部集合需要两种检索权重和 OmniCloudMask。准备 Sen1Floods11 扩充集前，先下载 `flood`。
- 验证机上 6 组原始样本约 2.0 GiB，激活版本约 1.1 GiB，`lab/weights` 约 5.3 GiB。另需为 RemoteCLIP、依赖缓存、构建文件、基础平台数据和任务输出预留空间。
- 要让基础平台浏览这些样本，可以用 `publish` [登记到 GeoNeMo Catalog](data.md#登记到-geonemo-catalog)。只用 MCP 查询样本时可跳过。

### SAM 3

如需按英文概念分割，请先取得授权并下载 [Meta SAM 3 快照](https://huggingface.co/facebook/sam3/tree/3c879f39826c281e95690f02c7821c4de09afae7)。将环境变量 `SAM3_DIR` 设为该快照的本机目录。导入只复制 [pins.json](../../geoext/lab/pins.json) 中列出的 9 个文件，核对每项大小及 SHA-256。使用其他模型时可跳过这一步。

```bash
python3 -B appctl.py fetch --sam3-dir "${SAM3_DIR:?请指定本地 SAM 3 快照}" sam3
python3 -B appctl.py fetch --check sam3
```

### 完整 Sentinel-2 产品与 Maritime

OlmoEarth 和 TESSERA 的五期推理会读取 10、20、60 米波段和 SCL。Clay 示例只下载了部分波段。请到 `geonemo-amd-cpu/` 运行下面两条命令，使用 Maritime 下载器补齐产品。只做多光谱推理时，执行到 `check` 就可以返回扩展项目。

```bash
python3 -B maritimectl.py prepare
python3 -B maritimectl.py check
```

如果要检测船舶，继续在 `geonemo-amd-cpu/` 运行以下命令。`enable` 会切换 API 配置并登记产品。整景检测占用较多 CPU 和内存，建议等其他计算任务完成后再运行。

```bash
python3 -B maritimectl.py enable
python3 -B maritimectl.py health
python3 -B maritimectl.py run s2-20261024
python3 -B maritimectl.py run s1-20261020
```

回到 `geonemo-extensions-apps/`，传入已完成检测的产品 ID，生成浏览图和报告。只完成一景时传一个 ID 即可。构建期间，程序会在扩展目录暂存所需的原分辨率波段。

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

`acceptance` 联测会从任务中心读取原图和结果图，运行时请同时保持 API 和扩展 Console 在线。

`start` 通过当前目录对应的 systemd 用户单元启动服务。排查错误时，查看 `local/geo/logs/` 和任务目录里的 `worker.log`。无 systemd 时可分别在终端运行 `python3 -B appctl.py serve api`、`serve console`、`serve pi`，用对应终端管理前台进程。重建 Console 后需重启其单元。

```bash
python3 -B appctl.py stop
```

`stop` 只管理当前扩展目录的服务。若有任务排队或执行中，扩展 API 会拒绝停止。基础平台的停服和配置还原见[操作步骤](https://github.com/zane-su/geonemo-amd-cpu/blob/main/docs/zh-CN/setup.md#导出结果与停机)。

## 5. 三项案例和可选实验

```bash
python3 -B appctl.py examples --prepare --example match
python3 -B appctl.py examples --example all
bash scripts/check.sh cases
```

首次运行 `--prepare` 时需要访问 Sentinel 数据源和 NOAA。程序会校验输入摘要，准备上游脚本的依赖，并在基础平台的 Catalog 登记三个窗口。摘要不符时会停止。默认验收在 CPU 上复算三个案例，无需视觉服务。归档里有视觉结果时，也会校验它与输入影像的对应关系。各项指标见[案例说明](../../examples/README.zh-CN.md#7-复核变化检测光学与-sar-匹配潮位异常)。

如需强制复核变化检测的两幅输入图，先[配置视觉端点](agent.md)，再运行下面两行。第一行要求本次模型调用成功，第二行只检查保存的结果，缺少视觉证据时会报错。

```bash
python3 -B appctl.py examples --example all --require-vision
bash scripts/check.sh cases --require-vision
```

```bash
bash scripts/bootstrap.sh annual
python3 -B appctl.py annual olmoearth tessera
python3 -B appctl.py lab --help
python3 -B appctl.py pixels
```

`annual` 读取公开年度产品指定小窗，默认年份为 2024 和 2025。`pixels` 需要先运行成功的 10 米特征任务，参见[离线实验](experiments.md)。

## 6. 离线、缓存与诊断

将 `GEO_CACHE` 设为已有部署的 `local/geo` 目录，可按组复用与清单匹配的模型和样本。SAM 3 使用上面的单独导入命令。历史任务、数据库、聊天和密钥仍留在原目录。

```bash
CPU_OFFLINE=1 python3 -B appctl.py fetch --from-geo "${GEO_CACHE:?请指定缓存根目录}" \
  scene dinov3 sam olmo13 encoders quality eurosat levir flood floodplus pastis cloudsen
python3 -B appctl.py fetch --check scene dinov3 sam olmo13 encoders quality eurosat levir flood floodplus pastis cloudsen
```

`CPU_OFFLINE=1` 让安装器和下载器使用缓存。离线安装前还需准备 uv 缓存、Node 包、npm 缓存和上游源码。该设置不改变操作系统的网络权限。

| 现象 | 核对方法 |
|---|---|
| 找不到平台或提交不匹配 | 运行 `doctor`，核对基础平台路径和上游提交。用 `git status` 查看上游源码的本地改动 |
| 页面能打开，某模型不可用 | `/v1/discovery` 是轻量就绪检查。核对权重、图库、完整产品和任务的 `worker.log`。只运行 `bootstrap` 不会取得模型 |
| 样本页面为空 | 在扩展目录执行 `ingest` 和 `check`，确认样本库有活动版本 |
| 没有对话或推理后端未就绪 | 检查 [Pi 配置](agent.md)、Pi 依赖、服务端口、密钥文件权限与模型别名 |
| 启动失败或 403 | 核对服务是否属于同一工作目录、端口是否冲突、是否使用本机地址。POST 要求项目 `default` 和受支持的客户端标记 |
| 原版 Console 看不到扩展任务 | 打开[扩展版任务中心](http://127.0.0.1:13102/tasks)。原版 Console 使用端口 13101 |
