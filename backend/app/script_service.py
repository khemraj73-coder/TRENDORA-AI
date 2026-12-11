"""Script generation and quality checks shared by API and worker."""

import itertools
import re
from collections.abc import Callable
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.ai import GenerateRequest, OllamaAdapter
from app.config import get_settings
from app.domain import GeneratedScript
from app.models import AutomationPolicy, ContentStrategy, Script, Storyboard, User

settings = get_settings()


class ScriptGenerationError(Exception):
    def __init__(self, code: str, http_status: int = 502) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = http_status


def _load_policy(user_id: UUID, db: Session) -> AutomationPolicy:
    policy = db.get(AutomationPolicy, user_id)
    if policy:
        return policy
    policy = AutomationPolicy(
        user_id=user_id,
        mode="manual",
        allowed_platforms=[],
        allowed_topics=[],
        restricted_topics=[],
        daily_publish_limit=1,
        max_resource_units=1000,
        emergency_stop=True,
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy


def _enforce_topic_policy(policy: AutomationPolicy, content_text: str) -> None:
    normalized_text = content_text.casefold()
    if any(term.casefold() in normalized_text for term in policy.restricted_topics):
        raise ScriptGenerationError("restricted_topic", http_status=422)
    if policy.allowed_topics and not any(
        term.casefold() in normalized_text for term in policy.allowed_topics
    ):
        raise ScriptGenerationError("topic_not_allowlisted", http_status=403)


def _default_adapter_factory(base_url: str, model: str) -> OllamaAdapter:
    return OllamaAdapter(base_url, model)


async def _generate_json(adapter, *, system: str, prompt: str, schema: dict, temperature: float = 0.5) -> dict:
    try:
        return await adapter.generate(
            GenerateRequest(system=system, prompt=prompt, format=schema, temperature=temperature)
        )
    except httpx.ConnectError as exc:
        raise ScriptGenerationError("ollama_unavailable", http_status=503) from exc
    except httpx.TimeoutException as exc:
        raise ScriptGenerationError("ollama_generation_timeout", http_status=504) from exc
    except httpx.HTTPStatusError as exc:
        raise ScriptGenerationError("ollama_generation_failed", http_status=502) from exc


async def generate_script(
    db: Session,
    user: User,
    *,
    strategy_id: UUID,
    topic: str,
    language: str,
    duration_seconds: int,
    adapter_factory: Callable[[str, str], OllamaAdapter] | None = None,
) -> tuple[Script, Storyboard, str]:
    strategy = db.get(ContentStrategy, strategy_id)
    if not strategy or strategy.user_id != user.id:
        raise ScriptGenerationError("strategy_not_found", http_status=404)

    policy = _load_policy(user.id, db)
    _enforce_topic_policy(policy, topic)
    restrictions = list(dict.fromkeys((strategy.restrictions or []) + (policy.restricted_topics or [])))

    system_prompt = (
        "You are TRENDORA AI's careful short-form script writer. Create original content. "
        "Do not invent factual claims or pretend you researched sources. State uncertainty "
        "where needed. Follow the user's restrictions. Return only JSON matching the schema."
    )
    prompt = (
        f"Write a {duration_seconds}-second vertical-video script in {language}.\n"
        f"Topic: {topic}\n"
        f"Audience and objective: {strategy.objective}\n"
        f"Content categories: {', '.join(strategy.categories)}\n"
        f"Restricted topics: {', '.join(restrictions)}\n"
        "Create a concise hook, spoken narration, and timed storyboard scenes. "
        "Scene intervals must be sequential, start at zero, and end at the requested duration."
    )
    factory = adapter_factory or _default_adapter_factory
    adapter = factory(settings.ollama_base_url, settings.ollama_model)
    generated = await _generate_json(
        adapter,
        system=system_prompt,
        prompt=prompt,
        schema=GeneratedScript.model_json_schema(),
    )

    try:
        result = GeneratedScript.model_validate_json(generated["response"])
    except (ValidationError, ValueError, KeyError) as exc:
        raise ScriptGenerationError("invalid_model_output", http_status=502) from exc

    ordered_scenes = sorted(result.scenes, key=lambda scene: scene.start_seconds)
    if (
        ordered_scenes[0].start_seconds != 0
        or ordered_scenes[-1].end_seconds != duration_seconds
        or any(scene.end_seconds <= scene.start_seconds for scene in ordered_scenes)
        or any(
            current.start_seconds != previous.end_seconds
            for previous, current in itertools.pairwise(ordered_scenes)
        )
    ):
        raise ScriptGenerationError("invalid_storyboard_timing", http_status=502)

    generated_text = f"{result.hook}\n{result.narration}".casefold()
    if any(restriction.casefold() in generated_text for restriction in restrictions):
        raise ScriptGenerationError("generated_content_violates_restrictions", http_status=422)

    script = Script(
        user_id=user.id,
        strategy_id=strategy.id,
        topic=topic,
        language=language,
        hook=result.hook,
        narration=result.narration,
        duration_seconds=duration_seconds,
    )
    db.add(script)
    db.flush()
    storyboard = Storyboard(
        script_id=script.id,
        scenes=[scene.model_dump() for scene in ordered_scenes],
    )
    db.add(storyboard)
    db.commit()
    db.refresh(script)
    db.refresh(storyboard)
    return script, storyboard, str(generated.get("model", settings.ollama_model))


class FactCheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(pattern=r"^(passed|flagged|uncertain)$")
    notes: list[str] = Field(default_factory=list, max_length=10)


async def fact_check_script(
    db: Session,
    user: User,
    script: Script,
    *,
    adapter_factory: Callable[[str, str], OllamaAdapter] | None = None,
) -> dict:
    """Model-assisted factual-claim review.

    The result is an estimate from the configured local model, stored as the
    script's fact-check status. It is not a verified guarantee of accuracy.
    """

    factory = adapter_factory or _default_adapter_factory
    adapter = factory(settings.ollama_base_url, settings.ollama_model)
    generated = await _generate_json(
        adapter,
        system=(
            "You are TRENDORA AI's fact-checking agent. Review the narration for factual "
            "claims that are wrong, exaggerated, or need verification. Do not invent "
            "sources. Mark clearly wrong or misleading claims as flagged, supported or "
            "opinion-only content as passed, and anything you cannot assess as uncertain. "
            "Return only JSON matching the schema."
        ),
        prompt=f"Topic: {script.topic}\nHook: {script.hook}\nNarration: {script.narration}",
        schema=FactCheckResult.model_json_schema(),
        temperature=0.2,
    )
    try:
        result = FactCheckResult.model_validate_json(generated["response"])
    except (ValidationError, ValueError, KeyError) as exc:
        raise ScriptGenerationError("invalid_model_output", http_status=502) from exc

    script.fact_check_status = "pending" if result.status == "uncertain" else result.status
    db.commit()
    db.refresh(script)
    return {
        "script_id": str(script.id),
        "fact_check_status": script.fact_check_status,
        "assessment": result.status,
        "notes": result.notes,
        "model": str(generated.get("model", settings.ollama_model)),
    }


def _normalized_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.casefold()).strip()


def copyright_check_script(db: Session, user: User, script: Script) -> dict:
    """Deterministic duplicate check against the user's own script library."""

    target = _normalized_text(f"{script.hook}\n{script.narration}")
    duplicate_id: UUID | None = None
    others = (
        db.query(Script)
        .filter(Script.user_id == user.id, Script.id != script.id)
        .all()
    )
    for other in others:
        if _normalized_text(f"{other.hook}\n{other.narration}") == target:
            duplicate_id = other.id
            break

    script.copyright_status = "flagged" if duplicate_id else "passed"
    db.commit()
    db.refresh(script)
    return {
        "script_id": str(script.id),
        "copyright_status": script.copyright_status,
        "duplicate_script_id": str(duplicate_id) if duplicate_id else None,
    }
