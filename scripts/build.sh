#!/usr/bin/env bash
# Rebuild the CSS, run the checks and tests of CI, and build the package into dist/.
# It changes no version and never commits, tags or pushes: releasing is docs/RELEASING.md.
set -euo pipefail
cd "$(dirname "$0")/.."

# The environment CI tests with (.github/workflows/ci.yml)
export PROJECT_NAME=whiteneuron.base DJANGO_SETTINGS_MODULE=whiteneuron.base.settings
export SECRET_KEY=ci-only-not-secret DEBUG=True SKIP_GUEST_LOGIN=True DATABASE=sqlite
export PYTHONPATH="$PWD"

command -v msgfmt >/dev/null || { echo "msgfmt is required: install gettext" >&2; exit 1; }

echo "Installing locked dependencies..."
uv sync --frozen
npm ci

echo "Building Tailwind CSS..."
bash scripts/tailwind.sh

echo "Running Django system check..."
(cd whiteneuron && uv run --frozen python -m django check)

echo "Checking migrations..."
(cd whiteneuron && uv run --frozen python -m django makemigrations --check --dry-run)

echo "Checking translation catalogs..."
find whiteneuron -name django.po -print0 | xargs -0 -n1 msgfmt --check -o /dev/null

echo "Running tests..."
(cd whiteneuron && uv run --frozen python -m django test whiteneuron)

echo "Building package..."
rm -rf dist
uv build

echo "Built dist/. To release it, follow docs/RELEASING.md."
