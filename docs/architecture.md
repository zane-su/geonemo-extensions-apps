# How the extensions connect to GeoNeMo

**English** | [简体中文](zh-CN/architecture.md)

[Home](../README.md) · [Installation](setup.md) · [Data and quality](data.md) · [Agent interfaces](agent.md)

[GeoNeMo AMD CPU](https://github.com/zane-su/geonemo-amd-cpu) manages the image catalog, Clay retrieval, the geographic knowledge base (GKB) and Maritime vessel detection. The extensions run a separate API and Console for sample versions, five models, Pi integration and job review.

Install both projects on the same host. The APIs carry queries and job status. Local files provide the Python environments and source pixels, so multispectral inference also needs filesystem access to the platform installation.

```mermaid
flowchart TB
  subgraph Ext["GeoNeMo Extensions & Apps"]
    Pi["Pi Web or CLI"] --> Agent["Pi Agent and Skills"]
    Agent --> Tools["Extension MCP · stdio"]
    Tools --> API["Extension API · 18103"]
    API --> Jobs["Model and sample jobs"]
    Samples["Sample library and quality checks"] --> Jobs
    Jobs --> Files["Job records, imagery and features"]
    Tools --> Reports["Text-to-image search, analyses and vessel reports"]
    UI["Extension Console · 13102"] --> API
    UI --> Files
    UI --> Reports
  end
  subgraph Core["GeoNeMo AMD CPU"]
    Reads["Read-only MCP · 18202"] --> REST["Toolkit REST · 18102"]
    Maritime["Maritime MCP · stdio"] --> REST
    REST --> Services["Catalog, Clay retrieval, GKB and detectors"]
    Local["Patches, SAFE products and Python environments"]
  end
  Agent --> Reads
  Tools --> Maritime
  Reports --> Reads
  Reports --> REST
  UI --> REST
  Samples -. "Optional preview registration" .-> REST
  Local --> Jobs
```

## Components and interfaces

| Source | What it provides |
|---|---|
| [NVIDIA GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81) | The upstream [architecture](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/index.md) supplies Part registration, the SDK, Skills, MCP, the reference Console, example scripts and the [Maritime](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime) report renderer |
| [CPU platform `003e370`](https://github.com/zane-su/geonemo-amd-cpu/tree/003e3707ebce7547dd80711d11aba3eb58dedb4d) | The revision used during testing. It provides the five scenes and their patches, Clay vectors, Milvus, PostgreSQL, the Catalog, the GKB and optional full-scene Sentinel-1 and Sentinel-2 detection |
| Extensions | [Connection and data access](../geoext/platform.py), [inference queue](../geoext/service.py), [samples and quality checks](../geoext/samples/), [Pi adapter](../geoext/pilink/), [task pages](../geoext/console/) and the models below |

`CORE` is the platform root, which defaults to `../geonemo-amd-cpu`. The `appctl.py connect` command saves the path in `local/platform.json`. On load, the extensions check the NVIDIA commit and inspect tracked files for local modifications. Use `/v1/discovery` on the extension API to inspect the five model registrations.

| Endpoint or path | Used by | Contents |
|---|---|---|
| `127.0.0.1:18102/v1` | Extension services and task center | Catalog, media, detection status and results, existing GKB records |
| `127.0.0.1:18202/mcp` | Pi's `core` connection and local tools | Eight read-only tools. The five-scene corpus is `s2-sample-amd` and the development catalog is `preview-imagery` |
| `maritimectl.py mcp` | Pi's vessel tools | Products, detection, status, results, reports and restricted cancellation for `maritime-amd` |
| `CORE/geonemo` | Installer and example programs | Upstream source checkout, Skills, Console and example scripts |
| `CORE/local/geo` | Models and report generators | CPU and service interpreters, uv, patches, previews, complete products and detection records |
| `127.0.0.1:18103/v1` | Extension MCP and Console | Model discovery, sample search, job submission, status and files |
| `127.0.0.1:13102` and `127.0.0.1:17861` | Local browser | Extension Console and Pi Web. The platform's reference Console uses `13101` |

## How models register and share results

Each [`*_part.py`](../geoext/lab/) implements `register(registry)`. [`registration.py`](../geoext/earth/registration.py) lists the model modules. [`service.py`](../geoext/service.py) loads them using the upstream `load_parts(..., strict=True)`. All five models share parameter validation, job directory conventions and file checks. Sample and job queries use common routes. The standalone CLI uses [`parts.yaml`](../geoext/lab/parts.yaml) to register model commands under `lab`.

| Pack | Inputs and computation | How to reuse a result |
|---|---|---|
| [SAM 2.1](../geoext/lab/sam_part.py) | [Hiera Tiny](../geoext/lab/segment.py) takes RGB imagery and a pixel bounding box. Spectral rules or a previous mask can supply the box | Each date produces a mask, area and vector outline. Pass the job ID to use those regions for feature extraction |
| [SAM 3](../geoext/lab/sam3_part.py) | Accepts [concept or box prompts](../geoext/lab/sam3.py) and an optional date filter. Retains empty masks and instance scores | Use `sample_segment` for benchmark samples. Ground-truth boxes are for evaluation only |
| [DINOv3](../geoext/lab/dinov3_part.py) | The [SAT-493M gallery](../geoext/lab/harbor.py) stores 910 vectors of 1,024 dimensions and the corresponding patches. Each query re-encodes the reference image | Rank across dates at the same location or across locations. Refer to a match as `ep_…:<rank>` and supply the observation date separately |
| [OlmoEarth](../geoext/lab/olmoearth_part.py) | [Read multispectral data](../geoext/lab/chip.py) and [encode it](../geoext/lab/encoders.py). Version 1.3 Base supports per-date or joint encoding on a 10 m grid. Version 1.2 Nano uses a 40 m grid | Retrieve 128-dimensional features, valid-pixel masks and cosine similarity maps relative to a query region |
| [TESSERA](../geoext/lab/tessera_part.py) | v2 Nano fuses five Sentinel-2 optical observations of one location | Query one joint set of 128-dimensional features on a 10 m grid using the union of the regions. Use OlmoEarth when you need a separate result per date |

### Find imagery from a description

[RemoteCLIP](../geoext/scene/) uses `retrieval_list_corpora` and `retrieval_list_artifacts` to verify dates, rows, columns, source products, pixel scales and centers for all 910 patches. NumPy ranks their 512-dimensional vectors locally by exact cosine similarity. A vision service can review the candidates. Clay, DINOv3 and RemoteCLIP use separate indexes. Compare rankings or retrieval metrics across models.

### Go from a patch to a full-scene vessel report

Use the date and product name to locate the source scene. The [Maritime adapter](../geoext/pilink/maritime.py) checks the sensor and provenance, requests a detection or reads existing results from the platform, and checks paginated responses against the CPU job outputs. The [upstream renderer](../geoext/maritime/render.py) creates the report. The extensions export [overlays and candidate tables](../geoext/maritime/export.py) for a common port boundary. Port counts come from the coordinates of full-scene candidates.

## Compare water masks on the same samples

To compare optical and radar masks, Pi can save a versioned selection of low-cloud samples and pass its job ID to both methods. Pi decides which tools to use and whether to continue based on the question and each result.

```mermaid
sequenceDiagram
  participant P as Pi
  participant M as Extension MCP
  participant E as Extension API
  participant W as CPU worker
  participant C as Task center
  P->>M: Find collections, quality fields and methods
  M->>E: sample_catalog
  E-->>M: Sensors, versions and splits
  M-->>P: Available filters
  P->>M: sample_quality
  M->>E: Submit filters
  E->>W: Pin the version and select samples
  W-->>E: Selected samples and quality layers
  E-->>M: Selection job ID
  M-->>P: Reusable selection
  loop Run NDWI and VV separately
    P->>M: sample_water with the same selection ID
    M->>E: Check parent, version and inputs
    E->>W: Extract water
    W-->>E: Save masks and statistics
    E-->>M: Child job and evaluation
    M-->>P: Tool result
  end
  C->>E: Read jobs and associated files
  E-->>C: Images, quality layers, masks and metrics
```

## How the task center collects results

The [extension service](../geoext/earth/api.py) saves `task.json`, `result.json` and output files under `local/geo/lab/runs/ep_…/`. The single-host queue accepts up to 10 jobs and runs one CPU subprocess at a time. Each job has a 1,200-second timeout. If a worker terminates unexpectedly, the next read of the unfinished job reports a failure.

The [extension Console](../geoext/console_build.py) builds on a copy of the upstream UI. [`/tasks/feed`](../geoext/console/tasks/feed/route.ts) combines extension jobs, [vessel jobs](../geoext/console/tasks/ships.ts) and [analysis reports](../geoext/console/tasks/cases.ts). The `skipped` field flags unreadable records. The `gkbComplete` field indicates whether the [GKB links](../geoext/console/tasks/services.ts) are complete. Only existing records with an exact job ID match appear as linked GKB entries.

| Identifier | Meaning |
|---|---|
| `ep_…` | Extension job ID. Open `/tasks?run=<ID>` for details |
| `eg_…` or `batch` | A group of calls. Inspect `parents` for actual data dependencies |
| UUID | Maritime detection job ID |
| Run timestamp and analysis type | Index for change detection, matching and tide reports |

Sample previews and time series appear at `/tasks/samples`. Pi chat and the gallery display text-to-image search results. Standalone `lab` commands, annual products and pixel caches write local experiment files.

## Where data is written

| Operation | Destination |
|---|---|
| `connect`, `bootstrap.sh`, `stage`, `fetch`, `ingest`, `gallery`, `scene` | The extensions' `local/` directory. Staging stops if existing patches differ from the platform copies |
| `appctl.py publish` | PNG files in the platform's `local/geo/data/media/bench-…` and metadata in the Catalog. Raw arrays and receipts stay in the extensions directory |
| `appctl.py examples --prepare` | Case windows and tide data in the extensions directory, example images in the platform media directory and `amd-examples-v1` in the Catalog |
| Maritime detection | The platform stores jobs, states and candidates. The extensions store links and figures |
| Models, samples and Pi | Inputs, layers, selections, results, sessions and configuration in the extensions directory |
| `pixels`, `coverage`, `maritime` | Experiment summaries and reports in the extensions directory. The pixel cache uses SQLite and Zarr |

`appctl.py stop` stops only the extension services launched from this directory. The CPU platform and the language model have separate lifecycle controls.
