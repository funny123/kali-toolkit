import copy
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from config_reader import ROOT
from config_validator import ConfigError, catalog
from executor import Redactor, prepare, run
from report_generator import FORMATS, make_report
from storage import Store, write_json
from test_validator import SCOPE

TOOL = {"id": "fixture", "name": "本地测试程序"}


class ExecutorTests(unittest.TestCase):
    def test_literal_argv_and_option_injection(self):
        tool = dict(TOOL, executable="printf", enabled=True, network_access=False, requires_root=False,
                    package="coreutils", fields=[dict(id="arg", type="string", required=True)],
                    args=["%s", "{arg}"])
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            sentinel = folder / "never-created"
            arg = f"payload; touch {sentinel}; $(touch {sentinel})"
            argv, masked, target = prepare(tool, {"arg": arg}, SCOPE)
            result = run(argv, masked, TOOL, "default", target, 3, folder, show=False)
            self.assertEqual(result["status"], "success")
            self.assertFalse(sentinel.exists())
            self.assertEqual((folder / "stdout.log").read_text(), arg)
        for text in ("--flag", "@file"):
            with self.assertRaises(ConfigError):
                prepare(tool, {"arg": text}, SCOPE)

    def test_timeout_and_interrupt(self):
        argv = [sys.executable, "-c", "import time; time.sleep(30)"]
        start = time.monotonic()
        result = run(argv, argv, TOOL, "default", None, 0.2, show=False)
        self.assertEqual(result["status"], "timeout")
        self.assertLess(time.monotonic() - start, 3)
        timer = threading.Timer(0.2, os.kill, args=(os.getpid(), signal.SIGINT))
        timer.start()
        try:
            result = run(argv, argv, TOOL, "default", None, 3, show=False)
        finally:
            timer.cancel()
            timer.join()
        self.assertEqual(result["status"], "interrupted")
        self.assertIsNotNone(result["exit_code"])

    def test_logs_redaction_export_report_and_delete(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp).resolve(), SCOPE)
            project = store.create("fixture", "测试", "", "授权记录", SCOPE["scope"], True)
            with self.assertRaises(FileExistsError):
                store.create("fixture", "重复", "", "", SCOPE["scope"], False)
            folder = store.new_log(project["id"])
            args = [sys.executable, "-c", "import sys; print('<script>secret</script>'); print('ERR', file=sys.stderr)"]
            record = run(args, [args[0], "[masked]"], TOOL, project["id"], None, 3, folder,
                         secrets=["secret"], show=False)
            write_json(folder / "metadata.json", record)
            self.assertEqual(record["exit_code"], 0)
            self.assertEqual((folder / "stderr.log").read_text(), "ERR\n")
            self.assertEqual((folder / "stdout.log").read_text(), "<script>[REDACTED]</script>\n")
            self.assertEqual(len(store.records("fixture", folder.parent.name, "fixture", "success")), 1)
            self.assertTrue(store.export(folder).is_file())
            for format in FORMATS:
                path = make_report(store, project, format)
                body = path.read_text()
                self.assertIn("已确认的问题", body)
                self.assertNotIn("secret", body)
                if format == "html":
                    self.assertIn("&lt;script&gt;", body)
                    self.assertNotIn("<script>", body)
            store.delete(folder)
            self.assertFalse(folder.exists())

    def test_redaction_across_chunks(self):
        redact = Redactor(["secret", "secrets"])
        cleaned = redact.feed(b"prefix se") + redact.feed(b"cret") + redact.feed(b"s!", final=True)
        self.assertEqual(cleaned, b"prefix [REDACTED]!")

    def test_curl_loopback_never_follows_redirect(self):
        if not shutil.which("curl"):
            self.skipTest("缺少 curl")
        visited = []

        class Handler(BaseHTTPRequestHandler):
            def do_HEAD(self):
                visited.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/unauthorized")
                self.end_headers()

            def log_message(self, *_):
                pass

        try:
            server = HTTPServer(("127.0.0.1", 0), Handler)
        except (PermissionError, OSError) as exc:
            self.skipTest(f"无法绑定回环地址: {exc}")
        with server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                target = f"http://127.0.0.1:{server.server_port}/allowed"
                rules = copy.deepcopy(SCOPE)
                rules["scope"]["allowed_hosts"] = []
                rules["scope"]["allowed_urls"] = [target]
                tool = catalog(ROOT / "config")["tools"]["curl-head"]
                argv, masked, target = prepare(tool, {"url": target}, rules)
                result = run(argv, masked, tool, "default", target, 3, show=False)
                self.assertEqual(result["status"], "success")
                self.assertEqual(visited, ["/allowed"])
            finally:
                server.shutdown()
                thread.join()
