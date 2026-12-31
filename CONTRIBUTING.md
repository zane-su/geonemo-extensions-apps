# Contributing to GeoNeMo Extensions & Apps

**English** | [简体中文](docs/zh-CN/CONTRIBUTING.md)

[Architecture](docs/architecture.md) · [Data conventions](docs/data.md) · [Pi tools](docs/agent.md) · [Test results](docs/validation.md)

## Where to contribute

This repository covers model Packs, data import, Pi tools and the task center. Submit changes to the Clay corpus, CPU dependencies, Milvus, upstream SDK integration or Maritime detectors to [GeoNeMo AMD CPU](https://github.com/zane-su/geonemo-amd-cpu). For changes spanning both interfaces, state the compatible platform version in the change description.

## Development guidelines

- **Models.** Follow the [SAM implementation](geoext/lab/sam_part.py) to add a `*_part.py` module. Define [input parameters](geoext/earth/contracts.py) and [register the model](geoext/earth/registration.py). Include readiness checks, an isolated inference environment, output validation and a matching Skill.
- **Data.** Preserve old sample versions. Distinguish missing labels, invalid labels, labeled images without targets and empty model predictions. Check whether dates from one site cross training, validation and test splits. For a new quality metric, document its denominator and how to interpret missing values.
- **MCP.** Give each tool one operation and return a job ID or result that another tool can use. Keep fixed sequences in regression tests and specific examples so Pi can choose its next action from the results. Add new tools to full mode by default. Review permissions before considering them for read-only mode.
- **UI.** Show running jobs, failures, denied access and missing or corrupt files. Keep sensors, source data, parent jobs and metric definitions beside the result. Use synthetic samples to reproduce small issues when possible.

## Before submitting

A fresh checkout supports `bash scripts/check.sh basic`. After installation, choose relevant cases from the [test guide](docs/validation.md). Stage your changes, then run these checks.

```bash
git diff --cached --check
bash scripts/check.sh source
```

In a Git working tree, `source` checks the staged snapshot. In a freshly unpacked source archive, it checks the whole tree. The validation record includes a hash of runtime code, dependency locks, Skills and tests. After changing those files, rerun the affected integration tests and use [snapshot.py](scripts/snapshot.py) to regenerate and review the results.

Before updating a README screenshot, check for personal information, job IDs, paths and credentials. Place reviewed PNG files in `docs/screenshots/`. From the repository root, run `LC_ALL=C sha256sum docs/screenshots/*.png > docs/screenshots.sha256`, then review the staged changes.

Describe the purpose of the change, affected interfaces, scenarios verified and tests you did not run. Original contributions use the [MIT License](LICENSE). Preserve source credits and notices when incorporating or adapting third-party code.
