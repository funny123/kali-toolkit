# V2.0 验收记录

本次在 macOS ARM64、Bash 3.2、Python 3.13 和 PyYAML 6.0.3 下验证。现有 PyYAML 通过临时目录供测试进程加载。系统依赖未安装，系统配置未修改。

| 验证项 | 结果 |
| --- | --- |
| 所有 Bash 文件逐一执行 `bash -n` | 通过 |
| Python 源码与测试语法编译 | 通过 |
| PyYAML 配置校验 | 通过，9 个分类和 45 条工具配置 |
| 文本主菜单启动、退出选项、返回与 EOF | 通过 |
| 缺少 dialog 时降级与非 TTY 自动降级 | 通过 |
| dialog 深色主题参数、菜单尺寸、隐藏内部标签、小窗口降级 | 通过，使用模拟进程验证 |
| 工具分类加载、已安装与缺失程序检测 | 通过 |
| 新增 YAML 自动加载与错误字段定位 | 通过 |
| 十种表单类型、危险 YAML 标签以及参数注入防护 | 通过 |
| 授权范围、排除项、精确 URL 和地址规范化 | 通过 |
| curl 禁用代理与重定向的参数检查 | 通过 |
| curl 回环服务器重定向端到端检查 | 跳过，沙箱拒绝绑定回环端口 |
| 首页直达参数、校验失败后重填、取消预览、确认执行与日志生成 | 通过 |
| 超时和 SIGINT 中断 | 通过 |
| 日志脱敏、筛选、压缩导出和删除 | 通过 |
| TXT、Markdown、JSON、HTML 报告与 HTML 转义 | 通过 |
| 非 Kali 环境的安装拦截 | 通过 |
| Kali Bash 5、dialog 界面、APT 安装及卸载流程 | 未验证，当前环境不是 Kali，亦没有可访问的容器运行时 |
| Kali 专用审计程序、ICMP、HTTPS、不同虚拟化环境及 ARM64/AMD64 双平台 | 未验证 |

自动化用例共 15 项，14 项通过，1 项跳过。

复验命令

```bash
./tests/test_executor.sh
./kali-toolkit.sh --check-config
python3 -m compileall -q scripts tests
```
