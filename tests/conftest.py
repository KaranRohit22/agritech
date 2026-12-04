"""Pytest fixtures for AgriTech test suite."""

from __future__ import annotations

import os

os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT", "1")

import pytest

from app import create_app
from app.extensions import db
from app.models.user import User
from app.services.copilot import ensure_starter_knowledge_articles
from app.services.security import hash_password
from app.services.treatment_kb import ensure_starter_disease_kb


@pytest.fixture()
def app():
    application = create_app("testing")
    with application.app_context():
        db.create_all()
        ensure_starter_disease_kb()
        ensure_starter_knowledge_articles()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def login_as(client, identifier: str, password: str):
    return client.post(
        "/auth/login",
        data={"identifier": identifier, "password": password},
        follow_redirects=False,
    )


def create_user(role: str, email: str, password: str = "TestPass@123", district: str = "Anand", is_demo: bool = False) -> User:
    user = User(
        role=role,
        full_name=f"Test {role.title()}",
        email=email,
        password_hash=hash_password(password),
        status="active",
        district=district,
        is_demo=is_demo,
    )
    db.session.add(user)
    db.session.commit()
    return user

