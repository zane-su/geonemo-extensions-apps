# How Pi selects and calls GeoNeMo tools

**English** | [简体中文](zh-CN/agent.md)

[Home](../README.md) · [Architecture](architecture.md) · [Prepare data](data.md) · [Tool parameters](skills.md) · [Example prompts](../examples/README.md) · [Integration results](validation.md)

Try asking Pi Web to “Select three low-cloud images from the extended flood set and compare water extraction from optical and radar imagery.” Pi chooses a method from the available data and tools. To check whether both runs used the same images, open the job details and compare `parents` and `inputs`. You can also ask Pi to check these fields in read-only mode.

## Where Pi finds tools

| Connection | Capabilities | Implementation |
|---|---|---|
| `core` | The platform's HTTP MCP server. Pi can use 8 read-only tools to query the Catalog, Clay corpora, vectors and GKB records | [Connection and tool list](../geoext/settings.py) |
| `geonemo` | The extension stdio MCP server. Full mode exposes 38 tools and read-only mode exposes 23. Start it separately with `python3 -B appctl.py mcp` | [Tool registry](../geoext/pilink/__init__.py) and [argument conversion and execution](../geoext/pilink/mcp.py) |
| `geonemo-earth` | Provides 15 model and sample tools and 7 Skills for other local clients. Start it with `python3 -B appctl.py earth-mcp` | [Configuration generator](../geoext/earth/registration.py) and [adapter](../geoext/earth/mcp.py) |

Pi uses `read_skill` or `skill://<name>/SKILL.md` to look up parameters, outputs and when to use a tool. Seven of the 18 Skills come from the [extensions](../geoext/earth/skills/). The other 11 come from `core/mcp/src/geonemo/mcp/_skills` in the platform's upstream checkout.

At startup, the extension API writes the `geonemo-earth` client configuration to `local/geo/lab/mcp.json`. It contains absolute paths, so regenerate it after moving to another machine. Pi already gets the 15 tools through `geonemo`. Register them only once.

### Extension tool inventory

| Count | Purpose | Tools |
|---|---|---|
| 7 | Five-scene site lookup, inference and tracking | `earth_sites`, `earth_dinov3`, `earth_sam`, `earth_sam3`, `earth_olmoearth`, `earth_tessera`, `earth_result` |
| 8 | Samples, time series, quality and inference | `sample_catalog`, `sample_search`, `sample_profile`, `sample_quality`, `sample_rank`, `sample_screen`, `sample_segment`, `sample_water` |
| 11 | Maritime products and vessel detection | `catalog_list_collections`, `catalog_search`, `catalog_get_record`, `show_imagery`, one `sentinel_*_vessel_detection_start` tool per sensor, `vessel_detection_get_status`, `vessel_detection_get_result`, `show_vessels`, `vessel_detection_render_report`, `vessel_detection_cancel` |
| 10 | Scenes, examples and conversions | `system_status`, `pixel_area`, `distance_km`, `lowest_cloud`, `geonemo_catalog`, `similar_chips`, `scene_search`, `scene_view`, `port_report`, `geonemo_example` |
| 2 | Discovery and review | `read_skill`, `task_list` |

Both connections expose `catalog_search`. Choose `core` for collections available through the platform and `geonemo` for Maritime products. The table counts only `geonemo` tools. The 8 `core` tools, Pi's internal `tool_search` and resource discovery are separate.

## Configure a local model

[Start the platform and extension API](setup.md), then choose a local language model service. The installer uses the [Pi lockfile](../pi/package-lock.json) to install Pi CLI 1.8.0 and create a dedicated working directory. Start the model service separately. A vision endpoint is optional for reviewing text-to-image results and interpreting case images.

| Role | Default loopback port | Check before starting |
|---|---:|---|
| `lora` | 8086 | The OpenAI-compatible service lists `qwen4-pi` at `/v1/models`. The only entry at `/lora-adapters` is `Qwen4-35B-A3B-pi-adapted-lora-F16.gguf` at scale 1 |
| `fastflow` | 8089 | `/api/ps` shows `qwen4-oga-hipep:35b-a3b` loaded with backend `oga-hipep` on device `gpu`. Chat uses `/v1` |
| `vision` | 8080 | The [vision client](../qwen4.py) requests `qwen4-35b-a3b`. The service must accept images. Run `examples --require-vision` to exercise it |

