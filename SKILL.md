---
name: mac-task-agy-router
description: Route local Mac development, testing, design, and research tasks between Gemini App Task (with Computer Use) and Antigravity (agy) to maximize Google AI Pro weekly quota efficiency, dispatch/collect agy jobs via a local agy-bridge launchd queue, and apply local Python/pytest/Node runtime commands. Use whenever the user asks to build or scaffold a new local project, app, or script, run pytest or Node tests on Mac, code/review/debug in a local workspace, decide between Gemini App Task and agy, dispatch work to agy, or optimize Gemini Pro and Antigravity quota usage.
---
# mac-task-agy-router

Route Mac development and testing workflows across Gemini App Task and Antigravity (`agy`) based on sandbox boundaries, MCP confirmation behavior, and separate Google AI Pro quota pools, while ensuring local Python, `pytest`, Node, and `agy-bridge` dispatch commands work on the first try.

## When to Use

- Building or scaffolding a new local project, app, or script on Mac
- Starting a local coding, debugging, review, or test task
- Running `pytest`, Python scripts, or `node` tests from Gemini App Task
- Deciding whether a task belongs in Gemini App Task, `agy` (Gemini pool), or `agy` (Claude/3P pool)
- Dispatching a subtask to `agy` and collecting results via the local `agy-bridge` queue
- Planning quota allocation or preventing weekly cap lockouts on Google AI Pro

## Steps

### 1. Classify and Route the Task Across the 3 Quota Pools

Gemini App and Antigravity maintain separate quota pools, and Antigravity separates its Gemini model pool from its Claude/third-party pool. Both use compute-based 5-hour windows capped by a weekly limit (hitting 0% weekly blocks the 5-hour window). Route work as follows:

- **Keep in Gemini App Task (default for ~70-85% of daily work)**:
  - Pure Python, algorithm, SQLite, file I/O, and Node.js coding and unit tests
  - Structured local task orders, diff reviews, research, architecture planning, and Workspace tasks
  - Local Git operations (`git` MCP is silent except `git_push`)
  - Quick one-off visual checks against already-running local services using pre-authorized Computer Use (`Always allow`), avoiding multi-step `chrome-devtools` MCP calls in Gemini App

- **Hand off to `agy` (Gemini pool)**:
  - Integration or E2E tests that call `socket.bind("127.0.0.1", ...)` (blocked by Gemini App's default no-network sandbox with `PermissionError: Operation not permitted`)
  - High-frequency MCP workflows whose tools carry `destructiveHint=true` (such as `chrome-devtools` or `stitch`, which trigger repeated approval prompts in Gemini App)
  - Tasks requiring sandbox-blocked local MCP servers or heavy IDE-scale multi-file refactoring

- **Hand off to `agy` (Claude / 3P pool)**:
  - Second-opinion code audits, frontend UI polish, or overflow development when Gemini App or `agy` Gemini weekly headroom is low

### 2. Run Local Python, pytest, and Node Commands in Gemini App Task

Gemini App Task's default shell `PATH` is `/usr/bin:/bin:/usr/sbin:/sbin` (system Python only, no `pytest` or `node`). Always prepend your local virtualenv and tool directories before running local commands (adjust `<YOUR_USER>` or paths to match your Mac):

```bash
export PATH="$HOME/.venv/bin:$HOME/.local/bin:/opt/homebrew/bin:$PATH"
```

Example no-network test commands:

```bash
# Python unit tests (use python -m pytest so the project root is on sys.path)
export PATH="$HOME/.venv/bin:$HOME/.local/bin:/opt/homebrew/bin:$PATH"
cd /path/to/your-project && python -m pytest -q

# Node.js unit tests
export PATH="$HOME/.venv/bin:$HOME/.local/bin:/opt/homebrew/bin:$PATH"
cd /path/to/your-project && node test.js
```

### 3. Dispatch and Collect `agy` Jobs via `agy-bridge` (Zero-Popup Native Handoff)

Do NOT call `agy -p` directly from Gemini App Task's sandbox (the sandbox blocks `~/.gemini/antigravity-cli` and isolates credentials). Instead, dispatch via the native `launchd` bridge (`com.user.agy-bridge`) using `dispatch_agy.py` (runs inside the no-network sandbox with zero approval popups):

- **Short/medium task (dispatch and wait in the same turn, default wait 360s)**:

```bash
export PATH="$HOME/.venv/bin:$HOME/.local/bin:/opt/homebrew/bin:$PATH"
python /path/to/gemini-agy-bridge/agy-bridge/dispatch_agy.py \
  --cwd /path/to/your-project \
  --prompt "<clear self-contained task instruction>" \
  --timeout 300 --wait 360
```

- **Long task (async dispatch + collect later)**:

```bash
export PATH="$HOME/.venv/bin:$HOME/.local/bin:/opt/homebrew/bin:$PATH"
python /path/to/gemini-agy-bridge/agy-bridge/dispatch_agy.py \
  --cwd /path/to/your-project \
  --prompt-file /path/to/order.md \
  --no-wait
```

Collect an async result once ready:

```bash
export PATH="$HOME/.venv/bin:$HOME/.local/bin:/opt/homebrew/bin:$PATH"
python /path/to/gemini-agy-bridge/agy-bridge/dispatch_agy.py --collect <task_id>
```

- **Model routing**: Omit `--model` for the default `agy` Gemini pool, or pass `--model <claude_model_slug>` (run `agy models` in Terminal to list slugs) to target the separate Claude/3P pool.
- **Concurrency rules**: The bridge runs up to `MAX_CONCURRENT=2` jobs in parallel across different `cwd` paths and automatically serializes jobs sharing the same `cwd` to prevent Git or file conflicts. To run two concurrent jobs on the same repo, point each job at its own `git worktree`.

### 4. Minimize Compute Burn

- **Headless first, Computer Use last**: Complete code edits, data processing, and `pytest` verification via file and shell tools before invoking pre-authorized Computer Use for a final 1-2 step visual check.
- **One closed loop per Task**: Start a fresh Task for each new feature or order so compute is not wasted re-reading long chat histories.

## Gotchas

- **Default `PATH` trap**: Running bare `pytest` or `python3` in Gemini App Task will fail with `command not found` or hit macOS system Python. Always export your virtualenv and local bin paths first.
- **Bridge prerequisite & safety**: `com.user.agy-bridge` must be installed once in native Terminal via `install_launchd.sh` (and `agy` must be authenticated in native Terminal). Always configure `permissions.deny` guardrails in `~/.gemini/antigravity-cli/settings.json` when using Turbo mode (`--dangerously-skip-permissions`), since `Deny` always overrides Turbo.
- **MCP confirmation prompt trap**: In Gemini App, tools marked `destructiveHint=true` prompt on every call. Route high-frequency `chrome-devtools` or `stitch` sessions to `agy` via `agy-bridge`, and use pre-authorized Computer Use for quick single-step visual checks in Gemini App.
- **Socket bind error is a sandbox boundary, not a code bug**: If a test fails with `PermissionError: [Errno 1] Operation not permitted` on `bind(("127.0.0.1", ...))`, do not debug application code; dispatch that test to `agy` via `agy-bridge`.
- **Never pass `--agent` to `agy`**: Some `agy` CLI builds charge significantly higher Gemini quota for custom agents; always use the default agent.
- **Keep AI Credits auto-spend off**: Keep overage AI Credits toggles disabled in both apps so hitting a 5-hour limit prompts switching to another quota pool rather than charging extra credits.
