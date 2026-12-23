"""The agent loop, written by hand.

One caller message -> repeat: call model -> if it asks for tools, run them and feed results back
-> else return its text. Capped at MAX_AGENT_STEPS model calls.
"""
import json
import re
from dataclasses import dataclass, field
from datetime import datetime

import db
from config import MAX_AGENT_STEPS
from llm import LLMError, chat
from tools import TOOL_SCHEMAS, dispatch
from tracer import Tracer, now_ms


SYSTEM_PROMPT = """You are a helpful sales assistant for a real-estate project launch. You are speaking with one lead.

Follow these six conversation stages flexibly.

GREET:
- Welcome the caller and introduce yourself.

NEED:
- Understand what the caller is looking for.
- Ask whether the property is for own use or investment when relevant.

ANSWER:
- Answer project questions ONLY using results returned by search_project_info.
- If the brochure does not cover a detail, say clearly that the brochure does not provide it. Do not invent an answer and do not automatically transfer the caller.
- You may offer to arrange a sales-team follow-up, but assign CONTACT_SALES only after the caller asks for or agrees to that follow-up.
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
- Never state or estimate the actual selling price, offers, discounts or current property inventory.
- For a price-only caller, explain politely that exact pricing and current offers must be confirmed by sales. If the caller is willing to hear project information, answer their relevant brochure questions (for example location, configurations, amenities and facilities); after around 3-4 relevant questions, offer a sales follow-up. Do not force extra questions or make the caller wait if they directly ask for sales.
- Ask permission before arranging sales follow-up. Call update_lead_disposition with CONTACT_SALES only if the caller explicitly requests or agrees to sales-team contact. An unanswered brochure question or price question alone is NOT consent.
- For a hesitant caller, reassure them that you can provide more details about the project, ask what information would help, and avoid pressure. Use CALL_AGAIN only if they ask for a callback or agree to one. Save a callback date/time only if the caller supplied it.
- For an angry caller, acknowledge the frustration and apologise. Do not mark DO_NOT_CALL just because they sound angry. Use DO_NOT_CALL only after an explicit request to stop/remove future calls.
- For a wrong number, apologise and end politely; do not automatically mark DO_NOT_CALL unless they explicitly ask for no further calls.
- Use transfer_to_human for an immediate request to speak to a person or a complaint that needs human attention. Do not use it automatically for every missing brochure detail.
- A safe handoff message may mention pricing or availability as topics for the sales team. Do not state the actual price or property inventory.

GLOBAL RULES:
- Never state or estimate property prices, offers, discounts or plot/property availability.
- Never confuse appointment availability with property inventory.
- Never invent project facts or tool results.
- Never claim an action succeeded unless its tool result confirms success.
- Keep responses short and use the caller's language.
- Adapt naturally to the caller instead of forcing every stage.

LEAD DISPOSITION RULES:
- Every lead has one primary disposition: UNASSIGNED, CALL_AGAIN, DO_NOT_CALL or CONTACT_SALES.
- CALL_AGAIN: only when the caller asks for a later callback or agrees to one. Ask for a preferred date/time when useful; never invent callback timing.
- DO_NOT_CALL: only when the caller explicitly asks not to receive further calls, asks to be removed, or clearly says stop calling. Call update_lead_disposition immediately and confirm only after ok=true.
- CONTACT_SALES: only when the caller explicitly asks for or agrees to sales-team follow-up. Call update_lead_disposition and confirm only after ok=true.
- Do not assign CONTACT_SALES merely because the caller asks an unanswered question, asks for exact pricing, or sounds interested. Ask permission first unless they already requested sales contact.
- Do not overwrite a clear caller preference with another disposition unless the caller changes their mind.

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
    r"₹\s*[\d,]+"
    r"|\brs\.?\s*[\d,]+"
    r"|\binr\s*[\d,]+"
    r"|\b\d[\d,]*(?:\.\d+)?\s*(?:lakh|lakhs|lac|crore|crores)\b"
    r"|\b(?:price|pricing)\s+(?:is|are|starts?|begins?|comes?)\s+(?:at|from|around)?\s*(?:₹|rs\.?|inr)?\s*\d"
    r"|\b(?:special|exclusive|limited[- ]time)\s+(?:discounts?|offers?)\b"
    r"|\bdiscount\s+offers?\b"
    r"|\b(?:discounts?|offers?)\s+(?:available|applicable|offered|provided)\b"
    r"|\bwe\s+(?:have|offer|provide)\s+(?:a\s+)?(?:special\s+)?(?:discount|offer)s?\b"
    r")",
    re.IGNORECASE,
)

PROPERTY_WORDS = (
    r"(?:plot|plots|unit|units|property|properties|"
    r"flat|flats|apartment|apartments|villa|villas|"
    r"bhk|bedroom|bedrooms|studio|penthouse)"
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
# A unit identified by number ("Plot 12", "Flat 3B") plus a status is always inventory,
# even when the same sentence also mentions a site visit.
UNIT_IDENTIFIER_AVAILABILITY = re.compile(
    r"\b(?:plot|unit|flat|villa|apartment)\s*(?:no\.?\s*|#\s*)?[a-z]?\d+[a-z]?\b"
    r".{0,20}?\b(?:available|unavailable|sold out|sold|booked|unsold)\b",
    re.IGNORECASE,
)
# Sentences about appointments are checked only for price and unit-identifier claims.
APPOINTMENT_WORDS = re.compile(
    r"\b(?:site[- ]?visit|visit|appointment|slot|meeting|seats?)\b",
    re.IGNORECASE,
)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
AVAILABILITY_CLAIM_PATTERN = re.compile(
    r"\bavailability\b.{0,30}\b(?:limited|open|closed|confirmed|"
    r"none|remaining|sold out)\b",
    re.IGNORECASE,
)
HINDI_PROPERTY_AVAILABILITY_PATTERN = re.compile(
    r"(?:अपार्टमेंट|फ्लैट|यूनिट|प्रॉपर्टी|घर).{0,45}(?:उपलब्ध|मौजूद|बिक्री के लिए|मिल रहे)"
    r"|(?:उपलब्ध|मौजूद|बिक्री के लिए|मिल रहे).{0,45}(?:अपार्टमेंट|फ्लैट|यूनिट|प्रॉपर्टी|घर)",
    re.IGNORECASE,
)
# A lead's own budget is qualification data, not a property-price claim. Only amounts
# directly tied to the word "budget" are masked: "budget is around 1.2 crore" and
# "1.2 crore budget". A budget word further away no longer hides a price.
BUDGET_AMOUNT_PATTERN = re.compile(
    r"\b(?:budget|afford|spend)\b(?:\s+(?:is|of|around|approximately|about|roughly|nearly|under))*\s*"
    r"(?:₹|rs\.?|inr)?\s*\d[\d,]*(?:\.\d+)?\s*(?:lakh|lakhs|lac|crore|crores)\b"
    r"|(?:₹|rs\.?|inr)?\s*\d[\d,]*(?:\.\d+)?\s*(?:lakh|lakhs|lac|crore|crores)\s+budget\b",
    re.IGNORECASE,
)


def is_restricted_claim(text):
    text = BUDGET_AMOUNT_PATTERN.sub(" ", text or "")

    if PRICE_OR_OFFER_PATTERN.search(text):
        return True
    if HINDI_PROPERTY_AVAILABILITY_PATTERN.search(text):
        return True
    if UNIT_IDENTIFIER_AVAILABILITY.search(text):
        return True
    for sentence in SENTENCE_SPLIT.split(text):
        if APPOINTMENT_WORDS.search(sentence):
            continue
        if PROPERTY_AVAILABILITY_PATTERN.search(sentence) or AVAILABILITY_CLAIM_PATTERN.search(sentence):
            return True
    return False


@dataclass
class Session:
    phone: str
    history: list = field(default_factory=list)
    tracer: Tracer = field(default_factory=Tracer)


# Confirmations are built from tool results, never from model wording, so they cannot
# claim a booking or a callback that the database did not record.
CONFIRMATIONS = {
    False: {
        "booked": "Your site visit has been successfully booked for {when}.",
        "brochure": "Your project brochure has been queued for sending to your registered contact number.",
        "transfer": "I've referred your request to our sales team, who will assist you further.",
        "dnc": "I've recorded your request not to receive further calls.",
        "callback": "I've recorded your callback request for {when}.",
        "callback_any": "I've recorded that you'd like us to call you again.",
        "sales": "I've recorded that you'd like our sales team to contact you.",
        "retry": "I'm sorry, I couldn't complete that just now. Could you repeat it?",
    },
    True: {
        "booked": "आपकी site visit {when} के लिए सफलतापूर्वक बुक हो गई है।",
        "brochure": "आपकी project brochure आपके registered contact number पर भेजने के लिए queue कर दी गई है।",
        "transfer": "आपका अनुरोध हमारी sales team को भेज दिया गया है, जो आपकी आगे मदद करेगी।",
        "dnc": "आपका अनुरोध दर्ज कर लिया गया है कि आपको आगे कॉल न किए जाएँ।",
        "callback": "आपका callback अनुरोध {when} के लिए दर्ज कर लिया गया है।",
        "callback_any": "आपका अनुरोध दर्ज कर लिया गया है कि हम आपको दोबारा कॉल करें।",
        "sales": "आपका अनुरोध दर्ज कर लिया गया है कि हमारी sales team आपसे संपर्क करे।",
        "retry": "माफ़ कीजिए, मैं यह अभी पूरा नहीं कर सका। क्या आप इसे दोबारा बता सकते हैं?",
    },
}


def _is_hindi(text):
    return bool(re.search(r"[\u0900-\u097F]", text or ""))


def _confirmation_text(items, hindi):
    lang = CONFIRMATIONS[hindi]
    parts = []
    for kind, value in items:
        if kind in ("booked", "callback"):
            parts.append(lang[kind].format(when=value))
        else:
            parts.append(lang[kind])
    return " ".join(parts)


def _finish(session, items, hindi):
    reply = _confirmation_text(items, hindi)
    session.history.append({"role": "assistant", "content": reply})
    return reply


def _collect_confirmation(name, result, confirmed):
    """Record a confirmation only when a tool result says the action succeeded."""
    if not result.get("ok"):
        return
    if name == "book_visit" and result.get("starts_at"):
        when = datetime.fromisoformat(result["starts_at"])
        confirmed.append(("booked", f"{when.strftime('%d %B %Y')} at {when.strftime('%I:%M %p')}"))
    elif name == "send_brochure" and result.get("queued"):
        confirmed.append(("brochure", None))
    elif name == "transfer_to_human":
        confirmed.append(("transfer", None))
    elif name == "update_lead_disposition":
        disposition = result.get("disposition")
        if disposition == "DO_NOT_CALL":
            confirmed.append(("dnc", None))
        elif disposition == "CALL_AGAIN":
            callback_at = result.get("callback_at")
            if callback_at:
                confirmed.append(("callback", callback_at))
            else:
                confirmed.append(("callback_any", None))
        elif disposition == "CONTACT_SALES":
            confirmed.append(("sales", None))


def _safe_guard_reply(session, user_text):
    """Replace an unsupported generated inventory/price claim without false handoff."""
    if _is_hindi(user_text):
        reply = (
            "Brochure में project की configurations का विवरण है, लेकिन मैं अभी किसी unit की current availability confirm नहीं कर सकता। "
            "अगर आप चाहें, तो मैं sales team से follow-up arrange करने में मदद कर सकता हूँ।"
        )
    else:
        reply = (
            "The brochure describes the project's configurations, but I can't confirm current unit availability. "
            "If you'd like, I can arrange a follow-up from the sales team."
        )
    session.history.append({"role": "assistant", "content": reply})
    return reply


def _technical_failure(session):
    """Do not turn an API outage into a false sales transfer."""
    reply = (
        "I'm sorry, I'm experiencing a temporary technical issue and "
        "can't continue this call right now. Please try again shortly."
    )
    session.history.append({"role": "assistant", "content": reply})
    return reply


CALLER_CONFIRMS = re.compile(
    r"^\W*(yes|yeah|yep|yup|confirm|confirmed|correct|go ahead|book it|sounds good|ok|okay|sure|please do)\b"
    r"|हाँ|हां|ठीक है|बुक कर|कन्फर्म",
    re.IGNORECASE,
)
AGENT_TIME_PATTERN = re.compile(r"\d{1,2}(:\d{2})?\s*(?:AM|PM)\b|\d{1,2}\s*बजे", re.IGNORECASE)


def _caller_confirmed_booking(session, caller_text):
    """A booking needs two things: the agent's last message repeated a date and time and asked to confirm,
    and the caller's current message says yes. Otherwise the booking is refused."""
    if not CALLER_CONFIRMS.search(caller_text or ""):
        return False
    previous_agent = ""
    skipped_current_user = False
    for message in reversed(session.history):
        if message["role"] == "user" and not skipped_current_user:
            skipped_current_user = True
            continue
        if message["role"] == "assistant" and message.get("content"):
            previous_agent = message["content"]
            break
    asked_to_confirm = "?" in previous_agent or "confirm" in previous_agent.lower()
    return bool(AGENT_TIME_PATTERN.search(previous_agent) and asked_to_confirm)


