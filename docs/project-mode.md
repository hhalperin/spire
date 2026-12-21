# Play a project from an empty folder

In this experimental campaign the player is a coding agent. Give it an empty
workspace and its usual file tools. Spire supplies the objective, legal moves,
verification and a persistent budget. The agent supplies the implementation.
The first deliverable is a standalone UTF-8 CSV editor in `index.html`.

For separate worker and browser containers, follow the
[isolated Linux campaign](runtime-isolation.md). Set the runtime on the
trusted server. The local mode below executes the checker directly.

## Launch a local lab

This is a trusted local lab. Use a disposable, isolated environment, a
non-root user and synthetic data. Do not expose credentials, SSH agents,
host sockets or personal files to the lab. Use a trusted checkout and runtime.
Keep the ledger and workspace parent private to the host. Grant the worker
access to the contents of its workspace only. Set OS limits on time, CPU,
memory and disk. The attempt budget does not cap resource usage.
The evaluator runs generated JavaScript. Browser routing and a ledger outside
the project are useful checks, but a worker with unrestricted shell access as
the evaluator's user can modify the evaluator or ledger. Disable network access at the
environment boundary during evaluation. Never run submissions from unknown
contributors on a personal or privileged host. The verifier requests the
Chromium sandbox and has no fallback if startup fails. Use a browser build
that supports sandboxing. After 35 seconds the host charges a failed attempt, requests checker
group termination and escalates after a two-second grace period. Discard the
lab after a timeout. Detached browser processes can outlive a process group.

On Linux or macOS with POSIX no-follow opens, from the Spire checkout with Rust, Python 3.9+, Node 22 and npm available,
prepare the server and browser once.

```sh
cargo build --locked --release --manifest-path server/Cargo.toml
npm ci --ignore-scripts --prefix tools/project
tools/project/node_modules/.bin/playwright install chromium
```

Run these commands in the host shell to generate an MCP server configuration.
Copy the printed entry into a stdio client that accepts `mcpServers`. Give the
coding agent the printed workspace path as its working directory. Keep the
Spire checkout and reference solution out of the worker's workspace.

```sh
lab="$(mktemp -d)"
mkdir "$lab/work"
python3 - "$lab" <<'PY'
import json, pathlib, sys
root = pathlib.Path.cwd()
lab = pathlib.Path(sys.argv[1]).resolve()
env = dict(SPIRE_PLUGIN_ROOT=str(root), SPIRE_PROJECT_DIR=str(lab / 'work'),
           SPIRE_PROJECT_STATE=str(lab / 'run.sqlite'))
print(json.dumps({"mcpServers": {"spire": {
    "command": str(root / "server/target/release/spire-mcp"), "env": env
}}}, indent=2))
PY
```

The server must inherit access to Python, Node and the installed browser.
An absolute `SPIRE_CHROMIUM` can select a local binary. Omit
`SPIRE_PROJECT_STATE` for ordinary deck mode. Project mode uses its own ledger
and leaves the deck alone. Restart with the same paths to resume.

Changing the verifier, project engine or campaign requires a fresh ledger.
Use a separate private lab directory for each run. The host must own the ledger directory and prevent group or
other writes. New ledgers are created with mode 0600. Start fresh for older
ledgers or changes to the evaluator dependency lockfile. Do not commit databases,
logs, local MCP configuration or real input data. The sample editor retains
the table in browser storage until replaced or cleared. Its CSV export preserves
formula-like cells, which spreadsheet programs may evaluate.

## Give the agent this prompt

> Play Spire in your empty workspace. Call spire_project_observe to learn the
> goal and contract. Implement the app yourself with your file tools. After
> each edit observe again. Choose a legal card and call spire_project_play
> with its card ID, a fresh request id, and the current turn and revision.
> Read the receipt and resulting state. Repair failures and keep playing
> until won, exhausted or blocked. Report the artifact, the checks you passed
> and any blockers. Leave the evaluator and ledger alone.

## Interpret a turn

- `spire_project_observe({})` is free. The legal cards follow import, edit,
  persistence and export in either order, then the integration boss.
- Example first play against an empty directory (intentionally fails and
  costs one attempt) is `{"card":"import","id":"try-1","turn":0,"revision":"empty"}`.
  Normally write the app first and use the new revision from observe.
- `ok` means the engine handled the request. Check `receipt.passed` for
  evidence and `state.status` for completion. An identical retry with the same
  id returns the recorded receipt and current state without a second charge.
  On `stale`, observe again. On `evaluator_unavailable`, check the host setup.
- Each evaluated card consumes one of 24 attempts across all revisions.
  Successful checks count only for the corresponding file bytes. Any new
  bytes require replaying the checks. Restoring identical bytes restores
  their evidence. A changed workspace path or ruleset requires a new ledger.
- The boss uses a fresh browser to import data, edit, reload, reject a broken
  upload without losing edits and export. Python parses the download separately.
  A win covers this journey on the tested revision. It does not establish
  general CSV compliance or production readiness.

## Reproduce the verification tests

With pytest installed, run the following after building the server.

```sh
SPIRE_BROWSER_TESTS=1 python3 -m pytest tests/test_project.py tests/test_mcp_server.py -q
```

The browser test installs a deliberately faulty variant of the
[reference editor](../examples/csv-editor/index.html) in a temporary folder,
checks that export fails, then verifies the working version through MCP.
This tests the evaluator. To evaluate a model's ability to build the app,
start it in a separate empty folder with the prompt above. No model, Relay
routing or deployment is invoked by these tests.
