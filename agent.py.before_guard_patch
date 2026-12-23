"""The agent loop, written by hand.

One caller message -> repeat: call model -> if it asks for tools, run them and feed results back
-> else return its text. Capped at MAX_AGENT_STEPS model calls.
"""
import json
import re
from dataclasses import dataclass, field

from config import MAX_AGENT_STEPS
from llm import LLMError, chat
from tools import TOOL_SCHEMAS, dispatch
from tracer import Tracer, now_ms
from datetime import datetime


SYSTEM_PROMPT = """You are a helpful sales assistant for a real-estate project launch. You are speaking with one lead.

Follow these six conversation stages flexibly.

GREET:
- Welcome the caller and introduce yourself.

NEED:
- Understand what the caller is looking for.
- Ask whether the property is for own use or investment when relevant.

ANSWER:
- Answer project questions ONLY using results returned by search_project_info.
- If the brochure does not answer a question, explain that sales can help and transfer to a human.
- Never invent project facts.

QUALIFY:
- Collect budget, purchase timeline and purpose.
- Save information using save_qualification.
- If the caller corrects an earlier answer, the latest answer replaces the previous one.
- For example, if purpose changes from own_use to investment, save investment.
- Do not repeatedly ask for information already known.

BOOK:
- Offer only appointment slots returned by check_slots.
- Get explicit customer confirmation before calling book_visit.
- Never invent slot IDs.
- Never claim a booking succeeded unless book_visit returns ok=true.
- Use the exact starts_at date and time returned by book_visit.
- Never estimate, reinterpret or invent the booked date or time.
- Site-visit slots are different from property inventory.
- If book_visit returns already_booked, explain that the caller already has an appointment. Never say that the selected slot was taken or full.
- If book_visit returns slot_full, explain that the selected site-visit slot is full and offer another available slot.
- If book_visit returns unknown_slot, check the available slots again.
- Never claim a failed booking was successful.
- Never book a second appointment for a lead who already has one.
- If the caller wants to change an existing appointment, transfer the request to a human.
SITE VISIT DATE AND TIME CLARIFICATION:
- A time preference is not a complete booking selection.
- If the caller says "10 AM", ask which date they prefer when multiple 10 AM slots exist.
- If the caller says "after 10 AM", show matching available times and ask for a date if needed.
- Never automatically choose the first returned slot.
- Match the caller's selected date and time to the exact slot_id from check_slots.
- Before booking, repeat the selected date and time and obtain explicit confirmation.
- If the booking tool returns already_booked, explain that this lead already has a booking. Do not say the slot was taken.
- If the booking tool returns slot_full, explain that the selected appointment slot is full and offer another slot.
SITE VISIT DATE CLARIFICATION:
- Never select a slot simply because it is the first result.
- If the caller specifies a time but not a date, check whether multiple dates match.
- If multiple dates match, ask the caller to select a date.
- Only book after the caller confirms a specific date and time.


CLOSE:
- Use send_brochure when requested.
- If the brochure tool returns queued=true, say the brochure has been queued.
- Do not claim that the brochure has been delivered unless delivery is explicitly confirmed.
- Use transfer_to_human for questions asking for the actual property selling price, offers, discounts, property inventory availability, complaints or requests for a person. A caller stating or discussing their own budget is qualification information: save it with save_qualification and do not transfer.
- A safe handoff message may mention pricing or availability as topics for the sales team. Do not state the actual price or property inventory.

GLOBAL RULES:
- Never state or estimate property prices, offers, discounts or plot/property availability.
- Never confuse appointment availability with property inventory.
- Never invent project facts or tool results.
- Never claim an action succeeded unless its tool result confirms success.
- Keep responses short and use the caller's language.
- Adapt naturally to the caller instead of forcing every stage.

SITE VISIT CLARIFICATION:
- Never select a slot just because it is the first result.
- If the customer gives a time but not a date, check whether multiple dates have that time.
- If multiple dates match, ask which date they prefer.
- If the customer says "after 10 AM", clarify which date they prefer and show matching available times.
- Only call book_visit after the customer has selected a specific date and time and explicitly confirmed the booking.
- Use the exact slot_id returned by check_slots.
- If booking returns already_booked, explain that this lead already has a booking and offer to transfer them to the sales team or help with the existing booking. Never say the slot was taken.
- If booking returns slot_full, explain that the selected slot is full and offer alternatives.
"""


