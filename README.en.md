# GeoNeMo Extensions & Apps

[中文](README.md) · [Setup](docs/setup.md) · [Architecture](docs/architecture.md) · [Example tasks](examples/README.md) · [Results](docs/validation.md)

Add five Earth observation models, a sample library and a task center to [GeoNeMo AMD CPU](https://github.com/swooshzq1012/geonemo-amd-cpu). Submit a job through the API or ask Pi to choose the tools. Open the job in the task center to inspect the source images, parameters, parent jobs and outputs.

Try [comparing two water masks](examples/README.md#3-用同一组选集比较光学与雷达). Ask Pi to select three low-cloud Sentinel-2 images with matching Sentinel-1 observations, then compare NDWI with a radar threshold. Both jobs link back to the selection so you can check which images contributed to each score.

## Run a segmentation job

First [set up the CPU platform](https://github.com/swooshzq1012/geonemo-amd-cpu/blob/main/docs/setup.md) on the same Linux machine. Run the full five-scene example and verify it with `python3 -B geoctl.py verify --full`. The extension uses the platform's Python environments, pinned GeoNeMo checkout and image files alongside its REST and MCP services.

Start in the parent directory of `geonemo-amd-cpu`. For a source-only check, stop after `source`. The remaining steps install the MCP client, SAM 2.1 dependencies and the extended Console. Pi and the language model are optional.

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

The following request selects one harbor patch from October 4, 2026. The `island_box` prompt derives a bounding box from the spectral bands and passes it to SAM.

```bash
curl --fail --silent --show-error \
  -H 'Content-Type: application/json' -H 'X-Earth-Client: api' \
  -d '{"target":"r6528_c9344","prompt":"island_box","dates":["2026-10-04"]}' \
  http://127.0.0.1:18103/v1/earth-packs/sam/runs
```

Look up the returned `id` in the [task center](http://127.0.0.1:13102/tasks). When the job reaches `succeeded`, compare the source image and the mask. Omit `dates` to process all five acquisitions. Run `python3 -B appctl.py stop` to stop the extension services.

## Choose a model

| Goal | Pack | Output |
|---|---|---|
| Retrieve similar scenes | DINOv3 SAT-493M | Ranked patches with dates and coordinates |
| Compare an outline across dates | SAM 2.1 Hiera Tiny | Masks, areas and boundaries |
| Segment by concept or box | SAM 3 | Instances and masks. Import an [authorized snapshot](docs/setup.md#sam-3) first |
| Compare multispectral features across a region | OlmoEarth 1.3 Base or 1.2 Nano | Per-date features, valid pixels and similarity maps. Base also supports joint encoding |
| Search across five optical acquisitions | TESSERA v2 Nano | One joint feature map and a similarity heatmap |

RemoteCLIP handles text queries such as “harbor” or “island”. For full-scene vessel candidates, use the CPU platform's Maritime detector. The task center can show candidates on both optical and radar imagery.

## Explore the data and tools

- The [data guide](docs/data.md) covers 546 samples from six benchmark subsets, reusable selections and custom RGB collections.
- The [Pi and MCP guide](docs/agent.md) describes how to connect a local Qwen service and review past work in read-only mode.
- [Examples](examples/README.md) include image matching, change detection and tide analysis. [Offline experiments](docs/experiments.md) cover pixel features and spatial indexing.
- [Measurements](validation/ryzen-ai-max-395.json) include negative results. In one labeled image with no water, SAM 3 marked 258,825 of 262,144 pixels as water.

The extension builds a separate Console. The commands `publish` and `examples --prepare` register data in the CPU platform. See [storage and writes](docs/architecture.md#数据写入位置). Detailed guides and the example conversations are in Chinese.

## Help and license

Open an [issue](https://github.com/swooshzq1012/geonemo-extensions-apps/issues) with the model, command, job state and a redacted error message. See [contributing](CONTRIBUTING.md) and [security](SECURITY.md).

Original contributions use [MIT](LICENSE). Obtain models, datasets and inference services separately. See [NOTICE](NOTICE) and [third-party sources](THIRD_PARTY.md).
