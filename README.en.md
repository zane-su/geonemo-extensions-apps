# GeoNeMo Extensions & Apps

[中文](README.md) · [Installation](docs/setup.md) · [Architecture](docs/architecture.md) · [Examples](examples/README.md) · [Test results](docs/validation.md)

Add five Earth observation models, a sample library and a visual task center to [GeoNeMo AMD CPU](https://github.com/swooshzq1012/geonemo-amd-cpu). Submit jobs through the REST API or ask Pi Agent to choose and call tools over MCP.

## One island, five dates

We used SAM 2.1 to outline the same island near the Port of Long Beach in five Sentinel-2 scenes. Passing the segmentation job ID to OlmoEarth and TESSERA lets both models search for similar areas using the same masks. OlmoEarth produces a similarity map for each date. TESSERA combines all five observations into one map.

```mermaid
flowchart LR
    A["Sentinel-2<br/>5 dates"] --> B["SAM 2.1<br/>5 masks"]
    B --> C["OlmoEarth<br/>5 per-date maps"]
    B --> D["TESSERA<br/>1 joint map"]
```

Open either result in the task center to inspect the source images, model parameters and original segmentation job. [View the experiment](docs/validation.md#1-五景检索和模型组合).

## Quick start

[Install the CPU platform](https://github.com/swooshzq1012/geonemo-amd-cpu/blob/main/docs/setup.md) on the same Linux host, process the five sample scenes and run `python3 -B geoctl.py verify --full`. The extension uses the platform's Python environments and local imagery.

Start in the parent directory of `geonemo-amd-cpu`. This example installs SAM 2.1, the MCP client and the task center. Pi and the language model are optional.

```bash
git clone https://github.com/swooshzq1012/geonemo-extensions-apps.git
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

The largest mask in our run covered 533 pixels on **October 19, 2026**. At 10 m × 10 m per pixel, that corresponds to about **5.33 hectares**.

<details>
<summary>Reuse the masks with OlmoEarth and TESSERA</summary>

[Download the full Sentinel-2 products](docs/setup.md#完整-sentinel-2-产品与-maritime) for all five dates. Install the encoders and fetch the weights from the extension directory.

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

[Connect a local model](docs/agent.md), select GeoNeMo mode in Pi Web and try the same task in natural language.

> Use SAM 2.1 to outline the island in patch r6528_c9344. Show the five outlines in date order, estimate the area on each date and identify the largest mask.

## Models and data

| Model | Use |
|---|---|
| [DINOv3 SAT-493M](geoext/earth/skills/geonemo-dinov3/SKILL.md) | Find similar patches and their acquisition dates |
| [SAM 2.1 Hiera Tiny](geoext/earth/skills/geonemo-sam/SKILL.md) | Turn boxes into masks, outlines and area estimates |
| [SAM 3](geoext/earth/skills/geonemo-sam3/SKILL.md) | Segment instances with English prompts or boxes. [Import authorized weights](docs/setup.md#sam-3) first |
| [OlmoEarth 1.3 Base](geoext/earth/skills/geonemo-olmoearth/SKILL.md) | Encode multispectral images separately or jointly. Version 1.2 Nano is also available |
| [TESSERA v2 Nano](geoext/earth/skills/geonemo-tessera/SKILL.md) | Combine five optical observations into one pixel embedding map |

You can also [import your own RGB images](docs/data.md#接入自己的-rgb-数据) or download a selection of 546 samples from [six benchmark subsets](docs/data.md#已验证的六个集合).

[Seven example tasks](examples/README.md) · [Pixel embeddings and spatial indexing](docs/experiments.md) · [Image quality filters](docs/data.md#怎样选出可比较的影像)

## License

Original contributions use the [MIT License](LICENSE). Obtain models and datasets separately under their respective licenses. See [third-party sources](THIRD_PARTY.md) and [NOTICE](NOTICE).

[Issues](https://github.com/swooshzq1012/geonemo-extensions-apps/issues) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)
