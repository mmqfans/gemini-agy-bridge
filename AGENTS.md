# Agent Entry Guide (READ FIRST)

**Mandatory first step**: Before editing files, running tests, or dispatching jobs in this repository, read [`docs/LESSONS_LEARNED.md`](docs/LESSONS_LEARNED.md) in full.

## Core Invariants

1. **Zero personal data in this public repo**: Never hardcode personal usernames, home paths, private repo names, tokens, or runtime queue outputs (`inbox/`, `running/`, `outbox/`, `archive/`, `logs/`).
2. **Preserve concurrency safety**: Keep atomic `os.replace` state transitions (`inbox -> running -> outbox/archive`), `MAX_CONCURRENT` limiting, and Git top-level mutex (`git -C <cwd> rev-parse --show-toplevel`) intact in `agy-bridge/agy_bridge.py`.
3. **Preserve safety defaults**: Keep `AGY_BRIDGE_TURBO=0` as the public default and document `permissions.deny` guardrails whenever Turbo mode (`--dangerously-skip-permissions`) is referenced.
4. **Never pass `--mode auto` by default or `--agent`** to `agy -p`.
5. **Test in `/tmp` isolation**: Always test `agy_bridge.py` and `dispatch_agy.py` using a temporary `AGY_BRIDGE_DIR` and mock `agy` binary under `/tmp` so real queues are never polluted.
