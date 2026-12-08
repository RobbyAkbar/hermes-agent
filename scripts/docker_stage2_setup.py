#!/usr/bin/env python3
"""stage2's Python steps in one process: config schema migration, dependency refresh, default
plugins, bundled skills.

Each step used to start its own interpreter, and each paid for importing the same modules again
(~0.3 s of a new container's boot). A step that fails prints the warning stage2 printed for it and
the next step still runs, as before.

Usage: docker_stage2_setup.py HERMES_HOME INSTALL_DIR
"""
from __future__ import annotations

import runpy
import sys
import traceback
from pathlib import Path
from typing import Callable


def config_backend(home: Path) -> str:
    """The agent's own backend selection (same dotenv parser and precedence as at boot), or "" when
    it cannot be decided."""
    try:
        from hermes_cli.env_loader import selected_config_backend_name
        return selected_config_backend_name(home)
    except Exception:
        return ""


def _run_script(path: Path) -> None:
    """Run *path* as ``__main__``, as ``python path`` did; a non-zero exit raises RuntimeError, so
    one step's exit never ends the steps after it."""
    argv = sys.argv
    sys.argv = [str(path)]
    try:
        runpy.run_path(str(path), run_name="__main__")
    except SystemExit as exc:
        if exc.code not in (None, 0):
            raise RuntimeError(f"{path.name} exited {exc.code}") from None
    finally:
        sys.argv = argv


def migrate_config(home: Path, install: Path, backend: str) -> None:
    # Remote config mode has no local config to migrate: the agent migrates the fetched document in
    # memory and never writes it back, so a leftover config.yaml must not be migrated. If the backend
    # cannot be decided nothing is migrated: the agent still decides at boot.
    if backend == "remote":
        print("[stage2] HERMES_CONFIG_BACKEND=remote: skipping docker_config_migrate.py")
    elif not backend:
        print("[stage2] Warning: could not determine the config backend; skipping docker_config_migrate.py")
    elif (home / "config.yaml").is_file():
        _run_script(install / "scripts" / "docker_config_migrate.py")


def refresh_dependencies(install: Path) -> None:
    from hermes_cli.runtime_state import collect_generations
    from pm.environments import install_state_dir
    from pm.recovery import refresh_dependencies as refresh
    from pm.runtime import collect_runtime_generations
    print("[stage2] dependency environment:", refresh(install))
    removed = collect_generations(install) + collect_runtime_generations(install_state_dir(install) / "pm-runtime")
    print("[stage2] collected", len(removed), "unused dependency generations")


def ensure_default_plugins(backend: str) -> None:
    if backend == "remote":
        print("[stage2] HERMES_CONFIG_BACKEND=remote: skipping default plugins preflight")
        return
    from hermes_cli.default_plugins_ensure import main
    if main(["ensure", "--json", "--timeout", "300"]):
        raise RuntimeError("default plugins ensure exited non-zero")


def sync_skills(install: Path) -> None:
    if (install / "skills").is_dir():
        _run_script(install / "tools" / "skills_sync.py")


def _step(warning: str, run: Callable[[], None]) -> None:
    try:
        run()
    except Exception:
        traceback.print_exc()
        print(f"[stage2] Warning: {warning}; continuing")


def main(home: Path, install: Path) -> None:
    sys.stdout.reconfigure(line_buffering=True)  # interleave with the hook's own lines in the boot log
    backend = config_backend(home)
    _step("docker_config_migrate.py failed", lambda: migrate_config(home, install, backend))
    _step("dependency refresh failed", lambda: refresh_dependencies(install))
    _step("default plugins not settled", lambda: ensure_default_plugins(backend))
    _step("skills_sync.py failed", lambda: sync_skills(install))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
