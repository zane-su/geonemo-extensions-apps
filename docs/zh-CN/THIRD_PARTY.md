# 外部组件、模型和数据来源

[English](../../THIRD_PARTY.md) | **简体中文**

[项目首页](../../README.zh-CN.md) · [版权说明](../../NOTICE) · [本项目原创代码许可](../../LICENSE)

项目的 [MIT 许可](../../LICENSE)适用于原创代码和文档。下表列出安装时使用的外部软件、权重和数据。请按对应版本的许可使用和分发这些组件。

[README 截图](../screenshots)来自本机的任务中心和 Pi Web。图中是长滩港附近的 Sentinel-2 影像、模型输出和对已有任务的只读查询。Contains modified Copernicus Sentinel data (2026).

## 平台和运行环境

| 组件 | 来源与使用方式 |
|---|---|
| NVIDIA GeoNeMo | [上游固定版本](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/) 由基础平台检出。原许可与声明见 [Apache-2.0](../../LICENSES/Apache-2.0.txt) 和 [NVIDIA NOTICE](../../LICENSES/NVIDIA-NOTICE.txt)。扩展项目在本机读取这份源码 |
| AMD CPU 基础平台 | 改编文件、检测器和系统依赖见基础平台的 [THIRD_PARTY.md](https://github.com/zane-su/geonemo-amd-cpu/blob/main/docs/zh-CN/THIRD_PARTY.md) 和 [NOTICE](https://github.com/zane-su/geonemo-amd-cpu/blob/v0.1.0/NOTICE) |
| Console | [构建器](../../geoext/console_build.py)将基础平台中的上游参考应用复制到临时目录，增加页面和路由。生产构建保留上游 LICENSE、NOTICE 和第三方声明。若分发编译后的应用，需另行复核该产物的许可和署名 |
| Python 依赖 | [安装器](../../geoext/bootstrap.py)、[桥接锁文件](../../geoext/pilink/requirements.lock)、[场景锁文件](../../geoext/scene/requirements.lock)、[SAM 环境](../../geoext/lab/runtime.txt)、[SAM 3 环境](../../geoext/lab/sam3-runtime.txt)、[光谱编码器](../../geoext/lab/olmo-runtime.txt)、[质量](../../geoext/samples/quality-requirements.txt)、[Zarr](../../geoext/lab/zarr-runtime.txt)。不同环境分别使用精确版本或带摘要的锁文件 |
| Pi | [Node.js 22.22.0](https://nodejs.org/dist/v22.22.0/) 和 [Pi CLI](https://registry.npmjs.org/@earendil-works%2fpi-coding-agent/1.8.0) 在本机按 [npm 锁文件](../../pi/package-lock.json)安装 |
| 可选语言与视觉服务 | 客户端支持已部署的 Qwen、[Pi 适配器](https://huggingface.co/harness-hub/Qwen4-35B-A3B-pi-adapted-GGUF)和 [FastFlowLM](https://github.com/ROCm/FastFlowLM) 端点。驱动、语言模型和推理引擎由服务方单独管理 |

## 模型与结果图的使用条件

本仓发布集成代码、演示截图和汇总指标。模型权重、样本原片及标注由用户按需获取。下列材料的使用和再分发条件独立于本项目的 MIT 许可。

- **OlmoEarth** 由 Allen Institute for AI（Ai2）提供。1.3 Base、1.2 Nano 和 [1.3 年度特征](https://source.coop/olmoearth/olmoearth-v1-3-embeddings)适用 [OlmoEarth Artifact License](../../LICENSES/OlmoEarth.txt)。[中文热图](../screenshots/olmoearth-zh.png)和[英文热图](../screenshots/olmoearth-en.png)使用 Ai2 的模型特征。使用这两幅图和条款所涵盖的其他衍生物须遵守第 2 条，禁止用于军事和国防、人员监控和警务，以及采矿、油气开采、砍伐等原料开采活动。分发时注明来源 Ai2，分发原始材料时附上许可文本或链接。除非 Ai2 另有书面批准，再分发衍生物时须保留并要求下游遵守相同的用途限制。详见[原文第 1 至 3 条](https://huggingface.co/allenai/OlmoEarth-v1_3-Base/blob/9e9e918a369701c105dde7ef56789b0ff1d47f50/LICENSE.txt)。
- **SAM 3 与 DINOv3** 来自 Meta。小岛分割和同址检索分别使用了这两个模型。使用 SAM 3 前请在 [Meta 模型页](https://huggingface.co/facebook/sam3)申请访问并接受 [SAM License](../../LICENSES/SAM-3.txt)，再从本人有权使用的目录导入。哈希只核对内容。DINOv3 SAT-493M 使用 timm 转换版，参见 [DINOv3 License](../../LICENSES/DINOv3.txt)。发表相关研究结果时需致谢所用模型。分发相应模型材料或其衍生作品时，请遵守各自协议并附上许可副本。
- **SAM 2.1** 的 [Hiera Tiny 模型卡](https://huggingface.co/facebook/sam2.1-hiera-tiny/tree/de431c4043854a71d8101e17995dfe596bf101a5)标明 Apache-2.0。首页的小岛示例只需这组分割权重。
- **TESSERA** 团队将模型权重和特征标为 CC0，GeoTessera 软件为 MIT。见[项目说明](https://github.com/ucam-eo/geotessera)和[年度特征](https://source.coop/tessera/tessera)。本地推理用 v2 Nano，年度窗口读取 v1.1-dclimate。
- **RemoteCLIP** 的[代码](https://github.com/ChenDelong1999/RemoteCLIP/blob/main/LICENSE)为 Apache-2.0，使用的权重仓库未单列权重许可。**OmniCloudMask** 使用 7.97 V4 的 edgenext_small 与 regnety_004，均列在[作者的 MIT 文件清单](https://huggingface.co/NickWright/OmniCloudMask/blob/66b606a7199bd80b499f8a871930a7d5c7ef94eb/LICENSES.md)中。

## 模型来源

[下载脚本](../../geoext/lab/prepare.py)指定模型版本，[导入程序](../../geoext/assets.py)按[文件清单](../../geoext/lab/pins.json)核对大小和摘要。使用其他版本时需要重新验证兼容性。

| 功能 | 固定来源 | `fetch` 参数 |
|---|---|---|
| SAM 2.1 | [facebook/sam2.1-hiera-tiny](https://huggingface.co/facebook/sam2.1-hiera-tiny/tree/de431c4043854a71d8101e17995dfe596bf101a5) | `sam` |
| SAM 3 | [facebook/sam3](https://huggingface.co/facebook/sam3/tree/3c879f39826c281e95690f02c7821c4de09afae7) | `sam3` 仅接受已获许可的本地快照，导入说明见[准备步骤](setup.md#sam-3) |
| DINOv3 | [timm/vit_large_patch16_dinov3.sat493m](https://huggingface.co/timm/vit_large_patch16_dinov3.sat493m/tree/ce148bd5ed3de1eb75ebdccafcb2c280bb3e8f7c) | `dinov3`，见[转换版本附带的许可](https://huggingface.co/timm/vit_large_patch16_dinov3.sat493m/blob/ce148bd5ed3de1eb75ebdccafcb2c280bb3e8f7c/LICENSE.md) |
| OlmoEarth | [1.3 Base](https://huggingface.co/allenai/OlmoEarth-v1_3-Base/tree/9e9e918a369701c105dde7ef56789b0ff1d47f50)、[1.2 Nano](https://huggingface.co/allenai/OlmoEarth-v1_2-Nano/tree/e1f693ae2a7d5b57871a978e9d09e22d05206747) | `olmo13` 和 `encoders`，获取时保留随附声明 |
| TESSERA | [geotessera/TESSERA-V-2.0-2B-N](https://huggingface.co/geotessera/TESSERA-V-2.0-2B-N/tree/bd08c90bf56ca6a1e7609a395cd47115fa12f1d8) | `encoders` 获取 Nano 检查点和参考代码。运行前请审阅该版本的 `model.py` 与 `infer.py` |
| RemoteCLIP | [chendelong/RemoteCLIP](https://huggingface.co/chendelong/RemoteCLIP/tree/bf1d8a3ccf2ddbf7c875705e46373bfe542bce38) | `scene`，使用 [ViT-B/32 输入约定](../../geoext/scene/__init__.py) |
| OmniCloudMask | [NickWright/OmniCloudMask](https://huggingface.co/NickWright/OmniCloudMask/tree/66b606a7199bd80b499f8a871930a7d5c7ef94eb) | `quality`，用于质量估计 |

## 样本与标注

| 集合 | 下载版本及许可范围 |
|---|---|
| `eurosat` | [TorchGeo EuroSAT](https://huggingface.co/datasets/torchgeo/eurosat/tree/68508cef507a0dca26a913adda91d5fc60b28d89) 的 100 张教学子集，分发卡标为 MIT。展示卫星影像时保留 Copernicus 来源 |
| `levir` | 取自 [LEVIR-Ship 镜像](https://huggingface.co/datasets/duyle2408/LevirShipData/tree/8bb42dbb865466d02dbbd541e5c7b5b41da0e5f5)。[原作者](https://github.com/WindVChen/LEVIR-Ship)分别列明代码 MIT、标注 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，原图按中国资源卫星应用中心的条件使用。复用标注时请署名、附许可链接并指出改动 |
| `flood`、`floodplus` | [Sen1Floods11 v1.1](https://storage.googleapis.com/sen1floods11/v1.1/catalog/catalog.json) 的两个选集。[源集合](https://storage.googleapis.com/sen1floods11/v1.1/catalog/sen1floods11_hand_labeled_source/collection.json)与[手工标注集合](https://storage.googleapis.com/sen1floods11/v1.1/catalog/sen1floods11_hand_labeled_label/collection.json)的 STAC 许可字段为 `proprietary`。使用前请向数据提供方确认适用条件，尤其是人工标签的再分发权。原始卫星数据与人工标签分开处理 |
| `pastis` | 从 [IGNF PASTIS-HD](https://huggingface.co/datasets/IGNF/PASTIS-HD/tree/094ef818db3e826ac5ed611cd2ca11106fac7ed3) 选择 PASTIS-R 时序，分发卡标为 Etalab-2.0。请保留来源及数据更新日期 |
| `cloudsen` | [CloudSEN12+](https://huggingface.co/datasets/isp-uv-es/CloudSEN12Plus/tree/2bcd2e9d1a16f8986e8eed6df893f92cd5bca155) 固定版本的抽样，分发卡标为 CC0-1.0 |

按需选择数据集。例如 `python3 -B appctl.py fetch eurosat` 只下载教学子集。[自定义 RGB 示例](data.md#接入自己的-rgb-数据)可用本机生成的条纹图试验接入流程。

## 数据和参考案例

- [基础平台的来源清单](https://github.com/zane-su/geonemo-amd-cpu/blob/main/docs/zh-CN/THIRD_PARTY.md)列出五景 Sentinel-2、Sentinel-1 GRD、Clay 和 Maritime 的来源与署名。导出预览和报告时，请保留产品 ID、采集时间、坐标系、有效区域及来源标注。
- 年度产品取自 [Source Cooperative](https://source.coop/)，[窗口读取器](../../geoext/lab/annual.py)中列出 OlmoEarth 1.3 与 TESSERA v1.1 的对象路径和解码方式。
- 参考案例由上游 Skill 脚本、本地复核与公开窗口组成。Sentinel-2 来自 [Earth Search](https://earth-search.aws.element84.com/v1/)，Sentinel-1 RTC 取自 [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc)，潮位数据来自 [NOAA CO-OPS](https://tidesandcurrents.noaa.gov/stationhome.html?id=9410660)。可核对[数据来源](../../geoext/cases/sources.py)和[锁定清单](../../geoext/cases/sources.lock.json)。
- [合成示例生成器](../../examples/demo_rgb.py)用程序绘制条纹图。仓库中的[测试记录](../../validation/ryzen-ai-max-395.json)保存汇总数值和版本摘要。
