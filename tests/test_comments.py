import sys
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

AUTHOR_ID = 1
OTHER_USER_ID = 2
POST_ID = 1
DELETED_COMMENT_ID = 20
DELETED_CONTENT = "Comment to hide from the public list"
COMMENTS_URL = f"/posts/{POST_ID}/comments"
DELETE_URL = f"{COMMENTS_URL}/{DELETED_COMMENT_ID}"


@pytest.fixture(scope="module")
def comment_routes(tmp_path_factory):
    if "config" in sys.modules:
        pytest.fail("Run comment tests before loading application settings.")

    # Settings loads the relative .env during import. Use an empty directory
    # and test-only values before importing the real comment routes.
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(tmp_path_factory.mktemp("comment-settings"))
        patch.setenv("DATABASE_URL", "sqlite://")
        patch.setenv("JWT_SECRET_KEY", "unused-test-signing-key")
        patch.setenv("GEMINI_API_KEY", "unused-test-gemini-key")
        from routers import comments

    return comments


@pytest.fixture
def session_factory(tmp_path, comment_routes):
    models = comment_routes.models
    engine = create_engine(
        URL.create("sqlite", database=str(tmp_path / "comments.sqlite")),
        connect_args={"check_same_thread": False},
    )
    try:
        models.Base.metadata.create_all(bind=engine)
        factory = sessionmaker(bind=engine, autoflush=False)
        with factory.begin() as session:
            session.add_all(
                [
                    models.User(id=AUTHOR_ID, name="author", email="author@example.test"),
                    models.User(id=OTHER_USER_ID, name="reader", email="reader@example.test"),
                    models.Post(id=POST_ID, title="Test post", content="Body", owner_id=AUTHOR_ID),
                    models.Comment(
                        id=30, user_id=OTHER_USER_ID, post_id=POST_ID,
                        content="First visible comment", created_at=datetime(2025, 1, 1),
                        is_deleted=False,
                    ),
                    models.Comment(
                        id=DELETED_COMMENT_ID, user_id=AUTHOR_ID, post_id=POST_ID,
                        content=DELETED_CONTENT, created_at=datetime(2025, 1, 2),
                        is_deleted=False,
                    ),
                    models.Comment(
                        id=10, user_id=AUTHOR_ID, post_id=POST_ID,
                        content="Last visible comment", created_at=datetime(2025, 1, 3),
                        is_deleted=False,
                    ),
                ]
            )
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(comment_routes, session_factory):
    app = FastAPI()
    app.include_router(comment_routes.router)

    def get_test_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[comment_routes.get_db] = get_test_db
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def sign_in(client, comment_routes, session_factory):
    def set_actor(user_id):
        def get_test_user():
            with session_factory() as session:
                return session.get(comment_routes.models.User, user_id)

        client.app.dependency_overrides[comment_routes.access] = get_test_user

    return set_actor


def test_owner_soft_delete_hides_comment_from_public_list(
    client, sign_in, comment_routes, session_factory
):
    before = client.get(COMMENTS_URL)
    assert before.status_code == 200
    assert [row["id"] for row in before.json()] == [30, DELETED_COMMENT_ID, 10]

    sign_in(AUTHOR_ID)
    deleted = client.delete(DELETE_URL)
    assert deleted.status_code == 200
    assert deleted.json()["is_deleted"] is True

    with session_factory() as session:
        stored = session.get(comment_routes.models.Comment, DELETED_COMMENT_ID)
        assert stored is not None
        assert stored.is_deleted is True
        assert stored.content == DELETED_CONTENT

    client.app.dependency_overrides.pop(comment_routes.access)
    after = client.get(COMMENTS_URL)
    assert after.status_code == 200
    assert [row["id"] for row in after.json()] == [30, 10]
    assert DELETED_CONTENT not in [row["content"] for row in after.json()]


def test_non_owner_cannot_soft_delete_comment(client, sign_in, comment_routes, session_factory):
    sign_in(OTHER_USER_ID)
    denied = client.delete(DELETE_URL)
    assert denied.status_code == 403

    with session_factory() as session:
        stored = session.get(comment_routes.models.Comment, DELETED_COMMENT_ID)
        assert stored is not None
        assert stored.is_deleted is False

    client.app.dependency_overrides.pop(comment_routes.access)
    public = client.get(COMMENTS_URL)
    assert public.status_code == 200
    assert DELETED_COMMENT_ID in [row["id"] for row in public.json()]


def test_get_comments_for_missing_post_returns_404(client):
    response = client.get("/posts/999/comments")
    assert response.status_code == 404
    assert response.json()["detail"] == "post not exist"


def test_repeated_delete_returns_400(client, sign_in):
    sign_in(AUTHOR_ID)
    assert client.delete(DELETE_URL).status_code == 200

    response = client.delete(DELETE_URL)
    assert response.status_code == 400
    assert response.json()["detail"] == "comment already deleted"
