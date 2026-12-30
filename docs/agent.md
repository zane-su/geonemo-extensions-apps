# Pi 如何选择和调用工具

[首页](../README.md) · [架构](architecture.md) · [准备数据](data.md) · [可直接试用的问题](../examples/README.md) · [联测结果](validation.md)

Pi 是可选客户端。它根据用户的目标、当前工具表和返回的数据决定下一步。模型可以只查询一次，也可以先检索，再筛选、提交作业、等待或追问。服务端检查输入、保存父子关系和结果，任务是否成立不依赖自然语言回答。

## 入口与职责

| 入口 | 可见范围 | 实现 |
|---|---|---|
| `core` | 第一仓 HTTP MCP 允许的 8 个只读方法，覆盖 Catalog、Clay 语料、向量检索与 GKB 单项查询 | [连接与白名单](../geoext/settings.py) |
| `geonemo` | 本仓 stdio MCP，正常模式 38 项，只读模式 23 项。和上面的 8 项独立计数 | [工具表](../geoext/pilink/__init__.py)、[参数转换与执行](../geoext/pilink/mcp.py) |
| `geonemo-earth` | 给其他本机 MCP 客户端使用的精简入口。15 项模型和样本工具，7 个扩展 Skill | [生成配置](../geoext/earth/registration.py)和 [适配器](../geoext/earth/mcp.py) |
| Skill | 本仓 7 份和固定上游 11 份，可通过 `read_skill` 或 `skill://<名称>/SKILL.md` 读取。Skill 解释适用范围、参数、输出和误区 | [本仓 Skill](../geoext/earth/skills/)与第一仓上游 `core/mcp/src/geonemo/mcp/_skills` |

启动扩展 API 后，精简客户端配置位于 `local/geo/lab/mcp.json`。其中的绝对路径由本机生成，复制到其他机器时需重新生成。Pi 的扩展入口已包含这 15 项，避免再注册相同工具。两个 stdio 入口都要求在本机可信用户下运行。

### 38 项能力的组成

| 数量 | 用途 | 工具 |
|---|---|---|
| 7 | 五景定位、推理、跟踪 | `earth_sites`、`earth_dinov3`、`earth_sam`、`earth_sam3`、`earth_olmoearth`、`earth_tessera`、`earth_result` |
| 8 | 样本、时序、质量与推理 | `sample_catalog`、`sample_search`、`sample_profile`、`sample_quality`、`sample_rank`、`sample_screen`、`sample_segment`、`sample_water` |
| 11 | 第一仓 Maritime 集合与检测 | `catalog_list_collections`、`catalog_search`、`catalog_get_record`、`show_imagery`、两种传感器的 `sentinel_*_vessel_detection_start`、`vessel_detection_get_status`、`vessel_detection_get_result`、`show_vessels`、`vessel_detection_render_report`、`vessel_detection_cancel` |
| 10 | 场景、案例和换算 | `system_status`、`pixel_area`、`distance_km`、`lowest_cloud`、`geonemo_catalog`、`similar_chips`、`scene_search`、`scene_view`、`port_report`、`geonemo_example` |
| 2 | 发现与复查 | `read_skill`、`task_list` |

`core` 与 `geonemo` 中的同名 Catalog 操作有不同作用域。前者读取平台公开给该服务的集合，后者限于 Maritime。Pi 使用工具前缀区分二者。`tool_search` 和资源发现属于 Pi 内部功能，不计入 38 项。

## 配置本机模型

[先准备基础服务与扩展 API](setup.md)。后端由使用者另行安装并启动。本仓按 [Pi 锁文件](../pi/package-lock.json) 安装 CLI 1.8.0，生成隔离的工作目录与配置。两种语言模型可以只配置一个。视觉端点仅供图文检索复核与案例判读等可选环节使用。

| 角色 | 回环默认端口 | 启动前检查 |
|---|---|---|
| `lora` | 8086 | OpenAI 兼容服务，`/v1/models` 包含 `qwen4-pi`，`/lora-adapters` 仅有 `Qwen4-35B-A3B-pi-adapted-lora-F16.gguf`，比例为 1 |
| `fastflow` | 8089 | `/api/ps` 中已加载 `qwen4-oga-hipep:35b-a3b`，后端 `oga-hipep`，设备 `gpu`，聊天走 `/v1` |
| `vision` | 8080 | [视觉客户端](../qwen4.py)请求 `qwen4-35b-a3b`，需支持图像输入。用 `examples --require-vision` 做实际验证 |

