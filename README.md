**English** | [简体中文](README.zh-CN.md)

# gemini-agy-bridge

Zero-popup macOS task router & native `launchd` bridge between **Gemini App Task** (with Computer Use) and **Google Antigravity CLI (`agy`)**, designed to maximize **Google AI Pro** weekly quota efficiency across separate quota pools.

面向 **macOS + Google AI Pro** 用户的 **Gemini App Task 与 Antigravity CLI（`agy`）双池分工技能与零弹窗本地桥接器**。

## Why This Exists / 解决什么问题

1. **Separate Pro Quota Pools（三池隔离）**: Gemini App and Antigravity (`agy`) maintain separate 5-hour / weekly quota pools, and Antigravity separates its Gemini model pool from its Claude / third-party pool.
2. **Sandbox & Prompt Boundaries（沙箱与弹窗边界）**:
   - Gemini App Task runs pure Python, `pytest`, Node.js, and local `git` operations silently with zero approval popups (~70–85% of daily engineering work).
   - Tasks that require local TCP socket binding (`127.0.0.1`), sandbox-blocked local MCP servers, or high-frequency `destructiveHint=true` MCP calls (such as `chrome-devtools` or `stitch`) are routed to native `agy -p`.
   - Calling `agy -p` directly inside Gemini App's sandbox is blocked (`~/.gemini/antigravity-cli` is excluded). Running a native `launchd` queue (`agy-bridge`) lets Gemini App Task dispatch jobs and collect atomic JSON receipts via pure local file I/O with **zero confirmation popups**.

## Architecture / 架构

```text
Gemini App Task (no-network sandbox, zero popups)
   │  python dispatch_agy.py --cwd <repo> --prompt "..."
   ▼
agy-bridge/inbox/<task_id>.json
   │  atomic os.replace (MAX_CONCURRENT=2 + per-cwd mutex)
   ▼
launchd daemon (agy_bridge.py, native macOS env) ──▶ agy -p --output-format json
   │  atomic .tmp -> .json
   ▼
agy-bridge/outbox/<task_id>.json  ──▶  dispatch_agy.py collects result
```

## Quick Start / 快速上手

### 1. Prerequisites / 前置条件

- macOS with **Gemini App** (Task + Connected Folders enabled) and **Antigravity CLI (`agy`)** installed & signed in via native Terminal (`agy --version`).
- Python 3.10+ (`python3`).

### 2. Configure Safety Guardrails / 配置安全兜底（推荐）

Merge `agy-bridge/settings.deny.example.json` into `~/.gemini/antigravity-cli/settings.json`. In Antigravity's permission engine, `Deny` rules always take precedence (`Deny > Ask > Allow`), even in Turbo mode (`--dangerously-skip-permissions`).

### 3. Install & Start the `launchd` Bridge / 安装并启动桥接服务

```bash
# Default (uses your ~/.gemini/antigravity-cli/settings.json allowlist):
./agy-bridge/install_launchd.sh

# Or enable Turbo mode by default (pair with permissions.deny guardrails):
AGY_BRIDGE_TURBO=1 ./agy-bridge/install_launchd.sh
```

Useful commands:

```bash
# Check logs
tail -n 30 ./agy-bridge/logs/launchd.err.log

# Restart service
launchctl kickstart -k gui/$(id -u)/com.user.agy-bridge
```

### 4. Import `SKILL.md` into Gemini App / 导入技能

1. Update the placeholder paths in `SKILL.md` (`$HOME/.venv/bin`, `/path/to/gemini-agy-bridge`) to match your Mac.
2. Import `SKILL.md` in Gemini App's **Skills** UI (or ask Gemini to save it as a user skill).

## Usage Examples / 使用示例

```bash
# Synchronous dispatch + collect (short/medium tasks)
python3 ./agy-bridge/dispatch_agy.py \
  --cwd /path/to/your-repo \
  --prompt "Run the local port-binding pytest suite and report results" \
  --timeout 180 --wait 240

# Async dispatch (long tasks) + collect later
python3 ./agy-bridge/dispatch_agy.py --cwd /path/to/your-repo --prompt-file ./order.md --no-wait
python3 ./agy-bridge/dispatch_agy.py --collect <task_id>

# Route to a specific model pool (run 'agy models' to inspect available slugs)
python3 ./agy-bridge/dispatch_agy.py --cwd /path/to/your-repo --model <model_slug> --prompt "..."
```

## Concurrency & Safety / 并发与安全机制

- **Global concurrency cap**: `AGY_BRIDGE_MAX_CONCURRENT=2` (configurable) prevents exhausting 5-hour rate limits.
- **Per-`cwd` mutual exclusion**: Jobs targeting the same repo directory automatically serialize to prevent file or `.git/index.lock` races; use separate `git worktree` paths for parallel work on the same repo.
- **Stale recovery & timeouts**: Enforces `--print-timeout` + process-group cleanup, and recovers leftover `running/` jobs on restart as `status: "crashed"`.
- **Official binary only**: Invokes the unmodified official `agy` CLI locally under your own login without extracting or proxying OAuth tokens.

## License

[MIT](LICENSE)
