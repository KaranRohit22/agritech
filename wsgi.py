"""WSGI entry point auto-detected by Vercel, Gunicorn, and WSGI servers."""

import os
import sys

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT", "1")

from app import create_app

app = create_app()
