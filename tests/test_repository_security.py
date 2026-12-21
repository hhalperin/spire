"""Offline checks for the contributor workflow and settings audit."""
import re
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AUDIT = runpy.run_path(str(ROOT / "tools/check_repository.py"))


def test_pull_request_workflow():
    yaml = pytest.importorskip("yaml")
    source = (ROOT / ".github/workflows/ci.yml").read_text()
    ci = yaml.safe_load(source)
    assert ci["permissions"] == {"contents": "read"}
    assert "secrets" not in str(ci["jobs"]).lower()
    assert "pull_request_target" not in source
    for job in ci["jobs"].values():
        assert "permissions" not in job
        assert 0 < job["timeout-minutes"] <= 20
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[^@]+@[a-f0-9]{40}", step["uses"])
                if step["uses"].startswith("actions/checkout@"):
                    assert step["with"]["persist-credentials"] is False
    assert "SPIRE_BROWSER_TESTS" in str(ci["jobs"]["browser"])


def test_unavailable_settings_do_not_pass():
    assert all(value is None for _, value in AUDIT["audit"](lambda _: None))


def test_required_checks_from_rulesets_and_classic_protection():
    config = {
        "": {"security_and_analysis": {
            "secret_scanning": {"status": "enabled"},
            "secret_scanning_push_protection": {"status": "enabled"},
        }},
        "/private-vulnerability-reporting": {"enabled": True},
        "/branches/main/protection": {"required_status_checks": {"contexts": ["browser"]}},
        "/rules/branches/main?per_page=100": [
            {"type": "pull_request"},
            {"type": "required_status_checks", "parameters": {"required_status_checks": [
                {"context": name} for name in AUDIT["CHECKS"] - {"browser"}
            ]}},
        ],
    }
    assert all(value for _, value in AUDIT["audit"](config.get))
    config["/branches/main/protection"] = {}
    assert dict(AUDIT["audit"](config.get))["main requires browser"] is False
