import json
from typing import Any

from fastapi import HTTPException
from openai import OpenAI

from ..config import settings
from .historical import get_analytics, get_draws, get_catalog
from .verification import verify_analysis
from .advanced import get_temperature, get_distribution, get_relationships
from .advanced_verification import verify_advanced

SYSTEM_PROMPT = """You are the LottoTry AI Assistant. Answer questions using the user's LottoTry historical lottery database.
Use the provided read-only tools whenever a question asks about historical draws, frequencies, statistics, comparisons, or recent results. Statistical analytics tool results include a mandatory independent verification object. Use only the supplied analytics values, and explicitly report whether verification passed. If verification is FAIL or verified is false, do not present any statistics as verified and tell the user the analysis could not be validated. Never invent database results. If the user does not specify a lottery, use the lottery context supplied with the request. If the user does not specify a historical window, use the supplied window. Explain what data window you analyzed. Clearly distinguish main numbers from bonus/extra numbers. You may describe historical patterns, but never claim they predict future independent draws, improve jackpot odds, or guarantee winning numbers. If asked for predictions, explain the limitation and, if useful, provide a clearly labeled descriptive summary rather than a prediction. Keep answers clear and practical."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_lottery_analytics",
            "description": "Get descriptive statistics and main/bonus number frequencies from the most recent N historical draws for one supported lottery.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lottery_key": {"type": "string", "enum": [x["key"] for x in get_catalog()]},
                    "last_n": {"type": "integer", "minimum": 1, "maximum": 5000}
                },
                "required": ["lottery_key", "last_n"],
                "additionalProperties": False
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_recent_draws",
            "description": "Retrieve the most recent historical draw records for one supported lottery.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lottery_key": {"type": "string", "enum": [x["key"] for x in get_catalog()]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100}
                },
                "required": ["lottery_key", "limit"],
                "additionalProperties": False
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_number_temperature",
            "description": "Get verified hot, warm, neutral, and cold historical main-number frequency classifications for the recent N draws. Descriptive only, not predictive.",
            "parameters": {"type": "object", "properties": {"lottery_key": {"type": "string", "enum": [x["key"] for x in get_catalog()]}, "last_n": {"type": "integer", "minimum": 1, "maximum": 5000}}, "required": ["lottery_key", "last_n"], "additionalProperties": False}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_number_distribution",
            "description": "Get verified odd/even, low/high, number-band, and consecutive-pair distribution for recent historical draws.",
            "parameters": {"type": "object", "properties": {"lottery_key": {"type": "string", "enum": [x["key"] for x in get_catalog()]}, "last_n": {"type": "integer", "minimum": 1, "maximum": 5000}}, "required": ["lottery_key", "last_n"], "additionalProperties": False}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_number_relationships",
            "description": "Get verified most frequent co-occurring main-number pairs and triples from recent historical draws.",
            "parameters": {"type": "object", "properties": {"lottery_key": {"type": "string", "enum": [x["key"] for x in get_catalog()]}, "last_n": {"type": "integer", "minimum": 1, "maximum": 5000}, "top_k": {"type": "integer", "minimum": 1, "maximum": 100}}, "required": ["lottery_key", "last_n"], "additionalProperties": False}
        }
    }
]


def _run_tool(name: str, raw_arguments: str) -> dict[str, Any]:
    try:
        args = json.loads(raw_arguments or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="AI returned invalid tool arguments.") from exc

    if name == "get_lottery_analytics":
        key = str(args.get("lottery_key", "")).lower()
        last_n = max(1, min(int(args.get("last_n", 100)), 5000))
        verification = verify_analysis(key, last_n)
        if not verification.get("verified") or verification.get("status") != "PASS":
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Historical analytics failed independent verification. No statistics were sent to the AI model.",
                    "verification": verification,
                },
            )
        analytics = get_analytics(key, last_n)
        return {
            "verified": True,
            "verification": {
                "status": verification["status"],
                "draws_analyzed": verification["draws_analyzed"],
                "main_number_observations": verification["main_number_observations"],
                "draw_range": verification["draw_range"],
                "checks": verification["checks"],
                "note": verification["note"],
            },
            "analytics": analytics,
        }
    advanced_tools = {
        "get_number_temperature": ("temperature", get_temperature),
        "get_number_distribution": ("distribution", get_distribution),
        "get_number_relationships": ("relationships", get_relationships),
    }
    if name in advanced_tools:
        analysis_type, function = advanced_tools[name]
        key = str(args.get("lottery_key", "")).lower()
        last_n = max(1, min(int(args.get("last_n", 100)), 5000))
        top_k = max(1, min(int(args.get("top_k", 20)), 100))
        analysis = function(key, last_n, top_k) if analysis_type == "relationships" else function(key, last_n)
        verification = verify_advanced(key, last_n, analysis_type, top_k, analysis)
        if not verification.get("verified") or verification.get("status") != "PASS":
            raise HTTPException(status_code=409, detail={"message": f"{analysis_type.title()} analysis failed independent verification. No statistics were sent to the AI model.", "verification": verification})
        return {"verified": True, "verification": verification, "analysis": analysis}
    if name == "get_recent_draws":
        key = str(args.get("lottery_key", "")).lower()
        limit = max(1, min(int(args.get("limit", 20)), 100))
        return get_draws(key, limit=limit, offset=0)
    raise HTTPException(status_code=400, detail=f"Unsupported assistant tool: {name}")


def ask_assistant(message: str, history: list[dict[str, str]], lottery_key: str, last_n: int) -> dict[str, Any]:
    if not settings.deepseek_api_key:
        raise HTTPException(status_code=503, detail="DeepSeek API key is not configured. Add DEEPSEEK_API_KEY to backend/.env and restart the backend.")

    client = OpenAI(api_key=settings.deepseek_api_key, base_url=settings.deepseek_base_url, timeout=60.0)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT + f"\nCurrent dashboard context: lottery_key={lottery_key}; default historical window={last_n} draws."}
    ]
    for item in history[-8:]:
        role = item.get("role")
        content = item.get("content", "")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            messages.append({"role": role, "content": content[:4000]})
    messages.append({"role": "user", "content": message[:4000]})

    try:
        for _ in range(4):
            completion = client.chat.completions.create(
                model=settings.deepseek_model,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
                temperature=0.2,
            )
            assistant_message = completion.choices[0].message
            if not assistant_message.tool_calls:
                return {
                    "answer": assistant_message.content or "I couldn't generate a response. Please try again.",
                    "model": settings.deepseek_model,
                    "verification": {
                        "status": "PASS",
                        "message": "Statistical analytics were independently verified before being provided to the AI."
                    } if any(
                        item.get("role") == "tool" and '"verified": true' in str(item.get("content", "")).lower()
                        for item in messages
                    ) else None,
                }

            messages.append(assistant_message.model_dump(exclude_none=True))
            for tool_call in assistant_message.tool_calls:
                result = _run_tool(tool_call.function.name, tool_call.function.arguments)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result, default=str),
                })
        raise HTTPException(status_code=502, detail="The assistant exceeded the allowed number of data lookups. Please narrow your question.")
    except HTTPException:
        raise
    except Exception as exc:
        # Avoid returning API keys or provider request details to the browser.
        raise HTTPException(status_code=502, detail=f"DeepSeek request failed ({type(exc).__name__}). Check the backend terminal and DeepSeek API configuration.") from exc
