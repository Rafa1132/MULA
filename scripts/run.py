"""Start the local Mula stack and stop only the processes this launcher owns."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import webbrowser

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / ".runtime" / "logs"


def responds(url, statuses=(200,), headers=None):
    try:
        with urlopen(Request(url, headers=headers or {}), timeout=2) as response:
            return response.status in statuses
    except HTTPError as error:
        return error.code in statuses
    except (URLError, TimeoutError, OSError):
        return False


def server_ready():
    if not responds("http://127.0.0.1:8000/health"):
        return False
    # A server loaded before the folder migration can answer health checks but
    # still hold imports and certificate paths from the removed virtualenv.
    # GET checks route presence without authenticating or synthesizing speech.
    if not responds("http://127.0.0.1:8000/api/speech", statuses=(405,)):
        raise RuntimeError(
            "An older or incompatible server is running on port 8000. "
            "Stop its Terminal process, then run ./run.sh again to load server/src."
        )
    if not responds("http://127.0.0.1:8000/api/memory", statuses=(401,)):
        raise RuntimeError(
            "The server on port 8000 does not have account memory support. "
            "Stop its Terminal process, then run ./run.sh again to load the updated server."
        )
    if not responds("http://127.0.0.1:8000/api/team", statuses=(401,)) or not responds("http://127.0.0.1:8000/api/forecasting/latest", statuses=(401,)):
        raise RuntimeError(
            "The server on port 8000 does not have agent settings and forecasting support. "
            "Stop its Terminal process, then run ./run.sh again to load the updated server."
        )
    return responds("http://127.0.0.1:8000/api/auth/me", statuses=(401,))


def database_answers(url):
    """Whether the application database accepts a connection (checked with the backend's driver)."""
    import psycopg
    try:
        with psycopg.connect(url, connect_timeout=3) as connection:
            connection.execute("SELECT 1")
    except psycopg.Error:
        return False
    return True


def ensure_database(url, timeout=60):
    """Reuse a running PostgreSQL; otherwise start the compose service when Docker exists.

    A compose container keeps running after Ctrl+C (`docker compose down` stops it); a native
    PostgreSQL is never started or stopped by this launcher.
    """
    if not url:
        raise RuntimeError("MULA_DATABASE_URL is missing from server/.env.hermes. See server/README.md, 'Database'.")
    if database_answers(url):
        print("Database is already running.", flush=True)
        return
    if shutil.which("docker") is None:
        raise RuntimeError(
            "The application database does not answer at MULA_DATABASE_URL. Start PostgreSQL "
            "(Homebrew: brew services start postgresql@17; then createdb mula once) or install Docker "
            "so ./run.sh can start the compose service. See server/README.md, 'Database'."
        )
    print("Starting Database…", flush=True)
    subprocess.run(["docker", "compose", "up", "-d", "postgres"], cwd=ROOT, check=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if database_answers(url):
            print("Database is ready.", flush=True)
            return
        time.sleep(1)
    raise RuntimeError("The compose PostgreSQL did not become ready. See `docker compose logs postgres`.")


def migrate_database():
    """The migration step, before the server: the server only checks the schema and refuses to
    start when it is behind. Uses MULA_MIGRATION_URL (or MULA_DATABASE_URL) from the env file."""
    print("Migrating Database…", flush=True)
    result = subprocess.run([str(ROOT / "server/.venv/bin/python"), str(ROOT / "server/scripts/migrate.py")],
                            cwd=ROOT / "server")
    if result.returncode != 0:
        raise RuntimeError("The migration step failed; see the message above.")


def stop_children(children):
    for name, process in reversed(children):
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
    deadline = time.monotonic() + 8
    for name, process in reversed(children):
        remaining = max(0, deadline - time.monotonic())
        try:
            process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def launch(name, command, cwd, ready, stack, children, timeout=90):
    if ready():
        print(f"{name} is already running.", flush=True)
        return
    log_path = LOGS / f"{name.lower()}.log"
    log = stack.enter_context(log_path.open("w", encoding="utf-8"))
    process = subprocess.Popen(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                               start_new_session=True)
    children.append((name, process))
    print(f"Starting {name}…", flush=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{name} stopped during startup. See {log_path}")
        if ready():
            print(f"{name} is ready.", flush=True)
            return
        time.sleep(0.5)
    raise RuntimeError(f"{name} did not become ready. See {log_path}")


def main():
    parser = argparse.ArgumentParser(description="Run Mula with one command.")
    parser.add_argument("--no-open", action="store_true", help="Do not open a browser")
    parser.add_argument("--no-hermes", action="store_true",
                        help="Do not start Hermes or Ollama. For MULA_CHAT_RUNTIME=claude-code: the Board, "
                             "Forecasting and Customer Service need Hermes and will be unavailable.")
    args = parser.parse_args()
    env_file = ROOT / "server/.env.hermes"
    required = [env_file, ROOT / "server/.venv/bin/python", ROOT / "node_modules/next/dist/bin/next"]
    executables = ["node"]
    if not args.no_hermes:
        # Hermes and the local model it uses are only needed when something still runs on them.
        required.append(ROOT / ".runtime/hermes-source/.hermes/bin/hermes")
        executables.append("ollama")
    for path in required:
        if not path.exists():
            raise RuntimeError(f"Setup is missing: {path}. Follow server/README.md first.")
    for executable in executables:
        if shutil.which(executable) is None:
            raise RuntimeError(f"{executable} is not available in this Terminal's PATH.")
    # This launcher is for local development, so sign-up accepts any non-empty username and
    # password (MULA_RELAXED_AUTH, see server/src/common/config.py). Export
    # MULA_RELAXED_AUTH=false first to test the real rules; Docker and other launches keep them.
    os.environ.setdefault("MULA_RELAXED_AUTH", "true")
    settings = dict(dotenv_values(env_file))
    settings.update(os.environ)
    hermes = (settings.get("HERMES_BASE_URL") or "http://127.0.0.1:8642").rstrip("/")
    key = settings.get("HERMES_API_KEY")
    if not key and not args.no_hermes:
        raise RuntimeError("Hermes API key is missing. Follow server/README.md.")
    headers = {"Authorization": f"Bearer {key}"}
    LOGS.mkdir(parents=True, exist_ok=True)
    children = []
    try:
        with ExitStack() as stack:
            if not args.no_hermes:
                launch("Ollama", ["ollama", "serve"], ROOT,
                       lambda: responds("http://127.0.0.1:11434/api/tags"), stack, children)
            ensure_database(settings.get("MULA_DATABASE_URL", ""))
            migrate_database()
            # The server starts before Hermes: Hermes connects to the server's agent tools
            # (/mcp) once at startup and stops trying after three failed attempts, which would
            # leave every agent without its tools (remember, forecasts, ask_agent) until Hermes
            # restarts. The server itself only contacts Hermes when a chat turn starts.
            launch("Server", [str(ROOT / "server/.venv/bin/python"), "-m", "uvicorn", "src.main:app",
                   "--host", "127.0.0.1", "--port", "8000", "--env-file", str(env_file)],
                   ROOT / "server", server_ready, stack, children)
            if args.no_hermes:
                print("Hermes and Ollama are not started (--no-hermes): the Board, Forecasting and Customer Service are unavailable.", flush=True)
            else:
                launch("Hermes", ["bash", str(ROOT / "server/scripts/start_hermes.sh")], ROOT,
                       lambda: responds(f"{hermes}/v1/capabilities", headers=headers), stack, children)
            launch("Client", ["node", str(ROOT / "node_modules/next/dist/bin/next"),
                   "dev", "--hostname", "127.0.0.1", "--port", "3000"], ROOT,
                   lambda: responds("http://127.0.0.1:3000/") and
                   responds("http://127.0.0.1:3000/api/auth/me", statuses=(401,)), stack, children)
            print("\nMula is ready: http://127.0.0.1:3000\nPress Ctrl+C to stop services started by this command.", flush=True)
            if not args.no_open:
                webbrowser.open("http://127.0.0.1:3000")
            while True:
                for name, process in children:
                    if process.poll() is not None:
                        raise RuntimeError(f"{name} stopped. See {LOGS / (name.lower() + '.log')}")
                time.sleep(1)
    finally:
        stop_children(children)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        main()
    except KeyboardInterrupt:
        print("\nMula stopped.")
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
