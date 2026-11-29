import sys
from importlib import import_module
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from google import genai
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker


class GeminiStub:
    def __init__(self):
        self.client_creations = 0
        self.request_count = 0
        self.last_timeout_ms = None
        self.text = "有效摘要"
        self.error = None

    def respond_with(self, text):
        self.text = text
        self.error = None

    def fail_with(self, error):
        self.error = error

    def create_client(self, *, http_options=None, **kwargs):
        self.client_creations += 1
        client_timeout = self._option(http_options, "timeout")
        return GeminiStubClient(self, client_timeout)

    @staticmethod
    def _option(options, name):
        if isinstance(options, dict):
            return options.get(name)
        return getattr(options, name, None)


class GeminiStubClient:
    def __init__(self, stub, client_timeout):
        self.stub = stub
        self.client_timeout = client_timeout
        self.models = self

    def generate_content(self, *, config=None, **kwargs):
        self.stub.request_count += 1
        http_options = self.stub._option(config, "http_options")
        request_timeout = self.stub._option(http_options, "timeout")
        self.stub.last_timeout_ms = (
            self.client_timeout if request_timeout is None else request_timeout
        )
        if self.stub.error is not None:
            raise self.stub.error
        return SimpleNamespace(text=self.stub.text)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def close(self):
        pass


@pytest.fixture
def sdk(monkeypatch):
    fake = GeminiStub()
    monkeypatch.setattr(genai, "Client", fake.create_client)
    return fake


@pytest.fixture
def load_posts(monkeypatch, tmp_path, sdk):
    routers = import_module("routers")
    module_names = ("config", "database", "models", "security", "routers.posts")
    saved_modules = {
        name: sys.modules[name] for name in module_names if name in sys.modules
    }
    missing = object()
    saved_posts = vars(routers).get("posts", missing)
    settings_dir = tmp_path / "settings"
    settings_dir.mkdir()

    def load(*, enabled, api_key, timeout_ms=1_500):
        for name in module_names:
            sys.modules.pop(name, None)
        vars(routers).pop("posts", None)

        monkeypatch.setenv("DATABASE_URL", "sqlite://")
        monkeypatch.setenv("JWT_SECRET_KEY", "unused-test-signing-key")
        monkeypatch.setenv("JWT_ALGORITHM", "HS256")
        monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")
        monkeypatch.setenv("GEMINI_SUMMARY_ENABLED", str(enabled).lower())
        monkeypatch.setenv("GEMINI_TIMEOUT_MS", str(timeout_ms))
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        if api_key is not None:
            monkeypatch.setenv("GEMINI_API_KEY", api_key)

        # Settings loads a relative .env on import. Use an empty directory
        # so it can only see the synthetic test values above.
        with monkeypatch.context() as patch:
            patch.chdir(settings_dir)
            return import_module("routers.posts")

    try:
        yield load
    finally:
        database = sys.modules.get("database")
        if database is not None and database is not saved_modules.get("database"):
            database.engine.dispose()
        # Restore project imports so the comment tests can use their own settings.
        for name in module_names:
            sys.modules.pop(name, None)
        sys.modules.update(saved_modules)
        if saved_posts is missing:
            vars(routers).pop("posts", None)
        else:
            routers.posts = saved_posts


@pytest.fixture
def post_api(load_posts, tmp_path):
    posts = load_posts(enabled=True, api_key="test-only-key")
    engine = create_engine(
        URL.create("sqlite", database=str(tmp_path / "posts.sqlite")),
        connect_args={"check_same_thread": False},
    )
    try:
        posts.models.Base.metadata.create_all(bind=engine)
        session_factory = sessionmaker(bind=engine, autoflush=False)
        api = SimpleNamespace(
            models=posts.models, session_factory=session_factory, request_commits=0
        )

        with session_factory.begin() as session:
            owner = posts.models.User(name="author", email="author@example.test")
            session.add(owner)
            session.flush()
            owner_id = owner.id

        class RequestSession(Session):
            def commit(self):
                super().commit()
                api.request_commits += 1

        request_sessions = sessionmaker(bind=engine, class_=RequestSession, autoflush=False)

        def get_test_db():
            with request_sessions() as session:
                yield session

        def get_test_user():
            with session_factory() as session:
                return session.get(posts.models.User, owner_id)

        def seed_post(**fields):
            with session_factory.begin() as session:
                post = posts.models.Post(owner_id=owner_id, **fields)
                session.add(post)
                session.flush()
                return post.id

        def seed_category():
            with session_factory.begin() as session:
                category = posts.models.Category(name="Test category")
                session.add(category)
                session.flush()
                return category.id

        api.seed_post = seed_post
        api.seed_category = seed_category

        app = FastAPI()
        app.include_router(posts.router)
        app.dependency_overrides[posts.get_db] = get_test_db
        app.dependency_overrides[posts.access] = get_test_user

        with TestClient(app) as client:
            api.client = client
            yield api
    finally:
        engine.dispose()
