"""构建参数数组、限制网络模式并采集执行结果。"""
import codecs
import os
import selectors
import shlex
import shutil
import signal
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack
from datetime import datetime

from config_validator import FORMATTER, authorize, check, value

# 去除代理、用户配置和动态加载相关的环境变量。
def child_env():
    return {"PATH": os.defpath + ":/usr/sbin:/sbin", "LANG": "C.UTF-8",
            "HOME": "/nonexistent", "TERM": "dumb", "SYSTEMD_PAGER": "cat"}


def executable(tool):
    return shutil.which(tool["executable"])


def version(tool):
    path = executable(tool)
    args = tool.get("version_args")
    if not path or not args:
        return "未知"
    try:
        result = subprocess.run([path, *args], capture_output=True, text=True, errors="replace",
                                stdin=subprocess.DEVNULL, timeout=3, env=child_env())
        lines = (result.stdout or result.stderr).splitlines()
        if lines and result.returncode == 0:
            return safe_display(lines[0][:200])
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "未知"


def prepare(tool, fields, scope_data):
    check(tool["executable"] not in {"nmap", "nikto", "whatweb", "sslscan", "testssl.sh"},
          tool["id"], "该程序仅供目录查阅")
    check(tool["executable"] not in {"curl", "ping"} or tool["network_access"],
          tool["id"], "该程序需要受约束的网络模式")
    check(tool["enabled"] and "blocked_reason" not in tool, tool["id"], "工具执行已禁用")
    path = executable(tool)
    check(path, tool["executable"], f"工具未安装，软件包 {tool['package']}")
    check(not tool["requires_root"] or os.geteuid() == 0, tool["id"], "需要管理员权限")
    values = {f["id"]: value(f, fields.get(f["id"], f.get("default"))) for f in tool["fields"]}
    sensitive = {f["id"] for f in tool["fields"] if f.get("sensitive")}

    def expand(template, redact=False):
        keys = {key for _, key, _, _ in FORMATTER.parse(template) if key is not None}
        check(all(values[key] is not None for key in keys), "args", "模板使用了未填写的字段")
        if redact and keys & sensitive:
            return ["[已脱敏]"]
        if template in {"{" + key + "}" for key in keys}:
            item = values[next(iter(keys))]
            if isinstance(item, list):
                check(all(not part.startswith(("-", "@")) for part in item), "args", "选项值不能以连字符开头")
                return item
        rendered = template.format_map(values)
        check(not keys or not rendered.startswith("@"), "args", "输入不能引用响应文件")
        if keys and rendered.startswith("-"):
            literal = next(FORMATTER.parse(template))[0]
            check(literal.startswith("-") and literal.endswith("="), "args", "输入不能构造命令选项")
        if keys:
            check(bool(rendered), "args", "参数不能为空")
        return [rendered]

    target = None
    if tool["network_access"]:
        if tool["executable"] == "curl":
            target = values["url"]
            authorize(scope_data, target, "url")
            if tool["id"] == "curl-tls":
                check(target.startswith("https://"), "url", "需要 HTTPS")
            # curl 不读用户配置，不使用代理，不跟随重定向。
            argv = [path, "-q", "--noproxy", "*", "--globoff", "--proto", "=http,https",
                    "--path-as-is", "--head", "--silent", "--show-error", "--fail", "--", target]
        else:
            target = values["host"]
            address = authorize(scope_data, target, "host")
            argv = [path, "-6" if ":" in address else "-4", "-n", "-c", "3", "--", address]
        return argv, argv[:], target

    # 本地工具模板由有权限修改项目源码的管理员提供。
    templates = list(tool["args"])
    for condition in tool.get("conditional_args", []):
        if values[condition["field"]] == condition["equals"]:
            templates.extend(condition["args"])
    argv = [path, *(item for template in templates for item in expand(template))]
    for field in tool["fields"]:
        if field["type"] in ("file", "directory") and values[field["id"]]:
            check(not values[field["id"]].startswith(("/dev/", "/proc/", "/sys/")),
                  field["id"], "仅支持普通本地文件和目录")
    masked = [path, *(item for template in templates for item in expand(template, redact=True))]
    return argv, masked, target


