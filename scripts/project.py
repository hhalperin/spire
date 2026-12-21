"""Opt-in project play. Run with --path DIR and a JSON request, or use MCP.

The host supplies SPIRE_PROJECT_STATE (an absolute SQLite filename outside the
workspace). Only the evaluator can supply a verdict. Never read deck.json here.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import secrets
import signal
import sqlite3
import stat
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "tools" / "project" / "verify.mjs"
CAMPAIGN = ROOT / "content" / "csv-project.json"
LOCK = CHECKER.with_name("package-lock.json")
MAX_BYTES = 512 * 1024


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def snapshot(repo):
    """Only index.html is delivered. The verifier never loads workspace dependencies."""
    # Fail closed where we cannot open the workspace and artifact without
    # following links. The host owns the workspace's parent directory.
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        raise Refused("unsupported_host", "Project checks require POSIX no-follow opens.")
    try:
        directory = os.open(repo, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            try:
                fd = os.open("index.html", flags, dir_fd=directory)
            except FileNotFoundError:
                return "empty", ""
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise Refused("invalid_artifact", "Use a single-link regular file.")
                with os.fdopen(fd, "rb", closefd=False) as stream:
                    data = stream.read(MAX_BYTES + 1)
            finally:
                os.close(fd)
        finally:
            os.close(directory)
        if len(data) > MAX_BYTES:
            raise Refused("invalid_artifact", "Keep index.html within 512 KiB.")
        return hashlib.sha256(data).hexdigest(), data.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise Refused("invalid_artifact", "Use a readable regular UTF-8 index.html.") from exc


def run_checker(request, timeout=35):
    """Give Playwright time to close its browser, then stop the checker group."""
    env = {key: os.environ[key] for key in (
        "PATH", "HOME", "SPIRE_CHROMIUM", "PLAYWRIGHT_BROWSERS_PATH",
        "XDG_CACHE_HOME", "TMPDIR",
    ) if key in os.environ}
    with subprocess.Popen(
        ["node", str(CHECKER)], cwd=ROOT, env=env, start_new_session=True,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            output, _ = proc.communicate(json.dumps(request).encode(), timeout=timeout)
        except BaseException:
            # The new session does not receive terminal interrupts from the
            # parent. Clean up before Popen.__exit__ waits, then propagate.
            if proc.returncode is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    time.sleep(2)
                except ProcessLookupError:
                    pass
                finally:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            raise
        if proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode, "node")
        return json.loads(output)


def verify(card, html, checker=None):
    """Drive the pinned browser harness, then independently parse exported bytes."""
    if not html.strip():
        return False, "Create index.html in the project directory first."
    token = secrets.token_hex(6)
    rows = [["Name", "Notes", "Extra"], [token, 'He said "yes", twice', ""],
            ["Zoë", "two\nlines", "42"]]
    edited = f'New "{token}", value\nnext line'
    source = io.StringIO(newline="")
    csv.writer(source).writerows(rows)
    request = dict(card=card, html=html, csv=source.getvalue(), rows=rows, edited=edited)
    try:
        report = (checker or run_checker)(request)
    except subprocess.TimeoutExpired:
        return False, "Verification timed out. Discard the lab before retrying."
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise Refused("evaluator_unavailable", "Check Node, Playwright and Chromium.") from exc
    if report.get("passed") is not True:
        return False, report["check"]
    if card in ("export", "boss"):
        rows[1][1] = edited
        try:
            parsed = list(csv.reader(io.StringIO(report["output"], newline=""), strict=True))
        except csv.Error:
            parsed = None
        if parsed != rows:
            return False, "Downloaded CSV failed the independent round-trip check."
    return True, report["check"]


def observe(db, campaign, revision):
    receipts = db.execute(
        "SELECT card, id FROM attempts WHERE revision=? AND passed=1 ORDER BY seq",
        (revision,),
    )
    earned = dict(receipts)
    used = db.execute("SELECT count(*) FROM attempts").fetchone()[0]
    left = campaign["attempts"] - used
    hand = [card for card in campaign["cards"] if card["id"] not in earned
            and all(parent in earned for parent in card["requires"])]
    status = "won" if "boss" in earned else "exhausted" if not left else "playing"
    return dict(goal=campaign["goal"], contract=campaign["contract"], status=status,
                revision=revision, turn=used, remaining=left, receipts=earned,
                legal=hand if status == "playing" else [])


def play(db, repo, campaign, args, evaluator):
    revision, html = snapshot(repo)
    state = observe(db, campaign, revision)
    if args == {"action": "observe"}:
        return {"ok": True, "state": state}
    required = {"action", "card", "id", "revision", "turn"}
    if (set(args) != required or args["action"] != "play" or type(args["turn"]) is not int
            or not all(isinstance(args[k], str) for k in ("id", "card", "revision"))
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", args["id"])):
        raise Refused("bad_action", "Use observe, or play with card, id, revision and turn.")
    previous = db.execute("SELECT request, receipt FROM attempts WHERE id=?", (args["id"],))
    prior = previous.fetchone()
    if prior:
        if json.loads(prior[0]) != args:
            raise Refused("id_conflict", "Reuse an ID only for an identical retry.")
        return dict(ok=True, replayed=True, receipt=json.loads(prior[1]), state=state)
    if args["turn"] != state["turn"] or args["revision"] != revision:
        raise Refused("stale", "Observe again after an edit or another action.")
    if args["card"] not in {card["id"] for card in state["legal"]}:
        raise Refused("illegal_card", "Choose an available card from the current observation.")

    passed, detail = evaluator(args["card"], html)
    receipt = dict(id=args["id"], card=args["card"], revision=revision,
                   passed=passed is True, detail=detail, turn=state["turn"] + 1)
    db.execute("INSERT INTO attempts(id, card, revision, passed, request, receipt) "
               "VALUES (?, ?, ?, ?, ?, ?)", (args["id"], args["card"], revision,
                                              receipt["passed"], json.dumps(args),
                                              json.dumps(receipt)))
    # The same edit can race a slow browser check. Charge the attempt, but
    # never use its result to certify different bytes.
    try:
        current, _ = snapshot(repo)
    except Refused as exc:
        # Commit the receipt even when the next observation is impossible.
        return {"ok": False, "receipt": receipt,
                "error": {"code": exc.code, "message": str(exc)}}
    return dict(ok=True, receipt=receipt, state=observe(db, campaign, current))


def dispatch(repo, args, evaluator=verify):
    try:
        repo = Path(repo)
        if repo.is_symlink():
            raise Refused("bad_state", "Use a host-owned workspace directory.")
        repo = repo.resolve(strict=True)
        ledger = Path(os.environ.get("SPIRE_PROJECT_STATE", ""))
        if (not repo.is_dir() or ROOT.is_relative_to(repo) or not ledger.is_absolute()
                or ledger.is_symlink() or ledger.resolve().is_relative_to(repo)
                or (ledger.exists() and (not ledger.is_file() or ledger.stat().st_nlink != 1))):
            raise Refused("bad_state", "Keep evaluator and private ledger outside the project.")
        if not isinstance(args, dict):
            raise Refused("bad_action", "Expected one action object.")
        campaign = json.loads(CAMPAIGN.read_bytes())
        rules = (CAMPAIGN, CHECKER, LOCK, Path(__file__))
        identity = json.dumps([str(repo), *[hashlib.sha256(p.read_bytes()).hexdigest()
                                           for p in rules]])
        runtime = os.environ.get("SPIRE_PROJECT_RUNTIME", "local")
        if runtime == "isolated":
            # Python -I omits scripts/ from sys.path. Only use our trusted sibling.
            sys.path.insert(0, str(ROOT / "scripts"))
            try:
                import isolation
            finally:
                sys.path.pop(0)
            try:
                digest = isolation.image("checker")
                isolation.options("checker", 35)
            except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
                raise Refused("isolation_unavailable", "Check the isolated lab.") from exc
            identity = json.dumps([identity, runtime, digest, isolation.PROFILE_SHA,
                                   hashlib.sha256(Path(isolation.__file__).read_bytes()).hexdigest()])

            def evaluator(card, html):
                return verify(card, html, lambda request: isolation.check(request, digest))

        elif runtime != "local":
            raise Refused("bad_runtime", "Unknown project runtime.")
        parent = ledger.parent.stat()
        if parent.st_uid != os.getuid() or parent.st_mode & 0o022:
            raise Refused("bad_state", "Use a host-owned directory without shared writes.")
        try:
            fd = os.open(ledger, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            info = ledger.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.getuid() or info.st_mode & 0o077):
                raise Refused("bad_state", "Use a private ledger with mode 0600.") from None
        else:
            os.close(fd)
        db = sqlite3.connect(ledger, timeout=5)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS binding(identity TEXT PRIMARY KEY)")
                db.execute("CREATE TABLE IF NOT EXISTS attempts(seq INTEGER PRIMARY KEY, "
                           "id TEXT UNIQUE, card TEXT, revision TEXT, passed INTEGER, "
                           "request TEXT, receipt TEXT)")
                binding = db.execute("SELECT identity FROM binding").fetchone()
                if not binding:
                    db.execute("INSERT INTO binding VALUES (?)", (identity,))
                elif binding[0] != identity:
                    raise Refused("wrong_run", "Project or rules changed. Use a new ledger.")
                return play(db, repo, campaign, args, evaluator)
        finally:
            db.close()
    except Refused as exc:
        return {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
    except (OSError, ValueError, sqlite3.Error, RuntimeError):
        return {"ok": False, "error": {"code": "project_error",
                                        "message": "Check the host paths and ledger."}}


if __name__ == "__main__":
    if os.environ.get("SPIRE_PROJECT_RUNTIME") == "isolated":
        sys.path.insert(0, str(ROOT / "scripts"))
        from isolation import cancel
        sys.path.pop(0)
        signal.signal(signal.SIGTERM, cancel)
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True)
    parser.add_argument("request")
    options = parser.parse_args()
    try:
        request = json.loads(options.request)
    except ValueError:
        request = None
    json.dump(dispatch(options.path, request), sys.stdout)
