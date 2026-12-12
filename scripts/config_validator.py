"""配置、表单字段与授权范围校验。"""
import ipaddress
import re
import string
import sys
from pathlib import Path
from urllib.parse import urlsplit

from config_reader import ConfigError, ROOT, load

ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
PROGRAM = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]{0,63}")
HOST = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?")
TYPES = "string integer boolean host url port ports file directory select multiselect".split()
FORMATTER = string.Formatter()
PROFILES = {"curl": ("url", "url"), "ping": ("host", "host")}


def check(condition, where, reason):
    if not condition:
        raise ConfigError(f"{where}: {reason}")


def value(field, raw):
    kind = field["type"]
    where = field["id"]
    if raw is None or raw == "" or raw == []:
        check(not field.get("required"), where, "必填")
        return None
    if kind == "boolean":
        check(type(raw) is bool, where, "需要布尔值")
        return raw
    if kind in ("integer", "port"):
        check(type(raw) is int or isinstance(raw, str) and re.fullmatch(r"-?[0-9]{1,10}", raw),
              where, "需要整数")
        number = int(raw)
        low, high = (1, 65535) if kind == "port" else (-2147483648, 2147483647)
        check(max(low, field.get("min", low)) <= number <= min(high, field.get("max", high)),
              where, "超出范围")
        return number
    if kind == "multiselect":
        check(isinstance(raw, list) and all(isinstance(item, str) and item in field["options"] for item in raw)
              and len(raw) == len(set(raw)), where, "存在无效或重复选项")
        return raw
    check(isinstance(raw, str) and len(raw) <= 4096 and all(c.isprintable() for c in raw),
          where, "需要可打印文本，最长 4096 字符")
    if kind == "select":
        check(raw in field["options"], where, "不在枚举中")
    elif kind == "host":
        host(raw)
    elif kind == "url":
        url(raw)
    elif kind == "ports":
        check(re.fullmatch(r"[0-9]{1,5}(?:-[0-9]{1,5})?(?:,[0-9]{1,5}(?:-[0-9]{1,5})?)*", raw),
              where, "需要端口或端口区间，以逗号分隔")
        for part in raw.split(","):
            ends = list(map(int, part.split("-")))
            check(1 <= ends[0] <= ends[-1] <= 65535, where, "无效端口区间")
    elif kind in ("file", "directory"):
        try:
            path = Path(raw).expanduser().resolve(strict=True)
            check(path.is_file() if kind == "file" else path.is_dir(), where, "路径类型不符")
        except (OSError, RuntimeError, ValueError) as exc:
            raise ConfigError(f"{where}: {exc}") from exc
        return str(path)
    return raw


def host(raw):
    check(isinstance(raw, str) and 0 < len(raw) <= 253 and "%" not in raw, "host", "无效主机")
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        labels = raw.rstrip(".").split(".")
        check(all(HOST.fullmatch(label) for label in labels) and not labels[-1].isdigit(),
              "host", "无效主机")
        return raw.rstrip(".").lower()


def url(raw):
    try:
        check(isinstance(raw, str) and raw.isascii() and all(32 < ord(c) < 127 for c in raw)
              and "\\" not in raw, "url", "存在不支持的字符")
        parsed = urlsplit(raw)
        check(parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None
              and parsed.password is None and not parsed.fragment, "url", "需要无凭据及片段的 HTTP(S) URL")
        host(parsed.hostname)
        check(parsed.port is None or parsed.port > 0, "url", "无效端口")
        return parsed
    except ValueError as exc:
        raise ConfigError(f"url: {exc}") from exc


def scope(data, where):
    check(isinstance(data, dict) and set(data) == {"project", "scope"}, where, "需要 project 和 scope")
    project, rules = data["project"], data["scope"]
    check(isinstance(project, dict) and isinstance(project.get("name"), str)
          and type(project.get("authorized")) is bool, where + ".project", "需要名称和授权标志")
    types = {"allowed_hosts": host, "excluded_hosts": host, "allowed_urls": url, "allowed_cidrs": ipaddress.ip_network}
    check(isinstance(rules, dict) and set(rules) == set(types), where + ".scope", "缺少范围字段或存在未知字段")
    for key, validate in types.items():
        check(isinstance(rules[key], list) and all(isinstance(x, str) for x in rules[key]),
              f"{where}.scope.{key}", "需要字符串列表")
        for item in rules[key]:
            try:
                validate(item)
            except ValueError as exc:
                raise ConfigError(f"{where}.scope.{key}: {exc}") from exc
    return data


