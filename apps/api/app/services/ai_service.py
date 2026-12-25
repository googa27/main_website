"""
AI service for portfolio website using local LLM (Ollama).

This service provides:
- Resume Q&A using local language models
- ML predictions and visualizations
- Free, self-hosted AI capabilities
"""

import logging
import math
from pathlib import Path
from statistics import NormalDist
from typing import Any

import aiohttp

from app.core.config import settings
from app.schemas.ai import (
    ChatMessage,
    ChatResponse,
    PredictionResponse,
    VisualizationResponse,
)
from app.schemas.cv import CVProfile

logger = logging.getLogger(__name__)


def black_scholes_price(
    *,
    spot: float,
    strike: float,
    rate: float,
    volatility: float,
    time_to_expiry: float,
    option_type: str,
) -> float:
    """Price a European option on an asset without dividends."""
    if not all(map(math.isfinite, (spot, strike, rate, volatility, time_to_expiry))):
        raise ValueError("option inputs must be finite")
    if min(spot, strike, volatility, time_to_expiry) <= 0:
        raise ValueError(
            "spot_price, strike_price, volatility and time_to_expiry must be positive"
        )
    if option_type not in {"call", "put"}:
        raise ValueError("option_type must be call or put")
    sign = 1 if option_type == "call" else -1
    deviation = volatility * math.sqrt(time_to_expiry)
    discounted_strike = strike * math.exp(-rate * time_to_expiry)
    d1 = math.log(spot / discounted_strike) / deviation + deviation / 2
    cdf = NormalDist().cdf
    return sign * (
        spot * cdf(sign * d1) - discounted_strike * cdf(sign * (d1 - deviation))
    )


