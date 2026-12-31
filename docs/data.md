# Imagery, sample versions and quality

**English** | [简体中文](zh-CN/data.md)

[Home](../README.md) · [Model integration](architecture.md) · [Experiments](experiments.md)

## Choose the right input

To segment a harbor patch over five dates, call `earth_sam` with a site ID. To segment a Sen1Floods11 image, call `sample_segment` with a sample ID. Continue to use that sample ID for inference after registering the sample in the Catalog.

| Input | How to identify it | Storage | Common tools |
|---|---|---|---|
| Five dates over the ports of Los Angeles and Long Beach | Product, date, top-left pixel row and column, patch size | The platform stores SAFE products and Clay vectors. The extensions use `stage` to import 910 RGB previews, patch arrays, metadata and checksums | `earth_sites`, `similar_chips`, `scene_search`, `scene_view` and the five `earth_*` models |
| Full product or example window | Catalog collection, record and asset IDs | The platform's `maritime-amd` collection contains full Sentinel-1 and Sentinel-2 products. `amd-examples-v1` registers the three case windows | Vessel catalog and detection tools, `geonemo_example` |
| Benchmark and custom samples | `dataset + version + sample_id` | The extension registry at `local/geo/lab/registry/` stores versions, previews, labels, time series, quality metrics and retrieval features. Catalog registration is optional | `sample_catalog`, `sample_search`, `sample_profile`, `sample_quality` and sample inference tools |

## Six benchmark subsets

| Key | Samples | Valid labels | Split and source | Use cases |
|---|---:|---:|---|---|
| `eurosat` | 100 | 100 | EuroSAT100, 60 training, 20 validation, 20 test | Compare DINOv3 and RemoteCLIP for land-cover retrieval |
| `levir` | 12 | 12 | LEVIR-Ship, one positive and one negative sample from each of 6 source scenes | Hold out one scene at a time for small-object candidate selection |
| `flood` | 6 | 5 | Pilot subset from the Sen1Floods11 validation split | Inspect invalid labels and difficult images |
| `floodplus` | 83 | 81 | Same validation list, excluding the 6 pilot samples | Compare NDWI, VV and segmentation on the same selection |
| `pastis` | 160 | 160 | PASTIS-R from IGNF PASTIS-HD, 40 sites × 4 quarters, 96 training, 32 validation, 32 test | Read full optical and ascending/descending radar series to study crops and sampling gaps |
| `cloudsen` | 185 | 185 | CloudSEN12+, 37 sites × 5 dates, 90 validation, 95 test | Compare expert masks with cloud estimates and investigate errors |
| **Total** | **546** | **543** | Six local subsets | Counts refer to browsable samples |

`size` counts browsable samples. For all observations in a time series, see `timeseries.observations`. For example, the 160 PASTIS-R previews represent 40 sites. A valid label means that evaluation is possible. The labeled area may contain no water or targets. See [third-party sources](../THIRD_PARTY.md) for collection origins, versions and terms.

## Import, verify and switch versions

[`assets.py`](../geoext/assets.py) downloads the pinned upstream revision or files from a validation list and verifies each digest against the [checksum manifest](../geoext/lab/pins.json). [`ingest.py`](../geoext/samples/ingest.py) preserves native arrays, generates PNG previews and computes quality metrics, DINOv3 vectors and RemoteCLIP vectors. The SHA-256 of the final manifest becomes the version ID.

```text
local/geo/lab/
├── datasets/<source>/             Raw samples and sources.json or manifest.json
├── weights/<model>/               Verified local models
├── registry/
│   ├── active.json                Active version of each dataset
│   ├── <key>/<full-hash>/
│   │   ├── manifest.json          Rows, groups, capabilities, quality, encoders and hashes
│   │   ├── <sample-id>.npz        Native arrays with dataset-specific labels and bands
│   │   ├── <sample-id>.png        Display preview
│   │   ├── series_*.json          Time-series collections only
│   │   └── <encoder>.npy          Ordered feature matrix for the collection
│   └── receipts/                  Optional Catalog registration receipts
└── runs/ep_…/                     Job records, input provenance and results
```

During import, the process holds a local file lock and verifies files in a staging directory before switching the active version. Older versions stay on disk. The example below uses EuroSAT. To run the last command, set `EUROSAT_VERSION` to a complete hash from `--versions`. To replay an old selection, specify its original version or reactivate it. Every sample in one selection must come from the same version.

