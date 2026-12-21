# M2.5 maintainer checklist

Use this checklist before enabling autonomous work. Passing CI establishes
behavior for the reference campaign. It does not certify arbitrary submissions.

## Contributor checks

- Run `python3 -m pytest tests/` and `ruff check scripts/ tests/ tools/`.
  Install pytest, PyYAML and Ruff in a development environment. No model
  credentials are required. Manifest checks replace the optional hosted CLI job.
- Follow the [browser lab guide](project-mode.md) for the real MCP test.
  CI runs it on a separate ephemeral macOS runner with synthetic data.
  Confirm the corrupted export fails and the repaired editor wins. A skip
  must fail the browser job. Hosted runners still have network access.
- Review changes to workflows, dependencies, engine code, evidence and
  acceptance checks. Keep the existing owner in CODEOWNERS. Review weekly
  Dependabot pull requests for Actions, Cargo and Playwright. Keep direct
  actions pinned to reviewed commit IDs and inspect changes to lockfiles.
- Follow the [security policy](../SECURITY.md) for confidential reports.

## Repository administrator

Run `python3 -I tools/check_repository.py` from a trusted checkout using an
existing authenticated GitHub CLI with appropriate read access. It issues
GET requests only to hhalperin/spire and prints control names and outcomes.
Missing permissions, partial API responses and missing controls must be
investigated before proceeding. The check exits nonzero for any unknown or
failed result. It cannot assess bypass actors or the origin of a status check.

1. In Settings, enable private vulnerability reporting, secret scanning,
   push protection, Dependabot alerts and security updates. Confirm the
   private reporting link works without filing a test report.
2. Once the checks have run, protect main with a ruleset requiring pull
   requests and GitHub Actions checks named `test (3.9)`, `test (3.12)`,
   `client`, `pre-commit` and `browser`. Review bypass permissions, block
   force pushes and deletions, and require the branch to be current.
   Check for obsolete required contexts before retiring `plugin-validate`.
3. Keep Actions defaults read-only, deny write tokens and secrets to forks,
   review first-time contributors and keep untrusted jobs off self-hosted
   runners. Check alert settings, token defaults and bypasses manually.
4. Record audit results and the reviewed commit in the release checklist.
   Never publish admin API responses, private alerts or credentials.

## Runtime qualification

Run the [isolated Linux tests](runtime-isolation.md) on a fresh VM. The
`isolation` job must exercise the real worker and checker. Investigate any
failure or skipped live test. Do not transfer these results to a different
host policy or treat the trusted macOS lab as proof of Linux isolation.

## Before M3

Prove separation of worker and evaluator identities with a disposable lab.
Demonstrate that the worker cannot modify rules or receipts, reach the
network, access host credentials or exceed CPU, memory, disk and wall-time
limits. Verify teardown includes detached descendants on cancellation and
timeout. Require independent evidence for each before running untrusted
workers. Keep paid inference, deployment and cross-run transfers disabled.

Before distributing release binaries, compare clean builds, review an SBOM
and verify signed artifact provenance. Release credentials must stay outside
pull request jobs.
