"""Local Gemini API usage & free-tier quota tracker (resets daily at 00:00 America/Los_Angeles)."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
import logging
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import AsyncSessionLocal, ensure_schema_initialized
from ..models import AiUsageEvent

logger = logging.getLogger(__name__)

PACIFIC_TZ = ZoneInfo("America/Los_Angeles")

# Free-tier limits seeded directly from Google AI Studio Rate Limits screenshot
MODEL_LIMITS: dict[str, dict[str, Any]] = {
    "gemini-4-hydrogen": {
        "display_name": "Gemini 4 Hydrogen",
        "category": "Текст / Чат",
        "rpm": 5,
        "tpm": 250_000,
        "rpd": 20,
    },
    "gemini-3.8-flash": {
        "display_name": "Gemini 3.8 Flash",
        "category": "Текст / Фолбэк",
        "rpm": 5,
        "tpm": 250_000,
        "rpd": 20,
    },
    "gemini-3.5-flash-lite": {
        "display_name": "Gemini 3.5 Flash Lite",
        "category": "Текст / Быстрый фолбэк",
        "rpm": 15,
        "tpm": 250_000,
        "rpd": 500,
    },
    "gemini-3.8-flash-lite-tts": {
        "display_name": "Gemini 3.8 Flash Lite TTS",
        "category": "Озвучка (основная)",
        "rpm": 3,
        "tpm": 10_000,
        "rpd": 10,
    },
    "gemini-3.8-flash-tts": {
        "display_name": "Gemini 3.8 Flash TTS",
        "category": "Озвучка (фолбэк)",
        "rpm": 3,
        "tpm": 10_000,
        "rpd": 10,
    },
}

DEFAULT_MODEL_ORDER = list(MODEL_LIMITS.keys())


def _pacific_day_bounds(now_utc: datetime | None = None) -> tuple[datetime, datetime, str]:
    now = now_utc or datetime.now(timezone.utc)
    now_pt = now.astimezone(PACIFIC_TZ)
    start_pt = datetime.combine(now_pt.date(), time.min, tzinfo=PACIFIC_TZ)
    next_pt = start_pt + timedelta(days=1)
    return (
        start_pt.astimezone(timezone.utc),
        next_pt.astimezone(timezone.utc),
        now_pt.date().isoformat(),
    )


async def record_ai_usage(
    model: str,
    operation: str = "chat",
    status_code: int = 200,
    usage_metadata: dict[str, Any] | None = None,
) -> None:
    """Persist a single Gemini API attempt without ever failing the caller."""
    try:
        meta = usage_metadata or {}
        prompt_tokens = int(meta.get("promptTokenCount") or 0)
        output_tokens = int(meta.get("candidatesTokenCount") or 0)
        total_tokens = int(meta.get("totalTokenCount") or (prompt_tokens + output_tokens))
        await ensure_schema_initialized()
        async with AsyncSessionLocal() as session:
            session.add(
                AiUsageEvent(
                    model=(model or "unknown").strip()[:96],
                    operation=(operation or "chat").strip()[:32],
                    status_code=int(status_code or 0),
                    prompt_tokens=max(0, prompt_tokens),
                    output_tokens=max(0, output_tokens),
                    total_tokens=max(0, total_tokens),
                )
            )
            await session.commit()
    except Exception:
        logger.debug("Failed to record AI usage event for %s", model, exc_info=True)


async def get_ai_usage_summary(db: AsyncSession) -> dict[str, Any]:
    await ensure_schema_initialized()
    now_utc = datetime.now(timezone.utc)
    day_start_utc, next_reset_utc, day_pt = _pacific_day_bounds(now_utc)
    minute_ago_utc = now_utc - timedelta(seconds=60)

    # Today's totals per model (exclude 429 from successful usage? Count all attempts that hit quota + track 429 separately)
    today_rows = (
        await db.execute(
            select(
                AiUsageEvent.model,
                func.count(AiUsageEvent.id).filter(AiUsageEvent.status_code == 200),
                func.count(AiUsageEvent.id).filter(AiUsageEvent.status_code == 429),
                func.coalesce(func.sum(AiUsageEvent.total_tokens), 0),
                func.max(AiUsageEvent.created_at),
            )
            .where(AiUsageEvent.created_at >= day_start_utc)
            .group_by(AiUsageEvent.model)
        )
    ).all()

    minute_rows = (
        await db.execute(
            select(
                AiUsageEvent.model,
                func.count(AiUsageEvent.id).filter(AiUsageEvent.status_code == 200),
                func.coalesce(func.sum(AiUsageEvent.total_tokens), 0),
            )
            .where(AiUsageEvent.created_at >= minute_ago_utc)
            .group_by(AiUsageEvent.model)
        )
    ).all()

    today_map = {
        m: {
            "rpd_used": int(ok_cnt or 0),
            "errors_429": int(err_cnt or 0),
            "tokens_today": int(tok or 0),
            "last_used_at": last_at.isoformat() if last_at else None,
        }
        for m, ok_cnt, err_cnt, tok, last_at in today_rows
    }
    minute_map = {
        m: {
            "rpm_used": int(ok_cnt or 0),
            "tpm_used": int(tok or 0),
        }
        for m, ok_cnt, tok in minute_rows
    }

    seen_models: list[str] = list(DEFAULT_MODEL_ORDER)
    for m in list(today_map.keys()):
        if m not in seen_models:
            seen_models.append(m)

    models_out: list[dict[str, Any]] = []
    for m in seen_models:
        spec = MODEL_LIMITS.get(m, {})
        t = today_map.get(m, {})
        mn = minute_map.get(m, {})
        rpm_limit = spec.get("rpm")
        tpm_limit = spec.get("tpm")
        rpd_limit = spec.get("rpd")
        rpd_used = int(t.get("rpd_used", 0))
        rpm_used = int(mn.get("rpm_used", 0))
        tpm_used = int(mn.get("tpm_used", 0))
        models_out.append(
            {
                "model": m,
                "display_name": spec.get("display_name", m),
                "category": spec.get("category", "Другое"),
                "rpm_used": rpm_used,
                "rpm_limit": rpm_limit,
                "tpm_used": tpm_used,
                "tpm_limit": tpm_limit,
                "rpd_used": rpd_used,
                "rpd_limit": rpd_limit,
                "rpd_remaining": max(0, rpd_limit - rpd_used) if isinstance(rpd_limit, int) else None,
                "tokens_today": int(t.get("tokens_today", 0)),
                "errors_429_today": int(t.get("errors_429", 0)),
                "last_used_at": t.get("last_used_at"),
            }
        )

    reset_in_sec = max(0, int((next_reset_utc - now_utc).total_seconds()))
    return {
        "window_date_pt": day_pt,
        "reset_at": next_reset_utc.isoformat(),
        "reset_in_sec": reset_in_sec,
        "models": models_out,
    }
