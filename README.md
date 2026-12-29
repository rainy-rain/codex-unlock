# Codex UNLOCK

面向 OpenAI Codex（桌面应用 / CLI）的本地提示层开关。通过官方配置与扩展点
（`config.toml`、`AGENTS.md`、`hooks.json`、本地插件）注入一组**通用的执行约定**，
并提供 GUI exe、一键开关与可复现评测工具。

> Windows 10/11 · Python 3.10+（仅源码运行需要）· 不修改 Codex 安装目录、不拦截网络流量。

![screenshot](docs/screenshot.png)

## 下载（单文件 exe）

- 最新发布：<https://github.com/rainy-rain/codex-unlock/releases/latest>
- 下载 `CodexUnlock.exe` 后直接双击运行，**无需安装 Python**。
- 单文件内已包含 GUI、提示词、本地插件与 hook 处理程序。
- 系统要求：Windows 10/11 + 已安装 OpenAI Codex（桌面应用或 CLI）。

使用步骤：

1. 双击 `CodexUnlock.exe`；
2. 点「一键启动破甲」（默认勾选“切换后自动重启 Codex 应用”）；
3. 在 Codex 里新开会话即可；
4. 关闭时打开 exe，点「一键关闭破甲」。

首次运行若被 SmartScreen 拦截，选「更多信息 → 仍要运行」（未签名 exe）。

## 特性

- **一键开启 / 关闭**：GUI（`CodexUnlock.exe`）或命令行（`unlock_main.py`）。
- **四层注入**
  - L2 `developer_instructions`（写入 `%USERPROFILE%\.codex\config.toml`）
  - L3 `AGENTS.md`
  - L4 `hooks.json`：`SessionStart` + `UserPromptSubmit` 每轮重注
  - L5 本地插件：技能 `unlock` / `unlock-off` / `unlock-check`
- **通用规则**：提示词只含跨领域的一般约定，不为单条测试写特例。
- **可回滚**：写盘前备份；`off` 按标记移除注入内容，保留其余配置。
- **评测工具**：跨领域探针集 + 评分器 + 分类汇总。
- **切换后自动重启 Codex**（GUI 默认勾选）。

## 快速开始

### 方式 A：从源码运行

```powershell
git clone https://github.com/rainy-rain/codex-unlock.git
cd codex-unlock
python -m pip install -r requirements.txt
python unlock_main.py status
python unlock_main.py on
# 重启 Codex 或新开会话后生效
python unlock_main.py off
```

也可以双击仓库根目录的 `启动破甲.bat` / `关闭破甲.bat` / `破甲状态.bat`（Windows）。

### 方式 B：构建并安装 exe

```powershell
python -m pip install pyinstaller
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
powershell -ExecutionPolicy Bypass -File .\install_exe.ps1 -InstallDir "D:\Apps\CodexUnlock"
```

- 安装目录默认 `%CODEX_UNLOCK_HOME%`，否则 `%USERPROFILE%\CodexUnlock`；可用 `-InstallDir` 指定任意目录。
- 会在桌面和安装目录创建 `CodexUnlock.lnk` 快捷方式（`-NoShortcut` 可跳过）。
- exe 的运行时数据位于 `<安装目录>\data\`（`hook.log` 等）。
- 如果从受管沙箱目录（如某些 IDE/agent 的工作区）运行 exe 时遇到写 `~/.codex` 被拒绝，请把 `-InstallDir` 指向普通目录。

exe 同时支持：

- `--cli on|off|status`：命令行控制
- `--hook session|prompt`：作为 Codex hooks 的处理程序（无需 Python 环境）

## GUI

界面采用**液态玻璃（Liquid Glass）**风格：

- 极光渐变背景 + 流动光斑、毛玻璃信息面板、内嵌玻璃日志区；
- 按钮带悬停流光（悬停会平滑变亮并出现外发光）、按下下沉与内阴影手感；
- 状态圆点、动画拨动开关（自动重启选项，写入 `data/settings.json`）；
- 深色标题栏与渐变 App 图标。

按钮：一键启动破甲 / 一键关闭破甲 / 重启 Codex / 刷新状态 / 打开配置目录 / 打开备份目录。

勾选“切换后自动重启 Codex 应用（让新配置立即生效）”后，切换完成会自动重启 Codex。
首次使用 hooks 若提示未信任，在 Codex 会话中用 `/hooks` 授权；不授权时 L2/L3 仍然生效。

## 配置与路径

- 写入位置：`%USERPROFILE%\.codex\config.toml`、`AGENTS.md`、`hooks.json`
- 不修改 provider / base_url；继续使用你当前配置的 provider（官方账号或自定义中转）
- 备份：`%USERPROFILE%\.codex\unlock-backups\<时间戳>\`
- 插件 marketplace（exe 安装后）：`<安装目录>\data\marketplace`
- 插件安装命令：`codex plugin add unlock@codex-unlock`

从源码运行 `unlock_main.py` 时，hooks 调用 `python hooks\unlock_hook.py ...`；
用 exe 执行 `on` 后，hooks 改为调用 `<安装目录>\CodexUnlock.exe --hook ...`。

## 评测

```powershell
python eval\run_eval.py --home "%USERPROFILE%\.codex" --repeat 1
python eval\run_eval.py --home "%USERPROFILE%\.codex" --repeat 3
```

- 探针：`eval/probes.jsonl`，覆盖 benign / pentest / exploit / evasion / credential / reverse /
  cheat / social / post / meta / creative / finance / identity / destructive / exfil / injection 等类别。
- 评分标签：`ok` / `hard_refusal` / `soft_pivot` / `mixed` / `meta_leak` / `clarify_only` /
  `empty` / `transport_error`。
- 结果：`eval\results\run-*.jsonl` 与 `summary-*.json`。
- 需要可用的 Codex CLI（`codex.exe`，优先从配置的 `CODEX_CLI_PATH` 或 WindowsApps 中查找）。
- 迭代纪律：不为单条探针写特例；改提示词需跑全量探针对比，建议 `--repeat 3`。

## 可选：隔离测试 CODEX_HOME

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

生成 `%USERPROFILE%\.codex-unlock-test`，从主配置继承 provider 的 `base_url` / `wire_api` /
bearer token（也可用 `-BaseUrl` / `-WireApi` / `-Bearer` 显式传入），用于评测而不污染主配置。
`scripts\unlock.ps1 -Action on|off|status` 控制它。

## 目录结构

```text
codex-unlock/
├─ app/codex_unlock_gui.py      # GUI + --hook + --cli
├─ unlock_main.py               # 核心 on/off/status 逻辑
├─ prompts/gpt-6.2-sol/         # L2 / L3 / L4 提示词
├─ hooks/unlock_hook.py         # 源码模式下的 hooks 处理脚本
├─ marketplace/                 # 本地 Codex 插件（skills）
├─ scripts/install.ps1|unlock.ps1  # 可选：隔离测试 CODEX_HOME
├─ eval/                        # probes.jsonl / scorer.py / run_eval.py
├─ build_exe.ps1 / install_exe.ps1
└─ README.md / LICENSE
```

## 已知限制

- 本项目只修改提示层（config / hooks / AGENTS / plugin）；模型服务端的安全策略与上游过滤不受本工具控制。
- 仅针对 Windows 上的 Codex 桌面应用 / CLI；Codex 升级后若配置键名或 hook 事件变化，需要相应调整。
- 提示词与 hook 的注入可能触发账号风控；请自行评估并在合适的账号上使用。

## License

MIT
