# Kali Security Toolkit V2.0

Kali Linux 本地安全诊断、系统审计和文件取证管理工具。界面为简体中文，可按项目记录授权范围、任务日志和人工确认的检测结果。使用本机命令，无需 Web 服务或云端账户。

## 安装与启动

在 AMD64 或 ARM64 的 Kali Linux 终端中，以日常使用的普通用户运行。依赖 Bash 5、Python 3.9+ 和 PyYAML。dialog 可选。

```bash
./install.sh
kali-toolkit --doctor
kali-toolkit
```

安装器会校验配置，并在 `~/.local/bin` 创建指向当前源码目录的启动器。若当前 Shell 的 PATH 不含此目录，可在 Bash 或 Zsh 中运行：

```bash
export PATH="$HOME/.local/bin:$PATH"
./kali-toolkit.sh
```

只有确认后才会安装指定的缺失软件包。安装使用官方 Kali Rolling 源与系统 Kali 归档签名密钥，并为索引使用临时目录。[Kali 软件仓库文档](https://www.kali.org/docs/general-use/kali-linux-sources-list-repositories/)

运行 `./uninstall.sh` 并确认后会移除该启动器。源码目录中存放项目、配置、日志和报告。移动源码目录后，重新安装启动器。

## 常用操作

```bash
kali-toolkit --help
kali-toolkit --version
kali-toolkit --doctor
kali-toolkit --list-groups
kali-toolkit --list-tools
kali-toolkit --check-config
kali-toolkit --logs
kali-toolkit --text
```

- dialog 菜单使用方向键、Enter 和 Esc。默认采用深色主题，可在 `settings.yaml` 中将 `ui.theme` 改为 `default` 使用终端的 dialog 配色。dialog 缺失、窗口小于 34 列 × 12 行、非交互终端或指定 `--text` 时使用数字菜单，输入 0 返回。
- 首页列出已安装、已启用的命令。选择命令后直接填写参数，确认预览即可执行。无参数命令直接进入预览。超时与日志开关由 YAML 设置。终端实时显示输出，Ctrl+C 会中断当前任务并返回菜单。
- 从「管理」进入工具、项目与授权、日志、报告或设置。工具管理支持按分类和安装状态浏览，搜索名称，查看说明和版本，管理收藏，查看最近使用记录，以及验证或重载 YAML。
- 日志支持日期、项目、工具和状态筛选，可查看、搜索、导出 ZIP 和确认删除。在系统设置中可按保留天数确认清理。
- 报告支持 TXT、Markdown、JSON 和 HTML。生成时可人工填写已确认问题、待验证问题和修复建议。各输出流在报告中最多嵌入 128 KiB，完整记录通过日志索引查阅。

## 授权与执行范围

默认项目的网络授权关闭。通过「安全测试项目」创建项目，填写授权说明和允许目标并确认授权。最小范围的 HTTP 示例是仅在允许 URL 中填写 `http://127.0.0.1:8080/`。配置 `allowed_hosts` 或 `allowed_cidrs` 会允许该范围内的目标 IP；其中 URL 可以使用目标 IP 的任意有效端口。用 `excluded_hosts` 排除单个 IP。

网络执行支持 ping 单目标连通性检查和 curl 单 URL HEAD 请求。目标需要规范的 IPv4 或 IPv6 字面量。curl 使用直连，禁用用户配置、代理、URL 展开和重定向跟随。TLS 菜单中的 HTTPS 检查使用客户端默认的证书验证，OpenSSL 项可读取本地 PEM 证书详情。域名解析与重定向后的请求没有执行入口。网络行为仍受操作系统路由和本机网络配置影响。

nmap、WhatWeb、Nikto、sslscan、testssl.sh 作为目录索引保留。域名查询、网络路径分析、HTTPie、wget 和实时抓包模式也没有执行入口。PCAP 流量分析使用已有文件。少数本机审计工具要求操作人员在已有管理员权限的会话中运行，工具执行本身不调用 sudo。

## YAML 配置

`config/groups.yaml` 管理分类，`config/tools/*.yaml` 管理工具表单与命令模板。新增本地工具时，可新建 YAML 文件或扩展现有文件，在管理中心重新加载。CLI 每次启动重新读取配置。设置来自 `config/settings.yaml`。默认项目范围来自 `config/scope.yaml`，新建项目的独立范围写入 `projects/<项目编号>.json`。

工具配置应由能维护本机可执行程序的管理员编写。YAML 使用 PyYAML 的安全加载器和 schema 校验，工具依然是以当前用户身份运行的本机程序。只添加来源可信、行为明确的本地只读工具。网络模式由执行器按固定规则构建命令。

```yaml
schema_version: 1
group:
  id: forensic
tools:
  - id: file-size
    name: 文件大小
    executable: stat
    package: coreutils
    description: 读取本地文件大小
    enabled: true
    requires_root: false
    network_access: false
    timeout: 10
    fields:
      - id: path
        label: 文件路径
        type: file
        required: true
    args: ["--format=%s", "--", "{path}"]
    version_args: ["--version"]
```

字段类型包括 `string`、`integer`、`boolean`、`host`、`url`、`port`、`ports`、`file`、`directory`、`select` 和 `multiselect`。可配置 `default`、`required`、整数的 `min` 与 `max`，以及枚举的 `options`。可通过 `conditional_args` 的 `field`、`equals` 和 `args` 添加匹配值时使用的参数。独占一个参数的多选占位符会展开为多个参数。单独传入的动态值不能以连字符或 `@` 开头，数值选项需要负值时可使用受信任的 `--option={value}` 模板。

字段可用 `sensitive: true` 隐藏。命令预览和元数据会遮盖对应参数，终端和日志会遮盖输出中的原始值。外部程序自行编码或转换后的值可能不会被识别。文件字段接受带空格的路径。运行时日志和项目文件使用当前用户权限创建。项目日志存放于 `logs/<项目编号>/<日期>/<任务编号>/`。

AI 配置仅预留接口。项目状态支持归档和恢复。日志保留期通过有确认步骤的菜单应用。并行会话共享界面状态文件，后保存的会话可能覆盖先前会话的收藏和最近使用记录。

## 目录

```text
.
├── kali-toolkit.sh
├── install.sh
├── uninstall.sh
├── VERSION
├── LICENSE
├── README.md
├── TEST_RESULTS.md
├── config/
│   ├── dialog-dark.rc
│   ├── groups.yaml
│   ├── scope.yaml
│   ├── settings.yaml
│   └── tools/
│       ├── information.yaml
│       ├── network.yaml
│       ├── web.yaml
│       ├── tls.yaml
│       ├── http.yaml
│       ├── traffic.yaml
│       ├── audit.yaml
│       ├── forensic.yaml
│       └── system.yaml
├── lib/
│   └── dependency.sh
├── scripts/
│   ├── app.py
│   ├── config_reader.py
│   ├── config_validator.py
│   ├── executor.py
│   ├── report_generator.py
│   ├── storage.py
│   ├── toolkit.py
│   └── ui.py
├── cache/
├── logs/
├── projects/
├── reports/
└── tests/
    ├── test_config.py
    ├── test_executor.py
    ├── test_executor.sh
    └── test_validator.py
```

Bash 负责启动与安装流程。界面、校验、进程管理和持久化通过独立 Python 模块共享，避免 Shell 与 Python 重复解析同一份配置。

## 验收

```bash
./tests/test_executor.sh
./kali-toolkit.sh --check-config
python3 -m compileall -q scripts tests
```

本次验证环境和未验证项目见 [测试结果](TEST_RESULTS.md)。
