"""dialog 和数字菜单共享交互接口。"""
import getpass
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from executor import safe_display


class UI:
    def __init__(self, preference):
        self.dialog = shutil.which("dialog") if preference == "dialog" and all(
            stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)) else None

    def widget(self, title, *args):
        try:
            result = subprocess.run([self.dialog, "--stdout", "--clear", "--title",
                                     safe_display(title), *args], stdout=subprocess.PIPE,
                                    text=True, errors="replace")
        except KeyboardInterrupt:
            return None
        except OSError:
            self.dialog = None
            return None
        if result.returncode == 255:
            return None
        return result.stdout.rstrip("\n") if result.returncode == 0 else None

    @staticmethod
    def read(prompt, secret=False):
        try:
            return getpass.getpass(prompt) if secret else input(prompt)
        except (EOFError, KeyboardInterrupt):
            print()
            return None

    def menu(self, title, entries, prompt="请选择"):
        if not entries:
            self.message(title, "暂无记录")
            return None
        if self.dialog:
            args = [x for key, label in entries for x in (key, safe_display(label))]
            return self.widget(title, "--menu", safe_display(prompt), "0", "0", "0", *args)
        print(f"\n{safe_display(title)}\n{safe_display(prompt)}")
        for index, (_, label) in enumerate(entries, 1):
            print(f" {index:2}  {safe_display(label)}")
        choice = self.read("序号（0 返回）> ")
        if choice is not None and choice in {str(i) for i in range(1, len(entries) + 1)}:
            return entries[int(choice) - 1][0]
        return None

    def message(self, title, message):
        content = safe_display(str(message))
        if self.dialog:
            with tempfile.TemporaryDirectory(prefix="kst-") as folder:
                path = Path(folder) / "screen.txt"
                path.write_text(content, encoding="utf-8")
                self.widget(title, "--textbox", str(path), "0", "0")
        else:
            print(f"\n{safe_display(title)}\n{content}")

    def confirm(self, title, message):
        if self.dialog:
            return self.widget(title, "--defaultno", "--yesno", safe_display(message), "0", "0") is not None
        print(f"\n{safe_display(title)}\n{safe_display(message)}")
        return (self.read("确认？[y/N] ") or "").lower() == "y"

    def entry(self, title, label, default="", secret=False):
        if self.dialog:
            return self.widget(title, "--passwordbox" if secret else "--inputbox",
                               safe_display(label), "0", "0", "" if secret else safe_display(str(default)))
        result = self.read(f"{safe_display(label)}{f' [{safe_display(str(default))}]' if default != '' and not secret else ''}> ",
                           secret=secret)
        return default if result == "" and default != "" and not secret else result

    def field(self, title, field, current):
        kind, label = field["type"], field["label"]
        if kind == "boolean":
            result = self.menu(title, [("keep", f"保持当前值 ({'是' if current else '否'})"),
                                       ("yes", "是"), ("no", "否")], label)
            return current if result == "keep" else {"yes": True, "no": False}.get(result)
        if kind == "select":
            choices = [(str(i), option) for i, option in enumerate(field["options"])]
            selected = self.menu(title, choices, label)
            return field["options"][int(selected)] if selected is not None else None
        if kind == "multiselect":
            options = field["options"]
            if self.dialog:
                args = [x for i, option in enumerate(options)
                        for x in (str(i + 1), safe_display(option), "on" if option in (current or []) else "off")]
                response = self.widget(title, "--separate-output", "--checklist", label, "0", "0", "0", *args)
                return [options[int(i) - 1] for i in response.splitlines()] if response is not None else None
            print("\n".join(f"{i+1}: {option}" for i, option in enumerate(options)))
            default = ",".join(str(i+1) for i, option in enumerate(options) if option in (current or []))
            response = self.entry(title, f"{label}，输入逗号分隔序号，输入 - 清空", default)
            if response is None:
                return None
            if response in ("", "-"):
                return []
            if not all(index in {str(i + 1) for i in range(len(options))} for index in response.split(",")):
                raise ValueError(f"{field['id']}: 选择序号无效")
            return [options[int(i)-1] for i in response.split(",")]
        return self.entry(title, label, "" if current is None else current, field.get("sensitive", False))
