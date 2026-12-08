"""stage2 runs its Python setup steps in one process (scripts/docker_stage2_setup.py). As separate
processes, a step that failed printed its warning and the boot went on with the next step: one
process must keep that, or a failed dependency refresh would also skip default plugins and skills."""
from __future__ import annotations

import runpy
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _setup(monkeypatch, calls: list[str]):
    setup = runpy.run_path(str(REPO / "scripts" / "docker_stage2_setup.py"))
    main = setup["main"]
    names = {"migrate_config": "migrate", "refresh_dependencies": "refresh",
             "ensure_default_plugins": "ensure", "sync_skills": "skills"}
    for fn, label in names.items():
        monkeypatch.setitem(main.__globals__, fn, lambda *a, _label=label: calls.append(_label))
    monkeypatch.setitem(main.__globals__, "config_backend", lambda home: "file")
    return setup


def test_a_failing_step_warns_and_the_later_steps_still_run(tmp_path, monkeypatch, capsys):
    calls: list[str] = []
    setup = _setup(monkeypatch, calls)

    def broken(install):
        calls.append("refresh")
        raise OSError("offline")
    monkeypatch.setitem(setup["main"].__globals__, "refresh_dependencies", broken)

    setup["main"](tmp_path / "home", tmp_path / "install")

    assert calls == ["migrate", "refresh", "ensure", "skills"]
    assert "[stage2] Warning: dependency refresh failed; continuing" in capsys.readouterr().out


def test_a_step_script_exiting_non_zero_is_a_failed_step_not_the_end_of_setup(tmp_path, monkeypatch, capsys):
    calls: list[str] = []
    setup = _setup(monkeypatch, calls)
    install = tmp_path / "install"
    (install / "skills").mkdir(parents=True)
    (install / "tools").mkdir()
    (install / "tools" / "skills_sync.py").write_text("raise SystemExit(3)\n")
    monkeypatch.setitem(setup["main"].__globals__, "sync_skills", setup["sync_skills"])
    monkeypatch.setitem(setup["main"].__globals__, "ensure_default_plugins",
                        lambda backend: calls.append("ensure"))

    setup["main"](tmp_path / "home", install)

    assert calls == ["migrate", "refresh", "ensure"]
    assert "[stage2] Warning: skills_sync.py failed; continuing" in capsys.readouterr().out
