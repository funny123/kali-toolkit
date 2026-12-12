"""生成本地静态报告。所有问题均来自人工记录。"""
import argparse
import html
import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

from config_reader import ROOT
from config_validator import catalog, check
from storage import Store, directory

FORMATS = {"txt": "txt", "markdown": "md", "json": "json", "html": "html"}
LIMIT = 131072


def make_report(store, project, format, findings=None):
    check(format in FORMATS, "report.format", "不支持的格式")
    records = [entry for _, entry in store.records(project=project["id"])]
    raw = []
    for record in records:
        outputs = {}
        for label, filename in record["logs"].items():
            with Path(filename).open("rb") as stream:
                chunk = stream.read(LIMIT + 1)
            outputs[label] = {"text": chunk[:LIMIT].decode("utf-8", "replace"), "truncated": len(chunk) > LIMIT}
        raw.append(dict(task_id=record["task_id"], outputs=outputs))
    findings = findings or {}
    report = {
        "项目信息": {k: v for k, v in project.items() if k != "scope"},
        "授权范围": project["scope"],
        "工具": sorted({record["tool_id"] for record in records}),
        "执行记录": records,
        "原始输出": raw,
        "已确认的问题": findings.get("confirmed", []),
        "待人工验证": findings.get("pending", []),
        "修复建议": findings.get("recommendations", []),
        "日志索引": {record["task_id"]: record["logs"] for record in records},
    }
    content = json.dumps(report, ensure_ascii=False, indent=2)
    if format == "html":
        content = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>安全测试报告</title>'
                   '<style>body{margin:2rem;font:16px sans-serif;color:#182333}pre{white-space:pre-wrap;'
                   'overflow-wrap:anywhere;background:#edf1f7;padding:1rem}</style><h1>安全测试报告</h1>'
                   + "".join(f"<h2>{html.escape(key)}</h2><pre>{html.escape(json.dumps(data, ensure_ascii=False, indent=2))}</pre>"
                             for key, data in report.items()) + "</html>\n")
    elif format == "markdown":
        sections = []
        for key, data in report.items():
            body = json.dumps(data, ensure_ascii=False, indent=2)
            fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", body)), default=0))
            sections.append(f"## {key}\n\n{fence}json\n{body}\n{fence}\n")
        content = "# 安全测试报告\n\n" + "\n".join(sections)
    elif format == "txt":
        content = "安全测试报告\n\n" + "\n\n".join(
            key + "\n" + json.dumps(data, ensure_ascii=False, indent=2) for key, data in report.items())
    folder = directory(store.root, "reports", project["id"])
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:12]}.{FORMATS[format]}"
    with path.open("x", encoding="utf-8") as stream:
        stream.write(content)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project")
    parser.add_argument("--format", choices=FORMATS)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        data = catalog(ROOT / "config")
        store = Store(ROOT, data["scope"])
        print(make_report(store, store.project(args.project), args.format or data["settings"]["report"]["default_format"]))
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc))