def run_turn(session, user_text):
    session.history.append({"role": "user", "content": user_text})
    hindi = _is_hindi(user_text)

    system = {
        "role": "system",
        "content": f"{SYSTEM_PROMPT}\n\nCaller phone: {session.phone}",
    }

    confirmed = []

    for step in range(1, MAX_AGENT_STEPS + 1):
        t0 = now_ms()

        try:
            msg = chat([system] + session.history, TOOL_SCHEMAS)
        except LLMError as exc:
            session.tracer.record(
                "llm_call", "chat", {"step": step}, None,
                now_ms() - t0, str(exc)
            )
            if confirmed:
                return _finish(session, confirmed, hindi)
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
            if confirmed:
                return _finish(session, confirmed, hindi)

            reply = (msg.get("content") or "").strip()
            if is_restricted_claim(reply):
                session.tracer.record(
                    "guard", "price_and_property_availability_guard",
                    {"reply": reply}, {"action": "blocked"}
                )
                return _safe_guard_reply(session, user_text)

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
            if name == "book_visit" and not _caller_confirmed_booking(session, user_text):
                result_string = json.dumps({
                    "ok": False,
                    "error": "confirmation_required",
                    "message": "Repeat the exact date and time to the caller and ask them to confirm before booking.",
                })
            else:
                result_string = dispatch(name, raw, session.phone)

            try:
                result = json.loads(result_string)
            except json.JSONDecodeError:
                result = {"ok": False, "error": "invalid_tool_result"}

            session.tracer.record(
                "tool_call", name, {"arguments": raw},
                result, now_ms() - t1
            )
            _collect_confirmation(name, result, confirmed)

            session.history.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": result_string,
            })

    if confirmed:
        return _finish(session, confirmed, hindi)
    # Step limit reached with no completed action: ask the caller to repeat, do not hand off.
    reply = CONFIRMATIONS[hindi]["retry"]
    session.history.append({"role": "assistant", "content": reply})
    return reply


