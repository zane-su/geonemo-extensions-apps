#!/usr/bin/env bash
# Basic requires only the standard library. All other groups use installed local services or data.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
unset PYTHONPATH PYTHONOPTIMIZE VIRTUAL_ENV
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 PROJ_NETWORK=OFF
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export CPU_OFFLINE=1 UV_OFFLINE=1
mode="${1:-basic}"
shift || true
case "$mode" in
  basic) exec python3 -B -m unittest -v tests.test_release ;;
  source) exec python3 -B scripts/check_release.py ;;
  bridge) exec local/agent/venv/bin/python -Bu -m tests.bridge "$@" ;;
  pi) exec python3 -Bu -m tests.pi_roundtrip "$@" ;;
  acceptance) exec local/agent/venv/bin/python -Bu -m tests.acceptance "$@" ;;
  installed|cases|models) ;;
  *) echo "bash scripts/check.sh [basic|source|installed|cases|models|bridge|pi|acceptance]" >&2; exit 2 ;;
esac

py="$(python3 -B -c 'from geoext.settings import PY; print(PY)')"
cpu="$(python3 -B -c 'from geoext.settings import CPU; print(CPU)')"
case "$mode" in
  installed)
    "$py" -B -m pytest -q -p no:cacheprovider geoext/earth/test_contracts.py geoext/samples/test_multi.py geoext/samples/test_samples.py piweb/test_server.py
    local/agent/venv/bin/python -B -m unittest geoext.pilink.test_bridge
    "$cpu" -B -m unittest geoext.samples.test_ingest
    ;;
  cases)
    "$py" -B -m geoext.cases.verify "$@"
    "$py" -B -m pytest -q -p no:cacheprovider geoext/cases/test_cases.py
    ;;
  models)
    "$cpu" -B -m unittest geoext.lab.test_models
    ;;
esac
