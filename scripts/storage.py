"""项目、界面状态和执行记录本地存储。"""
import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from config_validator import ID, check, scope

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
TASK = re.compile(r"[0-9a-f]{32}")


def read_json(path):
    if path.is_symlink():
        raise ValueError(f"拒绝读取符号链接 {path}")
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(path, data, *, replace=True):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        if replace:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def directory(root, *parts):
    path = root
    for part in parts:
        path /= part
        check(not path.is_symlink(), path, "拒绝符号链接目录")
        path.mkdir(mode=0o700, exist_ok=True)
        check(path.is_dir(), path, "不是目录")
    return path


class Store:
    def __init__(self, root, default_scope):
        self.root = root
        self.default_scope = default_scope
        for name in ("projects", "logs", "reports", "cache"):
            directory(root, name)
        self.state_path = root / "cache/state.json"
        self.state = read_json(self.state_path) if self.state_path.exists() else {}
        check(isinstance(self.state, dict), self.state_path, "需要 JSON 对象")

    def save_state(self, key, data):
        self.state[key] = data
        write_json(self.state_path, self.state)

    def project(self, id=None):
        id = id or self.state.get("project") or "default"
        if id == "default":
            return dict(id=id, name=self.default_scope["project"]["name"], status="active",
                        created=None, description="", authorization="", scope=self.default_scope)
        check(isinstance(id, str) and ID.fullmatch(id), "project.id", "无效项目编号")
        path = self.root / "projects" / (id + ".json")
        data = read_json(path)
        check(isinstance(data, dict) and data.get("id") == id, path, "项目编号不一致")
        scope(data.get("scope"), str(path))
        return data

    def projects(self):
        return [self.project("default"), *(self.project(path.stem)
                for path in sorted((self.root / "projects").glob("*.json")))]

    def create(self, id, name, description, authorization, rules, authorized):
        check(ID.fullmatch(id) and id != "default", "project.id", "需要小写字母、数字、下划线或连字符")
        check(bool(name.strip()), "project.name", "需要项目名称")
        check(not authorized or bool(authorization.strip()), "project.authorization", "需要授权说明")
        data = dict(id=id, name=name, description=description, authorization=authorization,
                    created=datetime.now().astimezone().isoformat(), status="active",
                    log_dir=f"logs/{id}", report_dir=f"reports/{id}",
                    scope=scope({"project": {"name": name, "authorized": authorized}, "scope": rules}, "scope"))
        path = self.root / "projects" / f"{id}.json"
        write_json(path, data, replace=False)
        return data

    def new_log(self, project):
        date = datetime.now().astimezone().date().isoformat()
        return directory(self.root, "logs", project, date, uuid.uuid4().hex)

    def records(self, project="", date="", tool="", status=""):
        items = []
        for path in (self.root / "logs").glob("*/*/*/metadata.json"):
            project_id, day, task = path.relative_to(self.root / "logs").parts[:3]
            if (not ID.fullmatch(project_id) or not DATE.fullmatch(day) or not TASK.fullmatch(task)
                    or any(p.is_symlink() for p in (path.parent, path.parent.parent, path.parent.parent.parent, path))):
                continue
            if (project and project_id != project) or (date and date != day):
                continue
            record = read_json(path)
            if (tool and tool.casefold() not in (record["tool_name"] + " " + record["tool_id"]).casefold()
                    or status and status != record["status"]):
                continue
            record["logs"] = {label: str(path.parent / (label + ".log")) for label in ("stdout", "stderr")
                              if (path.parent / (label + ".log")).is_file()
                              and not (path.parent / (label + ".log")).is_symlink()}
            items.append((path.parent, record))
        return sorted(items, key=lambda entry: entry[1]["started"], reverse=True)

    def export(self, path):
        destination = directory(self.root, "cache", "exports")
        path = self.checked_task(path)
        for log in path.iterdir():
            check(log.name in ("stdout.log", "stderr.log", "metadata.json") and not log.is_symlink()
                  and log.is_file(), log, "无效日志条目")
        return Path(shutil.make_archive(str(destination / uuid.uuid4().hex), "zip", root_dir=path))

    def checked_task(self, path):
        parts = path.relative_to(self.root / "logs").parts
        check(len(parts) == 3 and ID.fullmatch(parts[0]) and DATE.fullmatch(parts[1]) and TASK.fullmatch(parts[2]),
              path, "无效任务路径")
        check(path.is_dir() and path.resolve() == path, path, "无效任务目录")
        return path

    def delete(self, path):
        shutil.rmtree(self.checked_task(path))
