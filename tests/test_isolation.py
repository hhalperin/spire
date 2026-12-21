"""Offline policy tests plus live, disposable Linux container regressions."""
import os
import subprocess
import sys
import time
from pathlib import Path

import isolation
import project
import pytest

live = pytest.mark.skipif(os.environ.get("SPIRE_LIVE_ISOLATION") != "1",
                          reason="requires a disposable Linux Docker VM")


def test_policy_and_no_fallback(tmp_path, monkeypatch):
    flags = isolation.options("worker", 10)
    assert {"--network=none", "--read-only", "--cap-drop=ALL", "--cpus=1",
            "--security-opt=no-new-privileges", "--pids-limit=128"} <= set(flags)
    assert not any("mount" in flag or "volume" in flag for flag in flags)
    monkeypatch.setenv("SPIRE_PROJECT_STATE", str(tmp_path / "ledger"))
    monkeypatch.setenv("SPIRE_PROJECT_RUNTIME", "isolated")
    monkeypatch.setattr(isolation, "image", lambda _: "fixture")
    monkeypatch.setattr(isolation, "PROFILE", tmp_path / "profile")
    isolation.PROFILE.write_text("changed")
    repo = tmp_path / "project"
    repo.mkdir()
    assert project.dispatch(repo, {"action": "observe"})["error"]["code"] == "isolation_unavailable"
    monkeypatch.setenv("SPIRE_PROJECT_RUNTIME", "typo")
    assert project.dispatch(repo, {"action": "observe"})["error"]["code"] == "bad_runtime"


def test_output_limit():
    with pytest.raises(isolation.IsolationError, match="Output limit"):
        isolation.exchange([sys.executable, "-c", "print('x'*600000)"], b"", 1)


def worker(code, seconds=10):
    return isolation.execute("worker", code.encode(), seconds)


@live
def test_live_boundary(tmp_path, monkeypatch):
    private = tmp_path / "ledger.sqlite"
    private.write_text("private")
    monkeypatch.setenv("SPIRE_TEST_PRIVATE", "canary")
    assert worker(f"""
import os, socket, pathlib
p = pathlib.Path
assert os.getuid() == 10001
assert 'SPIRE_TEST_PRIVATE' not in os.environ
assert 'SPIRE_PROJECT_STATE' not in os.environ
for path in [{str(private)!r}, {str(project.CHECKER)!r}, {str(project.ROOT / '.git')!r},
             '/var/run/docker.sock', '/opt/check/verify.mjs']:
    assert not p(path).exists()
    try:
        p(path).write_text('changed')
    except OSError:
        pass
    else:
        raise AssertionError(path)
assert os.listdir('/sys/class/net') == ['lo']
assert socket.socket().connect_ex(('192.0.2.1', 80)) != 0
cg = p('/sys/fs/cgroup')
assert int((cg/'memory.max').read_text()) == 128*1024**2
assert int((cg/'pids.max').read_text()) == 128
quota, period = map(int, (cg/'cpu.max').read_text().split())
assert quota == period
assert os.statvfs('/').f_flag & os.ST_RDONLY
try:
    with open('/tmp/large', 'wb') as f:
        for _ in range(20):
            f.write(bytes(1024*1024))
except OSError as e:
    assert e.errno == 28
else:
    raise AssertionError('scratch limit not enforced')
print('ok')
""") == b"ok\n"
    assert private.read_text() == "private"


@live
def test_live_fresh_runs_and_artifact(tmp_path):
    assert worker("open('/tmp/state','w').write('one'); print('one')") == b"one\n"
    assert worker("import os; assert not os.path.exists('/tmp/state'); print('two')") == b"two\n"
    isolation.build(tmp_path, b"print('<h1>From scratch</h1>')")
    assert (tmp_path / "index.html").read_bytes() == b"<h1>From scratch</h1>\n"
    with pytest.raises(isolation.IsolationError):
        isolation.build(tmp_path, b"print('replace')")


def containers():
    return set(subprocess.check_output(
        ["docker", "ps", "-aq", "--filter", "name=^/spire-"], text=True).split())


DETACHED = """
import subprocess,sys,time
subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'], start_new_session=True)
time.sleep(60)
"""


@live
def test_live_timeout():
    before = containers()
    with pytest.raises(subprocess.TimeoutExpired):
        worker(DETACHED, 2)
    assert containers() == before


@live
def test_live_cancellation(tmp_path):
    before = containers()
    with subprocess.Popen([sys.executable, "-I", isolation.__file__, "--path", tmp_path],
                          stdin=subprocess.PIPE) as proc:
        proc.stdin.write(DETACHED.encode())
        proc.stdin.close()
        try:
            for _ in range(60):
                if containers() - before:
                    break
                time.sleep(0.1)
            else:
                pytest.fail("No running lab")
            container, = containers() - before
            for _ in range(40):
                rows = subprocess.check_output(
                    ["docker", "top", container, "-eo", "pid,comm"], text=True
                ).splitlines()[1:]
                processes = [row.split()[0] for row in rows]
                if len(processes) >= 3:  # timeout, worker and detached child
                    break
                time.sleep(0.1)
            assert len(processes) >= 3
            proc.terminate()
            assert proc.wait(timeout=18) == 143
        finally:
            if proc.poll() is None:
                proc.kill()
    assert containers() == before
    assert not list(tmp_path.iterdir())
    assert all(not Path(f"/proc/{pid}").exists() for pid in processes)


@live
def test_live_memory_and_output_limits(tmp_path):
    before = containers()
    # Bounded allocation above the worker's cgroup limit. No host allocation.
    with pytest.raises((isolation.IsolationError, subprocess.TimeoutExpired)):
        isolation.build(tmp_path, b"block = bytearray(160 * 1024 * 1024); print('unexpected')")
    with pytest.raises(isolation.IsolationError, match="Output limit"):
        isolation.build(tmp_path, b"print('x' * 600000)")
    assert not list(tmp_path.iterdir())
    assert containers() == before


def test_local_and_isolated_ledgers_are_distinct(tmp_path, monkeypatch):
    repo = tmp_path / "work"
    repo.mkdir()
    monkeypatch.setenv("SPIRE_PROJECT_STATE", str(tmp_path / "ledger"))
    monkeypatch.setenv("SPIRE_PROJECT_RUNTIME", "local")
    observe = {"action": "observe"}
    assert project.dispatch(repo, observe)["ok"]
    monkeypatch.setenv("SPIRE_PROJECT_RUNTIME", "isolated")
    monkeypatch.setattr(isolation, "image", lambda _: "fixture")
    monkeypatch.setattr(isolation, "options", lambda *_: [])
    assert project.dispatch(repo, observe)["error"]["code"] == "wrong_run"
