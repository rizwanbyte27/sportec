"""
Vercel build step (ADR 0009): a production deploy stops here when the
production database is missing a migration, so the live site never runs new
code against an old schema. Production migrations stay a manual step
(docs/runbooks/production-migration.md); this only makes forgetting one loud instead of silent.

Run from the project root by vercel.json:  python -m config.vercel_build
Preview builds skip the check: they use their own Neon branch, and a PR that
adds a migration would otherwise fail its own preview.
"""

import os
import sys

import django  # at the top: a build without Django installed fails here, loudly


def pending_migrations() -> list[str]:
    """Migrations in the code that the connected database has not applied."""
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
    return [f"{migration.app_label}.{migration.name}" for migration, _backwards in plan]


def main(env=os.environ) -> int:
    vercel_env = env.get("VERCEL_ENV", "local")
    if vercel_env != "production":
        print(f"Migration guard: skipped ({vercel_env} build, Django {django.get_version()}).")
        return 0

    django.setup()
    pending = pending_migrations()
    if pending:
        print("Migration guard: the production database is missing these migrations:")
        for name in pending:
            print(f"  - {name}")
        print("Deploy stopped; the previous deployment stays live.")
        print("Fix: docs/runbooks/production-migration.md (migrate Neon), then Redeploy in Vercel.")
        return 1
    print("Migration guard: production database is up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
