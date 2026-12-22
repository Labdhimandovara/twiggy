"""Trusted server-side order confirmation state machine (never LLM-assigned)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.database.models import AgentConversation, OrderConfirmation, User
from app.orders.confirmation import hash_confirmation_token

# Ambiguous or hedging tokens that MUST NEVER trigger order placement
_AMBIGUOUS_RE = re.compile(
    r"\b(maybe|perhaps|wait|hold\s*on|not\s*sure|change|modify|instead|except|but|later|cancel|no|nahi|mat|ruk)\b",
    re.IGNORECASE,
)

# Explicit unambiguous approval phrases (English + Hinglish/Hindi)
_EXPLICIT_APPROVAL_PATTERNS = (
    re.compile(r"^\s*(yes|yep|yeah|confirm|confirmed|approve|approved|proceed|go\s*ahead)\s*[!.]*\s*$", re.I),
    re.compile(r"^\s*(yes,?\s*)?(please\s+)?(place|confirm|submit)\s+(the\s+|my\s+)?order\s*[!.]*\s*$", re.I),
    re.compile(r"^\s*(ok|okay|sure|haan|ha|ji)\s*,?\s*(place|confirm|go\s*ahead|order\s*karo|kar\s*do)\s*[!.]*\s*$", re.I),
    re.compile(r"^\s*(haan|ha|theek\s*hai|sahi\s*hai)\s*(order\s*karo|place\s*karo|confirm\s*karo)?\s*[!.]*\s*$", re.I),
)


def is_unambiguous_approval(message: str) -> bool:
    """Return True only for short, unambiguous, unquoted customer approval messages."""
    text = (message or "").strip()
    if not text or len(text) > 120:
        return False
    # Reject quoted or injected text
    if any(q in text for q in ('"', "'", "`", "\n")):
        return False
    if _AMBIGUOUS_RE.search(text):
        return False
    return any(pat.match(text) for pat in _EXPLICIT_APPROVAL_PATTERNS)


def sync_confirmation_state(db: Session, conv: AgentConversation) -> str:
    """Synchronize persisted conversation confirmation_state against actual DB confirmation."""
    if not conv.pending_confirmation_id:
        if conv.confirmation_state in (
            "AWAITING_CONFIRMATION",
            "AWAITING_HIGH_VALUE_CONFIRMATION",
            "AUTHORIZED",
        ):
            conv.confirmation_state = "BROWSING"
        return conv.confirmation_state

    conf = db.get(OrderConfirmation, conv.pending_confirmation_id)
    now = datetime.now(timezone.utc)
    if conf is None or conf.user_id != conv.user_id:
        conv.pending_confirmation_id = None
        conv.confirmation_state = "BROWSING"
        return conv.confirmation_state

    if conf.consumed_at is not None:
        conv.confirmation_state = "ORDER_PLACED"
        return conv.confirmation_state

    if conf.invalidated_at is not None:
        conv.pending_confirmation_id = None
        conv.confirmation_state = "CART_READY"
        return conv.confirmation_state

    expires_at = conf.expires_at if conf.expires_at.tzinfo else conf.expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        conv.confirmation_state = "PREVIEW_EXPIRED"
        return conv.confirmation_state

    if conf.requires_high_value_confirm and (
        not conf.high_value_confirmed or conf.high_value_authorized_at is None
    ):
        conv.confirmation_state = "AWAITING_HIGH_VALUE_CONFIRMATION"
    elif conf.requires_high_value_confirm and conf.high_value_confirmed:
        conv.confirmation_state = "AUTHORIZED"
    else:
        conv.confirmation_state = "AWAITING_CONFIRMATION"
    return conv.confirmation_state


def validate_placement_authorization(
    db: Session,
    user: User,
    conv: AgentConversation,
    *,
    requested_confirmation_id: str | None,
    user_message: str,
    approved_confirmation_id: str | None,
) -> tuple[bool, str | None, str | None]:
    """Verify trusted server-side approval before allowing MCP place_order.

    Returns (allowed, error_code, error_message).
    """
    state = sync_confirmation_state(db, conv)

    if state == "PREVIEW_EXPIRED":
        return (
            False,
            "CONFIRMATION_EXPIRED",
            "The order preview has expired. Please generate a fresh preview_order and review it again.",
        )

    if state == "ORDER_PLACED":
        return (
            False,
            "CONFIRMATION_ALREADY_USED",
            "This preview confirmation was already used to place an order.",
        )

    if state not in ("AWAITING_CONFIRMATION", "AWAITING_HIGH_VALUE_CONFIRMATION", "AUTHORIZED"):
        return (
            False,
            "CONFIRMATION_REQUIRED",
            "Order placement requires calling preview_order first and waiting for explicit customer approval in a subsequent turn.",
        )

    if conv.pending_confirmation_id is None:
        return (
            False,
            "CONFIRMATION_REQUIRED",
            "No active preview confirmation exists for this conversation.",
        )

    conf = db.get(OrderConfirmation, conv.pending_confirmation_id)
    if conf is None or conf.user_id != user.id:
        return False, "CONFIRMATION_INVALID", "Confirmation does not belong to the authenticated user."

    if requested_confirmation_id and hash_confirmation_token(requested_confirmation_id) != conf.token_hash:
        return (
            False,
            "CONFIRMATION_INVALID",
            "Confirmation ID does not match the active preview for this conversation.",
        )

    if conf.requires_high_value_confirm and (
        not conf.high_value_confirmed or conf.high_value_authorized_at is None
    ):
        return (
            False,
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Orders above ₹2,000 (₹{conf.total_amount}) require explicit browser high-value authorization before placement.",
        )

    # Explicit frontend button approval OR conservative conversational approval
    button_approved = bool(
        approved_confirmation_id and hash_confirmation_token(approved_confirmation_id) == conf.token_hash
    )
    text_approved = is_unambiguous_approval(user_message)
    if not (button_approved or text_approved):
        return (
            False,
            "EXPLICIT_APPROVAL_REQUIRED",
            "Please ask the customer for explicit confirmation (e.g. clicking Confirm Order or replying 'Yes, place order').",
        )

    return True, None, None
