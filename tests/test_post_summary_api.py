TITLE = "测试标题"
BODY = "测试正文"
FALLBACK = f"{TITLE} {BODY}"


def test_publish_saves_post_and_fallback_in_one_commit(post_api, sdk):
    sdk.fail_with(TimeoutError("test timeout"))

    response = post_api.client.post(
        "/posts/", json={"title": TITLE, "content": BODY}
    )

    assert response.status_code == 200
    result = response.json()
    assert result["ai_summary"] == FALLBACK

    with post_api.session_factory() as session:
        stored = session.get(post_api.models.Post, result["id"])
        assert stored is not None
        assert (stored.title, stored.content, stored.ai_summary) == (
            TITLE, BODY, FALLBACK
        )

    assert sdk.request_count == 1
    assert post_api.request_commits == 1


def test_content_edit_replaces_old_summary_after_timeout(post_api, sdk):
    post_id = post_api.seed_post(
        title=TITLE, content="旧正文", ai_summary="旧摘要"
    )
    sdk.fail_with(TimeoutError("test timeout"))

    response = post_api.client.patch(
        f"/posts/{post_id}", json={"content": BODY}
    )

    assert response.status_code == 200
    assert response.json()["ai_summary"] == FALLBACK

    with post_api.session_factory() as session:
        stored = session.get(post_api.models.Post, post_id)
        assert stored is not None
        assert (stored.content, stored.ai_summary) == (BODY, FALLBACK)

    assert sdk.request_count == 1
    assert post_api.request_commits == 1


def test_category_only_edit_preserves_summary_without_gemini(post_api, sdk):
    post_id = post_api.seed_post(
        title=TITLE, content=BODY, ai_summary="已有摘要"
    )
    category_id = post_api.seed_category()

    response = post_api.client.patch(
        f"/posts/{post_id}", json={"category_id": category_id}
    )

    assert response.status_code == 200
    assert response.json()["category"]["id"] == category_id
    assert response.json()["ai_summary"] == "已有摘要"

    with post_api.session_factory() as session:
        stored = session.get(post_api.models.Post, post_id)
        assert stored is not None
        assert stored.category_id == category_id
        assert stored.ai_summary == "已有摘要"

    assert sdk.request_count == 0
