## What & why

<!-- What does this change, and why? Link any related issue (e.g. Closes #12). -->

## Type of change

- [ ] Bug fix
- [ ] New class or card pack (data)
- [ ] Engine change (scripts / skills)
- [ ] Docs

## Checklist

- [ ] `python3 -m pytest tests/` passes
- [ ] `ruff check scripts/ tests/` is clean
- [ ] `claude plugin validate .` passes (if the Claude Code CLI is available)
- [ ] New class? Registered in `scripts/scan.py` and `scripts/deck.py`, with tests updated
- [ ] Updated `CHANGELOG.md` / docs for any user-facing change

## Security review

- [ ] No credentials, real user data, private logs or local ledgers in the diff
- [ ] Documented any new permissions, external calls or changes to trusted code
- [ ] Added negative tests for changes to verification or permissions, if applicable

Report vulnerabilities privately via SECURITY.md. Do not post sensitive details here.