class LocalAIService:
    """Service for local AI capabilities using Ollama."""

    def __init__(self):
        """Initialize the local AI service."""
        self.ollama_base_url = settings.OLLAMA_BASE_URL
        self.default_model = settings.OLLAMA_DEFAULT_MODEL
        # This optional service uses the same public fixture as the CV endpoint.
        # Load at startup; restart the service after a checked-in profile refresh.
        profile_path = Path(__file__).resolve().parents[1] / "static/cv/cv_profile.json"
        self.profile = CVProfile.model_validate_json(
            profile_path.read_text(encoding="utf-8")
        )
        self.cv_context = self._load_cv_context()

    def _load_cv_context(self) -> str:
        """Use validated career data, excluding contact details from the prompt."""
        return self.profile.model_dump_json(
            exclude={"personal_info": {"phone", "email", "profile_picture_url"}}
        )

    async def _call_ollama(self, prompt: str, model: str | None = None) -> str | None:
        """Return the model's text, or None when Ollama gives no answer."""
        if model is None:
            model = self.default_model

        try:
            async with aiohttp.ClientSession() as session:
                payload = {
                    "model": model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.7, "top_p": 0.9, "max_tokens": 500},
                }

                async with session.post(
                    f"{self.ollama_base_url}/api/generate", json=payload, timeout=30
                ) as response:
                    if response.status == 200:
                        result = await response.json()
                        return result.get("response")
                    logger.error(f"Ollama API error: {response.status}")

        except TimeoutError:
            logger.warning("Ollama API timeout")
        except Exception as e:
            logger.error(f"Error calling Ollama: {e!s}")
        return None

    def _fallback_response(self, prompt: str) -> str:
        """Answer from the public profile when the local model is unavailable."""
        question = prompt.lower()
        profile = self.profile
        if any(word in question for word in ["education", "degree", "university"]):
            return (
                "Education: "
                + "; ".join(
                    f"{item.degree}, {item.institution}" for item in profile.education
                )
                + "."
            )
        if any(word in question for word in ["project", "portfolio"]):
            return "Selected projects: " + "\n".join(
                f"{item.name}: {item.description} {' '.join(item.highlights)} {item.url}"
                for item in profile.projects
            )
        if any(word in question for word in ["skills", "technologies", "programming"]):
            return (
                "Technical background: "
                + "; ".join(
                    f"{skill.name} ({skill.level.value})"
                    for group in type(profile.skills).model_fields
                    for skill in getattr(profile.skills, group)
                )
                + "."
            )
        if any(word in question for word in ["experience", "work", "job"]):
            roles = profile.experience[:4]
            return "Recent experience: " + "\n".join(
                f"{role.position}, {role.company}: {role.description}" for role in roles
            )
        return profile.personal_info.summary

    async def chat_with_resume(
        self, message: str, conversation_history: list[ChatMessage] | None = None
    ) -> ChatResponse:
        """Answer from the local LLM, or from the public profile without it."""
        context = self.cv_context
        if conversation_history:
            recent_context = "\n".join(
                f"User: {msg.message}\nAssistant: {msg.response}"
                for msg in conversation_history[-3:]
            )
            context += f"\n\nRecent conversation:\n{recent_context}"

        prompt = f"""You are an AI assistant helping people learn about Cristobal Cortinez Duhalde's background and experience. 

Context about Cristobal:
{context}

User question: {message}

Please provide a helpful, accurate response based on Cristobal's background. Be conversational but professional. If asked about something not in the context, politely say you don't have that information.

Response:"""

        answer = await self._call_ollama(prompt)
        if answer and (text := answer.strip()):
            return ChatResponse(
                message=text,
                confidence=0.85,
                sources=["resume", "experience", "projects", "local_llm"],
            )
        return ChatResponse(
            message=self._fallback_response(message),
            confidence=0.7,
            sources=["resume", "fallback"],
        )

    async def make_prediction(
        self, input_data: dict, model_type: str
    ) -> PredictionResponse:
        """Make ML predictions using local models or simulations."""
        try:
            if model_type == "linear_regression":
                # Simple linear regression simulation
                x = input_data.get("x", 0)
                prediction = 2 * x + 1  # y = 2x + 1
                confidence = 0.85
                explanation = "Linear regression model: y = 2x + 1"

            elif model_type == "classification":
                # Simple classification simulation
                features = input_data.get("features", [0, 0])
                prediction = "class_a" if sum(features) > 0 else "class_b"
                confidence = 0.78
                explanation = "Binary classification based on feature sum"

            elif model_type == "financial_option":
                option_type = input_data.get("option_type", "call")
                prediction = black_scholes_price(
                    spot=input_data.get("spot_price", 100),
                    strike=input_data.get("strike_price", 100),
                    rate=input_data.get("risk_free_rate", 0.0),
                    volatility=input_data.get("volatility", 0.2),
                    time_to_expiry=input_data.get("time_to_expiry", 1.0),
                    option_type=option_type,
                )
                confidence = 1.0
                explanation = (
                    f"Black-Scholes price of a European {option_type} without "
                    "dividends; exact only under the model's assumptions"
                )

            else:
                prediction = "unknown"
                confidence = 0.5
                explanation = f"Unknown model type: {model_type}"

            return PredictionResponse(
                prediction=prediction,
                confidence=confidence,
                model_info={
                    "type": model_type,
                    "version": "1.0",
                    "explanation": explanation,
                    "local_model": True,
                },
            )

        except Exception as e:
            logger.error(f"Error in make_prediction: {e!s}")
            return PredictionResponse(
                prediction="error",
                confidence=0.0,
                model_info={"type": model_type, "version": "1.0", "error": str(e)},
            )

    async def create_visualization(
        self, data: dict, chart_type: str, options: dict | None = None
    ) -> VisualizationResponse:
        """Create data visualizations with sample data or real data processing."""
        try:
            if chart_type == "line_chart" and "data" in data:
                # Process real data for line chart
                chart_data = {
                    "labels": [str(i) for i in range(len(data["data"]))],
                    "datasets": [
                        {
                            "label": data.get("label", "Data"),
                            "data": data["data"],
                            "borderColor": "#3B82F6",
                            "backgroundColor": "rgba(59, 130, 246, 0.1)",
                        }
                    ],
                }

            elif chart_type == "bar_chart" and "data" in data:
                # Process real data for bar chart
                chart_data = {
                    "labels": [str(i) for i in range(len(data["data"]))],
                    "datasets": [
                        {
                            "label": data.get("label", "Data"),
                            "data": data["data"],
                            "backgroundColor": [
                                "#3B82F6",
                                "#8B5CF6",
                                "#06B6D4",
                                "#10B981",
                                "#F59E0B",
                            ],
                        }
                    ],
                }

            elif chart_type == "scatter_plot" and "x" in data and "y" in data:
                # Process real data for scatter plot
                chart_data = {
                    "datasets": [
                        {
                            "label": data.get("label", "Data Points"),
                            "data": [
                                {"x": x, "y": y} for x, y in zip(data["x"], data["y"])
                            ],
                            "backgroundColor": "#3B82F6",
                            "pointRadius": 6,
                        }
                    ]
                }

            else:
                # Fallback to sample data
                chart_data = {
                    "labels": ["A", "B", "C", "D", "E"],
                    "datasets": [
                        {
                            "label": "Sample Data",
                            "data": [10, 20, 15, 25, 18],
                            "backgroundColor": [
                                "#3B82F6",
                                "#8B5CF6",
                                "#06B6D4",
                                "#10B981",
                                "#F59E0B",
                            ],
                        }
                    ],
                }

            return VisualizationResponse(
                chart_data=chart_data,
                chart_type=chart_type,
                options=options or {"responsive": True, "maintainAspectRatio": False},
            )

        except Exception as e:
            logger.error(f"Error in create_visualization: {e!s}")
            # Return fallback visualization
            return VisualizationResponse(
                chart_data={
                    "labels": ["Error"],
                    "datasets": [
                        {"label": "Error", "data": [0], "backgroundColor": ["#EF4444"]}
                    ],
                },
                chart_type=chart_type,
                options={"responsive": True, "maintainAspectRatio": False},
            )

    async def check_ollama_status(self) -> dict[str, Any]:
        """Check if Ollama is running and available."""
        try:
            async with (
                aiohttp.ClientSession() as session,
                session.get(f"{self.ollama_base_url}/api/tags", timeout=5) as response,
            ):
                if response.status == 200:
                    models = await response.json()
                    return {
                        "status": "running",
                        "models": [model["name"] for model in models.get("models", [])],
                        "default_model": self.default_model,
                        "base_url": self.ollama_base_url,
                    }
                else:
                    return {"status": "error", "message": f"HTTP {response.status}"}
        except Exception as e:
            return {"status": "error", "message": str(e)}


# Global instance
ai_service = LocalAIService()


# Backward compatibility functions
async def chat_with_resume(
    message: str, conversation_history: list[ChatMessage] | None = None
) -> ChatResponse:
    """Chat with AI about resume and experience."""
    return await ai_service.chat_with_resume(message, conversation_history)


async def make_prediction(input_data: dict, model_type: str) -> PredictionResponse:
    """Make ML predictions."""
    return await ai_service.make_prediction(input_data, model_type)


async def create_visualization(
    data: dict, chart_type: str, options: dict | None = None
) -> VisualizationResponse:
    """Create data visualizations."""
    return await ai_service.create_visualization(data, chart_type, options)
