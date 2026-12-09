"""
P9-01: the nightly backup (.github/workflows/backup.yml) and the row counts that prove
a restore is complete (scripts/backup/row_counts.sql). The repository is public, so a
backup must never leave the runner unencrypted.
"""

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
