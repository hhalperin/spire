"""Read Spire's GitHub configuration using the maintainer's existing gh session."""
import json
import subprocess

REPO = "repos/hhalperin/spire"
CHECKS = {"test (3.9)", "test (3.12)", "client", "pre-commit", "browser"}


def get(path):
    try:
        result = subprocess.run(
            ["gh", "api", "--hostname", "github.com", "--method", "GET", REPO + path],
            capture_output=True, timeout=20, check=True,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def audit(read=get):
    security = (read("") or {}).get("security_and_analysis") or {}
    for name in ("secret_scanning", "secret_scanning_push_protection"):
        value = (security.get(name) or {}).get("status")
        yield name, None if value is None else value == "enabled"
    yield "private vulnerability reporting", (read("/private-vulnerability-reporting") or {}).get(
        "enabled")
    classic = read("/branches/main/protection")
    rules = read("/rules/branches/main?per_page=100")
    protected = classic or {}
    requires_pr = protected.get("required_pull_request_reviews") is not None
    status = protected.get("required_status_checks") or {}
    contexts = set(status.get("contexts") or [])
    contexts.update(item["context"] for item in status.get("checks") or [])
    for rule in rules or []:
        if rule["type"] == "pull_request":
            requires_pr = True
        if rule["type"] == "required_status_checks":
            contexts.update(item["context"] for item in
                            rule["parameters"]["required_status_checks"])
    missing = None if classic is None or rules is None else False
    yield "main requires pull requests", requires_pr or missing
    for check in sorted(CHECKS):
        yield f"main requires {check}", (check in contexts) or missing


def main():
    passed = True
    for name, value in audit():
        print({True: "PASS", False: "FAIL", None: "UNVERIFIED"}[value], name)
        passed &= value is True
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
