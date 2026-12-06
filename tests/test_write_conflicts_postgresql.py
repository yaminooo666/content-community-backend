import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker


pytestmark = pytest.mark.skipif(
    os.environ.get("TASK5_RUN_POSTGRES_TESTS") != "1",
    reason="Requires the dedicated PostgreSQL task 5 test database",
)


@pytest.mark.parametrize(
    ("case", "constraint", "expected_conflict"),
    [
        ("username", "users_name_key", (400, "username already taken")),
        ("email", "users_email_key", (400, "email already taken")),
        ("vote", "votes_pkey", (409, "cannot like twice")),
    ],
    ids=["duplicate-username", "duplicate-email", "duplicate-vote"],
)
def test_concurrent_writes_keep_one_row(
    monkeypatch, tmp_path, case, constraint, expected_conflict
):
    url = make_url(os.environ["DATABASE_URL"])
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "127.0.0.1"
    assert url.database == "community_task5_test"

    # Settings loads a relative .env when the application is first imported.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("JWT_SECRET_KEY", "task5-test-only-signing-key")
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")
    monkeypatch.setenv("GEMINI_SUMMARY_ENABLED", "false")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    import models
    from database import SessionLocal, engine, get_db
    from main import app

    if engine.url != url:
        pytest.fail("Run this file separately so it loads the task 5 database settings.")

    with engine.connect() as connection:
        database_name = connection.exec_driver_sql("SELECT current_database()").scalar_one()
        isolation_level = connection.exec_driver_sql("SHOW transaction_isolation").scalar_one()
        assert database_name == url.database
        assert isolation_level == "read committed"

        schema = inspect(connection)
        unique_names = {
            tuple(item["column_names"]): item["name"]
            for item in schema.get_unique_constraints("users")
        }
        assert unique_names[("name",)] == "users_name_key"
        assert unique_names[("email",)] == "users_email_key"
        vote_key = schema.get_pk_constraint("votes")
        assert vote_key["name"] == "votes_pkey"
        assert vote_key["constrained_columns"] == ["user_id", "post_id"]

    tag = f"task5-{uuid4().hex}"
    password = "test-only-password"
    names = [f"{tag}-a", f"{tag}-b"]

    def registration(name, email):
        return {"name": name, "email": email, "password": password}

    barrier = Barrier(2, timeout=15)
    backend_ids = []
    database_errors = []
    rollback_states = []

    class ConcurrentSession(Session):
        def commit(self):
            pid = self.connection().exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
            backend_ids.append(pid)
            # Wait for both requests to finish their pre-insert checks.
            barrier.wait()
            try:
                super().commit()
            except IntegrityError as error:
                database_errors.append((error.orig.sqlstate, error.orig.diag.constraint_name))
                raise

        def rollback(self):
            super().rollback()
            rollback_states.append((self.is_active, self.in_transaction()))

    test_sessions = sessionmaker(bind=engine, class_=ConcurrentSession, autoflush=False)

    def get_concurrent_db():
        with test_sessions() as session:
            yield session

    route = "/auth/register"
    headers = {}
    model = models.User

    try:
        if case == "username":
            payloads = [
                registration(names[0], f"{tag}-a@example.com"),
                registration(names[0], f"{tag}-b@example.com"),
            ]
            condition = models.User.name == names[0]
        elif case == "email":
            email = f"{tag}@example.com"
            payloads = [
                registration(names[0], email),
                registration(names[1], f"{tag}@EXAMPLE.COM"),
            ]
            condition = models.User.email == email
        else:
            with TestClient(app) as client:
                created = client.post(
                    route, json=registration(names[0], f"{tag}@example.com")
                )
                assert created.status_code == 200
                login = client.post(
                    "/auth/login", data={"username": names[0], "password": password}
                )
                assert login.status_code == 200
                headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
                me = client.get("/auth/user/me", headers=headers)
                assert me.status_code == 200
                user_id = me.json()["id"]
                post = client.post(
                    "/posts/",
                    headers=headers,
                    json={"title": "Task 5 test", "content": "Concurrent vote test"},
                )
                assert post.status_code == 200
                post_id = post.json()["id"]

            route = "/vote/"
            payloads = [{"post_id": post_id, "dir": 1} for _ in range(2)]
            model = models.Vote
            condition = (models.Vote.user_id == user_id) & (models.Vote.post_id == post_id)

        def send(payload):
            with TestClient(app, raise_server_exceptions=False) as client:
                response = client.post(route, json=payload, headers=headers)
            detail = response.json().get("detail") if response.status_code < 500 else None
            return response.status_code, detail

        monkeypatch.setitem(app.dependency_overrides, get_db, get_concurrent_db)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(send, payloads))

        assert len(backend_ids) == 2 and len(set(backend_ids)) == 2
        assert database_errors == [("23505", constraint)]
        with SessionLocal() as session:
            row_count = session.scalar(select(func.count()).select_from(model).where(condition))
        assert row_count == 1
        assert results.count((200, None)) == 1
        assert expected_conflict in results, results
        assert rollback_states == [(True, False)]
    finally:
        with SessionLocal.begin() as session:
            user_ids = select(models.User.id).where(models.User.name.in_(names))
            session.execute(delete(models.Post).where(models.Post.owner_id.in_(user_ids)))
            session.execute(delete(models.User).where(models.User.name.in_(names)))
