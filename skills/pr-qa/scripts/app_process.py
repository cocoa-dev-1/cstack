#!/usr/bin/env python3
"""Run the app under test as a background process, wait until it is ready, and stop it with its whole process tree.

  start --name NAME --log PATH [--cwd DIR] [--wait-url URL | --wait-port PORT | --wait-log REGEX]
        [--timeout SEC] [--allow-existing] -- COMMAND...
  status
  stop (--name NAME | --prefix PREFIX | --all)

Process state is kept outside the project, in <system temp>/pr-qa-processes (override with --state-dir
or the PR_QA_STATE_DIR environment variable).
"""
import argparse
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

IS_WINDOWS = os.name == "nt"


def state_path(state_dir: Path, name: str) -> Path:
    return state_dir / f"{name}.json"


def is_alive(pid: int) -> bool:
    if IS_WINDOWS:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True
        ).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill_tree(pid: int) -> None:
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        return
    try:
        pgid = os.getpgid(pid)
    except OSError:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pgid, sig)
        except OSError:
            return
        for _ in range(30):
            if not is_alive(pid):
                return
            time.sleep(0.1)


def url_responds(url: str):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=2) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def port_open(port: int, host: str = "127.0.0.1") -> bool:
    for h in (host, "::1"):
        try:
            with socket.create_connection((h, port), timeout=1):
                return True
        except OSError:
            continue
    return False


def tail(path: Path, lines: int = 30) -> str:
    try:
        data = path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(data.splitlines()[-lines:])


def emit(obj) -> None:
    print(json.dumps(obj, ensure_ascii=True, indent=2))


def cmd_start(args) -> int:
    state_dir = Path(args.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    sp = state_path(state_dir, args.name)
    if sp.exists():
        old = json.loads(sp.read_text())
        if is_alive(old["pid"]):
            emit({"ok": False, "error": f"process '{args.name}' already running", "pid": old["pid"],
                  "hint": "stop it first: app_process.py stop --name " + args.name})
            return 1

    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        emit({"ok": False, "error": "no command given after --"})
        return 2

    if not args.allow_existing:
        busy = None
        if args.wait_url and url_responds(args.wait_url) is not None:
            busy = args.wait_url
        elif args.wait_port and port_open(args.wait_port):
            busy = f"port {args.wait_port}"
        if busy:
            emit({"ok": False, "error": f"{busy} is already serving before start",
                  "hint": "something else (maybe an old dev server) is running there; find and stop it, "
                          "or pass --allow-existing if you really mean to test that instance"})
            return 1

    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "ab")
    if len(command) == 1:
        cmdline = command[0]
    elif IS_WINDOWS:
        cmdline = subprocess.list2cmdline(command)
    else:
        cmdline = shlex.join(command)
    kwargs = dict(cwd=args.cwd, stdout=log_file, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, shell=True)
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmdline, **kwargs)

    state = {"name": args.name, "pid": proc.pid, "command": cmdline, "cwd": os.path.abspath(args.cwd),
             "log": str(log_path.resolve()), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    sp.write_text(json.dumps(state, indent=2))

    pattern = re.compile(args.wait_log) if args.wait_log else None
    deadline = time.time() + args.timeout
    t0 = time.time()
    detail = None
    while time.time() < deadline:
        if proc.poll() is not None:
            emit({"ok": False, "error": f"process exited early with code {proc.returncode}",
                  "log": state["log"], "log_tail": tail(log_path)})
            sp.unlink(missing_ok=True)
            return 1
        if args.wait_url:
            status = url_responds(args.wait_url)
            if status is not None:
                detail = f"{args.wait_url} -> HTTP {status}"
                break
        elif args.wait_port:
            if port_open(args.wait_port):
                detail = f"port {args.wait_port} open"
                break
        elif pattern:
            log_file.flush()
            m = pattern.search(tail(log_path, 200))
            if m:
                detail = f"log matched: {m.group(0)!r}"
                break
        else:
            detail = "no readiness check given; process is running"
            time.sleep(2)
            break
        time.sleep(0.5)
    else:
        emit({"ok": False, "error": f"not ready after {args.timeout}s (process still running, pid {proc.pid})",
              "log": state["log"], "log_tail": tail(log_path),
              "hint": "check the log; stop it with: app_process.py stop --name " + args.name})
        return 1

    emit({"ok": True, "name": args.name, "pid": proc.pid, "ready": detail,
          "elapsed_sec": round(time.time() - t0, 1), "log": state["log"]})
    return 0


def cmd_status(args) -> int:
    state_dir = Path(args.state_dir)
    rows = []
    for sp in sorted(state_dir.glob("*.json")) if state_dir.exists() else []:
        st = json.loads(sp.read_text())
        st["alive"] = is_alive(st["pid"])
        rows.append(st)
    emit(rows)
    return 0


def cmd_stop(args) -> int:
    state_dir = Path(args.state_dir)
    if args.all or args.prefix:
        targets = sorted(state_dir.glob(f"{args.prefix or ''}*.json")) if state_dir.exists() else []
    else:
        targets = [state_path(state_dir, args.name)]
    results = []
    for sp in targets:
        if not sp.exists():
            results.append({"name": sp.stem, "stopped": False, "error": "no such process record"})
            continue
        st = json.loads(sp.read_text())
        was_alive = is_alive(st["pid"])
        kill_tree(st["pid"])
        alive_after = is_alive(st["pid"])
        if not alive_after:
            sp.unlink(missing_ok=True)
        results.append({"name": st["name"], "pid": st["pid"], "was_alive": was_alive, "stopped": not alive_after})
    emit(results)
    return 0 if all(r.get("stopped") for r in results) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--state-dir", default=os.environ.get("PR_QA_STATE_DIR")
                        or os.path.join(tempfile.gettempdir(), "pr-qa-processes"))
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("start")
    p.add_argument("--name", required=True)
    p.add_argument("--log", required=True)
    p.add_argument("--cwd", default=".")
    p.add_argument("--wait-url")
    p.add_argument("--wait-port", type=int)
    p.add_argument("--wait-log")
    p.add_argument("--timeout", type=float, default=90)
    p.add_argument("--allow-existing", action="store_true")
    p.add_argument("command", nargs=argparse.REMAINDER)

    sub.add_parser("status")

    p = sub.add_parser("stop")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--name")
    g.add_argument("--prefix")
    g.add_argument("--all", action="store_true")

    args = parser.parse_args()
    return {"start": cmd_start, "status": cmd_status, "stop": cmd_stop}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
