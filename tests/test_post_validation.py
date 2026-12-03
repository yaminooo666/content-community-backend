import pytest
from sqlalchemy import func, select


TITLE = "测试标题"
CONTENT = "第一行\n第二行"
OLD_TITLE = "原标题"
OLD_CONTENT = "原正文"
OLD_SUMMARY = "原摘要"


def post_count(post_api):
    with post_api.session_factory() as session:
        return session.scalar(select(func.count()).select_from(post_api.models.Post))


@pytest.mark.parametrize("field", ["title", "content"])
@pytest.mark.parametrize("blank", ["", " \t\n "], ids=["empty", "whitespace"])
def test_create_post_rejects_blank_title_or_content(post_api, sdk, field, blank):
    payload = {"title": TITLE, "content": CONTENT}
    payload[field] = blank
    before = post_count(post_api)

    response = post_api.client.post("/posts/", json=payload)

    assert (
        response.status_code, post_count(post_api), post_api.request_commits, sdk.request_count
    ) == (400, before, 0, 0)
    assert response.json()["detail"] == f"{field} cannot be empty"


@pytest.mark.parametrize("field", ["title", "content"])
@pytest.mark.parametrize("blank", ["", " \t\n "], ids=["empty", "whitespace"])
def test_patch_rejects_blank_title_or_content_without_writing(post_api, sdk, field, blank):
    post_id = post_api.seed_post(
        title=OLD_TITLE, content=OLD_CONTENT, ai_summary=OLD_SUMMARY
    )
    payload = {"title": TITLE, "content": CONTENT}
    payload[field] = blank

    response = post_api.client.patch(f"/posts/{post_id}", json=payload)

    assert response.status_code == 400
    assert response.json()["detail"] == f"{field} cannot be empty"
    with post_api.session_factory() as session:
        stored = session.get(post_api.models.Post, post_id)
        assert stored is not None
        assert (stored.title, stored.content, stored.ai_summary) == (
            OLD_TITLE, OLD_CONTENT, OLD_SUMMARY
        )
    assert post_api.request_commits == 0
    assert sdk.request_count == 0


@pytest.mark.parametrize("method", ["POST", "PATCH"])
def test_create_and_patch_store_trimmed_text(post_api, method):
    payload = {"title": f"  {TITLE}  ", "content": f"\n{CONTENT}\t "}
    if method == "POST":
        response = post_api.client.post("/posts/", json=payload)
    else:
        post_id = post_api.seed_post(title=OLD_TITLE, content=OLD_CONTENT)
        response = post_api.client.patch(f"/posts/{post_id}", json=payload)

    assert response.status_code == 200
    result = response.json()
    with post_api.session_factory() as session:
        stored = session.get(post_api.models.Post, result["id"])
        assert stored is not None
        assert (
            (result["title"], result["content"]), (stored.title, stored.content)
        ) == ((TITLE, CONTENT), (TITLE, CONTENT))


@pytest.mark.parametrize("category_fields", [{}, {"category_id": None}], ids=["omitted", "null"])
def test_create_post_allows_omitted_or_null_category(post_api, category_fields):
    response = post_api.client.post(
        "/posts/", json={"title": TITLE, "content": CONTENT, **category_fields}
    )

    assert response.status_code == 200
    result = response.json()
    assert result["category"] is None
    with post_api.session_factory() as session:
        stored = session.get(post_api.models.Post, result["id"])
        assert stored is not None
        assert stored.category_id is None


def test_create_post_accepts_existing_category(post_api):
    category_id = post_api.seed_category()

    response = post_api.client.post(
        "/posts/", json={"title": TITLE, "content": CONTENT, "category_id": category_id}
    )

    assert response.status_code == 200
    result = response.json()
    assert result["category"]["id"] == category_id
    with post_api.session_factory() as session:
        stored = session.get(post_api.models.Post, result["id"])
        assert stored is not None
        assert stored.category_id == category_id


def test_create_post_rejects_missing_category_before_summary(post_api, sdk):
    missing_category_id = 999
    with post_api.session_factory() as session:
        assert session.get(post_api.models.Category, missing_category_id) is None
    before = post_count(post_api)

    response = post_api.client.post(
        "/posts/",
        json={"title": TITLE, "content": CONTENT, "category_id": missing_category_id},
    )

    assert (
        response.status_code, post_count(post_api), post_api.request_commits, sdk.request_count
    ) == (404, before, 0, 0)
    assert response.json()["detail"] == "category not exist"