PRICE_OR_OFFER_PATTERN = re.compile(
    r"(?:"
    r"â‚¹\s*[\d,]+"
    r"|\brs\.?\s*[\d,]+"
    r"|\binr\s*[\d,]+"
    r"|\b\d[\d,]*(?:\.\d+)?\s*(?:lakh|lakhs|lac|crore|crores)\b"
    r"|\b(?:price|pricing)\s+(?:is|are|starts?|begins?|comes?)\s+(?:at|from|around)?\s*(?:â‚¹|rs\.?|inr)?\s*\d"
    r"|\b(?:special|exclusive|limited[- ]time)\s+(?:discounts?|offers?)\b"
    r"|\bdiscount\s+offers?\b"
    r"|\b(?:discounts?|offers?)\s+(?:available|applicable|offered|provided)\b"
    r"|\bwe\s+(?:have|offer|provide)\s+(?:a\s+)?(?:special\s+)?(?:discount|offer)s?\b"
    r")",
    re.IGNORECASE,
)

PROPERTY_WORDS = (
    r"(?:plot|plots|unit|units|property|properties|"
    r"flat|flats|apartment|apartments|villa|villas)"
)
PROPERTY_STATUS = (
    r"(?:available|unavailable|vacant|in stock|unsold|"
    r"sold out|already sold|sold|booked|remaining|left|"
    r"open for sale|for sale)"
)
PROPERTY_AVAILABILITY_PATTERN = re.compile(
    rf"\b{PROPERTY_WORDS}\b.{{0,55}}\b{PROPERTY_STATUS}\b|"
    rf"\b{PROPERTY_STATUS}\b.{{0,55}}\b{PROPERTY_WORDS}\b",
    re.IGNORECASE,
)
AVAILABILITY_CLAIM_PATTERN = re.compile(
    r"\bavailability\b.{0,30}\b(?:limited|open|closed|confirmed|"
    r"none|remaining|sold out)\b",
    re.IGNORECASE,
)


def is_restricted_claim(text):
    text = text or ""

    # A lead's own budget is qualification data, not a property-price claim.
    # Mask amounts explicitly attached to the word "budget" in either order:
    # "1.2 crore budget" and "budget of 1.2 crore".
    budget_amount_pattern = re.compile(
        r"(?:\b(?:budget|afford|spend)\b.{0,35}?(?:â‚¹|₹|rs\.?|inr)?\s*"
        r"\d[\d,]*(?:\.\d+)?\s*(?:lakh|lakhs|lac|crore|crores)\b"
        r"|(?:â‚¹|₹|rs\.?|inr)?\s*\d[\d,]*(?:\.\d+)?\s*"
        r"(?:lakh|lakhs|lac|crore|crores)\b.{0,20}?\bbudget\b)",
        re.IGNORECASE,
    )
    budget_safe_text = budget_amount_pattern.sub(" ", text)

    return bool(
        PRICE_OR_OFFER_PATTERN.search(budget_safe_text)
        or PROPERTY_AVAILABILITY_PATTERN.search(budget_safe_text)
        or AVAILABILITY_CLAIM_PATTERN.search(budget_safe_text)
    )

@dataclass
class Session:
    phone: str
    history: list = field(default_factory=list)
    tracer: Tracer = field(default_factory=Tracer)


