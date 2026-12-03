#!/usr/bin/env python3
"""Zero-popup task dispatcher & collector for Gemini App Task -> agy-bridge.

Runs cleanly inside Gemini App Task's no-network sandbox:
  - Dispatch and wait:
      python dispatch_agy.py --cwd /path/to/repo --prompt "..."
  - Dispatch async (long task):
      python dispatch_agy.py --cwd /path/to/repo --prompt "..." --no-wait
  - Collect an existing outbox result:
      python dispatch_agy.py --collect <task_id>
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import time
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(os.environ.get("AGY_BRIDGE_DIR") or Path(__file__).resolve().parent)
INBOX_DIR = BASE_DIR / "inbox"
OUTBOX_DIR = BASE_DIR / "outbox"


def _make_task_id() -> str:
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"{ts}-{secrets.token_hex(3)}"


def _atomic_write_json(target: Path, payload: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)


def _collect(task_id: str) -> int:
    out_path = OUTBOX_DIR / f"{task_id}.json"
    if not out_path.exists():
        print(json.dumps({"task_id": task_id, "status": "pending", "outbox": str(out_path)}, ensure_ascii=False))
        return 2
    text = out_path.read_text(encoding="utf-8")
    print(text.strip())
    try:
        data = json.loads(text)
        return 0 if data.get("status") == "ok" else 1
    except ValueError:
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Dispatch a task to agy-bridge and optionally wait for outbox result.")
    parser.add_argument("--collect", help="Read an existing outbox result by task_id")
    parser.add_argument("--cwd", help="Target repository or worktree directory")
    parser.add_argument("--prompt", help="Prompt text for agy -p")
    parser.add_argument("--prompt-file", help="Read prompt text from a local file")
    parser.add_argument("--model", default="", help="Optional model slug (run 'agy models' to inspect)")
    parser.add_argument("--effort", default="", help="Optional reasoning effort (low|medium|high|xhigh|max)")
    parser.add_argument("--mode", default="", choices=("", "accept-edits", "plan", "auto"), help="Optional agy --mode override")
    parser.add_argument("--turbo", action="store_true", help="Enable Turbo mode (--dangerously-skip-permissions) for this task")
    parser.add_argument("--no-turbo", action="store_true", help="Explicitly disable Turbo mode for this task")
    parser.add_argument("--output-format", default="json", choices=("json", "text"))
    parser.add_argument("--timeout", type=int, default=300, help="agy --print-timeout seconds (default: 300)")
    parser.add_argument("--wait", type=int, default=360, help="Seconds to wait for outbox result (default: 360)")
    parser.add_argument("--no-wait", action="store_true", help="Return immediately with task_id without waiting")
    parser.add_argument("--add-dir", action="append", default=[], help="Extra directory to pass via --add-dir")
    args = parser.parse_args()

    if args.collect:
        return _collect(args.collect)

    prompt = args.prompt
    if args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8")
    if not prompt or not args.cwd:
        parser.error("--cwd and (--prompt or --prompt-file) are required unless using --collect")

    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)

    task_id = _make_task_id()
    spec: dict = {
        "task_id": task_id,
        "cwd": os.path.realpath(os.path.expanduser(args.cwd)),
        "prompt": prompt,
        "output_format": args.output_format,
        "timeout_sec": args.timeout,
    }
    if args.turbo:
        spec["dangerously_skip_permissions"] = True
    elif args.no_turbo:
        spec["dangerously_skip_permissions"] = False
    if args.mode:
        spec["mode"] = args.mode
    if args.model:
        spec["model"] = args.model
    if args.effort:
        spec["effort"] = args.effort
    if args.add_dir:
        spec["add_dirs"] = args.add_dir

    inbox_path = INBOX_DIR / f"{task_id}.json"
    outbox_path = OUTBOX_DIR / f"{task_id}.json"
    _atomic_write_json(inbox_path, spec)

    if args.no_wait or args.wait <= 0:
        print(json.dumps({"task_id": task_id, "status": "queued", "inbox": str(inbox_path), "outbox": str(outbox_path)}, ensure_ascii=False))
        return 0

    deadline = time.monotonic() + args.wait
    while time.monotonic() < deadline:
        if outbox_path.exists():
            return _collect(task_id)
        time.sleep(1.5)

    print(
        json.dumps(
            {
                "task_id": task_id,
                "status": "wait_timeout",
                "message": "Task may still be running in agy-bridge; run --collect later.",
                "outbox": str(outbox_path),
            },
            ensure_ascii=False,
        )
    )
    return 124


if __name__ == "__main__":
    raise SystemExit(main())
