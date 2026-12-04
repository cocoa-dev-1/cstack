#!/usr/bin/env python3
"""Playwright helpers for human-style web QA: numbered screenshots plus console, page error and network failure capture.

As a library (write your scenario script next to this file or add it to sys.path):

    from qa_web import Evidence, open_browser
    with open_browser(headless=True) as (browser, page):
        ev = Evidence(page, "qa-reports/<run>")
        page.goto("http://localhost:5173")
        ev.shot("home")
        ...
        ev.save_logs()

As a CLI, for a quick first look at one or more URLs at desktop and mobile widths:

    python qa_web.py snap http://localhost:5173 [other-path ...] --out qa-reports/<run>

To put a PR's base and head side by side, same paths and viewports, named NN-<viewport>-<path>-base/head.png:

    python qa_web.py compare http://localhost:5174 http://localhost:5173 "" settings --out qa-reports/<run>

Give paths without a leading slash ("" is the root). Git Bash on Windows rewrites "/settings" into
"C:/Program Files/Git/settings"; such paths are rejected with an explanation.
"""
import argparse
import contextlib
import json
import re
import sys
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.stderr.write(
        "playwright is not installed. Install it outside the project's dependency list:\n"
        "  python -m pip install --user playwright\n"
        "  python -m playwright install chromium\n"
    )
    raise

VIEWPORTS = {"desktop": {"width": 1440, "height": 900}, "mobile": {"width": 390, "height": 844}}


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return s or "step"


@contextlib.contextmanager
def open_browser(headless: bool = True, viewport: str = "desktop", **context_kwargs):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(viewport=VIEWPORTS.get(viewport, VIEWPORTS["desktop"]), **context_kwargs)
        page = context.new_page()
        try:
            yield browser, page
        finally:
            context.close()
            browser.close()


class Evidence:
    def __init__(self, page, run_dir, start_index: int = 1):
        self.page = page
        self.run_dir = Path(run_dir)
        self.shots_dir = self.run_dir / "screenshots"
        self.logs_dir = self.run_dir / "logs"
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.index = start_index
        self.console = []
        self.page_errors = []
        self.network_failures = []
        self._marks = (0, 0, 0)
        self.attach(page)

    def attach(self, page) -> None:
        page.on("console", self._on_console)
        page.on("pageerror", lambda exc: self.page_errors.append({"url": page.url, "error": str(exc)}))
        page.on("requestfailed", lambda req: self.network_failures.append(
            {"url": req.url, "method": req.method, "failure": req.failure}))
        page.on("response", self._on_response)

    def _on_console(self, msg) -> None:
        if msg.type in ("error", "warning"):
            self.console.append({"type": msg.type, "text": msg.text, "page": self.page.url})

    def _on_response(self, resp) -> None:
        if resp.status >= 400:
            self.network_failures.append({"url": resp.url, "method": resp.request.method, "status": resp.status})

    def shot(self, label: str, full_page: bool = False, target=None) -> Path:
        path = self.shots_dir / f"{self.index:02d}-{slugify(label)}.png"
        (target or self.page).screenshot(path=str(path), full_page=full_page)
        self.index += 1
        print(f"[shot] {path}")
        return path

    def new_problems(self) -> dict:
        c, e, n = self._marks
        problems = {
            "console": self.console[c:],
            "page_errors": self.page_errors[e:],
            "network": self.network_failures[n:],
        }
        self._marks = (len(self.console), len(self.page_errors), len(self.network_failures))
        return {k: v for k, v in problems.items() if v}

    def save_logs(self, name: str = "browser") -> Path:
        path = self.logs_dir / f"{name}.json"
        path.write_text(json.dumps({
            "console": self.console,
            "page_errors": self.page_errors,
            "network_failures": self.network_failures,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[logs] {path}  console={len(self.console)} page_errors={len(self.page_errors)} "
              f"network_failures={len(self.network_failures)}")
        return path


def cmd_snap(args) -> int:
    base = args.urls[0]
    urls = [base] + [join_url(base, u) for u in args.urls[1:]]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        for vp_name in args.viewports:
            context = browser.new_context(viewport=VIEWPORTS[vp_name])
            page = context.new_page()
            ev = Evidence(page, args.out, start_index=args.start_index)
            for url in urls:
                page.goto(url, wait_until="networkidle", timeout=args.timeout * 1000)
                ev.shot(f"{vp_name}-{url.split('://', 1)[-1]}", full_page=True)
            args.start_index = ev.index
            ev.save_logs(f"browser-{vp_name}")
            context.close()
        browser.close()
    return 0


def join_url(base: str, path: str) -> str:
    if path.startswith("http") or path.startswith("file:"):
        return path
    if re.match(r"^[A-Za-z]:[\/]", path):
        raise SystemExit(f"path {path!r} looks like a Windows path; Git Bash probably converted a leading '/'. "
                         "Pass paths without the leading slash (e.g. 'settings', or '' for the root), "
                         "or run with MSYS_NO_PATHCONV=1.")
    return base.rstrip("/") + "/" + path.lstrip("/")


def cmd_compare(args) -> int:
    paths = args.paths or [""]
    index = args.start_index
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        for vp_name in args.viewports:
            for path in paths:
                for side, base in (("base", args.base_url), ("head", args.head_url)):
                    context = browser.new_context(viewport=VIEWPORTS[vp_name])
                    page = context.new_page()
                    ev = Evidence(page, args.out, start_index=index)
                    page.goto(join_url(base, path), wait_until="networkidle", timeout=args.timeout * 1000)
                    ev.shot(f"{vp_name}-{path or 'root'}-{side}", full_page=True)
                    problems = ev.new_problems()
                    if problems:
                        print(f"[{side} {vp_name} {path}] problems: {json.dumps(problems, ensure_ascii=True)}")
                    index = ev.index
                    context.close()
        browser.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("snap")
    p.add_argument("urls", nargs="+")
    p.add_argument("--out", required=True)
    p.add_argument("--viewports", nargs="+", default=["desktop", "mobile"], choices=list(VIEWPORTS))
    p.add_argument("--headed", action="store_true")
    p.add_argument("--timeout", type=int, default=30)
    p.add_argument("--start-index", type=int, default=1)
    p = sub.add_parser("compare")
    p.add_argument("base_url")
    p.add_argument("head_url")
    p.add_argument("paths", nargs="*")
    p.add_argument("--out", required=True)
    p.add_argument("--viewports", nargs="+", default=["desktop", "mobile"], choices=list(VIEWPORTS))
    p.add_argument("--headed", action="store_true")
    p.add_argument("--timeout", type=int, default=30)
    p.add_argument("--start-index", type=int, default=1)
    args = parser.parse_args()
    return {"snap": cmd_snap, "compare": cmd_compare}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
