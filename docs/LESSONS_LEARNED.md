# Lessons Learned & Operational Summary

Verified architectural, runtime, and operational findings for **gemini-agy-bridge** (macOS + Google AI Pro + Gemini App Task + Antigravity CLI `agy`).

## 1. Quota Pools & Cost-Aware Routing Threshold

- **Three isolated weekly quota pools**: Gemini App, Antigravity (`agy`) Gemini models, and Antigravity Claude/third-party models are metered independently. Once a weekly cap hits 0%, the 5-hour refresh window is also blocked until the weekly reset.
- **Measured `agy -p` fixed overhead**: Each headless `agy -p` invocation takes roughly **24-32s** and **~30k input tokens** even for a tiny sub-second command.
- **Optimal routing threshold (do not offload blindly)**:
  - **Keep in Gemini App Task (~70-85%)**: All zero-popup local work (file edits, pure Python/SQLite/Node unit tests, read-only Git checks) AND single-step foreground confirmations (1 click, ~3-5s) when the user is actively attending.
  - **Batch & offload to `agy-bridge`**: Workflows expecting `>= 2` confirmation prompts, any Git write pipeline (`add`/`commit`/`push`/`gh`), hard sandbox blocks (`socket.bind("127.0.0.1", ...)`, `launchctl`, blocked local MCPs), or unattended/async runs. Always bundle related steps into ONE `agy-bridge` job to amortize startup overhead.
- **Headless first, Computer Use last**: Do edits and tests via shell/file tools; reserve pre-authorized Computer Use (`Always allow`) for a final 1-2 step visual check.

## 2. Empirical Sandbox, MCP & Permission Findings

- **Do not trust `destructiveHint=false` without testing**: Empirically in Gemini App, `git_add`, `git_commit`, and `git_push` all prompt for user approval (`>= 2-3` prompts per commit/push), and tools in `chrome-devtools` (31/31) and `stitch` (16/19) mark `destructiveHint=true`. Keep only read-only Git inspection (`status`, `diff`, `log`) in Task; batch Git write pipelines to `agy-bridge`.
- **Gemini App sandbox hard limits**:
  - Default shell `PATH` is `/usr/bin:/bin:/usr/sbin:/sbin` (macOS system Python only). Always prepend your virtualenv and local bin paths.
  - Sandbox permanently excludes `~/.gemini/antigravity-cli` and blocks local TCP `socket.bind("127.0.0.1", ...)`, so `agy -p` cannot be invoked directly from inside Task's sandbox with native credentials.
- **Antigravity headless execution modes**:
  - `--mode auto` requires a personal account AND an available terminal sandbox, and still defaults MCP/Web tools to `Ask` (which headless mode soft-denies).
  - For unattended headless execution, omit `--mode auto` and use either explicit `permissions.allow` rules in `~/.gemini/antigravity-cli/settings.json` or Turbo mode (`--dangerously-skip-permissions`) paired with mandatory `permissions.deny` guardrails (`Deny > Ask > Allow`).
  - Avoid `--agent` on affected `agy` CLI builds where custom agents consume ~4x Gemini quota; use the default agent.

## 3. Bridge Architecture & Concurrency Invariants

- **Zero-popup `launchd` queue**: Four same-filesystem directories (`inbox/` -> `running/` -> `outbox/` + `archive/`) using atomic `os.replace` prevent duplicate claims and partial JSON reads. Short tasks poll `outbox/` synchronously with zero extra LLM turns; long tasks use `--no-wait` + macOS notification + `--collect`.
- **Git top-level directory mutex**: Locking only on `realpath(cwd)` allows concurrent jobs on `/repo` and `/repo/sub` to race on `.git/index.lock`. Always resolve the mutex key with `git -C <cwd> rev-parse --show-toplevel` (which serializes root + subdirectories while allowing independent `git worktree` checkouts to run in parallel under `MAX_CONCURRENT=2`).
- **Timeout & crash recovery**: Enforce both `--print-timeout` and process-group termination (`os.killpg`), and mark leftover `running/*.json` files as `status: "crashed"` on daemon startup so waiting clients never hang.

## 4. Open-Source & Subagent Boundaries

- **Subagent folder isolation**: Cloud-sandboxed subagents do not inherit macOS Connected Folders; run local filesystem audits and `/tmp` isolated concurrency tests in the main local session or via `agy-bridge`.
- **Pre-publish privacy hygiene**: Never commit `inbox/`, `running/`, `outbox/`, `archive/`, `logs/`, or `__pycache__/`. Parameterize all home/venv paths and run a grep audit before every public push.