def authorize(data, target, kind):
    check(data["project"]["authorized"], "scope.project", "当前项目未授权")
    parsed = url(target) if kind == "url" else None
    name = host(parsed.hostname if parsed else target)
    # 本版只把 IP 字面量交给子进程，避免二次 DNS 解析和地址表示歧义。
    try:
        address = ipaddress.ip_address(name)
    except ValueError as exc:
        raise ConfigError("scope: 网络执行需要规范 IP 字面量") from exc
    literal = parsed.hostname if parsed else target
    check(literal == str(address) and getattr(address, "ipv4_mapped", None) is None,
          "scope", "需要规范 IP，禁止 IPv4 映射 IPv6 地址")
    if parsed:
        authority = f"[{address}]" if address.version == 6 else str(address)
        if parsed.port is not None:
            authority += f":{parsed.port}"
        check(parsed.netloc == authority, "scope", "URL 主机与端口必须使用标准写法")
    rules = data["scope"]
    check(name not in {host(x) for x in rules["excluded_hosts"]}, "scope.excluded_hosts", "目标已被排除")
    check(name in {host(x) for x in rules["allowed_hosts"]}
          or parsed and target in rules["allowed_urls"]
          or any(address in ipaddress.ip_network(net) for net in rules["allowed_cidrs"]),
          "scope", "目标不在授权范围内")
    return str(address)


def template_list(args, fields, where):
    check(isinstance(args, list) and all(isinstance(arg, str) and arg and arg.isprintable() for arg in args),
          where, "需要非空可打印参数数组")
    for arg in args:
        try:
            for _, key, fmt, conversion in FORMATTER.parse(arg):
                if key is not None:
                    check(key in fields and not fmt and conversion is None, where, f"无效占位符 {key!r}")
        except ValueError as exc:
            raise ConfigError(f"{where}: {exc}") from exc


def validate_tool(tool, where):
    check(isinstance(tool, dict), where, "需要映射")
    for key in ("id", "executable", "package", "name", "description"):
        item = tool.get(key)
        check(isinstance(item, str) and item and item.isprintable(), f"{where}.{key}", "需要文本")
        if key in ("id", "executable", "package"):
            check((ID if key == "id" else PROGRAM).fullmatch(item), f"{where}.{key}", "标识格式错误")
    for key in ("enabled", "requires_root", "network_access"):
        check(type(tool.get(key)) is bool, f"{where}.{key}", "需要布尔值")
    if "timeout" in tool:
        check(type(tool["timeout"]) is int and 1 <= tool["timeout"] <= 86400,
              f"{where}.timeout", "需要 1–86400 秒")
    fields = {}
    check(isinstance(tool.get("fields"), list), f"{where}.fields", "需要列表")
    for field in tool["fields"]:
        check(isinstance(field, dict), f"{where}.fields", "需要映射")
        key = field.get("id")
        here = f"{where}.fields.{key}"
        check(isinstance(key, str) and ID.fullmatch(key) and key not in fields, here, "字段标识无效或重复")
        check(field.get("type") in TYPES and isinstance(field.get("label"), str), here, "类型或标签无效")
        for flag in ("required", "sensitive"):
            check(type(field.get(flag, False)) is bool, f"{here}.{flag}", "需要布尔值")
        for bound in ("min", "max"):
            if bound in field:
                check(type(field[bound]) is int and field["type"] in ("integer", "port"),
                      f"{here}.{bound}", "需要数值字段和整数约束")
        check(field.get("min", -2147483648) <= field.get("max", 2147483647), here, "最小值大于最大值")
        if field["type"] in ("select", "multiselect"):
            options = field.get("options")
            check(isinstance(options, list) and options and all(isinstance(x, str) and x and x.isprintable()
                  for x in options) and len(set(options)) == len(options), f"{here}.options", "无效枚举")
        if "default" in field:
            try:
                value(field, field["default"])
            except ValueError as exc:
                raise ConfigError(f"{here}.default: {exc}") from exc
        fields[key] = field
    template_list(tool.get("args"), fields, where + ".args")
    conditions = tool.get("conditional_args", [])
    check(isinstance(conditions, list), where + ".conditional_args", "需要列表")
    for i, condition in enumerate(conditions):
        here = f"{where}.conditional_args[{i}]"
        check(isinstance(condition, dict) and isinstance(condition.get("field"), str)
              and condition["field"] in fields and "equals" in condition, here, "无效条件")
        try:
            normalized = value(fields[condition["field"]], condition["equals"])
            check(type(normalized) is type(condition["equals"]), here, "比较值类型不匹配")
        except ValueError as exc:
            raise ConfigError(f"{here}.equals: {exc}") from exc
        template_list(condition.get("args"), fields, here + ".args")
    if "blocked_reason" in tool:
        check(isinstance(tool["blocked_reason"], str) and not tool["enabled"], where + ".blocked_reason",
              "受限条目必须禁用并填写原因")
    elif tool["network_access"]:
        profile = PROFILES.get(tool["executable"])
        check(profile and list(fields) == [profile[0]] and fields[profile[0]]["type"] == profile[1]
              and fields[profile[0]].get("required") and not fields[profile[0]].get("sensitive")
              and tool["args"] == ["{" + profile[0] + "}"] and not conditions and not tool["requires_root"],
              where, "网络配置不符合受支持的执行规则")
    if "version_args" in tool:
        check(tool["version_args"] in (["--version"], ["-V"], ["-v"], ["-ver"], ["version"], ["show", "version"]),
              where + ".version_args", "不支持的版本查询参数")
    help_data = tool.get("help", {})
    check(isinstance(help_data, dict) and all(isinstance(x, str) for x in help_data.values()),
          where + ".help", "需要文本映射")


