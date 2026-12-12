"""读取本地配置，校验后提供命令行 JSON 接口。"""
import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ConfigError(ValueError):
    pass


def load(path):
    import yaml

    try:
        if path.stat().st_size > 262144:
            raise ValueError("文件超过 256 KiB")
        with path.open(encoding="utf-8") as stream:
            return yaml.safe_load(stream)
    except (OSError, UnicodeError, ValueError, yaml.YAMLError) as exc:
        raise ConfigError(f"{path} / YAML: {exc}") from exc


def main():
    from config_validator import catalog

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT / "config")
    args = parser.parse_args()
    try:
        print(json.dumps(catalog(args.root), ensure_ascii=False, indent=2))
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # 保持异常类型与导入方一致。
    sys.modules["config_reader"] = sys.modules[__name__]
    raise SystemExit(main())
