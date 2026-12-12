import copy
import tempfile
import unittest
from pathlib import Path

from config_reader import ROOT
from config_validator import ConfigError, authorize, catalog, value
from executor import prepare
from ui import UI

SCOPE = {"project": {"name": "测试", "authorized": True},
         "scope": {"allowed_hosts": ["127.0.0.1", "::1"], "allowed_urls": ["http://127.0.0.2:8000/ok"],
                   "allowed_cidrs": ["127.1.0.0/24"], "excluded_hosts": ["127.1.0.10"]}}


class ValidatorTests(unittest.TestCase):
    def test_field_types(self):
        with tempfile.TemporaryDirectory(prefix="含 空格 ") as temporary:
            target = Path(temporary) / "数据.txt"
            target.touch()
            valid = [
                ("string", "中文 ; $()", "中文 ; $()", {}), ("integer", "5", 5, {"min": 1, "max": 5}),
                ("boolean", False, False, {}), ("host", "::1", "::1", {}),
                ("url", "https://127.0.0.1:8443/p", "https://127.0.0.1:8443/p", {}),
                ("port", "65535", 65535, {}), ("ports", "80,4000-4010", "80,4000-4010", {}),
                ("file", str(target), str(target.resolve()), {}),
                ("directory", temporary, str(Path(temporary).resolve()), {}),
                ("select", "a", "a", {"options": ["a", "b"]}),
                ("multiselect", ["b", "a"], ["b", "a"], {"options": ["a", "b"]}),
            ]
            for kind, raw, expected, extra in valid:
                self.assertEqual(value(dict(id="test", type=kind, required=True, **extra), raw), expected)
        for kind, raw in [("integer", True), ("port", 65536), ("host", "-q"), ("host", "1.2.3.999"),
                          ("boolean", "false"), ("ports", "40-20"), ("file", "/kst-missing-file"),
                          ("url", "file:///etc/hosts"), ("url", "http://user@127.0.0.1"),
                          ("url", "https://127.0.0.1:0/"), ("string", "\x1b[2J")]:
            with self.subTest(kind=kind, raw=raw), self.assertRaises(ConfigError):
                value(dict(id="test", type=kind, required=True), raw)

    def test_fail_closed_scope(self):
        for target, kind in [("127.0.0.1", "host"), ("::1", "host"), ("127.1.0.9", "host"),
                             ("http://127.0.0.2:8000/ok", "url"), ("http://[::1]:8080", "url")]:
            authorize(SCOPE, target, kind)
        for target, kind in [("127.1.0.10", "host"), ("http://127.1.0.10", "url"),
                             ("127.0.0.3", "host"), ("localhost", "host"), ("0x7f000001", "host"),
                             ("http://127.0.0.2:8000/other", "url"), ("http://127.0.0.1:080/", "url"),
                             ("http://127.0.0.1./", "url"), ("http://[::ffff:7f00:1]", "url")]:
            with self.subTest(target=target), self.assertRaises(ConfigError):
                authorize(SCOPE, target, kind)
        disabled = copy.deepcopy(SCOPE)
        disabled["project"]["authorized"] = False
        with self.assertRaises(ConfigError):
            authorize(disabled, "127.0.0.1", "host")

    def test_curl_has_no_redirect_or_proxy_mode(self):
        import shutil
        if not shutil.which("curl"):
            self.skipTest("缺少 curl")
        tool = catalog(ROOT / "config")["tools"]["curl-head"]
        argv, masked, target = prepare(tool, {"url": "http://127.0.0.1/"} , SCOPE)
        self.assertEqual(argv, masked)
        self.assertEqual(target, argv[-1])
        self.assertEqual(argv[1], "-q")
        self.assertIn("--noproxy", argv)
        self.assertNotIn("--location", argv)

    def test_text_backend_when_dialog_cannot_be_found(self):
        from unittest.mock import patch
        with patch("ui.shutil.which", return_value=None), patch("sys.stdin.isatty", return_value=True), \
                patch("sys.stdout.isatty", return_value=True), patch("sys.stderr.isatty", return_value=True):
            self.assertIsNone(UI("dialog").dialog)

    def test_dialog_theme_menu_size_and_hidden_tags(self):
        import os
        from unittest.mock import patch
        from ui import THEME_FILE, fit

        self.assertEqual(fit("选择 A", 6), "选择 A")
        self.assertEqual(fit("选择工具", 5), "选择…")
        ui = UI("text")
        ui.dialog = "dialog"
        options = [(str(index), f"工具 {index}") for index in range(15)]
        with patch("ui.shutil.get_terminal_size", return_value=os.terminal_size((80, 26))), \
                patch("ui.subprocess.run") as dialog:
            dialog.return_value.returncode = 0
            dialog.return_value.stdout = "4"
            self.assertEqual(ui.menu("工具中心", options), "4")
            argv = dialog.call_args.args[0]
            self.assertIn("--no-tags", argv)
            self.assertEqual(argv[argv.index("--menu") + 2:argv.index("--menu") + 5], ["23", "76", "15"])
            self.assertEqual(dialog.call_args.kwargs["env"]["DIALOGRC"], str(THEME_FILE))
        with patch("ui.shutil.get_terminal_size", return_value=os.terminal_size((24, 10))), \
                patch.object(ui, "read", return_value="5"), patch("builtins.print"):
            self.assertEqual(ui.menu("工具中心", options), "4")