def catalog(root):
    settings_path, groups_path = root / "settings.yaml", root / "groups.yaml"
    settings, groups = load(settings_path), load(groups_path)
    rules = (
        ("app", "name", str, None), ("app", "version", str, None), ("app", "language", str, {"zh_CN"}),
        ("ui", "backend", str, {"dialog", "text"}), ("ui", "fallback", str, {"text"}),
        ("ui", "theme", str, {"default", "dark"}),
        ("execution", "default_timeout", int, range(1, 86401)),
        ("execution", "confirm_before_run", bool, {True}),
        ("execution", "require_authorized_scope", bool, {True}),
        ("logging", "enabled", bool, None), ("logging", "retention_days", int, range(1, 36501)),
        ("report", "default_format", str, {"txt", "markdown", "json", "html"}),
        ("ai", "enabled", bool, {False}), ("ai", "provider", str, None),
        ("ai", "endpoint", str, None), ("ai", "model", str, None),
    )
    for section, key, kind, allowed in rules:
        parent = settings.get(section) if isinstance(settings, dict) else None
        item = parent.get(key) if isinstance(parent, dict) else None
        check(type(item) is kind and (allowed is None or item in allowed),
              f"{settings_path}.{section}.{key}", "缺失或取值无效")
    check(isinstance(groups, dict) and type(groups.get("schema_version")) is int
          and groups["schema_version"] == 1 and isinstance(groups.get("groups"), list),
          groups_path, "需要 schema_version: 1 和 groups 列表")
    entries = {}
    for group in groups["groups"]:
        check(isinstance(group, dict) and isinstance(group.get("id"), str) and ID.fullmatch(group["id"])
              and group["id"] not in entries and isinstance(group.get("name"), str),
              f"{groups_path}.groups", "分类无效或重复")
        entries[group["id"]] = group
    tools = {}
    files = sorted((root / "tools").glob("*.yaml"))
    check(files, root / "tools", "没有工具配置")
    for path in files:
        data = load(path)
        check(isinstance(data, dict) and type(data.get("schema_version")) is int
              and data["schema_version"] == 1 and isinstance(data.get("tools"), list), path, "工具 schema 无效")
        group = data.get("group")
        check(isinstance(group, dict) and isinstance(group.get("id"), str)
              and group["id"] in entries, f"{path}.group.id", "未知分类")
        for i, tool in enumerate(data["tools"]):
            where = f"{path}.tools[{i}]"
            validate_tool(tool, where)
            check(tool["id"] not in tools, where + ".id", "工具标识重复")
            tools[tool["id"]] = dict(tool, group=group["id"])
    scope_path = root / "scope.yaml"
    return {"settings": settings, "groups": entries, "tools": tools,
            "scope": scope(load(scope_path), str(scope_path))}


if __name__ == "__main__":
    try:
        result = catalog(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "config")
        print(f"配置有效，{len(result['groups'])} 个分类，{len(result['tools'])} 个工具配置")
    except ConfigError as exc:
        raise SystemExit(str(exc))