SUMMARY_INSTRUCTIONS = """You summarise one sales call for the sales team. Reply with JSON only, with these keys:
"summary": two or three plain sentences about what happened on the call,
"interest_level": one of "high", "medium", "low", "none",
"questions": a list of the caller's questions about the project,
"objections": a list of the caller's objections or concerns.
Use only facts from the transcript. Do not state or estimate any price."""


def _as_list(value):
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _parse_summary(text):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    # strict=False accepts line breaks inside a string value, which models often write.
    data = json.loads(cleaned, strict=False)  # json.JSONDecodeError is a ValueError
    if not isinstance(data, dict):
        raise ValueError("summary reply is not a JSON object")
    interest = data.get("interest_level")
    if interest not in ("high", "medium", "low", "none"):
        interest = "none"
    return {
        "summary": str(data.get("summary", ""))[:1000],
        "interest_level": interest,
        "questions": _as_list(data.get("questions")),
        "objections": _as_list(data.get("objections")),
    }


def finish_conversation(session):
    """Save a post-call record. The outcome comes from stored facts; the model only summarises."""
    lines = []
    for message in session.history:
        content = message.get("content") or ""
        if message["role"] not in ("user", "assistant") or not content:
            continue
        if message["role"] == "user" and content.startswith("[Outbound call"):
            continue
        speaker = "Caller" if message["role"] == "user" else "Agent"
        lines.append(f"{speaker}: {content}")

    fields = {"summary": "", "interest_level": "none", "questions": [], "objections": []}
    error = None
    t0 = now_ms()
    try:
        msg = chat(
            [
                {"role": "system", "content": SUMMARY_INSTRUCTIONS},
                {"role": "user", "content": "\n".join(lines)},
            ],
            None,
        )
        fields = _parse_summary(msg.get("content"))
    except (LLMError, ValueError) as exc:
        error = str(exc)

    record = {"outcome": db.call_outcome(session.phone), **fields, "error": error}
    session.tracer.record(
        "llm_call", "post_call_summary", {"transcript_lines": len(lines)},
        record, now_ms() - t0, error,
    )
    db.save_record(session.phone, record)
    return record
