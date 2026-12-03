[English](README.md) | **简体中文**

# gemini-agy-bridge

面向 **macOS + Google AI Pro** 用户的 **Gemini App Task（含 Computer Use）与 Google Antigravity CLI（`agy`）零弹窗任务路由器及原生 `launchd` 桥接器**，用于在多个独立配额池之间高效分工，最大化每周额度利用率。

## 解决什么问题

1. **三池配额隔离**：Gemini App 与 Antigravity（`agy`）各自维护独立的 5 小时窗口与每周配额池，且 Antigravity 内部还将 Gemini 模型池与 Claude / 第三方模型池分开计算。
2. **沙箱与弹窗边界**：
   - **Gemini App Task** 可在零确认弹窗下静默执行纯 Python、`pytest`、Node.js 以及本地 `git` 操作（覆盖约 70%–85% 的日常开发任务）。
   - 需要本地 TCP 端口绑定（`127.0.0.1`）、受沙箱限制的本地 MCP 服务，或高频触发 `destructiveHint=true` 的 MCP 工作流（如 `chrome-devtools`、`stitch`）可自动交由原生 `agy -p` 执行。
   - 由于 Gemini App 沙箱会屏蔽 `~/.gemini/antigravity-cli`，无法在沙箱内直接调用 `agy -p`。通过运行原生 `launchd` 队列（`agy-bridge`），Gemini App Task 只需通过纯本地文件 I/O 即可派发任务并回收原子化 JSON 回执，全程**零确认弹窗**。

## 架构流程

```text
Gemini App Task（无网络沙箱，零弹窗）
   │  python dispatch_agy.py --cwd <repo> --prompt "..."
   ▼
agy-bridge/inbox/<task_id>.json
   │  原子化 os.replace（MAX_CONCURRENT=2 + Git 仓库/worktree 顶层目录互斥锁）
   ▼
launchd 守护进程（agy_bridge.py，原生 macOS 环境）──▶ agy -p --output-format json
   │  原子化写入 .tmp -> .json
   ▼
agy-bridge/outbox/<task_id>.json  ──▶  dispatch_agy.py 回收结果
```

## 快速上手

### 1. 前置条件

- macOS 系统，已安装 **Gemini App**（开启 Task 与 Connected Folders）以及 **Antigravity CLI（`agy`）**，并在原生终端中完成登录（可通过 `agy --version` 验证）。
- Python 3.10+（`python3`）。

### 2. 配置安全兜底（推荐）

将 `agy-bridge/settings.deny.example.json` 中的规则合并到 `~/.gemini/antigravity-cli/settings.json`。在 Antigravity 的权限引擎中，`Deny` 规则始终拥有最高优先级（`Deny > Ask > Allow`），即使开启 Turbo 模式（`--dangerously-skip-permissions`）也同样生效。

### 3. 安装并启动 `launchd` 桥接服务

```bash
# 默认模式（使用 ~/.gemini/antigravity-cli/settings.json 中的 allowlist）：
./agy-bridge/install_launchd.sh

# 或默认开启 Turbo 模式（建议配合 permissions.deny 安全规则使用）：
AGY_BRIDGE_TURBO=1 ./agy-bridge/install_launchd.sh
```

常用运维命令：

```bash
# 查看运行日志
tail -n 30 ./agy-bridge/logs/launchd.err.log

# 重启守护进程
launchctl kickstart -k gui/$(id -u)/com.user.agy-bridge
```

### 4. 导入 `SKILL.md` 到 Gemini App

1. 将 `SKILL.md` 中的占位路径（如 `$HOME/.venv/bin`、`/path/to/gemini-agy-bridge`）替换为本机实际路径。
2. 在 Gemini App 的 **Skills** 界面导入 `SKILL.md`（或直接让 Gemini 将其保存为用户技能）。

## 使用示例

```bash
# 同步派发并等待结果（适合中短耗时任务）
python3 ./agy-bridge/dispatch_agy.py \
  --cwd /path/to/your-repo \
  --prompt "Run the local port-binding pytest suite and report results" \
  --timeout 180 --wait 240

# 异步派发（适合长耗时任务）+ 稍后回收结果
python3 ./agy-bridge/dispatch_agy.py --cwd /path/to/your-repo --prompt-file ./order.md --no-wait
python3 ./agy-bridge/dispatch_agy.py --collect <task_id>

# 指定模型池（在终端执行 'agy models' 查看可用模型标识）
python3 ./agy-bridge/dispatch_agy.py --cwd /path/to/your-repo --model <model_slug> --prompt "..."
```

## 并发与安全机制

- **全局并发上限**：默认 `AGY_BRIDGE_MAX_CONCURRENT=2`（可配置），防止短时间耗尽 5 小时速率限制。
- **Git 仓库/Worktree 互斥**：指向同一 Git 仓库（含其子目录）的任务会自动串行排队，避免文件冲突或 `.git/index.lock` 竞争；如需对同一仓库并发执行多个任务，请为每个任务分配独立的 `git worktree`。
- **超时控制与异常恢复**：强制执行 `--print-timeout` 与进程组清理；守护进程重启时会自动将遗留在 `running/` 中的任务标记为 `status: "crashed"`。
- **仅调用官方二进制**：在用户自身登录态下直接调用未修改的官方 `agy` CLI，不提取也不代理任何 OAuth Token。

## 开源协议

[MIT](LICENSE)
