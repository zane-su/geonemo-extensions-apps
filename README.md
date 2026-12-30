# GeoNeMo Extensions & Apps

[English](README.en.md) · [安装指南](docs/setup.md) · [架构](docs/architecture.md) · [示例](examples/README.md) · [测试结果](docs/validation.md)

本项目为 [GeoNeMo AMD CPU](https://github.com/swooshzq1012/geonemo-amd-cpu) 增加五个遥感模型包（Pack）、样本库和可视化任务中心。你可以直接调用 REST API，也可以用自然语言描述任务，让 Pi Agent 通过 MCP 选择和调用模型。

## 同一座小岛的五次观测

我们用 SAM 2.1 在五期 Sentinel-2 影像中勾出长滩港附近一座小岛的轮廓。把分割任务的 ID 传给 OlmoEarth 和 TESSERA，两个模型就可以用同一组掩膜查找特征相似的区域。

```mermaid
flowchart LR
    A["Sentinel-2<br/>5 期影像"] --> B["SAM 2.1<br/>5 张掩膜"]
    B --> C["OlmoEarth<br/>逐期相似度图 × 5"]
    B --> D["TESSERA<br/>联合相似度图 × 1"]
```

在任务中心打开任一特征提取任务，可以查看原图和相似度图，也可以沿任务链接回到 SAM 的分割结果。[查看实验记录](docs/validation.md#1-五景检索和模型组合)

## 快速开始

扩展服务直接使用基础平台的 Python 环境和影像文件。请先在同一台 Linux 主机上[安装基础平台](https://github.com/swooshzq1012/geonemo-amd-cpu/blob/main/docs/setup.md)，完成五景影像处理，确认 `python3 -B geoctl.py verify --full` 通过。

在 `geonemo-amd-cpu` 的上级目录安装 SAM 2.1、MCP 客户端和任务中心。此时无需语言模型。

```bash
git clone https://github.com/swooshzq1012/geonemo-extensions-apps.git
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

**2026 年 10 月 19 日**的掩膜最大，共 533 个像元。按 10 米分辨率估算，面积约为 **5.33 公顷**。

<details>
<summary>继续运行 OlmoEarth 和 TESSERA</summary>

按[多光谱数据准备步骤](docs/setup.md#完整-sentinel-2-产品与-maritime)补齐五景 Sentinel-2 产品。在扩展目录安装编码器并下载权重。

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

[连接本地语言模型](docs/agent.md)后，在 Pi Web 选择 GeoNeMo 模式，就可以用自然语言提交同样的任务。

> 用 SAM 2.1 分割切片 r6528_c9344 里的小岛。把五期轮廓按日期排好，列出每期的估算面积，标出掩膜面积最大的一期。

## 模型与数据

| 模型 | 用途 |
|---|---|
| [DINOv3 SAT-493M](geoext/earth/skills/geonemo-dinov3/SKILL.md) | 以图搜图，按相似度返回切片和观测日期 |
| [SAM 2.1 Hiera Tiny](geoext/earth/skills/geonemo-sam/SKILL.md) | 用方框指定目标，输出逐期掩膜、面积和轮廓 |
| [SAM 3](geoext/earth/skills/geonemo-sam3/SKILL.md) | 用英文提示词或方框分割实例，需[导入授权权重](docs/setup.md#sam-3) |
| [OlmoEarth 1.3 Base](geoext/earth/skills/geonemo-olmoearth/SKILL.md) | 分别提取各期特征或联合编码多期影像，也支持 1.2 Nano |
| [TESSERA v2 Nano](geoext/earth/skills/geonemo-tessera/SKILL.md) | 融合五期光学观测，提取像元级时序特征 |

除了五景示例，你还可以[导入自己的 RGB 图像](docs/data.md#接入自己的-rgb-数据)，或从[六组基准子集](docs/data.md#已验证的六个集合)中按需下载样本，共 546 个。

[七组示例](examples/README.md) · [像元特征存储与检索](docs/experiments.md) · [数据质量筛选](docs/data.md#怎样选出可比较的影像)

## 许可

原创代码采用 [MIT](LICENSE)。模型权重和样本按各自的许可单独获取。详见[第三方来源](THIRD_PARTY.md)和[版权声明](NOTICE)。

[报告问题](https://github.com/swooshzq1012/geonemo-extensions-apps/issues) · [贡献指南](CONTRIBUTING.md) · [安全说明](SECURITY.md)
