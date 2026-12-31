# Pi 如何选择和调用工具

[English](../agent.md) | **简体中文**

[首页](../../README.zh-CN.md) · [架构](architecture.md) · [准备数据](data.md) · [工具参数](skills.md) · [可直接试用的问题](../../examples/README.zh-CN.md) · [联测结果](validation.md)

在 Pi Web 里问「从扩充集选三张低云影像，比较光学和雷达提取的水体」，Pi 会根据可用数据和工具决定怎样处理。想知道两次推理是否用了同一批影像，打开任务详情，比较 `parents` 和 `inputs`。也可以让 Pi 只读复核这两个字段。

## Pi 从哪里获取工具

| 入口 | 可用功能 | 实现 |
|---|---|---|
| `core` | 基础平台的 HTTP MCP。Pi 可调用 8 个只读工具，查询 Catalog、Clay 语料、向量和 GKB 记录 | [连接配置与工具清单](../../geoext/settings.py) |
| `geonemo` | 扩展服务的 stdio MCP。完整模式有 38 个工具，只读模式有 23 个。可用 `python3 -B appctl.py mcp` 单独启动 | [工具表](../../geoext/pilink/__init__.py)、[参数转换与执行](../../geoext/pilink/mcp.py) |
| `geonemo-earth` | 为其他本机客户端提供 15 个模型和样本工具及 7 份 Skill。用 `python3 -B appctl.py earth-mcp` 启动 | [生成配置](../../geoext/earth/registration.py)和[适配器](../../geoext/earth/mcp.py) |

Pi 通过 `read_skill` 或 `skill://<名称>/SKILL.md` 查阅参数、输出格式和适用场景。18 份 Skill 中有 7 份来自[扩展项目](../../geoext/earth/skills)，其余 11 份来自基础平台检出的上游目录 `core/mcp/src/geonemo/mcp/_skills`。

扩展 API 启动时会在 `local/geo/lab/mcp.json` 生成 `geonemo-earth` 的客户端配置。配置里含本机绝对路径，换机器后需重新生成。Pi 已经通过 `geonemo` 接入这 15 个工具，无需重复注册。

### 扩展工具清单

| 数量 | 用途 | 工具 |
|---|---|---|
| 7 | 五景定位、推理、跟踪 | `earth_sites`、`earth_dinov3`、`earth_sam`、`earth_sam3`、`earth_olmoearth`、`earth_tessera`、`earth_result` |
| 8 | 样本、时序、质量与推理 | `sample_catalog`、`sample_search`、`sample_profile`、`sample_quality`、`sample_rank`、`sample_screen`、`sample_segment`、`sample_water` |
| 11 | Maritime 产品与船舶检测 | `catalog_list_collections`、`catalog_search`、`catalog_get_record`、`show_imagery`、两种传感器的 `sentinel_*_vessel_detection_start`、`vessel_detection_get_status`、`vessel_detection_get_result`、`show_vessels`、`vessel_detection_render_report`、`vessel_detection_cancel` |
| 10 | 场景、案例和换算 | `system_status`、`pixel_area`、`distance_km`、`lowest_cloud`、`geonemo_catalog`、`similar_chips`、`scene_search`、`scene_view`、`port_report`、`geonemo_example` |
| 2 | 发现与复查 | `read_skill`、`task_list` |

两个入口都有 `catalog_search`。用 `core` 查平台开放的集合，用 `geonemo` 查 Maritime 产品。上表只统计 `geonemo` 的工具，`core` 的 8 个工具和 Pi 内部的 `tool_search`、资源发现功能另计。

## 配置本机模型

[启动基础平台和扩展 API](setup.md) 后，选择一个本地语言模型服务。安装脚本按[Pi 锁文件](../../pi/package-lock.json)安装 Pi CLI 1.8.0，并为它创建独立工作目录。语言模型服务需要自行启动。要让模型复核图文检索结果或判读案例图片，可再接入视觉端点。

| 角色 | 回环默认端口 | 启动前检查 |
|---|---|---|
| `lora` | 8086 | OpenAI 兼容服务，`/v1/models` 包含 `qwen4-pi`，`/lora-adapters` 仅有 `Qwen4-35B-A3B-pi-adapted-lora-F16.gguf`，比例为 1 |
| `fastflow` | 8089 | `/api/ps` 中已加载 `qwen4-oga-hipep:35b-a3b`，后端 `oga-hipep`，设备 `gpu`，聊天走 `/v1` |
| `vision` | 8080 | [视觉客户端](../../qwen4.py)请求 `qwen4-35b-a3b`，需支持图像输入。用 `examples --require-vision` 做实际验证 |

