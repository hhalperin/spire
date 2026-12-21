# Isolated CSV campaign

Use a fresh, disposable x86-64 Linux VM with Docker Engine, a local daemon,
cgroup v2 with CPU, memory, swap and PID controls, Python 3.9+, curl and Rust.
Keep credentials, sensitive data, other tenants and host services off this VM.
The trusted host runs the broker and Spire engine. Never give a worker a Docker
socket, an unrestricted host shell or permission to edit the Spire checkout.
Docker access is privileged. Review the checkout and build inputs first.

## Prepare the lab

Build on the disposable VM with network access. The build downloads base
images and browser dependencies. It verifies the Playwright Chromium seccomp
profile against the digest in the broker. The profile comes from
[Playwright](https://github.com/microsoft/playwright/blob/26a9e470a7b3c7822084b09fb7f13902c5f37b51/utils/docker/seccomp_profile.json)
and allows Chromium to create namespaces for its own sandbox. The build
keeps clone3 denied with ENOSYS and permits the chroot syscall so Chromium
can restrict its own root inside the nested namespace. No capabilities are
added to the container. Workers use
Docker's default seccomp policy. Do not disable the browser sandbox or
weaken host policy to work around startup failures.

```sh
sh tools/isolation/build.sh
cargo build --locked --release --manifest-path server/Cargo.toml
lab="$(mktemp -d)"
mkdir "$lab/work"
export SPIRE_PROJECT_RUNTIME=isolated
export SPIRE_PROJECT_STATE="$lab/run.sqlite"
export SPIRE_PROJECT_DIR="$lab/work"
export SPIRE_PLUGIN_ROOT="$PWD"
```

## Exercise the boundary

From the same host shell, send a UTF-8 Python program of at most 512 KiB
to the worker. This example generates a tiny page to test transport. It
should fail the CSV import card.

```sh
python3 -I scripts/isolation.py --path "$lab/work" <<'PY'
print('<!doctype html><title>Hello</title><h1>Hello, Spire</h1>')
PY
python3 -I scripts/project.py --path "$lab/work" '{"action":"observe"}'
```

Launch `server/target/release/spire-mcp` with the four variables above for
the [project protocol](project-mode.md). Use a fresh empty directory for each
worker invocation. The trusted host can select a candidate for verification.
The broker writes only a new UTF-8 index.html after successful worker exit.
Do not open submissions in a personal browser. No model is launched.

The isolated mode requires both the local checker image and the verified
profile. Missing prerequisites stop play. Omitting SPIRE_PROJECT_RUNTIME
selects the original trusted local lab. Never mix those modes in one ledger.
The host binds evidence to the checker image ID and broker implementation.
Only the host opens the ledger. The worker receives its program, and the
checker receives candidate bytes and generated fixtures. Neither receives
host filesystem mounts or model credentials.

## Enforced limits per invocation

| Resource | Worker | Browser checker |
|---|---|---|
| Linux UID | 10001 | 10002 |
| CPU quota | 1 core | 1 core |
| Memory, including scratch | 128 MiB | 768 MiB |
| Swap | 0 | 0 |
| Tasks | 128 | 128 |
| Private /tmp | 16 MiB | 96 MiB |
| Shared memory | 32 MiB | 32 MiB |
| Execution deadline | 10 seconds | 35 seconds |
| Maximum stdout | 512 KiB | 512 KiB |

Containers have a read-only root, private PID and network namespaces,
loopback only, no added privileges and no Linux capabilities. The guard
checks kernel limits before processing input. The in-container supervisor
allows one second for shutdown. The host independently bounds the attached
process, removes the container on exit or cancellation and fails on cleanup
errors. Timings exclude image lookup, container setup and removal.

## Run the live suite

Install pytest in a host virtual environment. From the checkout after building
the images and server, run the tests in a new shell with no project variables.

```sh
SPIRE_LIVE_ISOLATION=1 python3 -m pytest tests/test_isolation.py -v
SPIRE_PROJECT_RUNTIME=isolated SPIRE_BROWSER_TESTS=1 python3 -m pytest \
  tests/test_mcp_server.py::test_project_browser_campaign \
  tests/test_mcp_server.py::test_isolated_mcp_cleanup -v
```

The second command passes the reference source through a deterministic worker.
It also checks a corrupted export, revocation on edits, cancellation over MCP
and server termination. The server holds a pipe open for each isolated call.
Closing that pipe signals the host broker to discard the running check and
remove its container. It tests runtime
behavior, not a model's ability to write the application.

## Residual risk

These containers share the VM kernel. Use a single disposable VM per trust
domain and destroy it on infrastructure failure, hard host termination or
uncertain cleanup. A broker killed with SIGKILL cannot run its cleanup hook.
Base image tags and package repositories can change between builds. The lab
does not provide release provenance, multi-tenant isolation, a global budget
across concurrent invocations or protection against a compromised host.
