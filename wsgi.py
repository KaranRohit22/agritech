"""WSGI entry point auto-detected by Vercel, Gunicorn, and WSGI servers."""

import os

os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT", "1")

from app import create_app

app = create_app()
