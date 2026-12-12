#!/usr/bin/env bash
# 保留调用者工作目录，确保文件表单可使用相对路径。
set -u
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || exit 1
export KST_BASH_VERSION="$BASH_VERSION"
export PYTHONDONTWRITEBYTECODE=1
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' '缺少 Python 3。' >&2
    exit 1
fi
exec python3 "$root/scripts/toolkit.py" "$@"
