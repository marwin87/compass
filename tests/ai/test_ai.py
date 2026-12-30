import pytest
from fastapi.testclient import TestClient

from compass import ai

KEY = "sk-secret-123"


def s(**kw: object) -> dict[str, object]:
    base: dict[str, object] = {
        "ai_enabled": True,
        "ai_connection": "openrouter",
        "ai_address": "",
        "ai_model_openrouter": "m",
        "ai_model_local": "m",
        "ai_embed_model_openrouter": "",
        "ai_embed_model_local": "",
        "ai_vision_model_openrouter": "",
        "ai_vision_model_local": "",
    }
    return {**base, **kw}


@pytest.mark.parametrize(
    ("settings", "key", "missing"),
    [
        (s(), "", ["key"]),
        (s(ai_model_openrouter=""), "", ["key", "model"]),
        (s(), KEY, []),
        (s(ai_connection="local"), "", ["address"]),
        (
            s(ai_connection="local", ai_address="http://x/v1", ai_model_local=""),
            "",
            ["model"],
        ),
        (s(ai_connection="local", ai_address="http://x/v1"), "", []),
    ],
)
def test_missing_values(
    monkeypatch: pytest.MonkeyPatch,
    settings: dict[str, object],
    key: str,
    missing: list[str],
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", key)
    got = ai.status(settings)
    assert got["missing"] == missing and got["configured"] == (not missing)


@pytest.mark.parametrize(
    ("connection", "address", "leaves"),
    [
        ("openrouter", "", True),
        ("local", "http://localhost:11434/v1", False),
        ("local", "127.0.0.1:1234", False),
        ("local", "http://host.docker.internal:11434/v1", False),
        ("local", "http://[::1]:8080/v1", False),
        ("local", "http://192.168.1.5:11434/v1", True),
        ("local", "https://llm.example.com/v1", True),
    ],
)
def test_leaves_machine(connection: str, address: str, leaves: bool) -> None:
    got = ai.status(s(ai_connection=connection, ai_address=address))
    assert got["leaves_machine"] is leaves


def test_endpoint_needs_login_and_never_returns_the_key(
    authed: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from compass.main import app

    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    assert TestClient(app).get("/api/ai/status").status_code == 401
    authed.put("/api/settings", json={"ai_model_openrouter": "m", "ai_enabled": True})
    r = authed.get("/api/ai/status")
    assert r.status_code == 200 and r.json()["configured"] is True
    assert KEY not in r.text and KEY not in authed.get("/api/settings").text
    assert KEY not in authed.get("/settings").text


def test_export_has_no_ai_settings(
    authed: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    authed.put(
        "/api/settings",
        json={
            "ai_enabled": True,
            "ai_address": "http://secret-host/v1",
            "ai_model_openrouter": "secret-model",
        },
    )
    text = authed.get("/api/export").text
    assert "secret-host" not in text and "secret-model" not in text and KEY not in text
    assert "ai_" not in text


def test_each_connection_has_its_own_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    both = s(ai_model_openrouter="", ai_model_local="llama3", ai_address="x")
    assert ai.status(both)["missing"] == ["model"]  # OpenRouter has no model yet
    assert ai.status({**both, "ai_connection": "local"})["missing"] == []
    assert ai.model({**both, "ai_connection": "local"}) == "llama3"


@pytest.mark.parametrize(
    "key", ["ai_model_local", "ai_embed_model_local", "ai_vision_model_local"]
)
@pytest.mark.parametrize("name", ["gpt-oss:120b-cloud", "glm-4.6:cloud"])
def test_ollama_cloud_models_leave_the_machine(key: str, name: str) -> None:
    # Ollama on localhost forwards these to its own servers
    settings = s(ai_connection="local", ai_address="localhost:11434/v1", **{key: name})
    assert ai.status(settings)["leaves_machine"] is True
