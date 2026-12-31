# Install the extensions and reproduce the examples

**English** | [简体中文](zh-CN/setup.md)

[Home](../README.md) · [Architecture and interfaces](architecture.md) · [Data import](data.md) · [Pi configuration](agent.md) · [Test results](validation.md)

## Compatible versions

| CPU platform | Extensions and task center | NVIDIA GeoNeMo |
|---|---|---|
| [`geonemo-amd-cpu v0.1.0`](https://github.com/zane-su/geonemo-amd-cpu/tree/v0.1.0) | [`geonemo-extensions-apps v0.1.0`](https://github.com/zane-su/geonemo-extensions-apps/tree/v0.1.0) | [`d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81) |

Clone both projects into the same empty parent directory and install them in the order below. If the CPU platform is already installed, clone only the extensions project.

```bash
git clone --branch v0.1.0 https://github.com/zane-su/geonemo-amd-cpu.git
git clone --branch v0.1.0 https://github.com/zane-su/geonemo-extensions-apps.git
```

## 1. Prepare the CPU platform

We tested these steps on Ubuntu 24.04 x86_64 with system Python 3.12, Bash, Git, curl and a systemd user session. Use a regular account. Both projects run on the same machine. The extensions reuse the platform's Python environments and install additional dependencies under their own `local/` directory.

```text
work/
├── geonemo-amd-cpu/           CPU platform
│   ├── geonemo/               Pinned NVIDIA source
│   ├── geoctl.py
│   ├── maritimectl.py
│   └── local/geo/             CPU and service environments, base data
└── geonemo-extensions-apps/   Extensions
    ├── appctl.py
    ├── geoext/
    └── local/                 Created during installation
```

Check the system and disk requirements in the [CPU installation guide](https://github.com/zane-su/geonemo-amd-cpu/blob/main/docs/setup.md). For an existing installation, run `python3 -B geoctl.py status` and `python3 -B geoctl.py verify --full` from `geonemo-amd-cpu/`, then skip to step 2. For a new installation, start in the `work/` directory shown above.

```bash
cd geonemo-amd-cpu
bash scripts/bootstrap.sh cpu
bash scripts/produce.sh --full
bash scripts/bootstrap.sh services
python3 -B geoctl.py init
python3 -B geoctl.py verify --full
cd ../geonemo-extensions-apps
```

The extensions need the 910 patches, RGB previews and Clay vectors from `--full`. The `--smoke` run encodes just 16 patches. The extensions build their own Console, so the upstream Console is optional.

## 2. Connect and install

From here on, run commands in `geonemo-extensions-apps/` unless a step specifies another directory. The `connect` command writes the platform path to `local/platform.json`. Each extension working directory uses one set of platform data. Use a separate working directory for a different dataset.

```bash
bash scripts/check.sh basic
python3 -B appctl.py connect ../geonemo-amd-cpu
python3 -B appctl.py doctor
python3 -B appctl.py links
bash scripts/bootstrap.sh agent models console
python3 -B appctl.py stage
```

| Installation group | What it provides |
|---|---|
| `agent` | A separate MCP 1.x client and bridge environment. The base services continue to use MCP 2.x |
| `models` | Python dependencies for `sam sam3 encoders quality scene`. Download weights with `fetch` in step 3 |
| `annual` | Additional Zarr I/O dependencies for annual product windows and offline pixel reuse experiments |
| `console` | A verified Node.js installation and a copy of the pinned upstream Console with the extension pages. The installer runs Vitest, builds the production bundle and collects third-party notices |
| `pi` | A lockfile-based Pi CLI installation and two independent local agent configurations. See the [Pi guide](agent.md) to connect a model endpoint |

For SAM 2.1 alone, follow the smaller [quick start](../README.md#quick-start). The `stage` command checks the five scenes and patch locations, copies arrays, metadata and RGB previews, and derives auxiliary spectral information. On a repeat run it stops if an existing file differs from the source.

## 3. Prepare models and data

Review the [model and dataset terms](../THIRD_PARTY.md) and choose the download groups you need. These commands prepare five-scene retrieval, segmentation, multispectral encoding and six benchmark subsets. SAM 3 requires a separate weight import.

```bash
python3 -B appctl.py fetch scene dinov3 sam olmo13 encoders quality
python3 -B appctl.py scene
python3 -B appctl.py gallery
python3 -B appctl.py basemap
python3 -B appctl.py fetch eurosat levir flood floodplus pastis cloudsen
python3 -B appctl.py ingest
python3 -B appctl.py check
```

- `scene` builds the RemoteCLIP gallery and `gallery` builds the DINOv3 gallery. `basemap` generates five base images from the platform's SAFE products and compares all 910 RGB previews pixel by pixel. To have a model review text-to-image matches, [configure a vision endpoint](agent.md).
- `ingest` uses the CPU to generate PNGs, NPZ files, retrieval vectors, quality metrics and version manifests. Try `ingest eurosat` first. Importing all six collections requires both retrieval models and OmniCloudMask. Download `flood` before preparing the extended Sen1Floods11 set.
- On the test machine the six raw subsets used about 2.0 GiB, their active versions 1.1 GiB and `lab/weights` 5.3 GiB. Allow additional space for RemoteCLIP, dependency caches, builds, platform data and job outputs.
- To browse the samples from the CPU platform, use `publish` to [register them in the GeoNeMo Catalog](data.md#register-samples-in-the-geonemo-catalog). You can skip this step when querying the local sample library through MCP alone.

### SAM 3

For segmentation with English concept prompts, obtain access to the [Meta SAM 3 snapshot](https://huggingface.co/facebook/sam3/tree/3c879f39826c281e95690f02c7821c4de09afae7) and download it. Set `SAM3_DIR` to the local snapshot directory. Import copies just the nine files listed in [pins.json](../geoext/lab/pins.json) and verifies the size and SHA-256 of each. Skip this step for other models.

```bash
python3 -B appctl.py fetch --sam3-dir "${SAM3_DIR:?Set SAM3_DIR to the local SAM 3 snapshot}" sam3
python3 -B appctl.py fetch --check sam3
```

### Full Sentinel-2 products and Maritime

OlmoEarth and TESSERA use the 10 m, 20 m and 60 m bands and the scene classification layer (SCL) for all five dates. The Clay example downloads only a subset of these files. In `geonemo-amd-cpu/`, use the Maritime downloader to complete the products. For multispectral inference alone, return to the extensions directory after `check`.

```bash
python3 -B maritimectl.py prepare
python3 -B maritimectl.py check
```

For vessel detection, continue in `geonemo-amd-cpu/`. The `enable` command switches the API configuration and registers the products. Full-scene inference uses substantial CPU and memory, so let other compute jobs finish first.

```bash
python3 -B maritimectl.py enable
python3 -B maritimectl.py health
python3 -B maritimectl.py run s2-20261024
python3 -B maritimectl.py run s1-20261020
```

Back in `geonemo-extensions-apps/`, pass the IDs of the completed products to generate previews and reports. If only one scene has finished, pass just that ID. The build temporarily stages the required full-resolution bands in the extensions directory.

```bash
python3 -B appctl.py maritime s2-20261024 s1-20261020
```

## 4. Start and inspect the services

```bash
python3 -B appctl.py start api console
python3 -B appctl.py status
curl --fail --silent --show-error http://127.0.0.1:18103/v1/discovery
curl --fail --silent --show-error http://127.0.0.1:13102/tasks/feed
```

| What to inspect | Local links |
|---|---|
| Jobs, source imagery, model layers and related jobs | [Task center](http://127.0.0.1:13102/tasks) |
| Samples and time series | [Sample library](http://127.0.0.1:13102/tasks/samples) |
| Models, parameters and Skills | [Tools and Skills](http://127.0.0.1:13102/skills-tools) · [Pack catalog JSON](http://127.0.0.1:18103/v1/earth-packs/catalog) |
| Once Pi is running | [Chat](http://127.0.0.1:17861/) · [Gallery](http://127.0.0.1:17861/scenes) · [Vessel review](http://127.0.0.1:17861/maritime/) · [Analysis reports](http://127.0.0.1:17861/examples) |

Keep both the API and the extension Console running during `acceptance`. The integration tests read source and result images from the task center.

`start` launches the systemd user units for the current working directory. For diagnostics, check `local/geo/logs/` and the job's `worker.log`. Without systemd, run `python3 -B appctl.py serve api`, `python3 -B appctl.py serve console` and `python3 -B appctl.py serve pi` in separate terminals. Manage each foreground process in its own terminal. Restart the Console unit after rebuilding it.

### Stop the extensions

```bash
python3 -B appctl.py stop
```

`stop` manages services for the current extension directory only. The extension API refuses to stop while jobs are queued or running. See [restoring the base configuration and stopping the platform](https://github.com/zane-su/geonemo-amd-cpu/blob/main/docs/setup.md#export-results-and-stop-services) for the other services.

## 5. Run the three reference cases and optional experiments

```bash
python3 -B appctl.py examples --prepare --example match
python3 -B appctl.py examples --example all
bash scripts/check.sh cases
```

The first `--prepare` run needs access to the Sentinel data sources and NOAA. It verifies the input hashes, prepares dependencies for the upstream scripts and registers three windows in the platform Catalog. A checksum mismatch stops preparation. The default tests recompute all three cases on the CPU without a vision service. If the archive contains a vision result, the checks also verify that it belongs to the input images. See the [case examples](../examples/README.md#7-review-change-detection-optical-and-sar-matching-and-tide-anomalies) for the metrics.

To require a visual review of the two change-detection images, [configure a vision endpoint](agent.md), then run the two commands below. The first requires a successful model call on this run. The second checks the saved result and fails if the vision evidence is missing.

```bash
python3 -B appctl.py examples --example all --require-vision
bash scripts/check.sh cases --require-vision
```

### Annual products and pixel features

```bash
bash scripts/bootstrap.sh annual
python3 -B appctl.py annual olmoearth tessera
python3 -B appctl.py lab --help
python3 -B appctl.py pixels
```

`annual` reads small windows from public annual products for 2024 and 2025 by default. Run a successful 10 m feature job before using `pixels`. See the [offline experiments](experiments.md).

## 6. Offline installation and troubleshooting

Set `GEO_CACHE` to the `local/geo` directory of an existing deployment. You can reuse matching models and samples by group. Use the separate import above for SAM 3. Job history, databases, chats and keys stay in the original directory.

```bash
CPU_OFFLINE=1 python3 -B appctl.py fetch --from-geo "${GEO_CACHE:?Set GEO_CACHE to the cache root}" \
  scene dinov3 sam olmo13 encoders quality eurosat levir flood floodplus pastis cloudsen
python3 -B appctl.py fetch --check scene dinov3 sam olmo13 encoders quality eurosat levir flood floodplus pastis cloudsen
```

`CPU_OFFLINE=1` tells the installer and downloader to use local caches. An offline installation also needs the uv cache, Node.js packages, npm cache and upstream source. This flag leaves the operating system's network permissions unchanged.

| Symptom | What to check |
|---|---|
| Missing platform or revision mismatch | Run `doctor` and check the platform path and upstream commit. Run `git status` in the upstream checkout to see local changes |
| The page loads but a model is unavailable | `/v1/discovery` is a lightweight readiness check. Check the weights, galleries, full products and the job's `worker.log`. Run `fetch` after `bootstrap` to obtain the weights |
| Empty sample library | Run `ingest` and `check` from the extensions directory. Confirm the library has an active version |
| Chat is unavailable or the inference backend is waiting | Check the [Pi configuration](agent.md), Pi dependencies, service ports, key file permissions and model alias |
| Startup fails or a request returns 403 | Verify that services use the same working directory and local addresses, and check for port conflicts. POST requests require the `default` project and a supported client identifier |
| No extension jobs in the reference Console | Open the [extension task center](http://127.0.0.1:13102/tasks). The reference Console uses port 13101 |
