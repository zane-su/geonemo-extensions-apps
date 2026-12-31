# Third-party software, models and datasets

**English** | [简体中文](docs/zh-CN/THIRD_PARTY.md)

[Home](README.md) · [Copyright notices](NOTICE) · [Project license](LICENSE)

The project's [MIT License](LICENSE) covers original code and documentation. The tables below identify external software, weights and data used during installation. Each component has its own terms for use and distribution.

The [README screenshots](docs/screenshots) come from the local task center and Pi Web. They show Sentinel-2 imagery near the Port of Long Beach, model outputs and a read-only query about existing jobs. Contains modified Copernicus Sentinel data (2026).

## Platform and runtime

| Component | Source and use |
|---|---|
| NVIDIA GeoNeMo | The CPU platform checks out the [pinned upstream revision](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/). See [Apache-2.0](LICENSES/Apache-2.0.txt) and the [NVIDIA NOTICE](LICENSES/NVIDIA-NOTICE.txt). The extensions read this local checkout |
| AMD CPU platform | See the platform's [THIRD_PARTY.md](https://github.com/zane-su/geonemo-amd-cpu/blob/main/THIRD_PARTY.md) and [NOTICE](https://github.com/zane-su/geonemo-amd-cpu/blob/v0.1.0/NOTICE) for adapted files, detectors and system dependencies |
| Console | The [builder](geoext/console_build.py) copies the upstream reference application from the platform to a temporary directory and adds pages and routes. The production build preserves the upstream LICENSE, NOTICE and third-party notices. Review the compiled application's licenses and attributions before redistribution |
| Python dependencies | [Installer](geoext/bootstrap.py), [bridge](geoext/pilink/requirements.lock), [scene retrieval](geoext/scene/requirements.lock), [SAM](geoext/lab/runtime.txt), [SAM 3](geoext/lab/sam3-runtime.txt), [spectral encoders](geoext/lab/olmo-runtime.txt), [quality checks](geoext/samples/quality-requirements.txt) and [Zarr](geoext/lab/zarr-runtime.txt). The environments use exact versions or lockfiles with hashes |
| Pi | [Node.js 22.22.0](https://nodejs.org/dist/v22.22.0/) and [Pi CLI](https://registry.npmjs.org/@earendil-works%2fpi-coding-agent/1.8.0) installed locally with the [npm lockfile](pi/package-lock.json) |
| Optional language and vision services | The clients support existing Qwen, [Pi adapter](https://huggingface.co/harness-hub/Qwen4-35B-A3B-pi-adapted-GGUF) and [FastFlowLM](https://github.com/ROCm/FastFlowLM) endpoints. The service operator manages the drivers, language models and inference engines separately |

## Terms for models and result images

This repository distributes integration code, screenshots and aggregate metrics. Obtain weights, source imagery and annotations separately as needed. Their licenses govern use and redistribution independently of the project's MIT License.

- **OlmoEarth** comes from the Allen Institute for AI (Ai2). The [OlmoEarth Artifact License](LICENSES/OlmoEarth.txt) covers 1.3 Base, 1.2 Nano and [1.3 annual embeddings](https://source.coop/olmoearth/olmoearth-v1-3-embeddings). The [Chinese](docs/screenshots/olmoearth-zh.png) and [English](docs/screenshots/olmoearth-en.png) heatmaps use Ai2 model features. Section 2 applies to these images and other covered derivatives. It prohibits military and defense applications, human surveillance and policing, and extraction of raw materials, including mining, oil and gas extraction and deforestation. Credit Ai2 when distributing artifacts or derivatives. Include the license or a link to it when distributing artifacts. Unless Ai2 approves otherwise in writing, include and require the same use restrictions in all downstream distributions of derivatives. See [sections 1–3](https://huggingface.co/allenai/OlmoEarth-v1_3-Base/blob/9e9e918a369701c105dde7ef56789b0ff1d47f50/LICENSE.txt).
- **SAM 3 and DINOv3** come from Meta. The examples use them for island segmentation and same-site retrieval respectively. Request access on the [Meta model page](https://huggingface.co/facebook/sam3), accept the [SAM License](LICENSES/SAM-3.txt) and import SAM 3 from a directory you have permission to use. Hashes verify file contents only. DINOv3 SAT-493M uses the timm conversion. See the [DINOv3 License](LICENSES/DINOv3.txt). Acknowledge the models in publications reporting results obtained with them. When distributing model materials or derivatives, follow the corresponding agreement and include a copy of the license.
- **SAM 2.1** uses the [Hiera Tiny checkpoint](https://huggingface.co/facebook/sam2.1-hiera-tiny/tree/de431c4043854a71d8101e17995dfe596bf101a5), whose model card lists Apache-2.0. This is the only segmentation checkpoint the README quick start needs.
- **TESSERA** lists the weights and embeddings under CC0 and the GeoTessera software under MIT. See the [project description](https://github.com/ucam-eo/geotessera) and [annual embeddings](https://source.coop/tessera/tessera). Local inference uses v2 Nano. Annual windows use v1.1-dclimate.
- **RemoteCLIP** [code](https://github.com/ChenDelong1999/RemoteCLIP/blob/main/LICENSE) uses Apache-2.0. The weights repository used here lists no separate weight license. **OmniCloudMask** uses edgenext_small and regnety_004 from 7.97 V4, both listed in the [author's MIT file inventory](https://huggingface.co/NickWright/OmniCloudMask/blob/66b606a7199bd80b499f8a871930a7d5c7ef94eb/LICENSES.md).

## Model sources

The [download script](geoext/lab/prepare.py) pins revisions. The [importer](geoext/assets.py) checks sizes and digests against the [manifest](geoext/lab/pins.json). Recheck compatibility before switching revisions.

| Model | Pinned source | `fetch` argument |
|---|---|---|
| SAM 2.1 | [facebook/sam2.1-hiera-tiny](https://huggingface.co/facebook/sam2.1-hiera-tiny/tree/de431c4043854a71d8101e17995dfe596bf101a5) | `sam` |
| SAM 3 | [facebook/sam3](https://huggingface.co/facebook/sam3/tree/3c879f39826c281e95690f02c7821c4de09afae7) | `sam3` accepts an authorized local snapshot only. See the [import steps](docs/setup.md#sam-3) |
| DINOv3 | [timm/vit_large_patch16_dinov3.sat493m](https://huggingface.co/timm/vit_large_patch16_dinov3.sat493m/tree/ce148bd5ed3de1eb75ebdccafcb2c280bb3e8f7c) | `dinov3`. See the [license shipped with the conversion](https://huggingface.co/timm/vit_large_patch16_dinov3.sat493m/blob/ce148bd5ed3de1eb75ebdccafcb2c280bb3e8f7c/LICENSE.md) |
| OlmoEarth | [1.3 Base](https://huggingface.co/allenai/OlmoEarth-v1_3-Base/tree/9e9e918a369701c105dde7ef56789b0ff1d47f50) and [1.2 Nano](https://huggingface.co/allenai/OlmoEarth-v1_2-Nano/tree/e1f693ae2a7d5b57871a978e9d09e22d05206747) | `olmo13` and `encoders`. Keep the accompanying notices |
| TESSERA | [geotessera/TESSERA-V-2.0-2B-N](https://huggingface.co/geotessera/TESSERA-V-2.0-2B-N/tree/bd08c90bf56ca6a1e7609a395cd47115fa12f1d8) | `encoders` fetches the Nano checkpoint and reference code. Review `model.py` and `infer.py` for this revision before running |
| RemoteCLIP | [chendelong/RemoteCLIP](https://huggingface.co/chendelong/RemoteCLIP/tree/bf1d8a3ccf2ddbf7c875705e46373bfe542bce38) | `scene` uses the [ViT-B/32 input conventions](geoext/scene/__init__.py) |
| OmniCloudMask | [NickWright/OmniCloudMask](https://huggingface.co/NickWright/OmniCloudMask/tree/66b606a7199bd80b499f8a871930a7d5c7ef94eb) | `quality` for quality estimation |

## Samples and annotations

| Key | Source and scope of terms |
|---|---|
| `eurosat` | A 100-image teaching subset of [TorchGeo EuroSAT](https://huggingface.co/datasets/torchgeo/eurosat/tree/68508cef507a0dca26a913adda91d5fc60b28d89). The distribution card lists MIT. Preserve Copernicus attribution when displaying satellite imagery |
| `levir` | Taken from a [LEVIR-Ship mirror](https://huggingface.co/datasets/duyle2408/LevirShipData/tree/8bb42dbb865466d02dbbd541e5c7b5b41da0e5f5). The [original authors](https://github.com/WindVChen/LEVIR-Ship) list MIT for code and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) for annotations. The original imagery is subject to the terms of the China Centre for Resources Satellite Data and Application. Credit annotation authors, link to the license and identify changes when reusing their work |
| `flood`, `floodplus` | Two selections from [Sen1Floods11 v1.1](https://storage.googleapis.com/sen1floods11/v1.1/catalog/catalog.json). The STAC license fields for the [source collection](https://storage.googleapis.com/sen1floods11/v1.1/catalog/sen1floods11_hand_labeled_source/collection.json) and [hand-labeled collection](https://storage.googleapis.com/sen1floods11/v1.1/catalog/sen1floods11_hand_labeled_label/collection.json) read `proprietary`. Confirm applicable terms with the provider, especially before redistributing human annotations. Treat original satellite data and manual labels separately |
| `pastis` | PASTIS-R time series from [IGNF PASTIS-HD](https://huggingface.co/datasets/IGNF/PASTIS-HD/tree/094ef818db3e826ac5ed611cd2ca11106fac7ed3). The distribution card lists Etalab-2.0. Retain the source and data update date |
| `cloudsen` | A sample from a pinned [CloudSEN12+](https://huggingface.co/datasets/isp-uv-es/CloudSEN12Plus/tree/2bcd2e9d1a16f8986e8eed6df893f92cd5bca155) revision. The distribution card lists CC0-1.0 |

Choose only the groups you need. For example, `python3 -B appctl.py fetch eurosat` downloads the teaching subset alone. The [custom RGB example](docs/data.md#import-your-own-rgb-images) uses locally generated striped images to test import.

## Imagery and reference cases

- The [platform inventory](https://github.com/zane-su/geonemo-amd-cpu/blob/main/THIRD_PARTY.md) lists sources and credits for the five Sentinel-2 scenes, Sentinel-1 GRD, Clay and Maritime. Preserve product IDs, acquisition times, coordinate systems, valid regions and source credits in exported previews and reports.
- The annual products come from [Source Cooperative](https://source.coop/). The [window reader](geoext/lab/annual.py) records object paths and decoding for OlmoEarth 1.3 and TESSERA v1.1.
- The reference cases combine upstream Skill scripts, local checks and public data windows. Sentinel-2 comes from [Earth Search](https://earth-search.aws.element84.com/v1/), Sentinel-1 RTC from [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc) and tide records from [NOAA CO-OPS](https://tidesandcurrents.noaa.gov/stationhome.html?id=9410660). See the [source definitions](geoext/cases/sources.py) and [lockfile](geoext/cases/sources.lock.json).
- The [synthetic example generator](examples/demo_rgb.py) draws striped images. The [test record](validation/ryzen-ai-max-395.json) contains aggregate measurements and version hashes.
