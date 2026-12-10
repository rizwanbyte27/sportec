"""
P9-01: the nightly backup (.github/workflows/backup.yml) and the row counts that prove
a restore is complete (scripts/backup/row_counts.sql). The repository is public, so a
backup must never leave the runner unencrypted.
"""

import os
import subprocess
import textwrap
from pathlib import Path

import pytest
from django.db import connection

from apps.meet.models import Department

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github/workflows/backup.yml").read_text(encoding="utf-8")
COUNTS_SQL = (ROOT / "scripts/backup/row_counts.sql").read_text(encoding="utf-8")


def counts() -> dict[str, int]:
    with connection.cursor() as cursor:
        cursor.execute(COUNTS_SQL)
        return dict(cursor.fetchall())


@pytest.mark.django_db
def test_row_counts_lists_every_table_with_its_exact_count():
    before = counts()
    Department.objects.create(name="Zeta Testing", short_code="ZZT")

    after = counts()

    assert "competition_match" in after and "meet_player" in after
    assert after["meet_department"] == before["meet_department"] + 1
    assert all(isinstance(n, int) for n in after.values())


def test_the_backup_runs_nightly_and_on_demand_with_read_only_permissions():
    assert "schedule:" in WORKFLOW and "cron:" in WORKFLOW
    assert "workflow_dispatch:" in WORKFLOW
    assert "permissions:\n  contents: read" in WORKFLOW


def test_only_the_encrypted_file_is_uploaded():
    upload = WORKFLOW[WORKFLOW.index("actions/upload-artifact") :]
    assert "path: ${{ runner.temp }}/out/*.tar.gpg" in upload
    assert "gpg --batch" in WORKFLOW and "--encrypt" in WORKFLOW
    assert "retention-days: 14" in upload


def test_the_dump_is_checked_and_the_plain_copy_removed_before_upload():
    assert WORKFLOW.index("pg_restore --list") < WORKFLOW.index("--encrypt")
    assert WORKFLOW.index("shred") < WORKFLOW.index("actions/upload-artifact")


def test_the_database_url_is_never_echoed():
    assert "set -x" not in WORKFLOW
    assert 'echo "$BACKUP_DATABASE_URL' not in WORKFLOW
    assert "secrets.BACKUP_DATABASE_URL" in WORKFLOW


# ── Follow-ups from the first real setup (2026-12-10) ────────────────


@pytest.mark.django_db
def test_session_rows_are_left_out_of_the_backup_and_the_counts():
    assert "--exclude-table-data=django_session" in WORKFLOW
    with connection.cursor() as cursor:
        cursor.execute(COUNTS_SQL)
        tables = {row[0] for row in cursor.fetchall()}
    assert "django_session" not in tables and "meet_player" in tables


def run_secret_check(url: str, key: str) -> tuple[int, str]:
    """Run the workflow's own secret check (its bash, unchanged) with these values."""
    step = WORKFLOW[WORKFLOW.index("name: Check the secrets are set and well formed") :]
    script = step[step.index("run: |") + len("run: |") : step.index("\n      - name:")]
    script = textwrap.dedent(script)
    result = subprocess.run(
        ["bash", "-c", script],
        env={**os.environ, "BACKUP_DATABASE_URL": url, "BACKUP_GPG_PUBLIC_KEY": key},
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout


GOOD_URL = "postgresql://sportec_backup:s3cret@ep-x-123.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
GOOD_KEY = "-----BEGIN PGP PUBLIC KEY BLOCK-----\n\nmQINBG...\n-----END PGP PUBLIC KEY BLOCK-----"


@pytest.mark.parametrize(
    "url, key, message",
    [
        ("", GOOD_KEY, "BACKUP_DATABASE_URL is not set"),
        ("s3cret", GOOD_KEY, "not a full connection string"),  # only the password pasted
        ("neondb", GOOD_KEY, "not a full connection string"),
        (f"psql '{GOOD_URL}'", GOOD_KEY, "spaces or line breaks"),  # Neon's psql snippet
        (GOOD_URL + "\n", GOOD_KEY, "spaces or line breaks"),
        (GOOD_URL.replace("ep-x-123", "ep-x-123-pooler"), GOOD_KEY, "pooled host"),
        (GOOD_URL, "", "BACKUP_GPG_PUBLIC_KEY is not set"),
        (GOOD_URL, "Sportec backups", "not a public key block"),
    ],
)
def test_a_bad_secret_is_named_in_plain_words(url, key, message):
    code, out = run_secret_check(url, key)

    assert code == 1 and message in out
    assert "s3cret" not in out  # never echoes the password


def test_good_secrets_pass_the_check():
    assert run_secret_check(GOOD_URL, GOOD_KEY) == (0, "")
