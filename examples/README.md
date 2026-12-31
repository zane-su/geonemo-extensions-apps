# Seven tasks to try with Pi

**English** | [简体中文](README.zh-CN.md)

[Home](../README.md) · [Configure Pi](../docs/agent.md) · [Data and quality](../docs/data.md) · [Offline experiments](../docs/experiments.md)

Select GeoNeMo mode in Pi Web and send one of the prompts below. Each example stands on its own. Stay in the same conversation to refer to earlier results. Enable read-only mode when you only want to inspect completed jobs.

## 1. Find ports and islands in five scenes

> Show the five full Sentinel-2 scenes in date order. Find up to two patches with a port and two with a small island. Put the date and location next to each image and describe what you see. Skip uncertain matches.

Prepare the five scenes, `basemap`, `scene` and a vision endpoint. Open a candidate to locate its 128 × 128 patch in the full scene, then compare the same location on other dates. You can also build the gallery from the command line.

```bash
python3 -B appctl.py showcase harbor island --limit 2
```

## 2. Outline an island and compare features inside and outside it

> Use r6528_c9344 from October 4, 2026 as the reference. Find the three most similar images of this site on other dates. Outline the island on all five dates and compare multispectral features inside and outside the outline. Which differences can I inspect by date? Include links to the jobs.

Check that the ranking excludes the query patch, that the segmentation box covers the island and that the feature jobs list this segmentation as their parent. Multispectral encoders need the [full Sentinel-2 products](../docs/setup.md#full-sentinel-2-products-and-maritime). Try a follow-up such as “Read only existing results. List the inputs, parent jobs and output shapes for the segmentation and feature jobs.”

## 3. Compare optical and radar results on the same selection

> From the extended Sen1Floods11 set, select three labeled images with at most 5% cloud cover and at least 90% visible ground. Extract water with NDWI and VV on the same samples. Show both sets of masks, job IDs, the number of images scored, empty unions, missed pixels and false positives. If fewer than three images qualify, use the available ones.

In the task center, compare `parents` and `inputs` for the two water jobs. Both should refer to the same selection. Count empty unions separately from images with no valid labels. If you have [imported SAM 3](../docs/setup.md#sam-3), try “Run SAM 3 on the first image with the text prompt water and highlight the false positives.”

## 4. Inspect a time series and find similar fields

> Find a PASTIS-R site with optical imagery and both ascending and descending radar observations. How many observations are there for each sensor and orbit? Which dates have enough valid pixels to compare NDVI? Choose a clear preview and find similar fields at other sites.

`sample_profile` summarizes the full time series. Only the dates in `views` have images available to single-image models. Check that the similar-field results exclude other dates at the same site. You can also try CloudSEN12+ and compare clouds and cloud shadows across five observations of one location.

## 5. Evaluate scene retrieval and small-object selection

> Build a gallery from the EuroSAT training split and evaluate it only on validation images. How large is the gallery? How often is the top match in the right class? What is Precision@5? Then choose one patch from each positive/negative LEVIR-Ship pair. How many annotated boxes do the selected patches cover?

EuroSAT counts retrieval hits by land-cover class. LEVIR-Ship counts existing annotations in the selected patches. The yellow boxes are human annotations. For vessel locations predicted by detectors, use the next example.

## 6. Review two vessel detections in the same port area

> Read the existing vessel detection results for s2-20261024 and s1-20261020 without starting new jobs. Show the two port overlays and candidate tables side by side. For each product, give the candidate counts for the full scene, port area and reference patch. What does each detector's score mean? Tell me which scene is missing if a result is unavailable.

Complete the detections on the CPU platform, then [generate reports](../docs/setup.md#full-sentinel-2-products-and-maritime) in the extensions project. Acquisition time, footprint and detector differ between the scenes. Compare port and full-scene counts within each product. Inferring vessel movement also requires matching individual objects over time.

## 7. Review change detection, optical and SAR matching, and tide anomalies

> Review the two-date change detection, optical and SAR coverage matching, and Los Angeles tide anomaly cases. Show the upstream examples and observed windows separately. Include the change fraction, IoU of the valid-pixel masks, acquisition time gap and water-level z-score. Summarize the vision model's observations last.

The first command registers the case data in the GeoNeMo Catalog. You can then run cases individually or use `all` for all three. With a configured vision endpoint, add `--require-vision` to require a successful review of both input images.

```bash
python3 -B appctl.py examples --prepare --example match
python3 -B appctl.py examples --example change
python3 -B appctl.py examples --example water
python3 -B appctl.py examples --example all
bash scripts/check.sh cases
```

| Case | Reference | Interpretation |
|---|---|---|
| Change detection | Upstream script, synthetic masks and the jointly observable area of two Sentinel-2 images | The threshold and valid region affect the change fraction. Determining the cause requires further evidence |
| Optical and SAR matching | Catalog bounds, acquisition times, reprojected valid-pixel masks and shared area | IoU measures spatial overlap. Subpixel registration accuracy needs a separate test |
| Tide anomaly | Synthetic series, NOAA station 9410660 observations relative to mean lower low water (MLLW) and a baseline for the same UTC time over the previous 30 days | The z-score measures how far the observation lies from its historical baseline |

Reports are in `local/geo/artifacts/amd-examples-v1/`. The task center groups them by batch and analysis type. See the [data sources](../geoext/cases/sources.py), [upstream scripts and fixtures](../geoext/cases/fixtures.py), [calculations](../geoext/cases/measure.py) and [report generator](../geoext/cases/run.py).

## Bring your own samples

[demo_rgb.py](demo_rgb.py) generates eight synthetic images for trying out import and version checks. When you replace them with your own images, follow the [RGB import guide](../docs/data.md#import-your-own-rgb-images) to record labels and provenance.
