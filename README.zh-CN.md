<h1 align="center">
  <img src="https://repository-images.githubusercontent.com/1518127331/0a3f8d51-ade6-4638-bfa4-edd97ac00028" alt="GeoNeMo Extensions &amp; Apps" width="800">
</h1>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
  &nbsp; | &nbsp;
  <a href="#快速开始"><strong>快速开始</strong></a> ·
  <a href="#用-pi-agent-分析影像">Pi Agent</a> ·
  <a href="#其他四个-pack-的结果">Pack 结果</a> ·
  <a href="#模型与数据">模型与数据</a>
</p>

使用 [GeoNeMo AMD CPU](https://github.com/zane-su/geonemo-amd-cpu/blob/main/README.zh-CN.md) 在本地分析卫星影像。你可以让 Pi Agent 通过 MCP 调用五个遥感模型包（Pack），再到任务中心对比结果。

样本库支持按云量和标注情况筛选影像。你也可以直接通过 REST API 提交任务，无需部署语言模型。

**文档** &nbsp; [安装指南](docs/zh-CN/setup.md) · [架构](docs/zh-CN/architecture.md) · [数据](docs/zh-CN/data.md) · [Pi 配置](docs/zh-CN/agent.md) · [示例](examples/README.zh-CN.md) · [测试结果](docs/zh-CN/validation.md)

## 同一座小岛的五次观测

2026 年 10 月，Sentinel-2 五次拍到长滩港附近的这座小岛。我们用 SAM 2.1 在同一位置（`r6528_c9344`）逐期勾出小岛的轮廓。10 月 19 日的掩膜最大，覆盖 533 个像元，按 10 米分辨率估算约为 **5.33 公顷**。

![任务中心选中了 SAM 2.1 分割任务，右侧并排显示 10 月 19 日的原图和小岛掩膜，下方是五期结果](docs/screenshots/task-center-sam-zh.png)

*任务中心把原图和分割结果并排显示。绿色是掩膜，黄线是边界。底部可切换日期，「关联任务」可打开沿用这组掩膜的 OlmoEarth 和 TESSERA 结果。*

## 快速开始

扩展仓 `v0.1.0` 与 [GeoNeMo AMD CPU v0.1.0](https://github.com/zane-su/geonemo-amd-cpu/tree/v0.1.0) 配套使用。两者固定在 [NVIDIA GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81)。

扩展服务直接使用基础平台的 Python 环境和影像文件。请先在同一台 Linux 主机上[安装基础平台](https://github.com/zane-su/geonemo-amd-cpu/blob/main/docs/zh-CN/setup.md)，完成五景影像处理，确认 `python3 -B geoctl.py verify --full` 通过。

在 `geonemo-amd-cpu` 的上级目录安装 SAM 2.1、MCP 客户端和任务中心。此时无需语言模型。

```bash
git clone --branch v0.1.0 https://github.com/zane-su/geonemo-extensions-apps.git
cd geonemo-extensions-apps
python3 -B appctl.py connect ../geonemo-amd-cpu
bash scripts/bootstrap.sh agent sam console
python3 -B appctl.py stage
python3 -B appctl.py fetch sam
python3 -B appctl.py start api console
```

用 `island_box` 根据光谱特征定位小岛，给 SAM 提供一个包围框。下面的请求会处理全部五期影像。

```bash
curl -fsS http://127.0.0.1:18103/v1/earth-packs/sam/runs \
  -H 'X-Earth-Client: api' \
  --json '{"target":"r6528_c9344","prompt":"island_box"}'
```

根据响应中的 `id` 在[任务中心](http://127.0.0.1:13102/tasks)找到这次分割。任务完成后，切换日期即可对照原图和掩膜。

<details>
<summary>继续运行 OlmoEarth 和 TESSERA</summary>

```mermaid
flowchart LR
    A["Sentinel-2<br/>5 期影像"] --> B["SAM 2.1<br/>5 张掩膜"]
    B --> C["OlmoEarth<br/>逐期相似度图 × 5"]
    B --> D["TESSERA<br/>联合相似度图 × 1"]
```

按[多光谱数据准备步骤](docs/zh-CN/setup.md#完整-sentinel-2-产品与-maritime)补齐五景 Sentinel-2 产品。在扩展目录安装编码器并下载权重。

```bash
bash scripts/bootstrap.sh encoders
python3 -B appctl.py fetch olmo13 encoders
```

将 `ep_...` 替换为已成功的 SAM 任务 ID。`target` 从该任务读取切片位置，`region` 读取分割掩膜。

```bash
SAM_ID='ep_...'
for model in olmoearth tessera; do
  curl -fsS "http://127.0.0.1:18103/v1/earth-packs/$model/runs" \
    -H 'X-Earth-Client: api' \
    --json "{\"target\":\"$SAM_ID\",\"region\":\"$SAM_ID\"}"
done
```

</details>

## 用 Pi Agent 分析影像

[连接本地语言模型](docs/zh-CN/agent.md)后，在 Pi Web 选择 GeoNeMo 模式。要发起新任务，可以这样问。

> 用 SAM 2.1 分割切片 r6528_c9344 里的小岛。把五期轮廓按日期排好，列出每期的估算面积，标出掩膜面积最大的一期。

如果任务已经完成，打开「只读」就能直接查结果。下图中，Pi 用 `task_list` 找到分割任务，再用 `earth_result` 读取五期面积。点「打开任务」可以回到上面的原图和掩膜。

![Pi Web 只读查询五期 SAM 2.1 掩膜，返回 10 月 19 日的 5.33 公顷和任务卡片](docs/screenshots/pi-agent-zh.png)

## 其他四个 Pack 的结果

两个模型都沿用了 SAM 的掩膜。OlmoEarth 以 10 月 4 日的掩膜区域为参照，逐期计算余弦相似度。TESSERA 先融合五期影像，再用五张掩膜的并集作为参考区域。颜色越偏黄，特征越相似。两图的色标范围不同。

| OlmoEarth 1.3 Base · 逐期编码 | TESSERA v2 Nano · 五期融合 |
|:---:|:---:|
| [![OlmoEarth 的 10 月 19 日原图和余弦相似度图，参考区域为 533 个网格](docs/screenshots/olmoearth-zh.png)](docs/screenshots/olmoearth-zh.png) | [![TESSERA 的首期参考图和五期联合相似度图，参考区域为 551 个网格](docs/screenshots/tessera-zh.png)](docs/screenshots/tessera-zh.png) |
| 每期一张相似度图，上图为 10 月 19 日 | 一张联合相似度图，左侧为首期影像 |

在同一地点，我们用 DINOv3 查找与 10 月 4 日最相似的另一期影像，再用英文提示词 `island` 测试 SAM 3 能否在五期影像中分割出小岛。

| DINOv3 · 同址跨期检索 | SAM 3 · 文本提示 `island` |
|:---:|:---:|
| [![DINOv3 查询图与首位匹配图，分别来自 10 月 4 日和 10 月 14 日](docs/screenshots/dinov3-zh.png)](docs/screenshots/dinov3-zh.png) | [![SAM 3 用 island 分割出的 10 月 4 日小岛，掩膜为 531 个像元](docs/screenshots/sam3-zh.png)](docs/screenshots/sam3-zh.png) |
| 10 月 14 日排第一，余弦相似度 0.8963 | 五期中仅 10 月 4 日得到非空掩膜 |

图中使用了 Ai2 的 OlmoEarth、剑桥大学团队的 TESSERA，以及 Meta 的 DINOv3 和 SAM 3。复用 OlmoEarth 热图时请遵守 [OlmoEarth Artifact License](LICENSES/OlmoEarth.txt) 第 2 条的用途限制。详见[模型与数据许可](docs/zh-CN/THIRD_PARTY.md)。

[查看五景实验记录](docs/zh-CN/validation.md#1-五景检索和模型组合)

## 模型与数据

| 模型 | 用途 |
|---|---|
| [DINOv3 SAT-493M](docs/zh-CN/skills.md#dinov3) | 以图搜图，按相似度返回切片和观测日期 |
| [SAM 2.1 Hiera Tiny](docs/zh-CN/skills.md#sam-21) | 用方框指定目标，输出逐期掩膜、面积和轮廓 |
| [SAM 3](docs/zh-CN/skills.md#sam-3) | 用英文提示词或方框分割实例，需[导入授权权重](docs/zh-CN/setup.md#sam-3) |
| [OlmoEarth 1.3 Base](docs/zh-CN/skills.md#olmoearth) | 分别提取各期特征或联合编码多期影像，也支持 1.2 Nano |
| [TESSERA v2 Nano](docs/zh-CN/skills.md#tessera) | 融合五期光学观测，提取像元级时序特征 |

除了五景示例，你还可以[导入自己的 RGB 图像](docs/zh-CN/data.md#接入自己的-rgb-数据)，或从[六组基准子集](docs/zh-CN/data.md#已验证的六个集合)中按需下载样本，共 546 个。

[七组示例](examples/README.zh-CN.md) · [工具参数](docs/zh-CN/skills.md) · [像元特征存储与检索](docs/zh-CN/experiments.md) · [数据质量筛选](docs/zh-CN/data.md#怎样选出可比较的影像)

## 许可

Contains modified Copernicus Sentinel data (2026).

原创代码采用 [MIT](LICENSE)。模型权重和样本按各自的许可单独获取。详见[第三方来源](docs/zh-CN/THIRD_PARTY.md)和[版权声明](NOTICE)。

[报告问题](https://github.com/zane-su/geonemo-extensions-apps/issues) · [贡献指南](docs/zh-CN/CONTRIBUTING.md) · [安全说明](docs/zh-CN/SECURITY.md)
