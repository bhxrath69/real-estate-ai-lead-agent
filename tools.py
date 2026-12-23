"""Tool definitions (JSON schemas), validation, and dispatch.

Design rules:
- The caller's phone number is bound by the server (the session), never taken from model arguments.
  The model cannot book or read another lead's record.
- Every failure returns a JSON error object. Nothing raises into the agent loop.
"""
import json

import db

# Set once at startup by ui.py. None means the brochure was not loaded.
KB = None


def set_kb(kb):
    global KB
    KB = kb


# ---------- schemas sent to the model ----------

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "search_project_info",
        "description": "Search the project brochure. Use for every question about the project. Answer only from the results.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "A standalone English search query."}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "get_lead",
        "description": "Fetch the current caller's lead record.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "save_qualification",
        "description": "Save what the caller has told you about budget, timeline and purpose.",
        "parameters": {"type": "object", "properties": {
            "budget": {"type": "string"},
            "timeline": {"type": "string"},
            "purpose": {"type": "string", "enum": ["own_use", "investment", "unknown"]}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "check_slots",
        "description": "List site-visit slots that still have seats, for the next N days (1-7).",
        "parameters": {"type": "object", "properties": {
            "days_ahead": {"type": "integer", "minimum": 1, "maximum": 7}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "book_visit",
        "description": "Book a site visit in a slot from check_slots. Only call after the caller confirms the slot.",
        "parameters": {"type": "object", "properties": {
            "slot_id": {"type": "integer"}},
            "required": ["slot_id"]}}},
    {"type": "function", "function": {
        "name": "send_brochure",
        "description": "Queue the project brochure to the caller.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "update_lead_disposition",
        "description": (
            "Save the caller's explicitly stated next-step preference. Use CALL_AGAIN only when the caller asks for a later callback or agrees to one; "
            "use DO_NOT_CALL only when the caller explicitly asks to stop/remove future calls; use CONTACT_SALES only when the caller asks for or agrees to sales-team follow-up. "
            "Never use CONTACT_SALES merely because a brochure question is unanswered. For CALL_AGAIN, include callback_at only when the caller gave a date/time; never invent one."
        ),
        "parameters": {"type": "object", "properties": {
            "disposition": {"type": "string", "enum": ["CALL_AGAIN", "DO_NOT_CALL", "CONTACT_SALES"]},
            "reason": {"type": "string"},
            "callback_at": {"type": "string", "description": "Callback date and time in the format YYYY-MM-DD HH:MM, only if the caller gave one."}},
            "required": ["disposition", "reason"]}}},
    {"type": "function", "function": {
        "name": "transfer_to_human",
        "description": "Hand the current conversation to a human immediately when the caller explicitly asks to speak to a person or a complaint needs human attention. Do not use merely because a brochure question is unanswered or because the caller asks about price; first offer a sales follow-up and record CONTACT_SALES only if the caller agrees.",
        "parameters": {"type": "object", "properties": {
            "reason": {"type": "string"}},
            "required": ["reason"]}}},
]

SCHEMA_BY_NAME = {t["function"]["name"]: t["function"] for t in TOOL_SCHEMAS}


# ---------- handlers: each takes the server-bound phone plus model arguments ----------

def _lead_error(phone):
    return None if db.get_lead(phone) else {"ok": False, "error": "unknown_lead"}


def _search_project_info(phone, query):
    if KB is None:
        return {"ok": False, "error": "knowledge_base_unavailable"}
    return {"ok": True, "results": KB.search(query)}


def _get_lead(phone):
    lead = db.get_lead(phone)
    return {"ok": True, "lead": lead} if lead else {"ok": False, "error": "unknown_lead"}



def _save_qualification(phone, budget=None, timeline=None, purpose=None):
    err = _lead_error(phone)
    if err:
        return err

    db.update_qualification(
        phone,
        budget=budget,
        timeline=timeline,
        purpose=purpose,
    )

    # Return the updated record so the agent can verify what was saved.
    updated_lead = db.get_lead(phone)

    return {
        "ok": True,
        "saved": {
            "budget": updated_lead["budget"],
            "timeline": updated_lead["timeline"],
            "purpose": updated_lead["purpose"],
        },
    }



def _check_slots(phone, days_ahead=7):
    return {"ok": True, "slots": db.open_slots(days_ahead)}



def _book_visit(phone, slot_id):
    err = _lead_error(phone)
    if err:
        return err

    result = db.book_visit(phone, slot_id)

    # Return the exact date/time from the database.
    if result.get("ok"):
        return {
            "ok": True,
            "slot_id": result["slot_id"],
            "starts_at": result["starts_at"],
        }

    return result




def _send_brochure(phone):
    err = _lead_error(phone)
    if err:
        return err

    # An opted-out lead must not receive any further outbound contact.
    if db.get_lead(phone).get("disposition") == "DO_NOT_CALL":
        return {"ok": False, "error": "do_not_call", "message": "This lead has opted out of calls."}

    db.queue_outbox(phone, "brochure")

    return {
        "ok": True,
        "queued": True,
        "delivery_status": "queued",
        "message": "Brochure request has been queued for sending.",
    }



def _update_lead_disposition(phone, disposition, reason, callback_at=None):
    return db.set_lead_disposition(
        phone, disposition=disposition, reason=reason, callback_at=callback_at
    )


def _transfer_to_human(phone, reason):
    err = _lead_error(phone)
    if err:
        return err
    db.add_handoff(phone, reason)
    return {"ok": True, "transferred": True}


HANDLERS = {
    "search_project_info": _search_project_info,
    "get_lead": _get_lead,
    "save_qualification": _save_qualification,
    "check_slots": _check_slots,
    "book_visit": _book_visit,
    "send_brochure": _send_brochure,
    "update_lead_disposition": _update_lead_disposition,
    "transfer_to_human": _transfer_to_human,
}


# ---------- validation and dispatch ----------

def _error(code, message):
    return json.dumps({"ok": False, "error": code, "message": message})


def _validate(args, schema):
    """Minimal JSON-schema check: required keys, unknown keys, types, enums, ranges."""
    props = schema.get("properties", {})
    for key in schema.get("required", []):
        if key not in args:
            return f"missing required argument '{key}'"
    for key, value in args.items():
        if key not in props:
            return f"unexpected argument '{key}'"
        spec = props[key]
        if spec["type"] == "integer":
            if not isinstance(value, int) or isinstance(value, bool):
                return f"'{key}' must be an integer"
        elif spec["type"] == "string":
            if not isinstance(value, str):
                return f"'{key}' must be a string"
        if "enum" in spec and value not in spec["enum"]:
            return f"'{key}' must be one of {spec['enum']}"
        if "minimum" in spec and value < spec["minimum"]:
            return f"'{key}' must be >= {spec['minimum']}"
        if "maximum" in spec and value > spec["maximum"]:
            return f"'{key}' must be <= {spec['maximum']}"
    return None


def dispatch(name, raw_arguments, phone):
    """Run one model-requested tool call. Always returns a JSON string."""
    handler = HANDLERS.get(name)
    if handler is None:
        return _error("unknown_tool", f"no tool named '{name}'")

    try:
        args = json.loads(raw_arguments or "{}")
    except json.JSONDecodeError as exc:
        return _error("bad_arguments", f"arguments are not valid JSON: {exc}")
    if not isinstance(args, dict):
        return _error("bad_arguments", "arguments must be a JSON object")

    problem = _validate(args, SCHEMA_BY_NAME[name]["parameters"])
    if problem:
        return _error("bad_arguments", problem)

    try:
        return json.dumps(handler(phone, **args), default=str)
    except Exception as exc:  # a tool bug must not crash the agent loop
        return _error("tool_error", str(exc))
