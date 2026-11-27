"""Loads and checks backends.json, the single file that holds every CLI's exact invocation."""

from dataclasses import dataclass
import json
from pathlib import Path

CONFIG_PATH = Path(__file__).with_name("backends.json")
TASK_VIA = ("stdin", "argv")
PARSERS = ("claude-stream-json", "claude-chat-stream", "plain-text")


class ConfigError(ValueError):
    """backends.json is malformed. Raised at load time so a bad file never reaches a run."""


@dataclass(frozen=True)
class Backend:
    name: str
    label: str
    binary: str
    parser: str
    task_via: str
    # None means "no verified invocation": the backend can be listed but never started.
    read_only_args: tuple[str, ...] | None
    write_args: tuple[str, ...] | None
    add_dir_flag: str | None
    env_allow: tuple[str, ...]
    timeout_seconds: float
    max_output_bytes: int
    status_args: tuple[str, ...] | None
    login_command: str
    install_hint: str
    # Used by Mula itself (project chat), so it is not offered in the task form or Inventory.
    internal: bool = False

    @property
    def runnable(self) -> bool:
        return bool(self.binary) and self.read_only_args is not None


def string_list(value, label: str, allow_none: bool = False) -> tuple[str, ...] | None:
    if value is None and allow_none:
        return None
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{label} must be a list of strings.")
    return tuple(value)


def parse_backend(name: str, raw: dict) -> Backend:
    if not isinstance(raw, dict):
        raise ConfigError(f"Backend {name} must be an object.")
    if raw.get("task_via") not in TASK_VIA:
        raise ConfigError(f"Backend {name}: task_via must be one of {TASK_VIA}.")
    if raw.get("parser") not in PARSERS:
        raise ConfigError(f"Backend {name}: parser must be one of {PARSERS}.")
    timeout = raw.get("timeout_seconds")
    limit = raw.get("max_output_bytes")
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise ConfigError(f"Backend {name}: timeout_seconds must be a positive number.")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
        raise ConfigError(f"Backend {name}: max_output_bytes must be a positive integer.")
    return Backend(
        name=name,
        label=str(raw.get("label") or name),
        binary=str(raw.get("binary") or ""),
        parser=raw["parser"],
        task_via=raw["task_via"],
        read_only_args=string_list(raw.get("read_only_args"), f"{name}.read_only_args", allow_none=True),
        write_args=string_list(raw.get("write_args"), f"{name}.write_args", allow_none=True),
        add_dir_flag=raw.get("add_dir_flag"),
        env_allow=string_list(raw.get("env_allow", []), f"{name}.env_allow"),
        timeout_seconds=float(timeout),
        max_output_bytes=limit,
        status_args=string_list(raw.get("status_args"), f"{name}.status_args", allow_none=True),
        login_command=str(raw.get("login_command") or ""),
        install_hint=str(raw.get("install_hint") or ""),
        internal=raw.get("internal") is True,
    )


def load_backends(path: Path = CONFIG_PATH) -> dict[str, Backend]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ConfigError(f"Cannot read {path.name}: {error}") from error
    if not isinstance(document, dict):
        raise ConfigError("backends.json must be an object.")
    backends = {}
    for name, raw in document.items():
        # Keys starting with an underscore are comments.
        if name.startswith("_"):
            continue
        backends[name] = parse_backend(name, raw)
    return backends
