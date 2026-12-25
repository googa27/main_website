"""Prices follow Black-Scholes and offline answers are not presented as a model's."""

import math

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.services.ai_service import LocalAIService, make_prediction


async def _price(**inputs: object) -> float:
    response = await make_prediction(inputs, "financial_option")
    assert isinstance(response.prediction, float)
    return response.prediction


async def test_option_price_matches_the_textbook_example():
    # Hull, Options, Futures, and Other Derivatives, "The Black-Scholes-Merton Model".
    inputs = {
        "spot_price": 42,
        "strike_price": 40,
        "risk_free_rate": 0.1,
        "volatility": 0.2,
        "time_to_expiry": 0.5,
    }
    assert await _price(**inputs) == pytest.approx(4.76, abs=0.005)
    assert await _price(**inputs, option_type="put") == pytest.approx(0.81, abs=0.005)


async def test_default_option_is_an_at_the_money_call():
    assert await _price() == pytest.approx(7.9656, abs=1e-4)


@pytest.mark.parametrize("spot", [60, 100, 150])
async def test_put_call_parity(spot: float):
    inputs = {
        "spot_price": spot,
        "strike_price": 100,
        "risk_free_rate": 0.03,
        "volatility": 0.35,
        "time_to_expiry": 2,
    }
    call = await _price(**inputs)
    put = await _price(**inputs, option_type="put")
    assert call - put == pytest.approx(spot - 100 * math.exp(-0.06))
    assert call >= max(spot - 100 * math.exp(-0.06), 0)
    assert put > 0


@pytest.mark.parametrize(
    "inputs",
    [
        {"volatility": 0},
        {"spot_price": -1},
        {"time_to_expiry": 0},
        {"strike_price": 0},
        {"option_type": "straddle"},
        {"volatility": float("nan")},
        {"spot_price": float("inf")},
        {"time_to_expiry": float("inf")},
        {"risk_free_rate": float("nan")},
    ],
)
async def test_invalid_option_inputs_are_refused(inputs):
    response = await make_prediction(inputs, "financial_option")
    assert response.prediction == "error"
    assert response.confidence == 0.0


def test_ollama_address_and_model_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    monkeypatch.setenv("OLLAMA_DEFAULT_MODEL", "synthetic-model")
    monkeypatch.setattr("app.services.ai_service.settings", Settings(_env_file=None))
    service = LocalAIService()
    assert service.ollama_base_url == "http://ollama:11434"
    assert service.default_model == "synthetic-model"


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (200, {"response": " Model answer "}),
        (200, {"response": "  \n"}),
        (200, {}),
        (503, {}),
    ],
)
async def test_chat_names_the_source_of_its_answer(status: int, body: dict):
    async def generate(_request: web.Request) -> web.Response:
        return web.json_response(body, status=status)

    application = web.Application()
    application.router.add_post("/api/generate", generate)
    async with TestServer(application, host="127.0.0.1") as server:
        service = LocalAIService()
        service.ollama_base_url = str(server.make_url("")).rstrip("/")
        response = await service.chat_with_resume("education")
    if body.get("response", "").strip():
        assert response.message == "Model answer"
        assert "local_llm" in (response.sources or [])
    else:
        assert response.message == service._fallback_response("education")
        assert response.sources == ["resume", "fallback"]
        assert response.confidence < 0.85


def test_allowed_origins_are_literal_and_work():
    from app.core.config import settings

    with TestClient(app) as client:
        for origin in settings.ALLOWED_ORIGINS:
            assert "*" not in origin
            response = client.options(
                "/api/health",
                headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
            )
            assert response.headers["access-control-allow-origin"] == origin
