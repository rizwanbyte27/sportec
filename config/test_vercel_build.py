"""ADR 0009: the production build refuses a database that is missing migrations."""

import pytest
from django.db.migrations.recorder import MigrationRecorder

from config import vercel_build

pytestmark = pytest.mark.django_db


def test_preview_and_local_builds_skip_the_check(django_assert_num_queries, capsys):
    with django_assert_num_queries(0):
        assert vercel_build.main({"VERCEL_ENV": "preview"}) == 0
        assert vercel_build.main({}) == 0

    assert "skipped (preview build" in capsys.readouterr().out


def test_production_build_passes_when_fully_migrated(capsys):
    assert vercel_build.main({"VERCEL_ENV": "production"}) == 0
    assert "up to date" in capsys.readouterr().out


def test_production_build_fails_and_names_the_missing_migration(capsys):
    # Pretend production never ran competition's newest migration (rolled back
    # after the test). The newest, so this keeps working as migrations are added.
    newest = MigrationRecorder.Migration.objects.filter(app="competition").latest("name")
    newest.delete()
    missing = f"competition.{newest.name}"

    assert vercel_build.pending_migrations() == [missing]
    assert vercel_build.main({"VERCEL_ENV": "production"}) == 1
    out = capsys.readouterr().out
    assert f"- {missing}" in out
    assert "Redeploy" in out
