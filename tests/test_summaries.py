import pytest


TITLE = "测试标题"
BODY = "测试正文"
FALLBACK = f"{TITLE} {BODY}"


def test_posts_route_loads_without_gemini_key_when_disabled(load_posts, sdk):
    posts = load_posts(enabled=False, api_key=None)

    assert posts.router is not None
    assert posts.generate_summary(TITLE, BODY) is None
    assert sdk.client_creations == 0
    assert sdk.request_count == 0


def test_missing_key_skips_gemini_even_when_enabled(load_posts, sdk):
    posts = load_posts(enabled=True, api_key=None)

    assert posts.generate_summary(TITLE, BODY) is None
    assert sdk.client_creations == 0
    assert sdk.request_count == 0


def test_disabled_summary_with_key_does_not_call_gemini(load_posts, sdk):
    posts = load_posts(enabled=False, api_key="test-only-key")

    assert posts.generate_summary(TITLE, BODY) is None
    assert sdk.client_creations == 0
    assert sdk.request_count == 0


def test_valid_summary_is_trimmed_and_uses_configured_timeout(load_posts, sdk):
    text = "摘" * 80
    sdk.respond_with(f"  {text}  ")
    posts = load_posts(enabled=True, api_key="test-only-key", timeout_ms=1_500)

    assert sdk.client_creations == 0
    assert posts.generate_summary(TITLE, BODY) == text
    assert sdk.request_count == 1
    assert sdk.last_timeout_ms == 1_500


@pytest.mark.parametrize("text", [None, "", " \n ", "摘" * 81])
def test_invalid_model_output_uses_local_fallback(load_posts, sdk, text):
    sdk.respond_with(text)
    posts = load_posts(enabled=True, api_key="test-only-key")

    assert posts.generate_summary(TITLE, BODY) == FALLBACK
    assert sdk.request_count == 1


@pytest.mark.parametrize(
    "error", [TimeoutError("test timeout"), RuntimeError("test failure")]
)
def test_gemini_exception_uses_local_fallback(load_posts, sdk, error):
    sdk.fail_with(error)
    posts = load_posts(enabled=True, api_key="test-only-key")

    assert posts.generate_summary(TITLE, BODY) == FALLBACK
    assert sdk.request_count == 1


def test_empty_local_fallback_returns_none(load_posts, sdk):
    sdk.respond_with(" ")
    posts = load_posts(enabled=True, api_key="test-only-key")

    assert posts.generate_summary("", "") is None