```bash
python3 -B appctl.py ingest eurosat
python3 -B appctl.py ingest --versions eurosat
python3 -B appctl.py ingest --check eurosat
python3 -B appctl.py ingest --activate "${EUROSAT_VERSION:?Set EUROSAT_VERSION to the full 64-character hash}" eurosat
```

## Import your own RGB images

Start with eight striped images. The first command uses the Python standard library to generate the images and a manifest. It exits if the directory already exists. Before running the next two commands, follow the [installation guide](setup.md) to connect the platform, install model dependencies and fetch the `dinov3` and `scene` weights.

```bash
python3 -B -m examples.demo_rgb
python3 -B appctl.py ingest toy-rgb
python3 -B appctl.py ingest --check toy-rgb
```

A custom collection starts at `local/geo/lab/datasets/<key>/manifest.json`. The key must match `[a-z][a-z0-9-]{1,30}` and be distinct from built-in keys. The example uses a placeholder checksum. [demo_rgb.py](../examples/demo_rgb.py) generates a working manifest.

```json
{
  "dataset": "my-rgb",
  "samples": [
    {
      "image": "tiles/tile-001.png",
      "name": "tile-001",
      "sha256": "<SHA-256 of the file>",
      "split": "train",
      "label": "harbor",
      "region": "zone-01",
      "scene": "source-01",
      "boxes_xyxy": [[8, 10, 21, 35]]
    }
  ]
}
```

- `name`, `image` and `sha256` are required. Use a relative path to a regular file under the collection directory. The path must contain no symbolic links. Each image must be RGB with at most 4,194,304 pixels.
- `split` accepts `pool`, `train`, `val`, `test` or `paired` and defaults to `pool`. The name, label, region and scene fields accept 1 to 96 characters from letters, digits, underscores, periods, spaces and hyphens.
- `boxes_xyxy` records the top-left and bottom-right pixel coordinates. An empty array means an annotator found no objects. Omitting the field means no box annotations are available. Small-object selection uses paired positive and negative samples.
- This importer handles RGB images. Adding a multisensor source also requires band readers, coordinate and grid checks, valid-pixel masks, label parsing and tests. See [multi.py](../geoext/samples/multi.py) and [ingest.py](../geoext/samples/ingest.py).

## Choose comparable images

In the [water extraction experiment](validation.md), `floodplus` contained 83 images. After requiring valid labels, 81 entered the quality check (`examined`). Of these, 31 met both `max_cloud=5` and `min_clear=90` (`eligible`). We passed the first three (`selected`) to the downstream jobs.

**Why can low cloud cover still leave little visible ground?** The [optical quality checks](../geoext/samples/quality_cpu.py) use OmniCloudMask or dataset-specific preprocessing. Cloud cover divides cloudy pixels by valid pixels. Visible ground divides clear ground pixels by the entire image, excluding invalid pixels, clouds and cloud shadows from the numerator.

- Browse candidates with `sample_search`. To compare models on identical inputs, create a selection with `sample_quality` and pass the returned job ID to each downstream operation. A selection contains at most 48 images and excludes the test split.
- The [filter](../geoext/samples/quality.py) requires all requested conditions to hold. Missing metrics disqualify a sample. Radar images support valid-coverage filtering. For RGB images you can check exposure and sharpness.
- `sample_water` extracts water using NDWI > 0 or VV < −17 dB. Scoring uses only valid labeled pixels. If neither the prediction nor the ground truth contains a water pixel in the valid region, the union is empty. The image has no defined IoU and is counted separately.

## Register samples in the GeoNeMo Catalog

Use this step if you want to browse samples from the platform. Pi's `sample_*` tools can query the local library directly.

```bash
python3 -B appctl.py publish floodplus
python3 -B appctl.py publish --check floodplus
```

Omit the collection key to process all active versions. [`publish.py`](../geoext/samples/publish.py) uses the GeoNeMo Python client to register batches under `bench-<key>-<first 12 characters of the version>`. It uses idempotency keys for retries, reads the records back and verifies previews. It stops on a naming conflict.

The Catalog stores the complete version ID, sample checksum, sensors, split and quality metadata. It converts available geographic bounds to WGS84 and leaves missing bounds empty. PNGs go to the platform's media directory. The extensions retain the original NPZ files, labels and retrieval matrices. The platform's HTTP MCP configuration still controls which collections clients can query.
