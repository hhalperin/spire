# Security Policy

## Supported versions

spire is pre-1.0. Security fixes land on the latest `0.x` release.

| Version | Supported |
|---|---|
| 0.3.x | ✅ |
| 0.2.x | ✅ |
| 0.1.x | ✅ |
| < 0.1 | ❌ |

## Reporting a vulnerability

**Please do not open a public issue for security problems.**

Use GitHub's [private report form](https://github.com/hhalperin/spire/security/advisories/new).
If unavailable, request a private contact route from the maintainer without
disclosing vulnerability details. Remove credentials, personal data, real
project files and full logs. Include the following information.

- what the issue is and where (file / component),
- steps to reproduce or a proof of concept,
- the impact you foresee.

We aim to acknowledge a report within **7 days** and to agree on a fix timeline
after triage. Please give us reasonable time to release a fix before any public
disclosure.

## Threat model notes

spire is a Claude Code plugin. The following boundaries matter for security.

- **It writes config into your repository.** `/spire` creates `CLAUDE.md`,
  `.spire/deck.json`, and `.claude/skills/*` in the *target* project. It appends
  to an existing `CLAUDE.md` rather than overwriting, and refuses to re-deal over
  an existing `deck.json`. Reports about unintended writes, overwrites, or path
  traversal are in scope.
- **Its runtime scripts are pure standard library.** `scripts/scan.py` and
  `scripts/deck.py` take no network input and add no third-party dependencies,
  which keeps the runtime supply chain minimal. Reports about unsafe file
  handling or code execution in these scripts are in scope.

- **Project mode executes generated JavaScript.** The Node and Playwright
  verifier is opt-in. Use synthetic inputs in an isolated disposable lab with
  a trusted worker. Keep the evaluator, its parent paths and the SQLite ledger
  outside worker control. A same-user shell can rewrite evidence. Permission
  checks and browser routing alone cannot isolate an untrusted submission.
  Report forged progress, secret exposure, unintended external access and
  incomplete cleanup privately. See [project mode](docs/project-mode.md)
  and the [isolated Linux runtime](docs/runtime-isolation.md). The Docker
  daemon, trusted checkout, ledger and API credentials must stay inaccessible
  to workers. Containers share a kernel. Discard the entire VM between trust
  domains and whenever teardown cannot be confirmed.

Out of scope: vulnerabilities in Claude Code itself, or in optional soft
dependencies such as `claude-agent-sdk` when used only for the reward loop.
