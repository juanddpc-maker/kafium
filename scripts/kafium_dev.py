#!/usr/bin/env python3
"""Kafium local development tool (cross-platform, standard library only).

The PowerShell scripts in this folder are thin wrappers around this file, so
Windows, macOS and Linux behave the same:

    python scripts/kafium_dev.py setup      # install, .env, Docker, migrate, seed, start
    python scripts/kafium_dev.py start      # Docker services + API + web
    python scripts/kafium_dev.py stop       # stop API + web + Docker services (data kept)
    python scripts/kafium_dev.py status     # URLs and health of every service
    python scripts/kafium_dev.py seed       # idempotent development seed
    python scripts/kafium_dev.py reset      # drop + recreate kafium_dev (asks first)
    python scripts/kafium_dev.py test       # lint, unit, integration, e2e

Nothing here ever talks to a cloud service, and reset/seed refuse anything
that is not the local Docker database.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API_DIR = ROOT / "backend"
WEB_DIR = ROOT / "frontend"
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"
WEB_ENV_FILE = WEB_DIR / ".env.local"
RUN_DIR = ROOT / "data" / "run"
LOG_DIR = ROOT / "data" / "logs"
IS_WINDOWS = os.name == "nt"
MIN_PYTHON = (3, 12)
MIN_NODE = 22

# ------------------------------------------------------------------ output


def _supports_color() -> bool:
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


# Never crash on a console that can't print "·" or "é".
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")

if IS_WINDOWS:
    os.system("")  # enables ANSI escape codes in Windows terminals  # noqa: S605,S607

_C = _supports_color()


def _paint(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _C else text


def info(msg: str) -> None:
    print(_paint("36", "==> ") + msg, flush=True)


def ok(msg: str) -> None:
    print(_paint("32", " ok ") + msg, flush=True)


def warn(msg: str) -> None:
    print(_paint("33", "  ! ") + msg, flush=True)


class DevError(RuntimeError):
    """A problem the developer can fix; printed without a traceback."""


# -------------------------------------------------------------------- env


def read_env(path: Path = ENV_FILE) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def ensure_env_files() -> dict[str, str]:
    """Create .env from .env.example (with fresh secrets) or top it up. Never overwrites."""
    example_lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    if not ENV_FILE.exists():
        lines = [
            line.replace("=generate", "=" + secrets.token_urlsafe(32))
            if line.rstrip().endswith("=generate")
            else line
            for line in example_lines
        ]
        ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ok(".env created with new local secrets")
    else:
        current = read_env()
        text = ENV_FILE.read_text(encoding="utf-8")
        changed = False
        for key, value in list(current.items()):
            if value == "generate":
                text = text.replace(f"{key}=generate", f"{key}={secrets.token_urlsafe(32)}")
                changed = True
        missing = []
        for line in example_lines:
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                if key.strip() not in current:
                    value = secrets.token_urlsafe(32) if value.strip() == "generate" else value
                    missing.append(f"{key.strip()}={value}")
        if missing:
            text = text.rstrip("\n") + "\n\n# Added by setup\n" + "\n".join(missing) + "\n"
            changed = True
        if changed:
            ENV_FILE.write_text(text, encoding="utf-8")
            ok(".env updated (new keys from .env.example)")
        else:
            ok(".env already present (kept as is)")

    env = read_env()
    if not WEB_ENV_FILE.exists():
        WEB_ENV_FILE.write_text(
            "# Created by scripts/setup. Where Next.js forwards /api/v1 and /media.\n"
            f"API_INTERNAL_URL=http://localhost:{env.get('API_PORT', '8000')}\n",
            encoding="utf-8",
        )
        ok("frontend/.env.local created")
    for sub in ("storage/public", "storage/private", "run", "logs"):
        (ROOT / "data" / sub).mkdir(parents=True, exist_ok=True)
    return env


def load_env() -> dict[str, str]:
    if not ENV_FILE.exists():
        raise DevError(
            ".env not found. Run scripts/setup.ps1 (or `python scripts/kafium_dev.py setup`)."
        )
    return read_env()


def ports(env: dict[str, str]) -> dict[str, int]:
    return {
        "postgres": int(env.get("POSTGRES_PORT", "5432")),
        "mailpit_ui": int(env.get("MAILPIT_UI_PORT", "8025")),
        "mailpit_smtp": int(env.get("MAILPIT_SMTP_PORT", "1025")),
        "api": int(env.get("API_PORT", "8000")),
        "web": int(env.get("WEB_PORT", "3000")),
    }


PORT_ENV_NAMES = {
    "postgres": "POSTGRES_PORT",
    "mailpit_ui": "MAILPIT_UI_PORT",
    "mailpit_smtp": "MAILPIT_SMTP_PORT",
    "api": "API_PORT",
    "web": "WEB_PORT",
}

# --------------------------------------------------------------- commands


def run(
    cmd: Sequence[str], cwd: Path = ROOT, env: dict[str, str] | None = None, check: bool = True
) -> int:
    printable = " ".join(str(c) for c in cmd)
    print(_paint("90", f"    $ {printable}"), flush=True)
    full_env = {**os.environ, **(env or {})}
    result = subprocess.run(list(cmd), cwd=cwd, env=full_env, check=False)  # noqa: S603
    if check and result.returncode != 0:
        raise DevError(f"command failed ({result.returncode}): {printable}")
    return result.returncode


def capture(cmd: Sequence[str], cwd: Path = ROOT) -> tuple[int, str]:
    try:
        result = subprocess.run(  # noqa: S603
            list(cmd), cwd=cwd, capture_output=True, text=True, check=False, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return result.returncode, (result.stdout + result.stderr).strip()


def which(name: str) -> str | None:
    return shutil.which(name)


def venv_python() -> Path:
    return API_DIR / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def api_python() -> str:
    py = venv_python()
    if not py.exists():
        raise DevError("Python environment missing. Run scripts/setup.ps1 first.")
    return str(py)


def pnpm() -> str:
    exe = which("pnpm")
    if not exe:
        raise DevError("pnpm not found. Install Node.js 22+ and run `corepack enable`.")
    return exe


def compose(*args: str, check: bool = True) -> int:
    return run(["docker", "compose", *args], check=check)


# ------------------------------------------------------------ prerequisites


def check_prerequisites() -> None:
    info("Checking prerequisites")
    problems: list[str] = []

    if sys.version_info < MIN_PYTHON:
        problems.append(
            f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is required (found {sys.version.split()[0]})."
        )
    else:
        ok(f"Python {sys.version.split()[0]}")

    if which("git"):
        ok("git")
    else:
        warn("git not found (needed to commit, not to run Kafium)")

    if not which("docker"):
        problems.append(
            "Docker not found. Install Docker Desktop: https://docs.docker.com/desktop/"
        )
    else:
        code, out = capture(["docker", "info", "--format", "{{.ServerVersion}}"])
        if code != 0:
            problems.append("Docker is installed but not running. Start Docker Desktop and retry.")
        else:
            ok(f"Docker {out.splitlines()[-1] if out else ''}")
            code, out = capture(["docker", "compose", "version", "--short"])
            if code != 0:
                problems.append("Docker Compose v2 not available (`docker compose`).")
            else:
                ok(f"Docker Compose {out}")

    node = which("node")
    if not node:
        problems.append(f"Node.js {MIN_NODE}+ not found: https://nodejs.org/")
    else:
        _, out = capture([node, "--version"])
        major = int(out.lstrip("v").split(".")[0]) if out.startswith("v") else 0
        if major < MIN_NODE:
            problems.append(f"Node.js {MIN_NODE}+ is required (found {out}).")
        else:
            ok(f"Node.js {out}")
    if not which("pnpm"):
        problems.append("pnpm not found. Run `corepack enable` (comes with Node.js), then retry.")
    else:
        _, out = capture([pnpm(), "--version"])
        ok(f"pnpm {out}")

    if problems:
        raise DevError("Missing prerequisites:\n  - " + "\n  - ".join(problems))


# ----------------------------------------------------------------- ports


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def compose_services() -> dict[str, str]:
    """service -> health/state for our compose project."""
    code, out = capture(["docker", "compose", "ps", "--all", "--format", "json"])
    if code != 0 or not out:
        return {}
    services: dict[str, str] = {}
    rows = []
    if out.lstrip().startswith("["):
        rows = json.loads(out)
    else:
        rows = [json.loads(line) for line in out.splitlines() if line.strip().startswith("{")]
    for row in rows:
        state = row.get("Health") or row.get("State") or "unknown"
        services[row.get("Service", "?")] = state
    return services


def check_infra_ports(env: dict[str, str]) -> None:
    running = compose_services()
    p = ports(env)
    checks = [
        ("postgres", "postgres"),
        ("mailpit_ui", "mailpit"),
        ("mailpit_smtp", "mailpit"),
    ]
    for key, service in checks:
        if running.get(service) in ("healthy", "running", "starting"):
            continue
        if port_in_use(p[key]):
            raise DevError(
                f"Port {p[key]} ({key}) is already used by another program.\n"
                f"  Fix: stop that program, or set {PORT_ENV_NAMES[key]}=<free port> "
                "in .env and retry."
                + (
                    "\n  (A local PostgreSQL service is a common cause on Windows.)"
                    if key == "postgres"
                    else ""
                )
            )


# ------------------------------------------------------- managed processes


def _pid_file(name: str) -> Path:
    return RUN_DIR / f"{name}.pid"


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if IS_WINDOWS:
        code, out = capture(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"])
        return code == 0 and f'"{pid}"' in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def managed_pid(name: str) -> int | None:
    f = _pid_file(name)
    if not f.exists():
        return None
    try:
        pid = int(f.read_text().strip())
    except ValueError:
        f.unlink(missing_ok=True)
        return None
    if _pid_alive(pid):
        return pid
    f.unlink(missing_ok=True)
    return None


def spawn(name: str, cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> int:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"{name}.log"
    log = open(log_path, "ab")  # noqa: SIM115 - handed to the child process
    kwargs: dict = {
        "cwd": cwd,
        "env": {**os.environ, **(env or {})},
        "stdout": log,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kwargs)  # noqa: S603
    _pid_file(name).write_text(str(proc.pid))
    return proc.pid


def kill_tree(pid: int) -> None:
    if IS_WINDOWS:
        capture(["taskkill", "/PID", str(pid), "/T", "/F"])
        return
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    for _ in range(50):
        if not _pid_alive(pid):
            return
        time.sleep(0.1)
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)


def stop_managed(name: str) -> bool:
    pid = managed_pid(name)
    if pid is None:
        return False
    kill_tree(pid)
    _pid_file(name).unlink(missing_ok=True)
    return True


def wait_port_free(port: int, timeout: float = 15.0) -> None:
    """After stopping a server, wait until its port can be bound again."""
    deadline = time.monotonic() + timeout
    while port_in_use(port) and time.monotonic() < deadline:
        time.sleep(0.25)


def http_get(url: str, timeout: float = 2.0) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 - localhost only
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, TimeoutError):
        return 0, ""


def wait_for(
    url: str,
    name: str,
    timeout: float,
    accept: Sequence[int] = (200,),
    request_timeout: float = 2.0,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, _ = http_get(url, timeout=request_timeout)
        if status in accept:
            return
        time.sleep(0.5)
    raise DevError(
        f"{name} did not become ready at {url} within {int(timeout)}s. See data/logs/{name}.log"
    )


# ------------------------------------------------------------ operations


def start_infra(env: dict[str, str]) -> None:
    info("Starting Docker services (PostgreSQL, Mailpit)")
    check_infra_ports(env)
    compose("up", "-d", "--wait", "postgres", "mailpit")
    ok("PostgreSQL and Mailpit are healthy")


E2E_DATABASE = "kafium_e2e_test"


def db_cli(*args: str, env: dict[str, str] | None = None) -> None:
    run([api_python(), "-m", "app.cli.db", *args], cwd=API_DIR, env=env)


def seed_cli(*args: str, env: dict[str, str] | None = None) -> None:
    run([api_python(), "-m", "app.cli.seed", *args], cwd=API_DIR, env=env)


def start_api(env: dict[str, str], extra_env: dict[str, str] | None = None) -> None:
    port = ports(env)["api"]
    if managed_pid("api"):
        ok(f"API already running on :{port}")
        return
    if port_in_use(port):
        raise DevError(
            f"Port {port} (API) is already in use by another program.\n"
            "  Fix: stop it, or set API_PORT=<free port> in .env "
            "(and API_INTERNAL_URL in frontend/.env.local)."
        )
    spawn(
        "api",
        [
            api_python(),
            "-m",
            "uvicorn",
            "app.main:app",
            "--reload",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=API_DIR,
        env=extra_env,
    )
    wait_for(f"http://127.0.0.1:{port}/health", "api", timeout=60)
    ok(f"API running on http://localhost:{port}")


def start_web(env: dict[str, str]) -> None:
    port = ports(env)["web"]
    if managed_pid("web"):
        ok(f"Web already running on :{port}")
        return
    if port_in_use(port):
        raise DevError(
            f"Port {port} (web) is already in use by another program.\n"
            "  Fix: stop it, or set WEB_PORT=<free port> in .env."
        )
    spawn("web", [pnpm(), "--filter", "@kafium/web", "dev"], cwd=ROOT, env={"PORT": str(port)})
    # The first request compiles the page, and the home page itself waits on
    # the API: allow slow single responses, not just a long overall wait.
    wait_for(f"http://127.0.0.1:{port}/", "web", timeout=180, request_timeout=30)
    ok(f"Web running on http://localhost:{port}")


def cmd_setup(args: argparse.Namespace) -> None:
    check_prerequisites()
    info("Preparing configuration")
    env = ensure_env_files()
    start_infra(env)

    info("Installing API dependencies (Python virtual environment)")
    if not venv_python().exists():
        run([sys.executable, "-m", "venv", str(API_DIR / ".venv")])
    run([str(venv_python()), "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    run([str(venv_python()), "-m", "pip", "install", "--quiet", "-e", ".[dev]"], cwd=API_DIR)

    info("Installing web dependencies (pnpm)")
    run([pnpm(), "install"])
    if not args.skip_browsers:
        info("Installing the Playwright browser used by end-to-end tests")
        run(
            [pnpm(), "--filter", "@kafium/e2e", "exec", "playwright", "install", "chromium"],
            check=False,
        )

    info("Preparing databases (roles, kafium_dev, kafium_test)")
    db_cli("bootstrap")
    db_cli("migrate")
    db_cli("migrate", "--database", "kafium_test")

    info("Seeding development data")
    seed_cli()

    if args.no_start:
        ok("Setup complete. Start Kafium with scripts/start-local.ps1")
        return
    cmd_start(args)


def cmd_start(_: argparse.Namespace) -> None:
    env = load_env()
    start_infra(env)
    info("Applying pending migrations")
    db_cli("migrate")
    info("Starting API and web (logs in data/logs/)")
    start_api(env)
    start_web(env)
    cmd_status(_)


def cmd_stop(args: argparse.Namespace) -> None:
    info("Stopping Kafium")
    for name in ("web", "api"):
        ok(f"{name} stopped" if stop_managed(name) else f"{name} was not running")
    if not args.keep_docker:
        compose("stop", check=False)
        ok("Docker services stopped (data volume kept)")


def cmd_status(_: argparse.Namespace) -> None:
    env = load_env()
    p = ports(env)
    services = compose_services()
    _, ready_body = http_get(f"http://127.0.0.1:{p['api']}/ready")
    api_health, _ = http_get(f"http://127.0.0.1:{p['api']}/health")
    ready_status, _ = http_get(f"http://127.0.0.1:{p['api']}/ready")
    web_status, _ = http_get(f"http://127.0.0.1:{p['web']}/", timeout=10)

    def line(name: str, good: bool, detail: str, url: str) -> None:
        mark = _paint("32", "UP  ") if good else _paint("31", "DOWN")
        print(f"  {mark}  {name:<22} {detail:<28} {url}")

    print()
    print(_paint("1", "Kafium · Beyond the Cup — local status"))
    print()
    pg = services.get("postgres", "not running")
    line("PostgreSQL", pg == "healthy", pg, f"localhost:{p['postgres']}")
    mp = services.get("mailpit", "not running")
    line("Mailpit", mp == "healthy", mp, f"http://localhost:{p['mailpit_ui']}")
    line(
        "API",
        api_health == 200,
        "healthy" if api_health == 200 else "not responding",
        f"http://localhost:{p['api']}/docs",
    )
    migrations = "unknown"
    try:
        checks = json.loads(ready_body).get("checks", {})
        m = checks.get("migrations", {})
        migrations = f"{m.get('applied', '?')} applied, {len(m.get('pending', []))} pending"
    except (ValueError, AttributeError):
        pass
    line(
        "Database + migrations",
        ready_status == 200,
        migrations if api_health == 200 else "unknown",
        f"http://localhost:{p['api']}/ready",
    )
    line(
        "Web",
        web_status == 200,
        "healthy" if web_status == 200 else "not responding",
        f"http://localhost:{p['web']}",
    )
    print()
    print("  Demo cafeterias:")
    print(f"    Casa Café    http://localhost:{p['web']}/t/casacafe/menu")
    print(f"    Café Origen  http://localhost:{p['web']}/t/cafeorigen/menu")
    print(f"    Control      http://localhost:{p['web']}/control")
    print(f"  Logs: {LOG_DIR}")
    print()


def cmd_seed(_: argparse.Namespace) -> None:
    load_env()
    info("Seeding development data (idempotent)")
    seed_cli()


def cmd_reset(args: argparse.Namespace) -> None:
    env = load_env()
    database = env.get("LOCAL_DATABASE_NAME", "kafium_dev")
    host = env.get("LOCAL_DATABASE_HOST", "localhost")
    if env.get("APP_ENV", "development") not in ("development", "test"):
        raise DevError("Refusing: APP_ENV is not development/test.")
    if env.get("DATABASE_MODE", "local") != "local" or host not in (
        "localhost",
        "127.0.0.1",
        "::1",
    ):
        raise DevError("Refusing: reset only works on the local Docker database.")
    if not database.endswith(("_dev", "_test")):
        raise DevError(f"Refusing: database {database!r} does not end with _dev or _test.")

    print()
    warn(f"This DELETES every row in the local database '{database}' and recreates it.")
    warn("Uploaded files in data/storage and Mailpit messages are not touched.")
    if args.confirm != database:
        answer = input(f"  Type the database name ({database}) to confirm: ").strip()
        if answer != database:
            raise DevError("Not confirmed. Nothing was changed.")
    start_infra(env)
    was_running = stop_managed("api")
    db_cli("reset", "--database", database, "--confirm", database)
    seed_cli()
    ok(f"{database} recreated and seeded")
    if was_running:
        start_api(env)


def cmd_test(args: argparse.Namespace) -> None:
    env = load_env()
    results: list[tuple[str, bool]] = []

    def step(
        name: str, cmd: Sequence[str], cwd: Path = ROOT, extra_env: dict[str, str] | None = None
    ) -> None:
        info(name)
        code = run(cmd, cwd=cwd, env=extra_env, check=False)
        results.append((name, code == 0))

    start_infra(env)
    py = api_python()
    step("API lint (ruff)", [py, "-m", "ruff", "check", "."], cwd=API_DIR)
    step(
        "Scripts lint (ruff)",
        [
            py,
            "-m",
            "ruff",
            "check",
            "--config",
            str(API_DIR / "pyproject.toml"),
            str(ROOT / "scripts"),
        ],
    )
    step("API format check (ruff)", [py, "-m", "ruff", "format", "--check", "."], cwd=API_DIR)
    step(
        "API tests: unit + integration (pytest, kafium_test DB)", [py, "-m", "pytest"], cwd=API_DIR
    )
    step("Web lint (eslint + colour tokens)", [pnpm(), "--filter", "@kafium/web", "lint"])
    step("Web typecheck (tsc)", [pnpm(), "-r", "typecheck"])
    step("Web unit tests (vitest)", [pnpm(), "--filter", "@kafium/web", "test"])

    if args.no_e2e:
        warn("End-to-end tests skipped (--no-e2e)")
    else:
        # Playwright runs against a fresh, freshly seeded kafium_e2e_test database,
        # so it neither depends on nor adds to the owner's kafium_dev data. The
        # API is restarted on that database for the run and switched back after.
        e2e_env = {"LOCAL_DATABASE_NAME": E2E_DATABASE}
        info(f"Preparing a fresh {E2E_DATABASE} database for end-to-end tests")
        db_cli("reset", "--database", E2E_DATABASE, "--confirm", E2E_DATABASE, env=e2e_env)
        seed_cli(env=e2e_env)
        dev_api_was_running = stop_managed("api")
        web_started = False
        try:
            wait_port_free(ports(env)["api"])
            start_api(env, extra_env=e2e_env)
            if not managed_pid("web"):
                start_web(env)
                web_started = True
            step(
                f"End-to-end tests (Playwright, {E2E_DATABASE} DB)",
                [pnpm(), "--filter", "@kafium/e2e", "test"],
                extra_env={"WEB_URL": f"http://localhost:{ports(env)['web']}"},
            )
        finally:
            stop_managed("api")
            if web_started:
                stop_managed("web")
            if dev_api_was_running:
                wait_port_free(ports(env)["api"])
                start_api(env)

    print()
    print(_paint("1", "Test summary"))
    for name, passed in results:
        print(f"  {_paint('32', 'PASS') if passed else _paint('31', 'FAIL')}  {name}")
    if not all(p for _, p in results):
        raise DevError("Some checks failed (see output above).")
    ok("All checks passed")


# ------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kafium_dev", description="Kafium local development tool")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("setup", help="install everything and start Kafium (idempotent)")
    p.add_argument("--no-start", action="store_true", help="do not start API and web at the end")
    p.add_argument(
        "--skip-browsers", action="store_true", help="skip the Playwright browser download"
    )
    p.set_defaults(func=cmd_setup)
    sub.add_parser("start", help="start Docker services, API and web").set_defaults(func=cmd_start)
    p = sub.add_parser("stop", help="stop API, web and Docker services (data is kept)")
    p.add_argument(
        "--keep-docker", action="store_true", help="leave PostgreSQL and Mailpit running"
    )
    p.set_defaults(func=cmd_stop)
    sub.add_parser("status", help="show URLs and service health").set_defaults(func=cmd_status)
    sub.add_parser("seed", help="load development seed data (idempotent)").set_defaults(
        func=cmd_seed
    )
    p = sub.add_parser("reset", help="drop and recreate the local dev database (asks first)")
    p.add_argument("--confirm", help="database name, to skip the interactive prompt")
    p.set_defaults(func=cmd_reset)
    p = sub.add_parser("test", help="run lint, unit, integration and e2e tests")
    p.add_argument("--no-e2e", action="store_true", help="skip Playwright end-to-end tests")
    p.set_defaults(func=cmd_test)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except DevError as exc:
        print(_paint("31", "\nerror: ") + str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