The checks verify the model names and adapter settings reported by each service. Verify the file hashes separately to identify the exact weights. The vision client's `revision` field records the expected revision.

### LoRA

The commands below connect both the LoRA and vision services. Set `LORA_KEY_FILE` and `VISION_KEY_FILE` to absolute paths to key files owned by your user account with permissions such as `0600`. For language-only use, omit `--vision-key-file` and its argument.

```bash
bash scripts/bootstrap.sh agent pi
python3 -B qwenpi.py configure --lora-key-file "${LORA_KEY_FILE:?Set LORA_KEY_FILE to the language model key file}" \
  --vision-key-file "${VISION_KEY_FILE:?Set VISION_KEY_FILE to the vision model key file}"
python3 -B qwenpi.py check --backend lora
python3 -B qwenpi.py ask --backend lora --read-only 'List the available remote sensing datasets and their sensors.'
python3 -B appctl.py start api console pi
```

### FastFlow

Run these commands after installing Pi. FastFlow uses a local placeholder token. Its [adapter](../amdflow/ordered-tools.mjs) handles the order of tool arguments. Only the LoRA service receives the LoRA key.

```bash
python3 -B qwenpi.py configure --fastflow-port 8089
python3 -B qwenpi.py check --backend fastflow
python3 -B qwenpi.py ask --backend fastflow --read-only 'Which existing results in the task center have parent jobs?'
```

### Continue a conversation in Pi Web

Each `ask` command starts a separate session. For follow-up questions, start `python3 -B appctl.py start api console pi`, open [Pi Web](http://127.0.0.1:17861/) and select the backend and GeoNeMo mode in the same session. Free chat disables tools. Code drafting mode allows edits only to the draft in the session.

To change ports, pass `--lora-port`, `--vision-port` or `--fastflow-port` to `configure` and restart the affected processes.

## Reuse and verify results

1. **Identify the input.** Use a product record ID for a full scene, `r<row>_c<column>` for a five-date patch and the dataset, version and sample ID for a benchmark sample. Use `sample_profile` for same-site time series in `pastis` and `cloudsen`. To check the actual inputs of a flood job, use `earth_result` or `task_list`.
2. **Pass the job ID.** To reuse a selection, pass the full quality job ID. For the first DINOv3 match, append `:1` to the retrieval job ID. When you reuse a mask as a feature extraction region, the service checks that the sites match.
3. **Track progress.** Query `status` and errors with the same `run_id`. An identical extension job submitted again in the same turn reuses its receipt. Maritime runs a detector only on an explicit request for a new detection. Existing detections can supply results and maps.
4. **Review the output.** Open the [task center](http://127.0.0.1:13102/tasks), confirm success and inspect the inputs, parents, parameters, statistics and previews. To inspect only existing results, enable the read-only switch in the browser or add `--read-only` to the command.

Read-only mode hides and blocks job submission, new detections, cancellation and report generation. Search still uses compute resources. The web UI still saves sessions and caches display data. See [local access and security](../SECURITY.md).

## Check tools and multi-turn conversations

```bash
bash scripts/check.sh bridge
bash scripts/check.sh pi --backend lora
bash scripts/check.sh pi --backend fastflow
```

`bridge` checks the tool and Skill inventories in full and read-only modes. If both scene reports are ready, append `--record s2-20261024 --record s1-20261020` to verify result retrieval and display.

The `pi` check creates jobs. Start Pi Web, the extension Console, the extension API and the selected model service first. Prepare `floodplus`. The [test script](../tests/pi_roundtrip.py) sends two natural-language requests and checks the actual work and read-only follow-up in the task center. Run only the backend checks you have configured.

Once both services are ready, use identical inputs to test short requests and multi-turn caching. Keep background load consistent and repeat measurements before comparing results.

```bash
python3 -B -m amdflow.bench --cases short --runs 1 --label smoke
python3 -B -m amdflow.cache --cases follow --effort off -n 12 --label smoke-cache
```
