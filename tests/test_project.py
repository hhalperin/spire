"""Exercise the project rules without requiring a browser for the unit suite."""
import json

import project
import pytest


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    repo = tmp_path / "app"
    repo.mkdir()
    monkeypatch.setenv("SPIRE_PROJECT_STATE", str(tmp_path / "run.sqlite"))
    return repo


def observe(repo):
    return project.dispatch(repo, {"action": "observe"})["state"]


def action(repo, card, key):
    state = observe(repo)
    return dict(action="play", card=card, id=key, turn=state["turn"], revision=state["revision"])


def passed(card, html):
    return True, "fixture"


def test_empty_app_and_forged_result_do_not_advance(workspace):
    move = action(workspace, "import", "a")
    for invalid in (dict(move, passed=True), dict(move, force=True), dict(move, turn=False),
                    dict(move, action="clear"), dict(move, id=""), dict(move, action="observe")):
        assert project.dispatch(workspace, invalid)["error"]["code"] == "bad_action"
    assert project.dispatch(workspace, dict(move, card="boss"))["error"]["code"] == "illegal_card"
    result = project.dispatch(workspace, move)
    assert not result["receipt"]["passed"]
    assert result["state"]["receipts"] == {}
    assert result["state"]["turn"] == 1


def test_replay_and_stale_writers(workspace):
    move = action(workspace, "import", "a")
    first = project.dispatch(workspace, move, passed)
    assert first["receipt"]["passed"]
    again = project.dispatch(workspace, move, lambda *_: pytest.fail("ran twice"))
    assert again["receipt"] == first["receipt"]
    assert again["state"]["turn"] == 1
    assert project.dispatch(workspace, dict(move, id="b"))["error"]["code"] == "stale"
    conflict = action(workspace, "edit", "a")
    assert project.dispatch(workspace, conflict)["error"]["code"] == "id_conflict"


def test_revision_and_dependency_gates(workspace):
    app = workspace / "index.html"
    app.write_text("v1")
    queued = action(workspace, "import", "old")
    app.write_text("v2")
    assert project.dispatch(workspace, queued)["error"]["code"] == "stale"
    for card in ("import", "edit", "persist", "export", "boss"):
        state = observe(workspace)
        if card == "persist":
            assert {c["id"] for c in state["legal"]} == {"persist", "export"}
        assert state["status"] == "playing"
        move = action(workspace, card, card)
        assert project.dispatch(workspace, move, passed)["ok"]
    assert observe(workspace)["status"] == "won"
    app.write_text("v3")
    assert observe(workspace)["receipts"] == {}
    assert observe(workspace)["status"] == "playing"
    assert project.dispatch(workspace, move)["state"]["status"] == "playing"


def test_edit_during_verification(workspace):
    def race(card, html):
        (workspace / "index.html").write_text("new")
        return True, "old"

    result = project.dispatch(workspace, action(workspace, "import", "move"), race)
    assert result["state"]["turn"] == 1
    assert not result["state"]["receipts"]
    assert result["receipt"]["revision"] != result["state"]["revision"]


def test_budget_persists_across_edits(workspace):
    for i in range(observe(workspace)["remaining"]):
        (workspace / "index.html").write_text(str(i))
        move = action(workspace, "import", str(i))
        project.dispatch(workspace, move, lambda *_: (False, "failed"))
    state = observe(workspace)
    assert state["status"] == "exhausted"
    assert not state["legal"]


def test_save_tampering_and_ledger_scope(workspace, monkeypatch):
    fake = workspace / ".spire"
    fake.mkdir()
    (fake / "deck.json").write_text(json.dumps({"game": {"won": True}}))
    assert not observe(workspace)["receipts"]
    other = workspace.parent / "other"
    other.mkdir()
    req = {"action": "observe"}
    assert project.dispatch(other, req)["error"]["code"] == "wrong_run"
    monkeypatch.setenv("SPIRE_PROJECT_STATE", str(workspace / "ledger.db"))
    assert project.dispatch(workspace, req)["error"]["code"] == "bad_state"
    assert not (workspace / "ledger.db").exists()


def test_program_cannot_redirect_artifact(workspace):
    (workspace / "index.html").symlink_to(workspace.parent / "other")
    reply = project.dispatch(workspace, {"action": "observe"})
    assert reply["error"]["code"] == "invalid_artifact"