检查命令核对服务报告的模型名和适配器配置。若要确认权重版本，请另行核对文件摘要。视觉客户端里的 `revision` 记录预期版本。

### 使用 LoRA

下面的命令同时连接 LoRA 和视觉服务。将 `LORA_KEY_FILE` 和 `VISION_KEY_FILE` 设为密钥文件的绝对路径，文件归当前用户所有，权限可设为 `0600`。只用语言模型时，省略 `--vision-key-file` 及其参数。

```bash
bash scripts/bootstrap.sh agent pi
python3 -B qwenpi.py configure --lora-key-file "${LORA_KEY_FILE:?指定语言模型密钥文件}" \
  --vision-key-file "${VISION_KEY_FILE:?指定视觉模型密钥文件}"
python3 -B qwenpi.py check --backend lora
python3 -B qwenpi.py ask --backend lora --read-only '列出可用的遥感数据及传感器。'
python3 -B appctl.py start api console pi
```

### 使用 FastFlow

安装好 Pi 后执行以下命令。FastFlow 使用本地占位令牌，由[适配器](../../amdflow/ordered-tools.mjs)处理工具参数顺序，LoRA 的密钥只用于 LoRA 服务。

```bash
python3 -B qwenpi.py configure --fastflow-port 8089
python3 -B qwenpi.py check --backend fastflow
python3 -B qwenpi.py ask --backend fastflow --read-only '查看任务中心已有结果，哪些有父任务？'
```

### 在网页上继续对话

`ask` 每次开启一个独立会话。若要追问前一次的结果，启动 `python3 -B appctl.py start api console pi` 后打开 [Pi Web](http://127.0.0.1:17861/)，在同一会话中选择后端和 GeoNeMo 模式。自由对话模式会停用工具，代码草稿模式只允许编辑会话里的草稿。

要修改默认端口，给 `configure` 传入 `--lora-port`、`--vision-port` 或 `--fastflow-port`，再重启相关进程。

## 复用与核对结果

1. **找到输入。** 整景用产品记录号，五期切片用 `r行号_c列号`，基准样本用集合、版本和样本号。`sample_profile` 可查 `pastis` 和 `cloudsen` 的同址时序。查一次洪水推理的实际输入，用 `earth_result` 或 `task_list`。
2. **传递任务号。** 复用整组选集时传质量任务的完整编号。只取 DINOv3 第一名时，在检索任务号后加 `:1`。把掩膜用作特征提取区域时，服务会检查位置是否一致。
3. **查看进度。** 沿用 `run_id` 查询 `status` 和错误信息。同一轮重复提交相同扩展任务会复用回执。Maritime 只在明确要求新检测时运行检测器，读取结果和制图都可复用已有检测。
4. **核对结果。** 打开[任务中心](http://127.0.0.1:13102/tasks)，确认任务成功后，查看输入、父任务、参数、统计量和预览。只想查看已有结果时，打开网页的只读开关，或在命令行加 `--read-only`。

只读模式会隐藏并拦截提交任务、新建检测、取消和生成报告等操作。检索仍消耗算力，网页仍会保存会话和展示缓存。部署时请遵循[单机访问建议](SECURITY.md)。

## 检查工具和多轮对话

```bash
bash scripts/check.sh bridge
bash scripts/check.sh pi --backend lora
bash scripts/check.sh pi --backend fastflow
```

`bridge` 核对完整模式和只读模式下的工具及 Skill 清单。已有两景检测报告时，追加 `--record s2-20261024 --record s1-20261020`，还能检查结果读取与展示。

`pi` 会创建任务。先启动 Pi Web、扩展 Console、扩展 API 和相应的语言模型，并准备 `floodplus`。[联测脚本](../../tests/pi_roundtrip.py)向模型发出两条自然语言请求，再从任务中心核对实际调用和只读追问。只运行你已配置的后端即可。

两套服务都就绪后，可用相同输入测试短请求和多轮缓存。比较时保持其他负载一致，并重复测量。

```bash
python3 -B -m amdflow.bench --cases short --runs 1 --label smoke
python3 -B -m amdflow.cache --cases follow --effort off -n 12 --label smoke-cache
```