def secrets_for(tool, fields):
    secrets = set()
    for field in tool["fields"]:
        if not field.get("sensitive"):
            continue
        item = value(field, fields.get(field["id"], field.get("default")))
        if item is not None:
            secrets.update(map(str, item if isinstance(item, list) else [item]))
            secrets.add(str(item))
    return secrets


def safe_display(value):
    return "".join(c if c in "\t\n" or c.isprintable() else f"\\u{ord(c):04x}" for c in value)


class Redactor:
    """保留足够的尾部，使跨读取边界的值同样被遮盖。"""
    def __init__(self, secrets):
        self.secrets = sorted({x.encode("utf-8") for x in secrets if x}, key=len, reverse=True)
        self.keep = max(map(len, self.secrets), default=1) - 1
        self.tail = b""

    def feed(self, chunk, final=False):
        data = self.tail + chunk
        limit = len(data) if final else max(0, len(data) - self.keep)
        if not self.secrets:
            return data
        result = bytearray()
        index = 0
        while index < limit:
            for secret in self.secrets:
                if data.startswith(secret, index):
                    result.extend(b"[REDACTED]")
                    index += len(secret)
                    break
            else:
                result.append(data[index])
                index += 1
        self.tail = data[index:]
        return bytes(result)


def stop_group(child, sig):
    try:
        os.killpg(child.pid, sig)
    except ProcessLookupError:
        pass


def run(argv, masked, tool, project_id, target, timeout, log_directory=None, secrets=(), tool_version="未知",
        show=True):
    started = datetime.now().astimezone()
    begin = time.monotonic()
    status = "failed"
    exit_code = None
    failure = None
    child = None
    paths = {}
    with ExitStack() as resources:
        source = {}
        for label in ("stdout", "stderr"):
            logfile = None
            if log_directory is not None:
                path = log_directory / f"{label}.log"
                logfile = resources.enter_context(path.open("xb"))
                paths[label] = str(path)
            source[label] = (Redactor(secrets), codecs.getincrementaldecoder("utf-8")(errors="replace"),
                             logfile)

        def output(label, data, final=False):
            redact, decode, logfile = source[label]
            clean = redact.feed(data, final)
            if logfile:
                logfile.write(clean)
                logfile.flush()
            if show:
                stream = sys.stdout if label == "stdout" else sys.stderr
                stream.write(safe_display(decode.decode(clean, final)))
                stream.flush()

        try:
            child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, start_new_session=True, env=child_env())
            with selectors.DefaultSelector() as selector, child.stdout, child.stderr:
                selector.register(child.stdout, selectors.EVENT_READ, "stdout")
                selector.register(child.stderr, selectors.EVENT_READ, "stderr")
                deadline = begin + timeout
                while selector.get_map() or child.poll() is None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        status = "timeout"
                        stop_group(child, signal.SIGTERM)
                        break
                    for key, _ in selector.select(min(remaining, 0.1)):
                        data = os.read(key.fd, 65536)
                        if data:
                            output(key.data, data)
                        else:
                            selector.unregister(key.fileobj)
                if child.poll() is not None and status != "timeout":
                    status = "success" if child.returncode == 0 else "failed"
        except KeyboardInterrupt:
            status = "interrupted"
            if child:
                stop_group(child, signal.SIGINT)
        except (OSError, ValueError) as exc:
            failure = str(exc)
            output("stderr", failure.encode("utf-8", "replace"))
        finally:
            if child:
                # 正常结束后也清理仍留在同一进程组中的子进程。
                try:
                    child.wait(timeout=0.3)
                except (subprocess.TimeoutExpired, KeyboardInterrupt):
                    pass
                stop_group(child, signal.SIGKILL)
                exit_code = child.wait()
            for label in source:
                output(label, b"", final=True)

    return dict(task_id=log_directory.name if log_directory else uuid.uuid4().hex,
                project_id=project_id, tool_id=tool["id"], tool_name=tool["name"], tool_version=tool_version,
                command=shlex.join(masked), authorized_target=target,
                started=started.isoformat(), ended=datetime.now().astimezone().isoformat(),
                duration=round(time.monotonic() - begin, 3), exit_code=exit_code, status=status,
                logs=paths, error=bool(failure))