def test_reject_shared_and_special_artifacts(workspace):
    import os

    app = workspace / "index.html"
    outside = workspace.parent / "external"
    outside.write_text("private")
    os.link(outside, app)
    request = {"action": "observe"}
    assert project.dispatch(workspace, request)["error"]["code"] == "invalid_artifact"
    app.unlink()
    os.mkfifo(app)
    assert project.dispatch(workspace, request)["error"]["code"] == "invalid_artifact"
    app.unlink()
    app.write_bytes(b"\xff")
    assert project.dispatch(workspace, request)["error"]["code"] == "invalid_artifact"


def test_invalid_edit_cannot_refund_attempt(workspace):
    app = workspace / "index.html"
    app.write_text("before")

    def invalidate(card, html):
        app.write_bytes(b"\xff")
        return True, "checked original"

    move = action(workspace, "import", "once")
    reply = project.dispatch(workspace, move, invalidate)
    assert reply["error"]["code"] == "invalid_artifact"
    assert reply["receipt"]["turn"] == 1
    app.write_text("after")
    retry = project.dispatch(workspace, move)
    assert retry["replayed"]
    assert retry["state"]["turn"] == 1
    assert not retry["state"]["receipts"]


def test_ledger_and_workspace_must_not_be_links(workspace, monkeypatch):
    alias = workspace.parent / "alias"
    alias.symlink_to(workspace)
    req = {"action": "observe"}
    assert project.dispatch(alias, req)["error"]["code"] == "bad_state"
    ledger = workspace.parent / "ledger"
    ledger.symlink_to(workspace.parent / "target")
    monkeypatch.setenv("SPIRE_PROJECT_STATE", str(ledger))
    assert project.dispatch(workspace, req)["error"]["code"] == "bad_state"
    assert not ledger.exists()


def test_checker_environment_is_filtered(monkeypatch):
    import subprocess

    monkeypatch.setenv("SPIRE_TEST_SECRET", "private")
    monkeypatch.setenv("NODE_OPTIONS", "dummy")

    def inspect(*args, **kwargs):
        assert "SPIRE_TEST_SECRET" not in kwargs["env"]
        assert "NODE_OPTIONS" not in kwargs["env"]
        raise OSError("offline")

    monkeypatch.setattr(subprocess, "Popen", inspect)
    with pytest.raises(project.Refused) as failure:
        project.verify("import", "test")
    assert failure.value.code == "evaluator_unavailable"


def test_private_ledger_only(workspace):
    ledger = workspace.parent / "run.sqlite"
    observe(workspace)
    assert ledger.stat().st_mode & 0o777 == 0o600
    ledger.chmod(0o644)
    assert project.dispatch(workspace, {"action": "observe"})["error"]["code"] == "bad_state"


def test_no_shared_ledger_parent(workspace, monkeypatch):
    shared = workspace.parent / "shared"
    shared.mkdir()
    shared.chmod(0o775)
    monkeypatch.setenv("SPIRE_PROJECT_STATE", str(shared / "run.sqlite"))
    assert project.dispatch(workspace, {"action": "observe"})["error"]["code"] == "bad_state"
    assert not list(shared.iterdir())


def test_timeout_charged_once(workspace, monkeypatch):
    import subprocess

    def timeout(request):
        raise subprocess.TimeoutExpired("node", 35)

    monkeypatch.setattr(project, "run_checker", timeout)
    (workspace / "index.html").write_text("demo")
    move = action(workspace, "import", "slow")
    result = project.dispatch(workspace, move)
    assert result["receipt"]["passed"] is False
    assert "timed out" in result["receipt"]["detail"]
    assert project.dispatch(workspace, move)["replayed"]
    assert observe(workspace)["turn"] == 1


@pytest.mark.parametrize("interrupt", [False, True])
def test_checker_group_cleanup(monkeypatch, interrupt):
    import signal
    import subprocess
    import sys

    popen = subprocess.Popen
    signals = []
    kill = project.os.killpg

    def launch(argv, **kwargs):
        assert kwargs["start_new_session"]
        return popen([sys.executable, "-c", "import time; time.sleep(60)"], **kwargs)

    def record(pid, sig):
        signals.append(sig)
        kill(pid, sig)

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(project.os, "killpg", record)
    if interrupt:
        def cancel(*args, **kwargs):
            raise KeyboardInterrupt

        monkeypatch.setattr(popen, "communicate", cancel)
    with pytest.raises(KeyboardInterrupt if interrupt else subprocess.TimeoutExpired):
        project.run_checker({}, timeout=0.15)
    assert signals == [signal.SIGTERM, signal.SIGKILL]
