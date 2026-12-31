# Security for local services

**English** | [简体中文](docs/zh-CN/SECURITY.md)

Run the extensions on a trusted single-user Linux workstation. The API, Console and Pi Web bind to loopback by default. Other processes on the same host can reach these ports. Project headers and client identifiers indicate where a request originated. Keep the loopback bindings and set up authentication and access controls separately before allowing access from other machines.

## Models and data

- Install the CPU platform and extensions separately as a regular user. The extensions run the platform's Python interpreter and read the upstream source. Check the installation directory, upstream commit and local changes.
- Loading a model can execute third-party Python code. TESSERA imports a pinned reference implementation. Review the [model sources](THIRD_PARTY.md), versions, checksums and terms before running it.
- `publish`, `examples --prepare` and new vessel detections write to the platform. Confirm the working directory and collection first. See [where data is written](docs/architecture.md#where-data-is-written). Data remains on disk after shutdown.
- `local/` and `output/` may contain imagery, locations, conversations, key file paths, models and HTML reports. Build source archives from a reviewed Git commit. Check imagery rights, coordinates, metadata and sensitive information before sharing maps or reports.

## Pi and MCP

`qwenpi.py configure` accepts a key file path. The client reads the contents when calling the model. Set permissions to `0600` and assign ownership to the current user. Keep the key in its file and out of command lines, chat messages, sample manifests and logs.

Pi's GeoNeMo mode disables built-in host tools and uses the configured MCP connections. Allow only trusted local clients. To inspect completed jobs, enable read-only mode in the UI or add `--read-only` on the command line. This mode still allows data retrieval, resource use for inference and session caching.

After a new job, use the task center to check the inputs, thresholds, valid pixels and upstream products selected by the model.

## Reporting a vulnerability

Report exposed keys or permission issues privately to the maintainer. Include affected versions, minimal reproduction steps, impact and redacted error messages. Keep account names, private network addresses, chat histories, signed links and raw logs out of public discussions.
