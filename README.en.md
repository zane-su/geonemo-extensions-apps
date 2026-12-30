# GeoNeMo Extensions & Apps

[中文](README.md) · [Architecture](docs/architecture.md) · [Setup](docs/setup.md) · [Data](docs/data.md) · [Pi and MCP](docs/agent.md) · [Examples](examples/README.md) · [Validation](docs/validation.md)

A community extension for a local GeoNeMo workstation. Pair a user question with real imagery, let Pi choose compatible tools, then inspect the inputs, parent jobs and results in a dedicated task center. Detailed documentation and example conversations are in Chinese.

## Two repositories on one host

The companion project `geonemo-amd-cpu` supplies the pinned [NVIDIA GeoNeMo source](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/), CPU and service environments, five Sentinel-2 acquisitions, Clay retrieval, platform Catalog, GKB, read-only HTTP MCP and optional Maritime execution. Tested against platform commit `003e3707ebce7547dd80711d11aba3eb58dedb4d`.

This repository supplies the extension API, MCP adapters, seven additional Skills, a sample registry, Pi Web, a separately built Console and downstream analyses. Both checkouts need access to the same machine. The extension reads selected local files and uses platform APIs. It does not need platform database credentials. The platform can run independently.

| Goal | Implementation |
|---|---|
| Retrieve 128 × 128 chips | DINOv3 SAT-493M, RemoteCLIP text and image search, optional local visual review |
| Segment a target | SAM 2.1 prompts and SAM 3 concepts or boxes |
| Compare multispectral or temporal features | OlmoEarth 1.3 Base, optional 1.2 Nano, TESSERA v2 Nano |
| Build reusable sample selections | Six versioned subsets, quality filters, Sentinel-1 and Sentinel-2 series, fixed evaluation splits |
| Review results | Parent jobs, overlays, metrics, vessel reports, change analysis, EO/SAR overlap and water-level anomalies |

## Quick start

Only Bash, Python 3.12 and Git are needed for source checks in a clean checkout or source archive.

```bash
bash scripts/check.sh basic
bash scripts/check.sh source
python3 -B appctl.py links
```

For a live test, finish the CPU platform setup with the full five-date dataset and running services first. Use the following commands from this repository on Ubuntu x86-64 with a systemd user session. Read the [third-party notes](THIRD_PARTY.md) before downloading dependencies or models.

```bash
python3 -B appctl.py connect ../geonemo-amd-cpu
python3 -B appctl.py doctor
bash scripts/bootstrap.sh agent sam console
python3 -B appctl.py stage
python3 -B appctl.py fetch sam
python3 -B appctl.py start api console
curl --fail --silent --show-error \
  -H 'Content-Type: application/json' -H 'X-Earth-Client: api' \
  -d '{"target":"r6528_c9344","prompt":"island_box","dates":["2026-10-04"]}' \
  http://127.0.0.1:18103/v1/earth-packs/sam/runs
```

Look up the returned `id` in the [task center](http://127.0.0.1:13102/tasks). Use `python3 -B appctl.py stop` to stop the extension services. The upstream Console remains separate. Additional installation groups, model access and data requirements are described in [setup](docs/setup.md). Only import SAM 3 from an authorized local snapshot.

Pi, language models and the vision endpoint are optional. The Pi bridge exposes scoped tools. In read-only mode it cannot submit jobs, initiate detections or cancel them. Use the explicit read-only switch when reviewing prior jobs. See [Pi configuration](docs/agent.md). The commands `publish` and `examples --prepare` write to the companion platform. New Maritime detections run in the companion platform.

## Validation and limits

Replayed on a Ryzen AI Max+ 395 with 128 GB unified memory. GeoNeMo inference ran on the CPU. Separate loopback services used the Radeon 8060S for Qwen. Tests covered 910 chips, 546 samples across six subsets, both vessel detectors, two-turn Pi requests and browser rendering. [Aggregate results](validation/ryzen-ai-max-395.json) include weak baselines and a false-positive SAM 3 water mask. These checks do not establish general model accuracy or representative throughput. The local pixel store is an offline experiment.

Source only. Datasets, trained weights, application builds, model servers, credentials and user conversations are excluded. Original code is under [MIT](LICENSE). Third-party components retain their own terms. See [NOTICE](NOTICE), [security scope](SECURITY.md) and [contributing](CONTRIBUTING.md).
