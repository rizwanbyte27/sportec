"""
Vercel's Python bundler leaves folders named `public` out of the server
function, because it serves them as static files. A Python package there is
missing in production and every request crashes at startup
(FUNCTION_INVOCATION_FAILED), while tests and local runs pass. That happened
on 2026-12-04 with `apps/public`. This test keeps the name out of the repo.
"""

import subprocess
from pathlib import Path

from django.conf import settings


def test_no_folder_is_named_public():
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=settings.BASE_DIR, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    offenders = sorted(
        {path for path in tracked if "public" in Path(path).parts[:-1]}  # folders only
    )

    assert offenders == [], f"Rename these folders (Vercel drops 'public'): {offenders}"
