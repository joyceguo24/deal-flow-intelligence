"""Chat with a deal. Answers stream as server-sent events: `token` events while the answer
is written, then `citations` (checked against the stored sources), then `done`."""

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import AppSettings, ConversationDep, CurrentPrincipal, DealDep, TenantDb
from app.db import tenant_factory
from app.errors import ApiError, invalid
from app.models import Conversation, Message
from app.schemas.api import ConversationDetail, ConversationOut, MessageIn, MessageOut
from app.services.chat import ChatError, start_turn, within_rate_limit
from app.services.runs import over_budget

CHAT_BUDGET_MESSAGE = (
    "This firm's monthly model budget is used up. An admin can raise it in settings."
)

router = APIRouter(tags=["chat"])

# Set by tests to a scripted provider; None means the provider for LLM_MODE.
chat_provider_override = None


@router.post("/deals/{deal_id}/conversations", response_model=ConversationOut, status_code=201)
def new_conversation(deal: DealDep, db: TenantDb, principal: CurrentPrincipal):
    conversation = Conversation(
        firm_id=principal.firm_id, deal_id=deal.id, user_id=principal.user_id
    )
    db.add(conversation)
    db.commit()
    return conversation


@router.get("/deals/{deal_id}/conversations", response_model=list[ConversationOut])
def my_conversations(deal: DealDep, db: TenantDb, principal: CurrentPrincipal):
    return db.scalars(
        select(Conversation)
        .where(Conversation.deal_id == deal.id, Conversation.user_id == principal.user_id)
        .order_by(Conversation.created_at.desc())
    ).all()


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation: ConversationDep, db: TenantDb):
    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at, Message.id)
    ).all()
    return ConversationDetail(
        **ConversationOut.model_validate(conversation).model_dump(),
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.post("/conversations/{conversation_id}/messages")
def ask(
    body: MessageIn,
    conversation: ConversationDep,
    db: TenantDb,
    principal: CurrentPrincipal,
    settings: AppSettings,
):
    if not within_rate_limit(db, principal.user_id, settings):
        raise ApiError(429, "You have sent too many messages this hour. Try again later.")
    if over_budget(db, principal.firm_id):
        raise ApiError(429, CHAT_BUDGET_MESSAGE)
    try:
        turn = start_turn(
            db,
            tenant_factory(principal.firm_id),
            conversation,
            body.content,
            settings,
            provider=chat_provider_override,
        )
    except ChatError as exc:
        raise invalid(str(exc)) from exc
    return StreamingResponse(
        turn.stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
