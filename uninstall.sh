#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
source "$root/lib/dependency.sh"
launcher="${HOME:?}/.local/bin/kali-toolkit"
if [[ ! -e "$launcher" && ! -L "$launcher" ]]; then
    printf '%s\n' '全局启动器未安装。'
elif [[ ! -L "$launcher" && -f "$launcher" && $(cat -- "$launcher") == "$(kst_launcher "$root")" ]]; then
    if kst_confirm "移除 $launcher？"; then
        rm -- "$launcher"
        printf '已移除：%s\n' "$launcher"
    else
        printf '%s\n' '卸载已取消。'
    fi
else
    printf '启动器不属于当前项目：%s\n' "$launcher" >&2
    exit 1
fi
printf '%s\n' '项目、配置、日志和报告均保存在源码目录。'
