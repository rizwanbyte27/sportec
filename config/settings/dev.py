"""
Local development settings (your laptop) and the test suite.

Loads variables from the project's .env file *before* importing base.py,
because base.py reads them at import time.
"""

from pathlib import Path

from dotenv import load_dotenv

# override=False: a variable already set in the shell (e.g. by CI) wins over .env.
load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env", override=False)

from .base import *  # noqa: E402, F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
