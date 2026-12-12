"""Kali Security Toolkit 本地终端入口。"""
import argparse
import os
import platform
import shutil
import sys
from pathlib import Path


def cli():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Kali Security Toolkit V2.0 本地安全诊断与审计")
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--version", action="version", version=(root / "VERSION").read_text().strip())
    flags.add_argument("--doctor", action="store_true", help="检查环境、依赖、配置与目录")
    flags.add_argument("--list-groups", action="store_true", help="列出分类")
    flags.add_argument("--list-tools", action="store_true", help="列出工具与安装状态")
    flags.add_argument("--check-config", action="store_true", help="验证配置")
    flags.add_argument("--logs", action="store_true", help="列出历史日志")
    parser.add_argument("--text", action="store_true", help="使用数字菜单")
    args = parser.parse_args()
    os.umask(0o077)
    if args.doctor:
        return doctor(root)
    try:
        from config_validator import catalog
        from executor import executable
        from storage import Store
        data = catalog(root / "config")
        if args.check_config:
            print(f"配置有效，{len(data['groups'])} 个分类，{len(data['tools'])} 个工具配置")
        elif args.list_groups:
            for info in data["groups"].values():
                print(info["id"], info["name"], sep="\t")
        elif args.list_tools:
            for tool in data["tools"].values():
                print(tool["id"], tool["group"], "已安装" if executable(tool) else "未安装",
                      "可执行" if tool["enabled"] else "禁用", sep="\t")
        elif args.logs:
            for path, record in Store(root, data["scope"]).records():
                print(record["started"], record["project_id"], record["tool_name"], record["status"], path, sep="\t")
        else:
            from app import Application
            Application(root, data, args.text).main()
    except ModuleNotFoundError as exc:
        if exc.name != "yaml":
            raise
        print("缺少 PyYAML，请安装 Kali 软件包 python3-yaml。", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130
    return 0


def doctor(root):
    bash = os.environ.get("KST_BASH_VERSION", "未知")
    print(f"系统：{platform.system()} {platform.release()} {platform.machine()}")
    print(f"Bash：{bash} / Python：{platform.python_version()} / UID：{os.geteuid()}")
    print(f"dialog：{shutil.which('dialog') or '缺失，使用数字菜单'}")
    config_ok = False
    try:
        import yaml
        from config_validator import catalog
        print(f"PyYAML：{yaml.__version__}")
        catalog(root / "config")
        config_ok = True
        print("配置：有效")
    except (ImportError, ValueError) as exc:
        print(f"配置或依赖：{exc}")
    writable = True
    for name in ("projects", "logs", "reports", "cache"):
        path = root / name
        valid = path.is_dir() and not path.is_symlink() and os.access(path, os.W_OK | os.X_OK)
        writable &= valid
        print(f"{name}：{'可写' if valid else '不可写、缺失或为符号链接'}")
    release = Path("/etc/os-release")
    kali = platform.system() == "Linux" and release.is_file() and "ID=kali" in release.read_text().splitlines()
    supported = kali and platform.machine() in ("x86_64", "aarch64") and bash.split(".")[0].isdigit() and int(
        bash.split(".")[0]) >= 5 and sys.version_info >= (3, 9)
    print(f"Kali 运行环境：{'符合' if supported else '当前环境不符合目标系统要求'}")
    return 0 if supported and config_ok and writable else 1


if __name__ == "__main__":
    raise SystemExit(cli())
