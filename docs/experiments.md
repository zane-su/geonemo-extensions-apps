# Compare models and reuse pixel embeddings

**English** | [简体中文](zh-CN/experiments.md)

[Home](../README.md) · [Installation](setup.md) · [Model registration](architecture.md) · [Test results](validation.md)

Use `appctl.py lab` to run one model through the GeoNeMo CLI. Once you have results, use `pixels` to build a pixel index, `compare-olmo` to compare two OlmoEarth versions or `coverage` to measure how many vessel candidates fall within retrieved patches. The task center shows online inference jobs. Offline analyses write files to the extensions directory.

## Choose an experiment

| Question | Method | How to interpret the result |
|---|---|---|
| How does one island look across five dates? | Compare RGB images, mask outlines and feature similarity in the same 128 × 128 window | Per-date features retain the observation date. Joint encoding summarizes all five dates |
| How much do the regions retrieved by two OlmoEarth versions differ? | Hold the date and area fixed and measure overlap with a spectral reference | IoU measures agreement with a programmatically generated spectral rule |
| How does local TESSERA compare with the public annual product? | Check each product's inputs, time span, grid, quantization and valid pixels | Each product has its own feature space |
| With a daily budget of a few dozen patches, which ranking covers more vessel candidates? | Fix the number of patches and count candidate centers inside the selected patches | This measures coverage of detector outputs. Measuring recall against real vessels requires human annotations |

## Per-date and joint encoding

Follow the [installation guide](setup.md) to install `models` and prepare `sam`, `dinov3`, `encoders`, `olmo13`, `eurosat`, `levir` and the complete Sentinel-2 products. To run SAM 3 or the final model test suite, [import the SAM 3 weights](setup.md#sam-3) as well. The option `--chip 6528,9344` specifies the row and column of the patch's top-left pixel in the base grid.

```bash
python3 -B appctl.py lab --help
python3 -B appctl.py lab sam
python3 -B appctl.py lab sam3
python3 -B appctl.py lab dinov3
python3 -B appctl.py lab olmoearth --chip 6528,9344 --version 1.2
python3 -B appctl.py lab olmoearth --chip 6528,9344 --version 1.3
python3 -B appctl.py lab olmoearth --chip 6528,9344 --version 1.3 --joint
python3 -B appctl.py lab tessera --chip 6528,9344
python3 -B appctl.py compare-olmo
bash scripts/check.sh models
```

The [comparison script](../geoext/lab/compare_olmo.py) uses features from reference pixels on the first date as its query. For each later date, it selects the most similar valid pixels and compares them with a connected region derived from near-infrared reflectance and NDWI.

- Select 256, 512 and 1,024 pixels on the 10 m grid to see how the chosen area affects IoU.
- Downsample Base to 40 m and compare it with Nano's native 40 m output to reduce the effect of grid resolution.

Results go to `local/geo/lab/results/olmoearth-replay.json` and an NPZ file with the same stem.

## Reuse pixel features from the task center

The [pixel indexer](../geoext/lab/pixel_store.py) reads `data.npz` and valid-pixel masks from completed OlmoEarth and TESSERA jobs. Change the query region without running the encoders again. The current index covers the local five-date 10 m grid. The 40 m Nano output, public annual products and whole-image embeddings have separate storage.

If you have no completed jobs, run `python3 -B appctl.py start api console` first. The tests below submit jobs through MCP and read source images, result images and parent jobs from the task center. The `acceptance packs` suite also needs SAM 3. Skip that line if you only want to test pixel reuse.

```bash
bash scripts/bootstrap.sh annual
bash scripts/check.sh acceptance packs
bash scripts/check.sh acceptance pixels
```

`acceptance pixels` segments a query region at `r6528_c9344`, then searches for similar pixels at `r6400_c9216` with OlmoEarth and TESSERA separately. It saves the results in `output/geo-multisensor/pixel-replay.json`.

With compatible jobs already available, run the following two commands directly. Set `FEATURE_ID` to a feature job ID beginning with `ep_`. The query region needs valid pixels on the first date and the index needs another site in the same feature space.

```bash
python3 -B appctl.py pixels
python3 -B appctl.py pixels --query "${FEATURE_ID:?Set FEATURE_ID to a feature job ID}"
```

| Step | Storage and checks |
|---|---|
| Identify the feature space | `space_id` encodes the model, version, temporal mode, bands, preprocessing, stride, output field, dimensions and distance metric |
| Decide whether to reuse a block | `cid` derives from the feature space, grid, location, source digest, dates and patch identifiers. Compatible jobs share data blocks and retain separate provenance. Different features under the same key stop the operation |
| Store features | `local/geo/lab/pixel-pilot/<cid>.zarr` uses Zarr v3 with feature chunks of `1 × 64 × 64 × 128`, separate validity masks and vectors pooled over 32 × 32 pixels. Per-date encoding produces 5 layers and joint encoding produces 1 |
| Index the layers | `pixel.sqlite` contains `cube`, `layer`, `provenance` and an R\*Tree called `footprint`. Filter by projected location, date range and feature space. A rebuild checks the temporary database for integrity before switching to it |
| Verify retrieval | Recompute regional similarity and compare pixel by pixel with the original job. Change the region, run exact retrieval across locations and compare the top ten with block prefiltering and the FP16 candidate index |

Normal queries read SQLite and Zarr directly. To try a GiST spatial index, run the [PostGIS example](../geoext/lab/pixel_postgis.sql) in a test session with PostGIS enabled. It uses a temporary table to locate a pixel from coordinates in `EPSG:32611` and rolls back the transaction at the end.

## Small windows from annual products

```bash
bash scripts/bootstrap.sh annual
python3 -B appctl.py annual olmoearth tessera
python3 -B appctl.py lab olmoearth
python3 -B appctl.py lab tessera
```

The [reader](../geoext/lab/annual.py) converts longitude and latitude to a UTM grid and fetches windows by location and year from Source Cooperative. The default point is 71.8430° E, 29.3094° N for 2024 and 2025. OlmoEarth 1.3 and TESSERA v1.1 each have their own dequantization, provenance and checksums. The annual arrays stay separate. Harbor retrieval uses only the local five-date data.

## Measure vessel candidate coverage across five scenes

Run Sentinel-2 vessel detection for all five dates on the CPU platform, then complete `stage`, `gallery` and `scene` in the extensions project. If you only want reports for one optical and one radar scene that you already processed, pass those product IDs to the [full-scene report command](setup.md#full-sentinel-2-products-and-maritime).

```bash
python3 -B appctl.py maritime s2-20261004 s2-20261009 s2-20261014 s2-20261019 s2-20261024
python3 -B appctl.py coverage
```

The [coverage experiment](../geoext/lab/coverage.py) checks the five candidate CSV files against their digests, products, run IDs and coordinates. It assigns each candidate to the patch containing its center. The first date supplies a query image or the difference between positive and negative feature centroids. For each remaining date, it takes the top 18, 36, 91 and 182 patches in turn and counts the candidates covered at score thresholds of 0.9 and 0.5.

Reciprocal rank fusion (RRF) combines the rankings while each encoder computes vectors in its own space. The same sites appear on all five dates, so this experiment measures retrieval across dates. See `local/geo/lab/results/harbor-coverage.json` for the full results.
