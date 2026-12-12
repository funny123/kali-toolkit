# 安装器的系统检查与用户确认。
kst_check_platform() {
    if [[ $(uname -s) != Linux || ! -r /etc/os-release ]] || ! grep -Eq '^ID="?kali"?$' /etc/os-release; then
        printf '%s\n' '安装器需要 Kali Linux。' >&2
        return 1
    fi
    case "$(uname -m)" in
        x86_64|aarch64) ;;
        *) printf '%s\n' '只支持 AMD64 和 ARM64。' >&2; return 1 ;;
    esac
    if (( BASH_VERSINFO[0] < 5 )); then
        printf '%s\n' '需要 Bash 5 或以上。' >&2
        return 1
    fi
}
kst_confirm() {
    local answer
    [[ -t 0 ]] || return 1
    read -r -p "$1 [y/N] " answer || return 1
    [[ $answer == y || $answer == Y ]]
}
kst_launcher() {
    printf '#!/usr/bin/env bash\nexec %q "$@"\n' "$1/kali-toolkit.sh"
}

# 使用单独的源定义和索引目录，避免更改现有 APT 源和索引。
kst_install_official() (
    set -euo pipefail
    local package work
    local -a admin=() options
    for package in "$@"; do
        [[ $package =~ ^[a-z0-9][a-z0-9.+-]*$ ]] || {
            printf '无效的软件包名：%s\n' "$package" >&2
            return 1
        }
    done
    if (( EUID != 0 )); then
        admin=(sudo)
    fi
    [[ -r /usr/share/keyrings/kali-archive-keyring.gpg ]] || {
        printf '%s\n' '缺少 Kali 官方归档签名密钥。' >&2
        return 1
    }
    work=$(mktemp -d /tmp/kst-apt.XXXXXXXX)
    trap '${admin[@]+"${admin[@]}"} rm -rf -- "$work"' EXIT
    chmod 755 "$work"
    mkdir -m 755 "$work/lists"
    printf '%s\n' 'deb [signed-by=/usr/share/keyrings/kali-archive-keyring.gpg] http://http.kali.org/kali kali-rolling main contrib non-free non-free-firmware' > "$work/kali.list"
    chmod 644 "$work/kali.list"
    options=(-o "Dir::Etc::sourcelist=$work/kali.list" -o "Dir::Etc::sourceparts=-"
             -o "Dir::State::lists=$work/lists" -o "Dir::Cache::pkgcache=" -o "Dir::Cache::srcpkgcache=")
    "${admin[@]}" apt-get "${options[@]}" update
    "${admin[@]}" apt-get "${options[@]}" install -- "$@"
)

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    set -euo pipefail
    [[ ${1:-} == --install-official && $# -ge 2 ]] || exit 2
    shift
    kst_check_platform
    kst_confirm "确认更新临时索引并安装软件包：$*？" || exit 1
    kst_install_official "$@"
fi
