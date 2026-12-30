# GeoNeMo Extensions & Apps

[English](README.en.md) · [安装指南](docs/setup.md) · [架构图](docs/architecture.md) · [示例任务](examples/README.md) · [测试结果](docs/validation.md)

给 [GeoNeMo AMD CPU](https://github.com/swooshzq1012/geonemo-amd-cpu) 加上五个遥感模型、样本库和任务中心。你可以用 API 提交任务，也可以在 Pi 里描述问题，让它选择工具。打开任务详情，就能看到用了哪些影像、参数和上游结果。

光学影像和雷达影像提取的水体有多大差别？可以让 Pi 选三组低云的光学影像及配套雷达观测，再对同一批样本分别运行 NDWI 和 VV 阈值法。任务中心会保留原图、质量图、两套掩膜和评估指标。[查看完整示例](examples/README.md#3-用同一组选集比较光学与雷达)

## 先跑一次分割

在**同一台 Linux 主机**上完成[基础平台安装](https://github.com/swooshzq1012/geonemo-amd-cpu/blob/main/docs/setup.md)和五景数据处理。确认基础平台的 `python3 -B geoctl.py verify --full` 通过。以下示例使用 SAM 2.1，在 CPU 上运行，Pi 和语言模型都可以稍后再装。

在 `geonemo-amd-cpu` 所在的父目录执行。只想检查源码时，运行到 `source` 即可。

```bash
git clone https://github.com/swooshzq1012/geonemo-extensions-apps.git
cd geonemo-extensions-apps
bash scripts/check.sh basic
bash scripts/check.sh source
python3 -B appctl.py connect ../geonemo-amd-cpu
python3 -B appctl.py doctor
bash scripts/bootstrap.sh agent sam console
python3 -B appctl.py stage
python3 -B appctl.py fetch sam
python3 -B appctl.py start api console
```

选取 2026 年 10 月 4 日的一张港区切片。`island_box` 根据光谱特征找到岛状地物的包围框，再交给 SAM 分割。

```bash
curl --fail --silent --show-error \
  -H 'Content-Type: application/json' -H 'X-Earth-Client: api' \
  -d '{"target":"r6528_c9344","prompt":"island_box","dates":["2026-10-04"]}' \
  http://127.0.0.1:18103/v1/earth-packs/sam/runs
```

复制响应中的 `id`，在[任务中心](http://127.0.0.1:13102/tasks)找到这次作业。状态变为 `succeeded` 后，就能并排查看原图和掩膜。省略 `dates` 可比较同一位置的五期结果。用 `python3 -B appctl.py stop` 停止扩展服务。

## 按任务选择模型

| 想做的事 | Pack | 返回结果 |
|---|---|---|
| 从 910 张切片里找相似场景 | [DINOv3 SAT-493M](geoext/earth/skills/geonemo-dinov3/SKILL.md) | 候选排名、日期和位置，可把其中一张交给分割模型 |
| 比较同一地物在不同日期的轮廓 | [SAM 2.1 Hiera Tiny](geoext/earth/skills/geonemo-sam/SKILL.md) | 逐期掩膜、面积和轮廓 |
| 用英文概念或方框定位目标 | [SAM 3](geoext/earth/skills/geonemo-sam3/SKILL.md) | 实例和掩膜，需[导入授权快照](docs/setup.md#sam-3) |
| 比较选区内外的多光谱特征 | [OlmoEarth 1.3 Base](geoext/earth/skills/geonemo-olmoearth/SKILL.md) | 逐期或联合特征、有效区域和相似度图，可选 1.2 Nano |
| 综合五期观测，查找相似区域 | [TESSERA v2 Nano](geoext/earth/skills/geonemo-tessera/SKILL.md) | 一张联合特征图和对应的相似度热图 |

按文字找港口或小岛用 RemoteCLIP。统计整景船舶候选用基础平台的 Maritime 检测器。两者可以共用产品日期和位置，分别回答“哪里像港口”和“哪里有船舶候选”。

## 继续使用

- [样本与质量](docs/data.md)介绍六组基准子集、546 个样本和自定义 RGB 导入。先按云量和可见地表比例选图，再让多个任务复用同一选集。
- [Pi 与 MCP](docs/agent.md)说明如何连接本地 Qwen 服务。Pi 可以查阅 18 份 Skill。扩展工具在完整模式下有 38 项，只读模式下有 23 项。
- [七组示例](examples/README.md)涵盖跨期检索、分割、水体提取、农业时序、船舶复核、变化检测、光学与 SAR 匹配和潮位分析。
- [离线实验](docs/experiments.md)说明如何用 Zarr 和空间索引复用像元特征。[测试记录](docs/validation.md)给出模型表现、误报和评估方法。

基础平台继续提供 Catalog、向量检索、GKB 和原版 Console。扩展服务通过 API、MCP 和本机文件衔接。`publish` 和 `examples --prepare` 会在基础平台登记数据，详见[数据写入位置](docs/architecture.md#数据写入位置)。

## 帮助与许可

有问题可在 [Issues](https://github.com/swooshzq1012/geonemo-extensions-apps/issues) 中提供模型名、命令、任务状态和脱敏后的错误信息。贡献前请阅读[开发指南](CONTRIBUTING.md)和[安全说明](SECURITY.md)。

原创代码采用 [MIT](LICENSE)。模型、样本和推理服务需另行准备，详见[第三方来源](THIRD_PARTY.md)与[版权声明](NOTICE)。
