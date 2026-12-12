#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
export PYTHONDONTWRITEBYTECODE=1
for file in "$root"/*.sh "$root"/lib/*.sh "$root"/tests/*.sh; do
    bash -n "$file"
done
export PYTHONPATH="$root/scripts${PYTHONPATH:+:$PYTHONPATH}"
cd -- "$root"
python3 -m unittest discover -s tests -v
