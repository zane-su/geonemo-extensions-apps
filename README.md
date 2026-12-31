<h1 align="center">
  <img src="https://repository-images.githubusercontent.com/1518127331/0a3f8d51-ade6-4638-bfa4-edd97ac00028" alt="GeoNeMo Extensions &amp; Apps" width="800">
</h1>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
  &nbsp; | &nbsp;
  <a href="#quick-start"><strong>Quick start</strong></a> ·
  <a href="#using-pi-agent">Pi Agent</a> ·
  <a href="#results-from-four-more-models">Model results</a> ·
  <a href="#models-and-data">Models and data</a>
</p>

Analyze satellite imagery locally with [GeoNeMo AMD CPU](https://github.com/zane-su/geonemo-amd-cpu). Use Pi Agent and MCP to run five Earth observation models and compare results in the task center.

The sample library lets you filter images by cloud cover and label availability. You can also submit jobs directly through the REST API without a language model.

**Docs** &nbsp; [Installation](docs/setup.md) · [Architecture](docs/architecture.md) · [Data](docs/data.md) · [Pi setup](docs/agent.md) · [Examples](examples/README.md) · [Test results](docs/validation.md)

## One island, five dates

We used SAM 2.1 to outline an island near the Port of Long Beach in five Sentinel-2 observations of patch `r6528_c9344`. The largest mask, on October 19, 2026, covered 533 pixels. At 10 m × 10 m per pixel, that corresponds to **5.33 hectares**.

![Task center showing the October 19 image and SAM 2.1 island mask side by side, with all five dates below](docs/screenshots/task-center-sam-en.png)

*The task center shows the original image beside the mask in green with a yellow outline. Use the date strip to switch observations or open the related OlmoEarth and TESSERA jobs that used these masks.*

## Quick start

Use [GeoNeMo AMD CPU v0.1.0](https://github.com/zane-su/geonemo-amd-cpu/tree/v0.1.0) with this extension release (`v0.1.0`). Both use [NVIDIA GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81).

[Install the CPU platform](https://github.com/zane-su/geonemo-amd-cpu/blob/main/docs/setup.md) on the same Linux host, process the five sample scenes and run `python3 -B geoctl.py verify --full`. The extension uses the platform's Python environments and local imagery.

Start in the parent directory of `geonemo-amd-cpu`. This example installs SAM 2.1, the MCP client and the task center. Pi and the language model are optional.

```bash
git clone --branch v0.1.0 https://github.com/zane-su/geonemo-extensions-apps.git
cd geonemo-extensions-apps
python3 -B appctl.py connect ../geonemo-amd-cpu
bash scripts/bootstrap.sh agent sam console
python3 -B appctl.py stage
python3 -B appctl.py fetch sam
python3 -B appctl.py start api console
```

Submit a segmentation job for the island. The `island_box` prompt uses spectral information to locate the island and supplies a bounding box to SAM. The request processes all five dates by default.

```bash
curl -fsS http://127.0.0.1:18103/v1/earth-packs/sam/runs \
  -H 'X-Earth-Client: api' \
  --json '{"target":"r6528_c9344","prompt":"island_box"}'
```

Find the returned `id` in the [task center](http://127.0.0.1:13102/tasks). Once the job finishes, switch between dates to compare each mask with its source image.

<details>
<summary>Reuse the masks with OlmoEarth and TESSERA</summary>

```mermaid
flowchart LR
    A["Sentinel-2<br/>5 dates"] --> B["SAM 2.1<br/>5 masks"]
    B --> C["OlmoEarth<br/>5 per-date maps"]
    B --> D["TESSERA<br/>1 joint map"]
```

[Download the full Sentinel-2 products](docs/setup.md#full-sentinel-2-products-and-maritime) for all five dates. Install the encoders and fetch the weights from the extension directory.

```bash
bash scripts/bootstrap.sh encoders
python3 -B appctl.py fetch olmo13 encoders
```

Replace `ep_...` with the ID of the completed SAM job. The `target` field selects the patch location and `region` selects the masks from that job.

```bash
SAM_ID='ep_...'
for model in olmoearth tessera; do
  curl -fsS "http://127.0.0.1:18103/v1/earth-packs/$model/runs" \
    -H 'X-Earth-Client: api' \
    --json "{\"target\":\"$SAM_ID\",\"region\":\"$SAM_ID\"}"
done
```

</details>

## Using Pi Agent

[Connect a local model](docs/agent.md) and select GeoNeMo mode in Pi Web. To start a new job, try this prompt.

> Use SAM 2.1 to outline the island in patch r6528_c9344. Show the five outlines in date order, estimate the area on each date and identify the largest mask.

For a finished job, enable read-only mode. Here Pi used `task_list` to find the segmentation job and `earth_result` to read the five measurements. The result card links back to the task center.

![Pi Web answering a read-only question about the largest SAM 2.1 mask and linking to the October 19 result](docs/screenshots/pi-agent-en.png)

## Results from four more models

OlmoEarth compares each date with the features inside the October 4 mask. TESSERA combines all five dates and uses the union of the masks as its reference region. Yellow indicates higher cosine similarity. Each heatmap has its own color scale.

| OlmoEarth 1.3 Base · Per date | TESSERA v2 Nano · All five dates |
|:---:|:---:|
| [![OlmoEarth image and cosine similarity map for October 19, with 533 reference cells](docs/screenshots/olmoearth-en.png)](docs/screenshots/olmoearth-en.png) | [![First observation and joint TESSERA similarity map, with 551 reference cells](docs/screenshots/tessera-en.png)](docs/screenshots/tessera-en.png) |
| October 19, one of five similarity maps | One joint map with the first image for reference |

We also used the October 4 patch to search the other dates at the same location and tested a text prompt on all five images.

| DINOv3 · Same-site retrieval | SAM 3 · Text prompt `island` |
|:---:|:---:|
| [![DINOv3 query from October 4 and its top match from October 14](docs/screenshots/dinov3-en.png)](docs/screenshots/dinov3-en.png) | [![SAM 3 produced a 531-pixel island mask on October 4](docs/screenshots/sam3-en.png)](docs/screenshots/sam3-en.png) |
| October 14 ranked first with cosine similarity 0.8963 | Only October 4 yielded a nonempty mask |

These examples use OlmoEarth by Ai2, TESSERA by the University of Cambridge team, and DINOv3 and SAM 3 by Meta. The OlmoEarth maps are subject to the [OlmoEarth Artifact License](LICENSES/OlmoEarth.txt), including the use restrictions in Section 2. See [model and dataset terms](THIRD_PARTY.md).

[View the five-scene experiment](docs/validation.md#1-five-scene-retrieval-and-model-composition)

## Models and data

| Model | Use |
|---|---|
| [DINOv3 SAT-493M](docs/skills.md#dinov3) | Find similar patches and their acquisition dates |
| [SAM 2.1 Hiera Tiny](docs/skills.md#sam-21) | Turn boxes into masks, outlines and area estimates |
| [SAM 3](docs/skills.md#sam-3) | Segment instances with English prompts or boxes. [Import authorized weights](docs/setup.md#sam-3) first |
| [OlmoEarth 1.3 Base](docs/skills.md#olmoearth) | Encode multispectral images separately or jointly. Version 1.2 Nano is also available |
| [TESSERA v2 Nano](docs/skills.md#tessera) | Combine five optical observations into one pixel embedding map |

You can also [import your own RGB images](docs/data.md#import-your-own-rgb-images) or download a selection of 546 samples from [six benchmark subsets](docs/data.md#six-benchmark-subsets).

[Seven example tasks](examples/README.md) · [Tool parameters](docs/skills.md) · [Pixel embeddings and spatial indexing](docs/experiments.md) · [Image quality filters](docs/data.md#choose-comparable-images)

## License

Contains modified Copernicus Sentinel data (2026).

Original contributions use the [MIT License](LICENSE). Obtain models and datasets separately under their respective licenses. See [third-party sources](THIRD_PARTY.md) and [NOTICE](NOTICE).

[Issues](https://github.com/zane-su/geonemo-extensions-apps/issues) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)
