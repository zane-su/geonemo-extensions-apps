# Test results on Ryzen AI Max+ 395

**English** | [简体中文](zh-CN/validation.md)

[Home](../README.md) · [Installation](setup.md) · [Architecture](architecture.md) · [Measurements and version hashes](../validation/ryzen-ai-max-395.json)

On December 30, 2026, we tested the platform and extensions together on a Ryzen AI Max+ 395 workstation with 128 GB of unified memory. The CPU handled patch generation, retrieval, Earth observation models and vessel detection. The Radeon 8060S ran the Qwen language and vision services used by Pi.

## Compatible v0.1.0 releases

Use [GeoNeMo AMD CPU v0.1.0](https://github.com/zane-su/geonemo-amd-cpu/tree/v0.1.0) and [Extensions & Apps v0.1.0](https://github.com/zane-su/geonemo-extensions-apps/tree/v0.1.0) to reproduce the examples. Both use NVIDIA GeoNeMo `d7d7f93`.

The [release checks](../validation/release.json) covered the three reference cases and the message Pi Web displays when the vision service is offline. We tested two archives, one with vision results and one regenerated with the vision service offline. Both archives passed all 16 checks. With `--require-vision`, only the archive with vision evidence passed. All five Pi Web tests passed. The sections below describe the original full integration run.

## Test conditions

- **Platform.** We used [GeoNeMo AMD CPU `003e370`](https://github.com/zane-su/geonemo-amd-cpu/tree/003e3707ebce7547dd80711d11aba3eb58dedb4d) and [NVIDIA GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81) with freshly initialized PostgreSQL, Milvus and services. All 12 required components were ready. Optional Phoenix was disabled, which produced an overall status of `degraded`.
- **Software.** Ubuntu 24.04 x86_64, Python 3.12, PyTorch 2.14.1+cpu, Node 22.22.0 and Pi 1.8.0. The base services used MCP 2.x and the extension client used MCP 1.30.0. Multispectral encoders used a separate dependency directory.
- **Inputs.** We installed dependencies from a local cache, verified the 90 source files for five scenes and the Clay weights, regenerated 910 vectors of 1,024 dimensions and checked the nine files in the existing SAM 3 snapshot. The run began with the weights and samples available. Initial model access requests and internet downloads fall outside these measurements.
- **Minimal installation.** Single-frame segmentation also completed in a directory with only the SAM 2.1 inference dependencies.

## 1. Five-scene retrieval and model composition

The five dates cover 182 locations. Comparing all 910 RGB previews with the corresponding regions in base images generated from SAFE products gave a maximum pixel difference of 0. The platform's Clay search and FAISS agreed on the top 14 in order, with a maximum score difference of about 3.82 × 10⁻⁹.

The extensions built 512-dimensional RemoteCLIP vectors and 1,024-dimensional DINOv3 vectors for the same patches. A review of five port candidates and four island candidates retained two images in each category. The gallery lacks complete scene labels, so we report candidate counts only.

The table shows a single run submitted through stdio MCP. The row numbers identify dependencies. We checked each result against the task center and output files. Elapsed time includes job overhead. A full-scene radar job was running concurrently.

| Job | Model | Input | Result | Time (s) |
|---|---|---|---|---:|
| 1 | DINOv3 | October 4, `r6528_c9344` | 3 same-site matches on other dates in a 910-image gallery | 10.238 |
| 2 | SAM 2.1 | Box from a spectral rule at the same site | Nonempty masks on all 5 dates | 10.389 |
| 3 | OlmoEarth 1.3 Base | Regions from job 2 | 5 × 128 × 128 × 128, 5 frames | 19.862 |
| 4 | TESSERA v2 Nano | Regions from job 2 | 128 × 128 × 128, 1 joint heatmap | 3.022 |
| 5 | SAM 3 | Top location from job 1, date set to October 14 | 1 nonempty mask from a box prompt | 21.616 |

In a separate CLI experiment, box-prompted SAM 3 masks had a mean intersection over union (IoU) of 0.9554 against the spectral reference over five dates. The text prompt `island` found an instance on just one date. The same spectral rule helped generate the boxes, so 0.9554 measures agreement with that rule.

## 2. Sample management and downstream tasks

We rebuilt [all six collections](data.md) from raw samples in a second working directory. All six active versions had the same SHA-256 values as the first import. We registered and read back 546 records through the platform Catalog. Of those samples, 543 had labels suitable for evaluation. Eight synthetic images tested custom RGB import.

Same-site time-series queries passed for both PASTIS-R and CloudSEN12+. Across the 40 PASTIS-R locations, we counted 2,779 ascending radar, 2,790 descending radar and 1,880 Sentinel-2 observations.

### Water extraction on the same low-cloud images

The extended Sen1Floods11 set contains 83 images. Of 81 with valid labels, 31 had estimated cloud cover ≤ 5% and visible ground ≥ 90%. We selected three of these images and passed them to both methods. Only label validity and image quality affected selection. Water area played no role.

| Method | Images scored individually | Empty unions | True positive pixels | False positive pixels | False negative pixels | Micro IoU |
|---|---:|---:|---:|---:|---:|---:|
| NDWI > 0 | 2 | 1 | 3,785 | 53 | 20,389 | 0.15623 |
| VV < −17 dB | 3 | 0 | 1,237 | 611 | 22,937 | 0.04991 |

Both methods missed most of the labeled water. Micro IoU pools TP, FP and FN over valid labeled pixels in all three images and computes `TP / (TP + FP + FN)`. We count images with an empty union separately.

We also ran SAM 3 on the first image with the prompt `water`. The labeled region contained no water. All 258,825 predicted water pixels were false positives, giving an IoU of 0. This negative example illustrates why clear imagery still needs a check against the labels.

### Scene retrieval and vessel patch selection

| Task | Evaluation | Result |
|---|---|---|
| DINOv3 retrieval on EuroSAT100 | Built an index from 60 training images and queried with 20 validation images. Held back the test split | The top match had the correct class in 14 queries. Precision@5 was 0.57 |
| RemoteCLIP selection on LEVIR-Ship | Held out each of 6 source scenes in turn and chose one patch per positive/negative pair | Selected 2 positive patches covering 3 of 7 annotated boxes. The metric evaluates patch selection. The boxes come from labels |

## 3. Multi-turn conversations with Pi

The [integration script](../tests/pi_roundtrip.py) sends only natural-language requests to the model. The first turn asks for two labeled images under the same low-cloud criteria and NDWI water extraction. The second asks for a read-only check of the parent job and actual inputs.

Both backends chose `sample_catalog → sample_quality → sample_water`, then called `earth_result` for the follow-up. The task center confirmed the reported inputs, parent job and result status. The second turn created no new job.

| Backend | First turn | Read-only follow-up | Tool calls in the last run |
|---|---:|---:|---|
| Vulkan + Pi LoRA | 30.491 s | 20.011 s | 3 + 1, all successful |
| FastFlowLM + HIP EP | 21.818 s | 12.317 s | 3 + 1, all successful |

In three consecutive early FastFlow tests, the model sent single-date flood samples to a time-series tool. We clarified that `sample_profile` accepts `pastis` and `cloudsen` and added missing input references to the job list. The table shows one end-to-end run after those changes, including tool calls and job waits. Comparing inference engines would require repeated runs with controlled load, cache state and input length.

## 4. Maritime and three reference cases

We reran detection on one full optical scene and one full radar scene using the CPU platform. The worker, REST and paginated MCP results agreed. The extensions used the upstream renderer, checked candidate tables against source pixel coordinates and exported CSV, GeoJSON, previews and port overlays. Both scenes passed the read-only status, candidate selection and image display checks.

| Product | Full-scene candidates | Port candidates | Score type | Job time | Peak RSS |
|---|---:|---:|---|---:|---:|
| Sentinel-2, 2026-10-24 | 304 | 93 | `detector_score` | 386.888 s | 7.53 GiB |
| Sentinel-1, 2026-10-20 | 2,301 | 101 | `objectness` | 1,467.558 s | 14.54 GiB |

The port region spans 118.29° W to 118.10° W and 33.63° N to 33.78° N. The Sentinel-2 Clay reference patch contained three candidates. Interpret the counts separately because acquisition times, detectors and scores differ between products.

### Reference calculations and observed windows

| Case | Upstream script with synthetic inputs | Observed window |
|---|---|---|
| Two-date change detection | 211 of 256 jointly observable pixels changed | Sentinel-2 on October 4 and 14, threshold 0.25. Of 13,506 observable pixels, 205 changed (1.5178%) |
| Optical and SAR matching | Catalog bounding-box IoU 0.64, independent mask example 0.80 | Sentinel-2 and Sentinel-1 RTC VV were 4 h 52 min 52 s apart. Valid-mask IoU 0.924207, shared area 1.518197 km² |
| Water-level anomaly | Synthetic z = 7, above threshold | NOAA station 9410660 recorded 1.986 m at 18:00 UTC on October 14. Against the same time on the previous 30 days, z = 0.9007, below the absolute threshold of 2 |

Four small synthetic TIFFs were absent from the upstream revision. We recreated them from the example and verified their expected checksums. The observed windows and tide records came from verified caches. Qwen reviewed two input images in the integration run. Offline regression checked 48 files, CPU calculations and the saved vision results.

## 5. Offline experiments

### Reusing pixel features

Two runs of model composition and pixel tests produced 12 reusable feature jobs. Deduplication left two locations, four Zarr datasets and 12 time layers using about 88.6 MiB. Recomputing similarity maps compared 15,936 candidate pixels for OlmoEarth and 16,384 for TESSERA. Both had a maximum absolute difference of 2.38 × 10⁻⁷ from their original jobs.

For both queries the top-four-block prefilter and the FP16 candidate index retained the first ten exact matches. This experiment covered only two locations. A temporary PostGIS table independently located the query point at row 74 and column 103. We rolled back the transaction after verification.

### OlmoEarth resolution comparison

We selected an area equivalent to 512 pixels at 10 m per date and computed mean IoU against the spectral reference over the final four dates. Version 1.2 Nano scored 0.6978, 1.3 Base scored 0.8268 and Base downsampled to 40 m scored 0.7424. See `lab.olmo_mean_rule_iou` in the [raw results](../validation/ryzen-ai-max-395.json) for other areas. The separate public annual product check used 25 jointly valid pixels per product.

### Candidate coverage with 36 patches per day

We reused five verified historical Sentinel-2 candidate tables and recomputed three sets of patch features. The first date supplied the query reference. For each of the remaining four dates we reviewed the top 36 patches. Of 168 candidates with detection scores of at least 0.9, the RemoteCLIP difference between positive and negative centroids covered the most.

| Retrieval method | Clay | RemoteCLIP | DINOv3 |
|---|---:|---:|---:|
| Single reference image | 111 | 75 | 81 |
| Difference between positive and negative centroids | 124 | 138 | 83 |

Combining the three rankings covered 128 candidates. The [experiment guide](experiments.md) explains how to vary the daily review budget and score threshold.

## 6. Reproduce the checks

| Command | Prerequisites and results |
|---|---|
| `bash scripts/check.sh basic` | Standard library only. 9 checks passed |
| `bash scripts/check.sh installed` | After installation and import. Services, samples and Pi Web had 28 checks and 5 subchecks, the MCP bridge had 8 and CPU import had 5 |
| `bash scripts/check.sh cases` | After running all cases. Recomputes values offline and runs 16 checks. Add `--require-vision` to require verified vision output in the archive |
| `bash scripts/check.sh models` | 3 checks after the [CLI comparisons](experiments.md) |
| `bash scripts/bootstrap.sh console` | 11 task-page Vitest checks passed during the build |
| `bash scripts/check.sh bridge --record s2-20261024 --record s1-20261020` | 38 full-mode tools, 23 read-only tools and 18 Skills. Prepare both scene reports first |
| `bash scripts/check.sh acceptance packs`, `samples`, `pixels` | Keep the extension API and Console running. The three suites submit 5, 6 and 5 jobs respectively and check source images, results and parent jobs |
| `bash scripts/check.sh pi --backend lora`, `bash scripts/check.sh pi --backend fastflow` | Start Pi and the backend under test. Each run checks two turns, including an inference job and a read-only follow-up |
| `python -B -m tests.browser` | Use a separate Playwright environment. Set `CHROME_BIN` to select Chromium. With both web services, cases, galleries, both scene reports and the required jobs ready, 16 checks passed. They covered switching dates, input and output images for five models, change and matching maps, the water-level plot and both detection overlays |
| `bash scripts/check.sh source` | Checks the staged Git snapshot or a fresh source archive for directory layout, file types, sensitive strings, relative links and runtime hashes |

After the integration run, use `python3 -B scripts/snapshot.py` to write local results to `output/validation.json`. To compare a second sample library build, pass its `active.json` with `--compare-registry`. To include historical vessel coverage, pass `harbor-coverage.json` with `--coverage`.

The record identifies parents by their one-based position within each group. The `elapsed` field uses seconds and Pi's `ms` field uses milliseconds. The `source_sha256` value identifies the runtime code, Skills, dependency locks and test scripts.
