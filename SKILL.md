---
name: mac-task-agy-router
description: Route local Mac development, testing, design, and research tasks between Gemini App Task (with Computer Use) and Antigravity (agy) to maximize Google AI Pro weekly quota efficiency, auto-offload multi-step permission-gated or sandbox-blocked work to agy via a local agy-bridge launchd queue, and apply local Python/pytest/Node runtime commands. Use whenever the user asks to build or scaffold a new local project, app, or script, run pytest or Node tests on Mac, code/review/debug in a local workspace, decide between Gemini App Task and agy, dispatch work to agy, or optimize Gemini Pro and Antigravity quota usage.
---
# mac-task-agy-router

Route Mac development and testing workflows across Gemini App Task and Antigravity (`agy`) using a cost-aware permission-gate auto-offload rule and separate Google AI Pro quota pools, while ensuring local Python, `pytest`, Node, and `agy-bridge` dispatch commands work on the first try.

## When to Use

- Building or scaffolding a new local project, app, or script on Mac
- Starting a local coding, debugging, review, or test task
- Running `pytest`, Python scripts, or `node` tests from Gemini App Task
- Deciding whether a task belongs in Gemini App Task, `agy` (Gemini pool), or `agy` (Claude/3P pool)
- Dispatching a subtask to `agy` and collecting results via the local `agy-bridge` queue
- Planning quota allocation or preventing weekly cap lockouts on Google AI Pro

## Steps

### 1. Apply the Cost-Aware Permission-Gate Auto-Offload Rule

Each `agy -p` invocation carries a fixed startup overhead (~24-32s and ~30k input tokens). Evaluate every local engineering step BEFORE executing it in Gemini App Task:

- **Keep in Gemini App Task (~70-85% of daily work)**:
  - All zero-popup local work (file edits, pure Python/SQLite/Node unit tests, local `git` MCP read/commit/branch, research, architecture planning, Workspace tasks, and 1-2 step visual checks via pre-authorized Computer Use).
  - **Single-step foreground confirmations**: If the user is actively attending and the step requires only 1 confirmation click (e.g., one `uv pip install` or a single final `git push`), run it directly in Task (~3-5s) rather than paying `agy` startup overhead.
- **Auto-offload to `agy` via `agy-bridge` (batch related steps into ONE job)**:
  1. **Multi-step confirmations (`>= 2` prompts expected)**: Any workflow that would trigger repeated approval prompts, including `destructiveHint=true` MCP sessions (`chrome-devtools`, `stitch`), multi-step `gh` / remote Git flows, or chained network commands.
  2. **Hard sandbox block**: Any step that fails or is blocked in the no-network sandbox (`socket.bind("127.0.0.1", ...)`, `launchctl`, excluded `~/.gemini/` paths, or sandbox-blocked local MCP servers). Immediately offload to `agy-bridge` instead of retrying in the sandbox.
  3. **Unattended / async batch runs**: When the user wants hands-free execution without sitting at the screen to click confirmations, bundle the remaining verification/build/push steps into a single `agy-bridge` job.
- **Safety boundary (never auto-offload)**: Do NOT use auto-offload to bypass confirmation for genuinely irreversible or external-impact actions (force pushes, mass deletions, sending external emails/messages, payments, logins, or dropping databases). Pause and ask the user explicitly, keep `permissions.deny` guardrails in `~/.gemini/antigravity-cli/settings.json`, and pass `--no-turbo` for extra-sensitive runs.
- **Pool balancing (`agy` Gemini vs. Claude / 3P)**: Use the default `agy` Gemini pool for offloaded engineering steps, and pass `--model <claude_model_slug>` (run `agy models` in Terminal to list slugs) to route code audits, UI polish, or overflow work to the separate Claude/3P weekly pool.

### 2. Run Local Python, pytest, and Node Commands in Gemini App Task

Gemini App Task's default shell `PATH` is `/usr/bin:/bin:/usr/sbin:/sbin` (system Python only, no `pytest` or `node`). Always prepend your local virtualenv and tool directories before running local commands (adjust paths to match your Mac):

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

- **Concurrency rules**: The bridge runs up to `MAX_CONCURRENT=2` jobs in parallel across different Git repositories/worktrees and automatically serializes jobs sharing the same Git top-level directory (including subdirectories of the same repo) to prevent `.git/index.lock` or file conflicts. To run two concurrent jobs on the same repo, point each job at its own `git worktree`.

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