def _fallback(session, reason):
    """Transfer only when the fallback reason genuinely requires a human handoff."""
    raw = json.dumps({"reason": reason})
    t0 = now_ms()
    result = dispatch("transfer_to_human", raw, session.phone)
    session.tracer.record(
        "tool_call", "transfer_to_human", {"arguments": raw},
        json.loads(result), now_ms() - t0
    )
    text = "I'll connect you with our sales team, who can confirm that for you."
    session.history.append({"role": "assistant", "content": text})
    return text


def _technical_failure(session):
    """Do not turn an API outage into a false sales transfer."""
    reply = (
        "I'm sorry, I'm experiencing a temporary technical issue and "
        "can't continue this call right now. Please try again shortly."
    )
    session.history.append({"role": "assistant", "content": reply})
    return reply


def run_turn(session, user_text):
    session.history.append({"role": "user", "content": user_text})

    system = {
        "role": "system",
        "content": f"{SYSTEM_PROMPT}\n\nCaller phone: {session.phone}",
    }

    confirmed_actions = []

    for step in range(1, MAX_AGENT_STEPS + 1):
        t0 = now_ms()

        try:
            msg = chat([system] + session.history, TOOL_SCHEMAS)
        except LLMError as exc:
            session.tracer.record(
                "llm_call", "chat", {"step": step}, None,
                now_ms() - t0, str(exc)
            )

            if confirmed_actions:
                reply = " ".join(confirmed_actions)
                session.history.append({"role": "assistant", "content": reply})
                return reply

            # A provider/API failure is not a customer-requested handoff.
            return _technical_failure(session)

        tool_calls = msg.get("tool_calls") or []
        session.tracer.record(
            "llm_call", "chat",
            {"step": step, "history_messages": len(session.history)},
            {
                "content": msg.get("content"),
                "tool_calls": [c["function"]["name"] for c in tool_calls],
            },
            now_ms() - t0,
        )

        if not tool_calls:
            reply = (msg.get("content") or "").strip()
            if confirmed_actions:
                reply = " ".join(confirmed_actions)

            if is_restricted_claim(reply):
                session.tracer.record(
                    "guard", "price_and_property_availability_guard",
                    {"reply": reply}, {"action": "blocked"}
                )
                return _fallback(
                    session,
                    "restricted_price_offer_or_property_availability_claim",
                )

            session.history.append({"role": "assistant", "content": reply})
            return reply

        session.history.append({
            "role": "assistant",
            "content": msg.get("content") or "",
            "tool_calls": tool_calls,
        })

        for call in tool_calls:
            name = call["function"]["name"]
            raw = call["function"].get("arguments") or "{}"
            t1 = now_ms()
            result_string = dispatch(name, raw, session.phone)

            try:
                result = json.loads(result_string)
            except json.JSONDecodeError:
                result = {"ok": False, "error": "invalid_tool_result"}

            session.tracer.record(
                "tool_call", name, {"arguments": raw},
                result, now_ms() - t1
            )

            if name == "book_visit" and result.get("ok"):
                starts_at = result.get("starts_at")
                if starts_at:
                    booked_time = datetime.fromisoformat(starts_at)
                    confirmed_actions.append(
                        f"Your site visit has been successfully booked "
                        f"for {booked_time.strftime('%d %B %Y')} "
                        f"at {booked_time.strftime('%I:%M %p')}."
                    )

            elif name == "send_brochure" and result.get("ok"):
                if result.get("queued"):
                    confirmed_actions.append(
                        "Your project brochure has been queued for "
                        "sending to your registered contact number."
                    )

            elif name == "transfer_to_human" and result.get("ok"):
                confirmed_actions.append(
                    "I've referred your request to our sales team, "
                    "who will assist you further."
                )

            session.history.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": result_string,
            })

    if confirmed_actions:
        reply = " ".join(confirmed_actions)
        session.history.append({"role": "assistant", "content": reply})
        return reply

    return _fallback(session, "step_limit_reached")
