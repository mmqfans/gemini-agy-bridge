#!/usr/bin/env python3
"""Native macOS launchd bridge for Gemini App Task -> Antigravity CLI (agy -p).

Directory state machine (same filesystem, atomic os.replace):
  inbox/   -> New task JSON files dropped by Gemini App Task
  running/ -> Claimed active tasks (enforces MAX_CONCURRENT + Git repo/worktree mutex)
  outbox/  -> Final result JSON files (atomic .tmp -> .json)
  archive/ -> Completed/failed original task specs
  logs/    -> Daemon logs
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

USER_HOME = Path(os.environ.get("AGY_BRIDGE_HOME") or Path.home())
BASE_DIR = Path(os.environ.get("AGY_BRIDGE_DIR") or Path(__file__).resolve().parent)
INBOX_DIR = BASE_DIR / "inbox"
RUNNING_DIR = BASE_DIR / "running"
OUTBOX_DIR = BASE_DIR / "outbox"
ARCHIVE_DIR = BASE_DIR / "archive"
LOGS_DIR = BASE_DIR / "logs"

MAX_CONCURRENT = int(os.environ.get("AGY_BRIDGE_MAX_CONCURRENT", "2"))
POLL_INTERVAL_SEC = float(os.environ.get("AGY_BRIDGE_POLL_SEC", "1.0"))
DEFAULT_TIMEOUT_SEC = int(os.environ.get("AGY_BRIDGE_DEFAULT_TIMEOUT", "300"))
NOTIFY_THRESHOLD_SEC = float(os.environ.get("AGY_BRIDGE_NOTIFY_SEC", "30"))
DEFAULT_TURBO = os.environ.get("AGY_BRIDGE_TURBO", "0") == "1"


def _resolve_agy_bin() -> str:
    env_bin = os.environ.get("AGY_BIN")
    if env_bin:
        return env_bin
    candidates = [
        str(USER_HOME / ".local/bin/agy"),
        "/opt/homebrew/bin/agy",
        "/usr/local/bin/agy",
        shutil.which("agy") or "",
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return "agy"


AGY_BIN = _resolve_agy_bin()
_STOP = False


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _log(msg: str) -> None:
    sys.stderr.write(f"[{_now_iso()}] {msg}\n")
    sys.stderr.flush()


def _ensure_dirs() -> None:
    for d in (INBOX_DIR, RUNNING_DIR, OUTBOX_DIR, ARCHIVE_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)


def _notify_macos(title: str, message: str) -> None:
    if os.environ.get("AGY_BRIDGE_NO_NOTIFY") == "1" or sys.platform != "darwin":
        return
    try:
        safe_title = title.replace('"', '\\"')
        safe_msg = message.replace('"', '\\"')[:180]
        subprocess.run(
            ["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        pass


def _norm_cwd(raw_cwd: str) -> str:
    return os.path.realpath(os.path.expanduser(raw_cwd))


def _lock_key(cwd: str) -> str:
    """Resolve Git repo/worktree root as mutex key so root and subdirectories serialize cleanly."""
    try:
        p = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if p.returncode == 0 and p.stdout.strip():
            return os.path.realpath(p.stdout.strip())
    except Exception:
        pass
    return cwd


@dataclass
class ActiveJob:
    task_id: str
    cwd: str
    lock_key: str
    running_path: Path
    spec: dict[str, Any]
    proc: subprocess.Popen[str]
    started_monotonic: float
    started_at: str
    timeout_sec: int
    stdout_path: Path
    stderr_path: Path


def _recover_stale_running() -> None:
    """Mark any leftover running/*.json from a previous crash as crashed so Tasks don't hang."""
    for p in sorted(RUNNING_DIR.glob("*.json")):
        task_id = p.stem
        out_path = OUTBOX_DIR / f"{task_id}.json"
        if not out_path.exists():
            _atomic_write_json(
                out_path,
                {
                    "task_id": task_id,
                    "status": "crashed",
                    "exit_code": -1,
                    "error": "Bridge restarted while task was running; please re-dispatch.",
                    "finished_at": _now_iso(),
                },
            )
        try:
            os.replace(p, ARCHIVE_DIR / p.name)
        except OSError:
            pass
        _log(f"Recovered stale task {task_id} -> outbox (status=crashed)")


def _build_agy_cmd(spec: dict[str, Any], timeout_sec: int) -> list[str]:
    prompt = str(spec["prompt"])
    output_format = str(spec.get("output_format") or "json")
    mode = str(spec.get("mode") or "").strip()

    cmd = [
        AGY_BIN,
        "-p",
        prompt,
        "--output-format",
        output_format,
        "--print-timeout",
        f"{timeout_sec}s",
    ]
    if mode:
        cmd.extend(["--mode", mode])
    if spec.get("model"):
        cmd.extend(["--model", str(spec["model"])])
    if spec.get("effort"):
        cmd.extend(["--effort", str(spec["effort"])])
    for extra_dir in spec.get("add_dirs") or []:
        cmd.extend(["--add-dir", str(extra_dir)])
    if spec.get("dangerously_skip_permissions", DEFAULT_TURBO):
        cmd.append("--dangerously-skip-permissions")
    return cmd


def _start_job(inbox_path: Path, active_locks: set[str]) -> ActiveJob | None:
    task_id = inbox_path.stem
    try:
        spec = json.loads(inbox_path.read_text(encoding="utf-8"))
    except Exception as exc:
        _log(f"Invalid JSON in {inbox_path.name}: {exc}")
        _atomic_write_json(
            OUTBOX_DIR / f"{task_id}.json",
            {
                "task_id": task_id,
                "status": "error",
                "exit_code": 2,
                "error": f"Invalid task JSON: {exc}",
                "finished_at": _now_iso(),
            },
        )
        try:
            os.replace(inbox_path, ARCHIVE_DIR / inbox_path.name)
        except OSError:
            pass
        return None

    if not isinstance(spec, dict) or not spec.get("prompt") or not spec.get("cwd"):
        _atomic_write_json(
            OUTBOX_DIR / f"{task_id}.json",
            {
                "task_id": task_id,
                "status": "error",
                "exit_code": 2,
                "error": "Task JSON must include non-empty 'prompt' and 'cwd'.",
                "finished_at": _now_iso(),
            },
        )
        try:
            os.replace(inbox_path, ARCHIVE_DIR / inbox_path.name)
        except OSError:
            pass
        return None

    cwd = _norm_cwd(str(spec["cwd"]))
    if not os.path.isdir(cwd):
        _atomic_write_json(
            OUTBOX_DIR / f"{task_id}.json",
            {
                "task_id": task_id,
                "cwd": cwd,
                "status": "error",
                "exit_code": 2,
                "error": f"Working directory does not exist: {cwd}",
                "finished_at": _now_iso(),
            },
        )
        try:
            os.replace(inbox_path, ARCHIVE_DIR / inbox_path.name)
        except OSError:
            pass
        return None

    lock_key = _lock_key(cwd)
    if lock_key in active_locks:
        return None

    running_path = RUNNING_DIR / inbox_path.name
    try:
        os.replace(inbox_path, running_path)
    except FileNotFoundError:
        return None

    timeout_sec = int(spec.get("timeout_sec") or DEFAULT_TIMEOUT_SEC)
    cmd = _build_agy_cmd(spec, timeout_sec)

    env = os.environ.copy()
    env["HOME"] = str(USER_HOME)
    extra_paths = [
        str(USER_HOME / ".local/bin"),
        "/opt/homebrew/bin",
        str(USER_HOME / ".venv/bin"),
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
        "/usr/sbin",
        "/sbin",
    ]
    existing = [p for p in env.get("PATH", "").split(os.pathsep) if p]
    merged: list[str] = []
    for p in extra_paths + existing:
        if p not in merged:
            merged.append(p)
    env["PATH"] = os.pathsep.join(merged)

    stdout_path = LOGS_DIR / f"{task_id}.stdout.log"
    stderr_path = LOGS_DIR / f"{task_id}.stderr.log"

    started_at = _now_iso()
    stdout_f = stdout_path.open("w", encoding="utf-8")
    stderr_f = stderr_path.open("w", encoding="utf-8")
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout_f,
            stderr=stderr_f,
            text=True,
            start_new_session=True,
        )
    except Exception as exc:
        stdout_f.close()
        stderr_f.close()
        _atomic_write_json(
            OUTBOX_DIR / f"{task_id}.json",
            {
                "task_id": task_id,
                "cwd": cwd,
                "status": "error",
                "exit_code": 127,
                "error": f"Failed to spawn agy: {exc}",
                "started_at": started_at,
                "finished_at": _now_iso(),
            },
        )
        try:
            os.replace(running_path, ARCHIVE_DIR / running_path.name)
        except OSError:
            pass
        return None
    finally:
        stdout_f.close()
        stderr_f.close()

    _log(f"Started {task_id} (pid={proc.pid}, cwd={cwd}, lock={lock_key}, model={spec.get('model') or 'default'})")
    return ActiveJob(
        task_id=task_id,
        cwd=cwd,
        lock_key=lock_key,
        running_path=running_path,
        spec=spec,
        proc=proc,
        started_monotonic=time.monotonic(),
        started_at=started_at,
        timeout_sec=timeout_sec,
        stdout_path=stdout_path,
        stderr_path=stderr_path,
    )


def _finalize_job(job: ActiveJob, exit_code: int, timed_out: bool) -> None:
    duration = round(time.monotonic() - job.started_monotonic, 2)
    raw_stdout = job.stdout_path.read_text(encoding="utf-8", errors="replace") if job.stdout_path.exists() else ""
    raw_stderr = job.stderr_path.read_text(encoding="utf-8", errors="replace") if job.stderr_path.exists() else ""

    parsed_result: Any = None
    if raw_stdout.strip():
        try:
            parsed_result = json.loads(raw_stdout)
        except ValueError:
            parsed_result = None

    if timed_out:
        status = "timeout"
    elif exit_code == 0:
        status = "ok"
    else:
        status = "error"

    payload: dict[str, Any] = {
        "task_id": job.task_id,
        "status": status,
        "exit_code": exit_code,
        "cwd": job.cwd,
        "model": job.spec.get("model") or "default",
        "started_at": job.started_at,
        "finished_at": _now_iso(),
        "duration_sec": duration,
        "result": parsed_result if parsed_result is not None else raw_stdout.strip(),
        "stderr": raw_stderr.strip()[-4000:],
    }

    _atomic_write_json(OUTBOX_DIR / f"{job.task_id}.json", payload)
    try:
        os.replace(job.running_path, ARCHIVE_DIR / job.running_path.name)
    except OSError:
        pass
    for tmp_log in (job.stdout_path, job.stderr_path):
        try:
            tmp_log.unlink(missing_ok=True)
        except OSError:
            pass

    _log(f"Finished {job.task_id} (status={status}, exit={exit_code}, {duration}s)")

    should_notify = job.spec.get("notify")
    if should_notify is True or (should_notify is None and (duration >= NOTIFY_THRESHOLD_SEC or status != "ok")):
        _notify_macos(
            f"agy task {'completed' if status == 'ok' else 'failed'}",
            f"{job.task_id} ({status}, {duration}s) -> outbox",
        )


def _kill_process_group(proc: subprocess.Popen[str]) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=5)
    except Exception:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            pass


def _handle_signal(signum: int, _frame: Any) -> None:
    global _STOP
    _STOP = True
    _log(f"Received signal {signum}, shutting down...")


def main() -> int:
    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    _ensure_dirs()
    _recover_stale_running()
    _log(f"agy_bridge started (agy={AGY_BIN}, max_concurrent={MAX_CONCURRENT}, default_turbo={DEFAULT_TURBO})")

    active: list[ActiveJob] = []

    while not _STOP:
        still_active: list[ActiveJob] = []
        now_m = time.monotonic()
        for job in active:
            rc = job.proc.poll()
            if rc is not None:
                _finalize_job(job, rc, timed_out=False)
                continue
            if now_m - job.started_monotonic > job.timeout_sec + 15:
                _log(f"Timeout reached for {job.task_id}, terminating pid={job.proc.pid}")
                _kill_process_group(job.proc)
                _finalize_job(job, 124, timed_out=True)
                continue
            still_active.append(job)
        active = still_active

        if len(active) < MAX_CONCURRENT:
            active_locks = {j.lock_key for j in active}
            for inbox_file in sorted(INBOX_DIR.glob("*.json")):
                if len(active) >= MAX_CONCURRENT:
                    break
                if inbox_file.name.startswith("."):
                    continue
                started = _start_job(inbox_file, active_locks)
                if started is not None:
                    active.append(started)
                    active_locks.add(started.lock_key)

        time.sleep(POLL_INTERVAL_SEC)

    for job in active:
        _kill_process_group(job.proc)
        _finalize_job(job, -15, timed_out=False)
    _log("agy_bridge stopped cleanly")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
