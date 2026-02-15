"""Wrapper around the OpenAI Python SDK using the Responses API."""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from basket_reco.config import settings
from basket_reco.schemas import GroupMealRequest
from basket_reco.utils.logging import get_logger

log = get_logger(__name__)

# JSON Schema for structured output (GroupMealRequest)
_GROUP_MEAL_REQUEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "raw_user_text": {"type": "string"},
        "currency": {"type": "string", "default": "EGP"},
        "total_budget": {"type": "integer"},
        "prefer_single_restaurant": {"type": "boolean"},
        "group_size": {"type": "integer"},
        "people": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "diet": {"type": "string", "enum": ["omnivore", "vegetarian", "vegan"]},
                    "avoid_allergens": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "strict_gluten_allergy": {"type": "boolean"},
                },
                "required": ["label", "diet", "avoid_allergens", "strict_gluten_allergy"],
                "additionalProperties": False,
            },
        },
        "category_plan": {
            "type": "object",
            "properties": {
                "mains": {"type": "integer"},
                "sides": {"type": "integer"},
                "drinks": {"type": "integer"},
                "desserts": {"type": "integer"},
            },
            "required": ["mains", "sides", "drinks", "desserts"],
            "additionalProperties": False,
        },
        "hard_constraints": {
            "type": "object",
            "properties": {
                "require_allergen_known": {"type": "boolean"},
            },
            "required": ["require_allergen_known"],
            "additionalProperties": False,
        },
        "soft_preferences": {
            "type": "object",
            "properties": {
                "cuisines": {
                    "anyOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "null"},
                    ],
                },
                "spicy_preference": {
                    "anyOf": [
                        {"type": "integer"},
                        {"type": "null"},
                    ],
                },
            },
            "required": ["cuisines", "spicy_preference"],
            "additionalProperties": False,
        },
    },
    "required": [
        "raw_user_text", "currency", "total_budget", "prefer_single_restaurant",
        "group_size", "people", "category_plan", "hard_constraints", "soft_preferences",
    ],
    "additionalProperties": False,
}


def _get_client() -> Any:
    """Lazily create an OpenAI client."""
    from openai import OpenAI
    return OpenAI(api_key=settings.OPENAI_API_KEY)


def parse_request(user_text: str) -> GroupMealRequest:
    """Use the LLM Planner to parse user text into GroupMealRequest."""
    from basket_reco.llm.prompts import PLANNER_SYSTEM, planner_user_prompt

    client = _get_client()
    response = client.responses.create(
        model=settings.OPENAI_MODEL_PLANNER,
        instructions=PLANNER_SYSTEM,
        input=planner_user_prompt(user_text),
        temperature=0,
        text={
            "format": {
                "type": "json_schema",
                "name": "group_meal_request",
                "schema": _GROUP_MEAL_REQUEST_SCHEMA,
                "strict": True,
            }
        },
    )

    raw_json = response.output_text
    log.info("Planner raw output: %s", raw_json[:500])

    try:
        data = json.loads(raw_json)
        req = GroupMealRequest(**data)
    except (json.JSONDecodeError, ValidationError) as e:
        log.warning("First parse failed (%s), retrying with repair prompt", e)
        req = _retry_parse(client, user_text, raw_json, str(e))

    return req


def _retry_parse(
    client: Any,
    user_text: str,
    bad_output: str,
    error_msg: str,
) -> GroupMealRequest:
    """Retry parsing with an auto-repair prompt."""
    from basket_reco.llm.prompts import PLANNER_SYSTEM

    repair_prompt = (
        f"The previous attempt to parse this meal request produced invalid JSON.\n"
        f"Original request: \"{user_text}\"\n"
        f"Previous output: {bad_output}\n"
        f"Error: {error_msg}\n\n"
        f"Please fix the output to match the schema exactly."
    )

    response = client.responses.create(
        model=settings.OPENAI_MODEL_PLANNER,
        instructions=PLANNER_SYSTEM,
        input=repair_prompt,
        temperature=0,
        text={
            "format": {
                "type": "json_schema",
                "name": "group_meal_request",
                "schema": _GROUP_MEAL_REQUEST_SCHEMA,
                "strict": True,
            }
        },
    )

    data = json.loads(response.output_text)
    return GroupMealRequest(**data)


def generate_explanation(
    system_prompt: str,
    user_prompt: str,
) -> str:
    """Use the LLM Explainer to generate a natural-language response."""
    client = _get_client()
    response = client.responses.create(
        model=settings.OPENAI_MODEL_EXPLAINER,
        instructions=system_prompt,
        input=user_prompt,
        temperature=0.2,
    )
    return response.output_text
