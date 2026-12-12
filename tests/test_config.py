import json
import sys
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from config_reader import ROOT
from config_validator import ConfigError, catalog
from executor import executable


class ConfigTests(unittest.TestCase):
    def test_catalog_groups_and_tools(self):
        data = catalog(ROOT / "config")
        self.assertEqual(len(data["groups"]), 9)
        self.assertGreaterEqual(len(data["tools"]), 45)
        self.assertEqual(data["tools"]["curl-head"]["group"], "web")
        self.assertFalse(data["tools"]["nikto"]["enabled"])

    def test_detect_available_and_missing(self):
        self.assertIsNotNone(executable({"executable": Path(sys.executable).name})
                             or executable({"executable": "sh"}))
        self.assertIsNone(executable({"executable": "kst-missing-test-21dc7f"}))

    def test_add_document_and_reject_bad_schema(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = Path(temporary) / "config"
            shutil.copytree(ROOT / "config", config)
            added = config / "tools/added.yaml"
            tool = {"id": "local-extra", "name": "本地测试", "executable": "uname", "package": "coreutils",
                    "enabled": True, "requires_root": False, "network_access": False, "description": "测试",
                    "fields": [], "args": ["-m"]}
            data = {"schema_version": 1, "group": {"id": "system"}, "tools": [tool]}
            added.write_text(yaml.safe_dump(data), encoding="utf-8")
            self.assertIn("local-extra", catalog(config)["tools"])
            tool["args"] = ["{unknown}"]
            added.write_text(yaml.safe_dump(data), encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, r"added.yaml.tools\[0\].args.*unknown"):
                catalog(config)
            added.write_text("!!python/object/apply:os.getcwd []", encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, r"added.yaml / YAML"):
                catalog(config)

    def test_menu_start_exit_and_dialog_absence(self):
        # 非 TTY 时无论是否安装 dialog，应用均应进入数字菜单。
        for selection in ("0\n", ""):
            with self.subTest(selection=selection):
                result = subprocess.run(["bash", str(ROOT / "kali-toolkit.sh")], input=selection, text=True,
                                        capture_output=True, timeout=5, check=True)
                self.assertIn("KALI SECURITY TOOLKIT V2.0", result.stdout)
                self.assertIn("管理", result.stdout)
                self.assertIn("退出程序", result.stdout)

    def test_run_local_tool_from_main_menu(self):
        if not shutil.which("file"):
            self.skipTest("缺少 file")
        with tempfile.TemporaryDirectory(prefix="kst project ") as temporary:
            root = Path(temporary)
            for folder in ("scripts", "config"):
                shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("VERSION", "kali-toolkit.sh"):
                shutil.copy2(ROOT / name, root / name)
            for path in (root / "config/tools").glob("*.yaml"):
                if path.stem != "forensic":
                    path.unlink()
                    continue
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                data["tools"] = [tool for tool in data["tools"] if tool["id"] == "file"]
                path.write_text(yaml.safe_dump(data), encoding="utf-8")
            input_file = root / "示例 ; 文本.txt"
            input_file.write_text("local sample\n", encoding="utf-8")
            commands = ["1", str(input_file), "n",
                        "1", str(root / "missing.txt"), str(input_file), "y", "0"]
            result = subprocess.run(["bash", str(root / "kali-toolkit.sh"), "--text"],
                                    input="\n".join(commands) + "\n", text=True,
                                    capture_output=True, timeout=10, check=True)
            self.assertIn("执行完成", result.stdout)
            self.assertIn("参数错误", result.stdout)
            self.assertNotIn("配置参数并执行", result.stdout)
            files = list((root / "logs").glob("default/*/*/metadata.json"))
            self.assertEqual(len(files), 1)
            record = json.loads(files[0].read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "success")
            self.assertEqual(record["tool_id"], "file")
            self.assertIn("text", (files[0].parent / "stdout.log").read_text(encoding="utf-8"))