别名和适配器文件名检查无法验证远端权重摘要。视觉客户端中的 revision 仅记录预期版本。FastFlow 使用本地占位令牌，并通过 [参数顺序适配](../amdflow/ordered-tools.mjs) 兼容工具参数格式。两个后端不共用 LoRA 密钥。

`LORA_KEY_FILE`、`VISION_KEY_FILE` 指向本用户所有的绝对路径普通文件，权限限本用户，例如 `0600`。按需传入相应参数，不能把密钥内容放进命令行。

```bash
bash scripts/bootstrap.sh agent pi
python3 -B qwenpi.py configure --lora-key-file "${LORA_KEY_FILE:?指定语言模型密钥文件}" \
  --vision-key-file "${VISION_KEY_FILE:?指定视觉模型密钥文件}"
python3 -B qwenpi.py check --backend lora
python3 -B qwenpi.py ask --backend lora --read-only '列出可用的遥感数据及传感器。'
python3 -B appctl.py start api console pi
```

只用 FastFlow 时，在 `bootstrap` 后可直接执行以下命令。端口可通过 `configure` 的 `--lora-port`、`--vision-port` 或 `--fastflow-port` 改写。切换配置后重启有关进程。

```bash
python3 -B qwenpi.py configure --fastflow-port 8089
python3 -B qwenpi.py check --backend fastflow
python3 -B qwenpi.py ask --backend fastflow --read-only '查看任务中心已有结果，哪些有父任务？'
```

网页 [Pi Web](http://127.0.0.1:17861/) 可选择推理后端和模式。GeoNeMo 模式只用明确列出的 MCP 和发现能力。自由对话禁用工具。代码草稿模式只能编辑会话内的草稿。`ask` 是一次独立命令，多轮复核请在同一网页会话中进行。

## 从调用到证据

1. 先确认证据属于哪里。整景用产品记录号，五期位置用 `r行号_c列号`，基准样本用集合、版本和样本号。`sample_profile` 仅用于 `pastis` 与 `cloudsen` 的同址时序。单次洪水推理的输入从 `earth_result` 或 `task_list` 查询。
2. 选择可以处理这些输入的工具。比如 DINOv3 排名用 `ep_…:1` 引用第一名，质量筛选的整组选集用返回的任务号。下游调用不重新拼样本列表。掩膜作为特征区域时必须满足同一位置等检查。
3. 等待已有任务时沿用 `run_id`。同一轮相同扩展提交会复用回执。Maritime 新检测需明确请求，读取或制图不隐式触发重算。长任务可以稍后追问。若出现失败，检查 `status` 和错误字段，避免把已接收当成成功。
4. 在 [任务中心](http://127.0.0.1:13102/tasks) 核对输入、`parents`、模型、参数、统计量和预览。需要追问时启用网页只读开关或 `--read-only`。工具表会缩减，执行入口再次拒绝越权调用。自然语言也识别部分只读表述，强制约束优先使用显式开关。

只读约束限制新任务、检测、取消和报告执行。检索仍可能消耗算力，网页仍可能保存对话与展示缓存。这是单机操作保护，不能用来隔离互不信任的用户。详见[使用边界](../SECURITY.md)。

## 验收

```bash
bash scripts/check.sh bridge
bash scripts/check.sh pi --backend lora
bash scripts/check.sh pi --backend fastflow
```

`bridge` 检查正常与只读工具和 Skill 表。增加 `--record s2-20261024 --record s1-20261020` 可检查已完成的整景记录。`pi` 会创建真实任务，需要 Pi Web、扩展 Console、扩展 API、对应模型及 `floodplus`。测试只给出两条自然语言请求，再从任务中心核对模型的决定。[测试源码](../tests/pi_roundtrip.py)不向模型预填工具调用。

若需单独观测两套推理服务，准备好二者后可运行 `python3 -B -m amdflow.bench --cases short --runs 1 --label smoke` 和 `python3 -B -m amdflow.cache --cases follow --effort off -n 12 --label smoke-cache`。测试期间其他作业会影响结果，不宜用一次耗时排名。
