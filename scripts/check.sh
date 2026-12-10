#!/usr/bin/env bash
# Local / CI quality gate: lint, types, tests, wheel build + content check, then for each interpreter a clean
# venv with the wheel installed offline (--offline --no-deps) and the full test suite run
# against the *installed* wheel (not the source tree).
#
# Usage: PYTHON=.venv/bin/python scripts/check.sh [interpreter ...]
# Requires uv. Installing pytest into the clean venvs uses the uv cache / package index.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
PY=${PYTHON:-python}

"$PY" -m ruff check src tests examples benchmarks tools
"$PY" -m ruff format --check src tests
"$PY" -m mypy
"$PY" -m pytest -q
rm -rf dist && "$PY" -m build --wheel --sdist --outdir dist >/dev/null
WHEEL=$(ls "$ROOT"/dist/idem_er-*.whl)
echo "built: $(ls dist | tr '\n' ' ')"
"$PY" tools/check_wheel.py "$WHEEL"

for TARGET in "${@:-$PY}"; do
  ENV_DIR=$(mktemp -d)
  uv venv --quiet --python "$TARGET" "$ENV_DIR/venv"
  uv pip install --quiet --python "$ENV_DIR/venv/bin/python" --offline --no-deps "$WHEEL"
  uv pip install --quiet --python "$ENV_DIR/venv/bin/python" pytest
  cp -R "$ROOT/tests" "$ROOT/examples" "$ROOT/docs" "$ENV_DIR/"
  (
    cd "$ENV_DIR"
    venv/bin/python -I -c "import idem, sys; assert 'site-packages' in idem.__file__, idem.__file__; print('installed idem', idem.__version__, 'on Python', sys.version.split()[0])"
    venv/bin/python -m pytest -q -p no:cacheprovider tests
  )
  rm -rf "$ENV_DIR"
done
