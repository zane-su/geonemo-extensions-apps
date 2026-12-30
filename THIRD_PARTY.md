# 外部组件、模型和数据来源

[项目首页](README.md) · [版权说明](NOTICE) · [本项目原创代码许可](LICENSE)

项目的 [MIT 许可](LICENSE)适用于原创代码和文档。下表列出安装时使用的外部软件、权重和数据。请按对应版本的许可使用和分发这些组件。

[README 截图](docs/screenshots)来自本机的任务中心和 Pi Web。图中是长滩港附近的 Sentinel-2 影像、模型输出和对已有任务的只读查询。Contains modified Copernicus Sentinel data (2026).

## 平台和运行环境

| 组件 | 来源与使用方式 |
|---|---|
| NVIDIA GeoNeMo | [上游固定版本](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/) 由基础平台检出。原许可与声明见 [Apache-2.0](LICENSES/Apache-2.0.txt) 和 [NVIDIA NOTICE](LICENSES/NVIDIA-NOTICE.txt)。扩展项目在本机读取这份源码 |
| AMD CPU 基础平台 | 改编文件、检测器和系统依赖见基础平台的 [THIRD_PARTY.md](https://github.com/swooshzq1012/geonemo-amd-cpu/blob/main/THIRD_PARTY.md) 和 [NOTICE](https://github.com/swooshzq1012/geonemo-amd-cpu/blob/main/NOTICE) |
| Console | [构建器](geoext/console_build.py)将基础平台中的上游参考应用复制到临时目录，增加页面和路由。生产构建保留上游 LICENSE、NOTICE 和第三方声明。若分发编译后的应用，需另行复核该产物的许可和署名 |
| Python 依赖 | [安装器](geoext/bootstrap.py)、[桥接锁文件](geoext/pilink/requirements.lock)、[场景锁文件](geoext/scene/requirements.lock)、[SAM 环境](geoext/lab/runtime.txt)、[SAM 3 环境](geoext/lab/sam3-runtime.txt)、[光谱编码器](geoext/lab/olmo-runtime.txt)、[质量](geoext/samples/quality-requirements.txt)、[Zarr](geoext/lab/zarr-runtime.txt)。不同环境分别使用精确版本或带摘要的锁文件 |
| Pi | [Node.js 22.22.0](https://nodejs.org/dist/v22.22.0/) 和 [Pi CLI](https://www.npmjs.com/package/@earendil-works/pi-coding-agent/v/1.8.0) 在本机按 [npm 锁文件](pi/package-lock.json)安装 |
| 可选语言与视觉服务 | 客户端支持已部署的 Qwen、[Pi 适配器](https://huggingface.co/harness-hub/Qwen4-35B-A3B-pi-adapted-GGUF)和 [FastFlowLM](https://github.com/FastFlowLM/FastFlowLM) 端点。驱动、语言模型和推理引擎由服务方单独管理 |

## 模型来源

[下载脚本](geoext/lab/prepare.py)指定模型版本，[导入程序](geoext/assets.py)按[文件清单](geoext/lab/pins.json)核对大小和摘要。使用其他版本时需要重新验证兼容性。

| 功能 | 固定来源 | `fetch` 参数 |
|---|---|---|
| SAM 2.1 | [facebook/sam2.1-hiera-tiny](https://huggingface.co/facebook/sam2.1-hiera-tiny/tree/de431c4043854a71d8101e17995dfe596bf101a5) | `sam` |
| SAM 3 | [facebook/sam3](https://huggingface.co/facebook/sam3/tree/3c879f39826c281e95690f02c7821c4de09afae7) | `sam3` 仅接受已获许可的本地快照，导入说明见[准备步骤](docs/setup.md#sam-3) |
| DINOv3 | [timm/vit_large_patch16_dinov3.sat493m](https://huggingface.co/timm/vit_large_patch16_dinov3.sat493m/tree/ce148bd5ed3de1eb75ebdccafcb2c280bb3e8f7c) | `dinov3`。复核原始模型和转换权重的条件 |
| OlmoEarth | [1.3 Base](https://huggingface.co/allenai/OlmoEarth-v1_3-Base/tree/9e9e918a369701c105dde7ef56789b0ff1d47f50)、[1.2 Nano](https://huggingface.co/allenai/OlmoEarth-v1_2-Nano/tree/e1f693ae2a7d5b57871a978e9d09e22d05206747) | `olmo13` 和 `encoders`，获取时保留随附声明 |
| TESSERA | [geotessera/TESSERA-V-2.0-2B-N](https://huggingface.co/geotessera/TESSERA-V-2.0-2B-N/tree/bd08c90bf56ca6a1e7609a395cd47115fa12f1d8) | `encoders` 获取 Nano 检查点和参考代码。运行前请审阅该版本的 `model.py` 与 `infer.py` |
| RemoteCLIP | [chendelong/RemoteCLIP](https://huggingface.co/chendelong/RemoteCLIP/tree/bf1d8a3ccf2ddbf7c875705e46373bfe542bce38) | `scene`，使用 [ViT-B/32 输入约定](geoext/scene/__init__.py) |
| OmniCloudMask | [NickWright/OmniCloudMask](https://huggingface.co/NickWright/OmniCloudMask/tree/66b606a7199bd80b499f8a871930a7d5c7ef94eb) | `quality`，用于质量估计 |

## 数据和参考案例

- [基础平台的来源清单](https://github.com/swooshzq1012/geonemo-amd-cpu/blob/main/THIRD_PARTY.md)列出五景 Sentinel-2、Sentinel-1 GRD、Clay 和 Maritime 的来源与署名。导出预览和报告时，请保留产品 ID、采集时间、坐标系、有效区域及来源标注。
- [EuroSAT](https://huggingface.co/datasets/torchgeo/eurosat/tree/68508cef507a0dca26a913adda91d5fc60b28d89) 与 [LEVIR-Ship](https://huggingface.co/datasets/duyle2408/LevirShipData/tree/8bb42dbb865466d02dbbd541e5c7b5b41da0e5f5) 来自对应分发版本。样本选择与摘要在[准备代码](geoext/lab/prepare.py)中。数据镜像、原始影像与标注可能有各自的条件。
- [Sen1Floods11](https://storage.googleapis.com/sen1floods11/v1.1/) 使用 v1.1 的验证划分。先导与扩充两组在本项目中分开登记。见[扩充集下载脚本](geoext/samples/prepare_flood.py)。
- [IGNF PASTIS-HD](https://huggingface.co/datasets/IGNF/PASTIS-HD/tree/094ef818db3e826ac5ed611cd2ca11106fac7ed3) 和 [CloudSEN12+](https://huggingface.co/datasets/isp-uv-es/CloudSEN12Plus/tree/2bcd2e9d1a16f8986e8eed6df893f92cd5bca155) 使用[固定版本和子集](geoext/samples/prepare_multi.py)。`pastis` 对应其中的 PASTIS-R 时序。
- 年度产品取自 [Source Cooperative](https://source.coop/)，[窗口读取器](geoext/lab/annual.py)中列出 OlmoEarth 1.3 与 TESSERA v1.1 的对象路径和解码方式。
- 参考案例由上游 Skill 脚本、本地复核与公开窗口组成。Sentinel-2 来自 [Earth Search](https://earth-search.aws.element84.com/v1/)，Sentinel-1 RTC 取自 [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc)，潮位数据来自 [NOAA CO-OPS](https://tidesandcurrents.noaa.gov/stationhome.html?id=9410660)。可核对[数据来源](geoext/cases/sources.py)和[锁定清单](geoext/cases/sources.lock.json)。
- [合成示例生成器](examples/demo_rgb.py)用程序绘制条纹图。仓库中的[测试记录](validation/ryzen-ai-max-395.json)保存汇总数值和版本摘要。
