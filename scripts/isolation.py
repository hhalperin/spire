"""Trusted Linux broker. Container inputs are bytes, never command arguments."""
import argparse
import hashlib
import json
import os
import re
import secrets
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "tools/isolation/chromium.json"
PROFILE_SHA = "882065d4790d0d082532c86570d40e14ac42e133e811d46209591ac725670b4f"
LIMIT = 512 * 1024


class IsolationError(RuntimeError):
    """Refuse the run without propagating worker output."""


def image(role):
    if role not in ("worker", "checker"):
        raise IsolationError("Unknown role")
    result = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", f"spire-{role}:m25"],
        timeout=10, stderr=subprocess.DEVNULL,
    ).decode().strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", result):
        raise IsolationError("Expected a local immutable image ID")
    return result


def options(role, seconds):
    if role not in ("worker", "checker") or type(seconds) is not int or not 1 <= seconds <= 35:
        raise IsolationError("Invalid runtime policy")
    worker = role == "worker"
    memory = (128 if worker else 768) * 1024 * 1024
    scratch = 16 if worker else 96
    flags = [
        "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--cgroupns=private", "--cpus=1",
        f"--memory={memory}", f"--memory-swap={memory}", "--pids-limit=128",
        "--ulimit=nofile=512:512", "--ulimit=core=0:0", "--log-driver=none",
        f"--tmpfs=/tmp:rw,noexec,nosuid,nodev,size={scratch}m,mode=1777",
        "--shm-size=32m", "--env=HOME=/tmp", f"--env=MEM_LIMIT={memory}",
        f"--env=WALL_LIMIT={seconds}", "--user=10001:10001" if worker else "--user=10002:10002",
    ]
    if not worker:
        if hashlib.sha256(PROFILE.read_bytes()).hexdigest() != PROFILE_SHA:
            raise IsolationError("Unexpected browser seccomp profile")
        flags.append(f"--security-opt=seccomp={PROFILE}")
    return flags


def exchange(command, payload, seconds):
    """Bound output before buffering it. Never echo the process's stderr."""
    with tempfile.TemporaryFile() as source, selectors.DefaultSelector() as ready:
        source.write(payload)
        source.seek(0)
        deadline = time.monotonic() + seconds + 4
        with subprocess.Popen(command, stdin=source, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, start_new_session=True) as proc:
            try:
                ready.register(proc.stdout, selectors.EVENT_READ)
                if os.environ.get("SPIRE_MCP_LEASE") == "1":
                    ready.register(sys.stdin, selectors.EVENT_READ)
                output = bytearray()
                while True:
                    left = deadline - time.monotonic()
                    events = ready.select(max(0, left))
                    if any(key.fileobj is sys.stdin for key, _ in events):
                        raise IsolationError("Request cancelled")
                    if not events:
                        raise subprocess.TimeoutExpired("container", seconds)
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    output.extend(chunk)
                    if len(output) > LIMIT:
                        raise IsolationError("Output limit exceeded")
                status = proc.wait(timeout=max(0, deadline - time.monotonic()))
                if status in (124, 137):
                    raise subprocess.TimeoutExpired("container", seconds)
                if status:
                    raise IsolationError("Container execution failed")
                return bytes(output)
            finally:
                if proc.poll() is None:
                    proc.kill()


def execute(role, payload, seconds, *, expected=None):
    flags = options(role, seconds)
    if len(payload) > (LIMIT if role == "worker" else 7 * LIMIT):
        raise IsolationError("Input limit exceeded")
    digest = image(role)
    if expected is not None and digest != expected:
        raise IsolationError("Image changed during evaluation")
    name = "spire-" + secrets.token_hex(16)
    with tempfile.TemporaryDirectory() as config:
        # An empty Docker configuration prevents ambient proxy injection.
        cli = ["docker", "--config", config]
        try:
            subprocess.run([*cli, "create", "-i", "--name", name, *flags, digest],
                           timeout=15, check=True, capture_output=True)
            return exchange([*cli, "start", "-ai", name], payload, seconds)
        finally:
            subprocess.run([*cli, "rm", "-f", name], timeout=15, check=True, capture_output=True)


def check(request, digest):
    return json.loads(execute("checker", json.dumps(request).encode(), 35, expected=digest))


def build(repo, source):
    """The only worker output accepted by the broker is a new UTF-8 index.html."""
    if not repo.is_dir() or repo.is_symlink() or any(repo.iterdir()):
        raise IsolationError("Use an empty host-owned directory")
    data = execute("worker", source, 10)
    if not data.decode("utf-8").strip():
        raise IsolationError("Missing HTML")
    with (repo / "index.html").open("xb") as artifact:
        artifact.write(data)


def cancel(signum, frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, cancel)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, required=True)
    args = parser.parse_args()
    try:
        build(args.path, sys.stdin.buffer.read(LIMIT + 1))
    except (IsolationError, OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Worker failed. Verify the lab and container cleanup before retrying.")
