#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ ! -d "${PROJECT_ROOT}/.venv" ]]; then
  echo "Virtual environment not found at ${PROJECT_ROOT}/.venv" >&2
  exit 1
fi

source "${PROJECT_ROOT}/.venv/bin/activate"
python -m pr_recommend.cli.main "$@"
