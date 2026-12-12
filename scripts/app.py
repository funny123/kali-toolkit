"""菜单与业务模块的交互协调。"""
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

from config_validator import catalog, check, value
from executor import executable, prepare, run, secrets_for, version
from report_generator import FORMATS, make_report
from storage import Store, write_json
from ui import UI

STATUS = {"success": "成功", "failed": "失败", "timeout": "超时", "interrupted": "已中断"}


class Application:
    def __init__(self, root, data, text):
        self.root = root
        self.data = data
        self.force_text = text
        self.ui = self.make_ui()
        self.store = Store(root, data["scope"])

    def make_ui(self):
        settings = self.data["settings"]["ui"]
        return UI("text" if self.force_text else settings["backend"], settings["theme"])

    def main(self):
        extras = {"10": ("工具管理中心", self.manager), "11": ("安全测试项目", self.projects),
                  "12": ("历史执行日志", self.history), "13": ("安全报告管理", self.reports),
                  "14": ("系统设置", self.settings)}
        while True:
            project = self.store.project()
            rules = project["scope"]
            scope_text = "未授权"
            if rules["project"]["authorized"]:
                scope_text = ", ".join(x for key in ("allowed_hosts", "allowed_urls", "allowed_cidrs")
                                       for x in rules["scope"][key]) or "无授权目标"
                if rules["scope"]["excluded_hosts"]:
                    scope_text += "；排除 " + ", ".join(rules["scope"]["excluded_hosts"])
            entries = [(key, f"{i:02d}  {group['name']}") for i, (key, group)
                       in enumerate(self.data["groups"].items(), 1)]
            entries += [(key, f"{key}  {label}") for key, (label, _) in extras.items()]
            choice = self.ui.menu("KALI SECURITY TOOLKIT V2.0",
                                  entries + [("00", "00  退出程序")],
                                  f"项目 {project['name']} ｜ UID {os.geteuid()} ｜ 授权范围 {scope_text}")
            if choice in (None, "00"):
                return
            try:
                if choice in extras:
                    extras[choice][1]()
                else:
                    self.tool_list([tool for tool in self.data["tools"].values() if tool["group"] == choice])
            except (ValueError, OSError) as exc:
                self.ui.message("操作失败", str(exc))
            except KeyboardInterrupt:
                self.ui.message("操作已中断", "已返回主菜单")

    def active(self, tool):
        return "blocked_reason" not in tool and self.store.state.get("enabled", {}).get(tool["id"], tool["enabled"])

    def tool_list(self, tools):
        while True:
            choice = self.ui.menu("工具列表", [(t["id"], f"{t['name']} · {t['description']} "
                                   f"[{'已安装' if executable(t) else '未安装'}"
                                   f"{'' if self.active(t) else ' / 禁用'}]") for t in tools])
            if choice is None:
                return
            try:
                self.tool(self.data["tools"][choice])
            except (ValueError, OSError) as exc:
                self.ui.message("工具操作失败", str(exc))

    def tool(self, tool):
        id = tool["id"]
        while True:
            installed = bool(executable(tool))
            active = self.active(tool)
            favorite = id in self.store.state.get("favorites", [])
            entries = []
            if active and installed:
                entries.append(("run", "配置参数并执行"))
            entries.append(("help", "查看说明"))
            if installed and tool.get("version_args"):
                entries.append(("version", "查询版本"))
            entries.append(("favorite", "取消收藏" if favorite else "收藏工具"))
            if "blocked_reason" not in tool:
                entries.append(("toggle", "停用配置" if active else "启用配置"))
            if not installed:
                entries.append(("install", "查看安装方式"))
            state = "仅供查阅" if "blocked_reason" in tool else "可执行" if active else "已停用"
            installed_label = "已安装" if installed else "未安装"
            choice = self.ui.menu(tool["name"], entries,
                                  f"{installed_label}  ·  {state}\n{tool['description']}")
            if choice is None:
                return
            if choice == "run":
                if self.active(tool):
                    self.form(dict(tool, enabled=True))
                else:
                    self.ui.message(tool["name"], tool.get("blocked_reason", "该配置已禁用"))
            elif choice == "help":
                help_data = tool.get("help", {})
                self.ui.message(tool["name"], "\n".join(
                    [help_data.get("description", tool["description"]), help_data.get("example", ""),
                     tool.get("blocked_reason", "")]))
            elif choice == "version":
                self.ui.message(tool["name"], version(tool))
            elif choice == "favorite":
                favorites = list(self.store.state.get("favorites", []))
                if id in favorites:
                    favorites.remove(id)
                else:
                    favorites.append(id)
                self.store.save_state("favorites", favorites)
            elif choice == "toggle":
                check("blocked_reason" not in tool, id, tool.get("blocked_reason", "功能受限"))
                enabled = dict(self.store.state.get("enabled", {}))
                enabled[id] = not self.active(tool)
                self.store.save_state("enabled", enabled)
            else:
                self.install(tool)

    def install(self, tool):
        package = tool["package"]
        command = ["sudo", "apt-get", "install", "--", package]
        release = Path("/etc/os-release")
        if not (release.is_file() and "ID=kali" in release.read_text().splitlines() and shutil.which("apt-get")):
            self.ui.message("Kali 软件包", shlex.join(command))
            return
        ret = subprocess.call(["bash", str(self.root / "lib/dependency.sh"), "--install-official", package])
        self.ui.message("软件包安装", f"退出码 {ret}")

    def form(self, tool):
        project = self.store.project()
        check(project["status"] == "active", "project.status", "当前项目已归档")
        settings = self.data["settings"]
        fields = {field["id"]: field for field in tool["fields"]}
        current = {key: field.get("default") for key, field in fields.items()}
        timeout = tool.get("timeout", settings["execution"]["default_timeout"])
        save = settings["logging"]["enabled"]
        while True:
            entries = [(f"field:{key}", f"{field['label']} · "
                        + ("[已脱敏]" if field.get("sensitive") and current[key] else str(current[key] if
                           current[key] is not None else "未填写"))) for key, field in fields.items()]
            entries += [("timeout", f"超时 {timeout} 秒"), ("save", f"保存日志 {'是' if save else '否'}"),
                        ("run", "预览命令并执行"), ("help", "查看帮助")]
            choice = self.ui.menu(tool["name"], entries, tool["description"])
            try:
                if choice is None:
                    return
                if choice.startswith("field:"):
                    key = choice[6:]
                    raw = self.ui.field(tool["name"], fields[key], current[key])
                    if raw is not None:
                        current[key] = value(fields[key], raw)
                elif choice == "timeout":
                    raw = self.ui.entry(tool["name"], "超时秒数", timeout)
                    if raw is not None:
                        timeout = value(dict(id="timeout", type="integer", required=True, min=1, max=86400), raw)
                elif choice == "save":
                    save = not save
                elif choice == "help":
                    self.ui.message(tool["name"], tool.get("help", {}).get("description", tool["description"]))
                else:
                    argv, masked, target = prepare(tool, current, project["scope"])
                    if not self.ui.confirm("确认执行", shlex.join(masked)):
                        continue
                    tool_version = version(tool)
                    secrets = secrets_for(tool, current)
                    folder = self.store.new_log(project["id"]) if save else None
                    record = run(argv, masked, tool, project["id"], target, timeout, folder, secrets, tool_version)
                    if folder:
                        write_json(folder / "metadata.json", record)
                    recent = self.store.state.get("recent", [])
                    self.store.save_state("recent", [tool["id"], *(x for x in recent if x != tool["id"])][:20])
                    self.ui.message("执行完成", f"状态 {STATUS[record['status']]} ｜退出码 {record['exit_code']} "
                                    f"｜耗时 {record['duration']} 秒\n日志 {folder or '未保存'}")
                    if folder and self.ui.confirm("执行日志", "查看本次执行的日志？"):
                        self.view_log(record)
                    return
            except (OSError, ValueError) as exc:
                self.ui.message("执行或参数错误", str(exc))

    def manager(self):
        tools = list(self.data["tools"].values())
        choice = self.ui.menu("工具管理中心", [("all", "全部工具"), ("yes", "已安装"), ("no", "未安装"),
                              ("search", "搜索工具名称"), ("favorites", "收藏"), ("recent", "最近使用"),
                              ("validate", "检查 YAML"), ("reload", "重新加载 YAML")])
        if choice in ("validate", "reload"):
            data = catalog(self.root / "config")
            if choice == "reload":
                self.data = data
                self.store.default_scope = data["scope"]
                self.ui = self.make_ui()
            self.ui.message("配置检查", f"有效配置 {len(data['tools'])} 条")
        elif choice in ("favorites", "recent"):
            self.tool_list([self.data["tools"][id] for id in self.store.state.get(choice, []) if id in self.data["tools"]])
        elif choice == "search":
            needle = self.ui.entry("工具搜索", "关键字")
            if needle is not None:
                self.tool_list([t for t in tools if needle.casefold() in (t["id"] + " " + t["name"]).casefold()])
        elif choice in ("all", "yes", "no"):
            self.tool_list([t for t in tools if choice == "all" or bool(executable(t)) == (choice == "yes")])

    def projects(self):
        choice = self.ui.menu("安全测试项目", [("create", "创建项目"), ("switch", "切换项目"),
                              ("view", "查看当前项目与范围"), ("status", "归档或恢复当前项目")])
        if choice == "view":
            self.ui.message("当前项目", json.dumps(self.store.project(), ensure_ascii=False, indent=2))
        elif choice == "status":
            project = self.store.project()
            check(project["id"] != "default", "project.id", "默认项目不可归档")
            status = "archived" if project["status"] == "active" else "active"
            if self.ui.confirm("项目状态", "归档当前项目？" if status == "archived" else "恢复当前项目？"):
                project["status"] = status
                write_json(self.root / "projects" / f"{project['id']}.json", project)
        elif choice == "switch":
            project_id = self.ui.menu("切换项目", [(p["id"], f"{p['name']} ({p['id']})") for p in self.store.projects()])
            if project_id:
                self.store.save_state("project", project_id)
        elif choice == "create":
            entries = []
            for label in ("项目编号", "项目名称", "项目描述", "授权说明"):
                item = self.ui.entry("创建项目", label)
                if item is None:
                    return
                entries.append(item)
            rules = {}
            for key, label in (("allowed_hosts", "允许的 IP 地址"), ("allowed_urls", "允许的完整 URL"),
                               ("allowed_cidrs", "允许的 CIDR"), ("excluded_hosts", "排除的 IP 地址")):
                item = self.ui.entry("创建项目", label + "，以空格分隔")
                if item is None:
                    return
                rules[key] = item.split()
            authorized = self.ui.confirm("确认授权范围", "确认已获得上述范围的测试授权？")
            project = self.store.create(*entries, rules, authorized)
            self.store.save_state("project", project["id"])

    def view_log(self, record, needle=""):
        sections = []
        for label, filename in record["logs"].items():
            with Path(filename).open("rb") as stream:
                raw = stream.read(262145)
            output = raw[:262144].decode("utf-8", "replace")
            if needle:
                output = "\n".join(line for line in output.splitlines() if needle.casefold() in line.casefold())
            sections.append(f"{label}\n{output}" + ("\n[已截断，请导出查看完整日志]" if len(raw) > 262144 else ""))
        self.ui.message("执行日志", "\n\n".join(sections) or "未保存输出")

    def history(self):
        title = "历史执行日志"
        filters = []
        for field in ("项目编号", "日期 YYYY-MM-DD", "工具名称", "状态 success/failed/timeout/interrupted"):
            item = self.ui.entry(title, field + "（留空显示全部）")
            if item is None:
                return
            filters.append(item)
        items = self.store.records(*filters)
        selected = self.ui.menu(title, [(str(i), f"{r['started']} {r['project_id']} {r['tool_name']} {r['status']}")
                                       for i, (_, r) in enumerate(items)])
        if selected is None:
            return
        path, record = items[int(selected)]
        action = self.ui.menu(title, [("view", "查看"), ("meta", "查看元数据"), ("search", "搜索输出"),
                              ("export", "导出 ZIP"), ("delete", "删除任务日志")])
        if action == "view":
            self.view_log(record)
        elif action == "meta":
            self.ui.message(title, json.dumps(record, ensure_ascii=False, indent=2))
        elif action == "search":
            needle = self.ui.entry(title, "输出关键字")
            if needle is not None:
                self.view_log(record, needle)
        elif action == "export":
            self.ui.message("日志已导出", self.store.export(path))
        elif action == "delete" and self.ui.confirm("确认删除", str(path)):
            self.store.delete(path)

    def reports(self):
        project = self.store.project()
        action = self.ui.menu("安全报告管理", [("make", "生成当前项目报告"), ("view", "列出当前项目报告")])
        if action == "view":
            folder = self.root / "reports" / project["id"]
            check(not folder.is_symlink(), folder, "拒绝符号链接")
            files = sorted(path for path in folder.glob("*") if path.is_file() and not path.is_symlink())
            self.ui.message("项目报告", "\n".join(map(str, files)) or "暂无报告")
        elif action == "make":
            default = self.data["settings"]["report"]["default_format"]
            options = [default, *(fmt for fmt in FORMATS if fmt != default)]
            fmt = self.ui.menu("报告格式", [(x, FORMATS[x].upper()) for x in options])
            if fmt is None:
                return
            findings = {}
            if self.ui.confirm("人工记录", "在报告中填写已确认问题、待验证问题或修复建议？"):
                for key, label in (("confirmed", "已确认问题"), ("pending", "待验证问题"), ("recommendations", "修复建议")):
                    text = self.ui.entry("人工记录", label)
                    if text is None:
                        return
                    findings[key] = [text] if text else []
            self.ui.message("报告已生成", make_report(self.store, project, fmt, findings))

    def settings(self):
        action = self.ui.menu("系统设置", [("view", "查看设置"), ("prune", "清理超过保留期的日志")])
        if action == "view":
            self.ui.message("系统设置", f"{self.root / 'config/settings.yaml'}\n"
                            + json.dumps(self.data["settings"], ensure_ascii=False, indent=2))
        elif action == "prune":
            from datetime import date, timedelta
            days = self.data["settings"]["logging"]["retention_days"]
            cutoff = date.today() - timedelta(days=days)
            expired = [path for path, _ in self.store.records()
                       if date.fromisoformat(path.parent.name) < cutoff]
            if expired and self.ui.confirm("确认删除", f"删除 {cutoff} 之前的 {len(expired)} 条任务日志？"):
                for path in expired:
                    self.store.delete(path)
                self.ui.message("日志清理", f"已删除 {len(expired)} 条任务日志")
            elif not expired:
                self.ui.message("日志清理", "没有超过保留期的日志")
