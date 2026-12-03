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
    # Pretend production never ran this one (rolled back after the test).
    MigrationRecorder.Migration.objects.filter(app="competition", name="0001_initial").delete()

    assert vercel_build.pending_migrations() == ["competition.0001_initial"]
    assert vercel_build.main({"VERCEL_ENV": "production"}) == 1
    out = capsys.readouterr().out
    assert "- competition.0001_initial" in out
    assert "Redeploy" in out
