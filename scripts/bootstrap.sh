#!/usr/bin/env bash
# Dependencies live in this repository. The platform venv is read only.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
unset PYTHONPATH VIRTUAL_ENV PYTHONOPTIMIZE
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 UV_NO_CONFIG=1 UV_PYTHON_DOWNLOADS=never
export UV_HTTP_TIMEOUT=180 UV_HTTP_RETRIES=5 NEXT_TELEMETRY_DISABLED=1
if [[ "${CPU_OFFLINE:-0}" == 1 ]]; then export UV_OFFLINE=1 npm_config_offline=true; fi
exec /usr/bin/python3.12 -B -m geoext.bootstrap "$@"
