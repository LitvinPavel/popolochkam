"""Public FAQ endpoint powered by lightweight RAG + GigaChat."""

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from ..services.rag_service import (
    MAX_QUESTION_LEN,
    MIN_QUESTION_LEN,
    answer_faq_question,
    faq_daily_request_limiter,
    faq_rate_limiter,
)

router = APIRouter(tags=["public-faq"])


class FaqQuestionRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=MIN_QUESTION_LEN,
        max_length=MAX_QUESTION_LEN,
        description="Вопрос пользователя о приложении «По полочкам»",
    )


class FaqSourceOut(BaseModel):
    title: str
    section: str
    source: str


class FaqAnswerResponse(BaseModel):
    answer: str
    sources: list[FaqSourceOut]
    mode: str


def _extract_client_ip(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip() or "unknown"
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@router.post("", response_model=FaqAnswerResponse)
async def ask_public_faq(payload: FaqQuestionRequest, request: Request):
    client_ip = _extract_client_ip(request)
    if not faq_rate_limiter.allow(client_ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много вопросов подряд. Пожалуйста, подождите минуту.",
        )
    if not faq_daily_request_limiter.allow(client_ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Достигнут дневной лимит вопросов без входа. Войдите в аккаунт, чтобы продолжить.",
        )

    try:
        result = await answer_faq_question(payload.question, client_ip=client_ip)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return FaqAnswerResponse(**result)
