"""
P7-04: the secret scan and the update alerts are set up so they can't quietly stop working.
The scan itself runs in CI (scripts/secret_scan.sh), where gitleaks is available; it
tests its own rules on made-up secrets every time.
"""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
JOB = CI[CI.index("  secret-scan:") :]
SCRIPT = (ROOT / "scripts/secret_scan.sh").read_text(encoding="utf-8")
DEPENDABOT = (ROOT / ".github/dependabot.yml").read_text(encoding="utf-8")
RULES = tomllib.loads((ROOT / ".gitleaks.toml").read_text(encoding="utf-8"))


def test_ci_scans_the_whole_history_with_a_verified_scanner():
    assert "fetch-depth: 0" in JOB
    assert "sha256sum --check --strict" in JOB
    assert "scripts/secret_scan.sh" in JOB
    assert "continue-on-error" not in JOB  # a leak must fail the check


def test_found_secrets_are_never_printed():
    """CI logs of a public repository are public."""
    runs = [line for line in SCRIPT.splitlines() if '"$gitleaks" ' in line]
    assert len(runs) == 2 and all("--redact" in line for line in runs)


def test_only_exact_test_values_are_allowed():
    """A folder or a loose pattern here would hide a real password too."""
    assert "allowlist" not in RULES and "allowlists" not in RULES  # nothing global
    allowed = [a for rule in RULES["rules"] for a in rule.get("allowlists", [])]
    assert len(allowed) == 1 and set(allowed[0]) == {"regexTarget", "regexes"}
    [pattern] = allowed[0]["regexes"]
    assert re.fullmatch(r"\^\(\?:[\w<>|-]+\)\$", pattern)  # whole plain words, no wildcards


def test_every_project_rule_is_covered_by_the_self_test():
    planted = set(re.findall(r"^plant (\S+)", SCRIPT, re.MULTILINE))
    assert {rule["id"] for rule in RULES["rules"]} <= planted


def test_updates_are_weekly_and_django_stays_on_its_long_term_version():
    assert "package-ecosystem: pip" in DEPENDABOT
    assert "package-ecosystem: github-actions" in DEPENDABOT
    ignore = DEPENDABOT[DEPENDABOT.index("dependency-name: Django") :].splitlines()[1]
    assert "version-update:semver-major" in ignore and "version-update:semver-minor" in ignore
    assert "semver-patch" not in ignore  # security fixes for 5.2 still arrive
