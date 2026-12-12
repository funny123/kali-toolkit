#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
source "$root/lib/dependency.sh"
if ! kst_check_platform; then
    exit 1
fi
if (( EUID == 0 )); then
    printf '%s\n' '请用将运行工具的普通用户安装。' >&2
    exit 1
fi
missing=()
command -v python3 >/dev/null 2>&1 || missing+=(python3)
command -v dialog >/dev/null 2>&1 || missing+=(dialog)
python3 -c 'import yaml' >/dev/null 2>&1 || missing+=(python3-yaml)
if (( ${#missing[@]} )); then
    printf '缺少软件包：%s\n' "${missing[*]}"
    if kst_confirm '通过当前 Kali APT 仓库安装这些软件包？'; then
        kst_install_official "${missing[@]}"
    else
        printf '%s\n' '已跳过软件包安装。'
    fi
fi
python3 -c 'import sys, yaml; sys.exit(sys.version_info < (3, 9))' || {
    printf '%s\n' '需要 Python 3.9 或以上与 PyYAML。' >&2
    exit 1
}
bash "$root/kali-toolkit.sh" --check-config
umask 077
for folder in projects logs reports cache; do
    if [[ -L "$root/$folder" ]]; then
        printf '拒绝符号链接目录：%s\n' "$root/$folder" >&2
        exit 1
    fi
    mkdir -p -- "$root/$folder"
done
chmod u+x -- "$root/kali-toolkit.sh" "$root/install.sh" "$root/uninstall.sh"
bindir="${HOME:?}/.local/bin"
mkdir -p -- "$bindir"
launcher="$bindir/kali-toolkit"
expected=$(kst_launcher "$root")
if [[ -e "$launcher" || -L "$launcher" ]]; then
    if [[ -L "$launcher" || ! -f "$launcher" || $(cat -- "$launcher") != "$expected" ]]; then
        printf '已存在其他启动器：%s\n' "$launcher" >&2
        exit 1
    fi
else
    (set -o noclobber; printf '%s\n' "$expected" > "$launcher")
fi
chmod u+x -- "$launcher"
printf '已安装：%s\n' "$launcher"
if ! command -v kali-toolkit >/dev/null 2>&1; then
    printf '%s\n' '将 ~/.local/bin 加入 PATH，或使用上述绝对路径。'
fi
