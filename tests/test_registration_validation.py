import sys
from importlib import import_module
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker


TEST_NAME = "test-user"
TEST_PASSWORD = "test-only-password"
EMAIL_AT_LIMIT = "a" * 60 + "@" + "b" * 55 + ".com"
EMAIL_OVER_LIMIT = "a" * 60 + "@" + "b" * 56 + ".com"


@pytest.fixture
def auth_api(load_posts, tmp_path):
    # Reuse the safe project import setup. Mount only the real auth router below.
    load_posts(enabled=False, api_key=None)
    routers = import_module("routers")
    previous_module = sys.modules.pop("routers.auth", None)
    previous_attribute = vars(routers).pop("auth", None)
    try:
        auth = import_module("routers.auth")
        engine = create_engine(
            URL.create("sqlite", database=str(tmp_path / "auth.sqlite")),
            connect_args={"check_same_thread": False},
        )
        try:
            auth.models.Base.metadata.create_all(bind=engine)
            sessions = sessionmaker(bind=engine, autoflush=False)

            def get_test_db():
                with sessions() as session:
                    yield session

            app = FastAPI()
            app.include_router(auth.router)
            app.dependency_overrides[auth.get_db] = get_test_db
            with TestClient(app) as client:
                yield SimpleNamespace(client=client, sessions=sessions, User=auth.models.User)
        finally:
            engine.dispose()
    finally:
        sys.modules.pop("routers.auth", None)
        vars(routers).pop("auth", None)
        if previous_module is not None:
            sys.modules["routers.auth"] = previous_module
        if previous_attribute is not None:
            routers.auth = previous_attribute


def assert_email_rejected(auth_api, email):
    response = auth_api.client.post(
        "/auth/register", json={"name": TEST_NAME, "email": email, "password": TEST_PASSWORD}
    )

    with auth_api.sessions() as session:
        stored_emails = session.scalars(select(auth_api.User.email)).all()

    assert (response.status_code, stored_emails) == (422, [])
    assert any(error["loc"] == ["body", "email"] for error in response.json()["detail"])


def test_register_rejects_invalid_email_format(auth_api):
    assert_email_rejected(auth_api, "not-an-email")


def test_register_rejects_email_longer_than_120_characters(auth_api):
    assert len(EMAIL_OVER_LIMIT) == 121
    assert_email_rejected(auth_api, EMAIL_OVER_LIMIT)


def test_register_accepts_email_at_120_character_boundary(auth_api):
    assert len(EMAIL_AT_LIMIT) == 120
    response = auth_api.client.post(
        "/auth/register",
        json={"name": TEST_NAME, "email": EMAIL_AT_LIMIT, "password": TEST_PASSWORD},
    )

    assert response.status_code == 200
    with auth_api.sessions() as session:
        stored = session.scalars(select(auth_api.User)).one()
        assert stored.email == EMAIL_AT_LIMIT
        assert stored.hash_password and stored.hash_password != TEST_PASSWORD


@pytest.mark.parametrize(
    ("stored_email", "submitted_email", "expected_status", "expected_new_email"),
    [
        pytest.param(
            "member@example.com", "member@EXAMPLE.COM", 400, None,
            id="canonical-duplicate",
        ),
        pytest.param(
            "member@EXAMPLE.COM", "member@EXAMPLE.COM", 400, None,
            id="legacy-same-input",
        ),
        pytest.param(
            "member@EXAMPLE.COM", "member@example.com", 400, None,
            id="legacy-normalized-input",
        ),
        pytest.param(
            "member@EXAMPLE.COM", "Member@EXAMPLE.COM", 200,
            "Member@example.com",
            id="distinct-local-case",
        ),
        pytest.param(
            "member@EXAMPLE.COM", "member@EXAMPLE.ORG", 200,
            "member@example.org",
            id="distinct-domain",
        ),
        pytest.param(
            "member@EXAMPLE.COM", "memberplus@EXAMPLE.COM", 200,
            "memberplus@example.com",
            id="distinct-local-prefix",
        ),
    ],
)
def test_register_checks_legacy_email_domain_case(
    auth_api, stored_email, submitted_email, expected_status, expected_new_email
):
    with auth_api.sessions.begin() as session:
        session.add(
            auth_api.User(
                name="existing-user",
                email=stored_email,
                hash_password="unused-in-this-test",
            )
        )

    response = auth_api.client.post(
        "/auth/register",
        json={
            "name": "new-user",
            "email": submitted_email,
            "password": TEST_PASSWORD,
        },
    )

    with auth_api.sessions() as session:
        user = auth_api.User
        stored_users = [
            (name, email)
            for name, email in session.execute(
                select(user.name, user.email).order_by(user.id)
            )
        ]

    expected_users = [("existing-user", stored_email)]
    if expected_new_email is not None:
        expected_users.append(("new-user", expected_new_email))

    assert (response.status_code, stored_users) == (expected_status, expected_users)

    if expected_status == 400:
        assert response.json()["detail"] == "email already taken"
