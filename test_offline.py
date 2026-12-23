"""Offline checks. No API keys, no model downloads. Run: python3 test_offline.py"""
import json
import os
import tempfile

# Point the DB at a temp file BEFORE importing modules that read config.
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

import db  # noqa: E402
import tools  # noqa: E402
from kb import chunk_fixed, cosine  # noqa: E402
from tracer import Tracer  # noqa: E402
import agent  # noqa: E402

RESULTS = []


def check(name, cond):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name)


def call(name, args, phone):
    return json.loads(tools.dispatch(name, args if isinstance(args, str) else json.dumps(args), phone))


# ---- database and booking ----
db.init_db()
leads = db.list_leads()
check("20 fake leads seeded", len(leads) == 20)
phone = leads[0]["phone"]

slots = db.open_slots(7)
check("open slots exist", len(slots) >= 2)

# Double booking by the same lead is refused.
slot_a = slots[0]["id"]
check("first booking succeeds", call("book_visit", {"slot_id": slot_a}, phone).get("ok") is True)
check("same lead cannot book twice", call("book_visit", {"slot_id": slot_a}, phone).get("error") == "already_booked")

# Fill a slot until it refuses. Seats left = s, so the (s+1)th booking must fail.
slot_b = slots[1]["id"]
s = slots[1]["seats_left"]
results = [call("book_visit", {"slot_id": slot_b}, l["phone"]) for l in leads[2:2 + s + 1]]
check("seats fill, then slot_full", all(r["ok"] for r in results[:s]) and results[s].get("error") == "slot_full")

check("unknown slot id rejected", call("book_visit", {"slot_id": 999999}, leads[10]["phone"]).get("error") == "unknown_slot")

# ---- tool failure handling ----
check("unknown tool name", call("teleport", {}, phone).get("error") == "unknown_tool")
check("invalid JSON arguments", call("check_slots", "{oops", phone).get("error") == "bad_arguments")
check("missing required argument", call("book_visit", {}, phone).get("error") == "bad_arguments")
check("wrong argument type", call("book_visit", {"slot_id": "3"}, phone).get("error") == "bad_arguments")
check("extra argument blocked", call("book_visit", {"slot_id": 1, "phone": "+910000000099"}, phone).get("error") == "bad_arguments")
check("enum violation", call("save_qualification", {"purpose": "fun"}, phone).get("error") == "bad_arguments")
check("range violation", call("check_slots", {"days_ahead": 30}, phone).get("error") == "bad_arguments")
check("unknown lead", call("get_lead", {}, "+910000000099").get("error") == "unknown_lead")
check("no knowledge base loaded -> clean error", call("search_project_info", {"query": "x"}, phone).get("error") == "knowledge_base_unavailable")

# ---- Milestone 3: caller disposition and outbound suppression ----
callback_phone = leads[16]["phone"]
sales_phone = leads[17]["phone"]
dnc_phone = leads[18]["phone"]
callback_result = call(
    "update_lead_disposition",
    {"disposition": "CALL_AGAIN", "reason": "Caller requested a later callback", "callback_at": "2026-12-24 15:00"},
    callback_phone,
)
callback_lead = db.get_lead(callback_phone)
check("CALL_AGAIN disposition and callback time saved",
      callback_result.get("ok") is True
      and callback_lead.get("disposition") == "CALL_AGAIN"
      and callback_lead.get("callback_at") == "2026-12-24 15:00"
      and callback_lead.get("status") == "callback_requested")

sales_result = call(
    "update_lead_disposition",
    {"disposition": "CONTACT_SALES", "reason": "Caller agreed to a sales-team callback"},
    sales_phone,
)
sales_lead = db.dashboard_lead_detail(sales_phone)
check("CONTACT_SALES saves consent and creates sales handoff",
      sales_result.get("ok") is True
      and sales_lead.get("disposition") == "CONTACT_SALES"
      and sales_lead.get("status") == "sales_followup"
      and sales_lead.get("handoff_reason") == "Caller agreed to a sales-team callback")

# A question alone must not be encoded as sales consent: the tool's own schema tells the model this.
disposition_schema = tools.SCHEMA_BY_NAME["update_lead_disposition"]["description"]
check("disposition tool requires explicit caller preference",
      "only when the caller asks for or agrees" in disposition_schema
      and "Never use CONTACT_SALES merely" in disposition_schema)

bad_disposition = call(
    "update_lead_disposition",
    {"disposition": "MAYBE", "reason": "unclear"},
    callback_phone,
)
check("invalid disposition rejected", bad_disposition.get("error") == "bad_arguments")

unknown_disposition = call(
    "update_lead_disposition",
    {"disposition": "DO_NOT_CALL", "reason": "Caller asked to stop"},
    "+910000000099",
)
check("disposition update rejects unknown lead", unknown_disposition.get("error") == "unknown_lead")

dnc_result = call(
    "update_lead_disposition",
    {"disposition": "DO_NOT_CALL", "reason": "Caller explicitly asked us to stop calling"},
    dnc_phone,
)
check("DO_NOT_CALL is persisted", dnc_result.get("ok") is True and db.get_lead(dnc_phone).get("disposition") == "DO_NOT_CALL")
check("opted-out lead excluded from outbound choices",
      dnc_phone not in {lead["phone"] for lead in db.list_callable_leads()})
check("opted-out lead cannot book through tool",
      call("book_visit", {"slot_id": slots[0]["id"]}, dnc_phone).get("error") == "do_not_call")
check("repeated opt-out request is safe",
      call("update_lead_disposition", {"disposition": "DO_NOT_CALL", "reason": "Repeat request"}, dnc_phone).get("ok") is True)


# ---- new Milestone 1 checks: tool exception, fake-model loop, safety guard ----
original_get_lead = tools.HANDLERS["get_lead"]
def _raising_get_lead(_phone):
    raise RuntimeError("simulated database/tool failure")

tools.HANDLERS["get_lead"] = _raising_get_lead
try:
    failed_tool = call("get_lead", {}, phone)
    check("tool exception becomes structured tool_error", failed_tool.get("error") == "tool_error")
finally:
    tools.HANDLERS["get_lead"] = original_get_lead


# Fake model: first request get_lead, then return a final response.
fake_messages = [
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [{
            "id": "fake_call_1",
            "type": "function",
            "function": {"name": "get_lead", "arguments": "{}"},
        }],
    },
    {"role": "assistant", "content": "Hello! I found your lead record.", "tool_calls": []},
]
fake_call_count = {"value": 0}
original_chat = agent.chat

def fake_chat(_messages, _tools):
    index = fake_call_count["value"]
    fake_call_count["value"] += 1
    return fake_messages[index]

agent.chat = fake_chat
try:
    fake_session = agent.Session(phone=phone)
    fake_reply = agent.run_turn(fake_session, "Hello")
    fake_loop_ok = (
        fake_reply == "Hello! I found your lead record."
        and fake_call_count["value"] == 2
        and any(event["kind"] == "tool_call" and event["name"] == "get_lead"
                for event in fake_session.tracer.events)
    )
    check("agent loop dispatches fake tool call and returns final model reply", fake_loop_ok)
finally:
    agent.chat = original_chat


# Four-example guard check: three restricted claims, one permitted visit-slot statement.
check("guard blocks a price statement",
      agent.is_restricted_claim("The property price is ₹50 lakh.") is True)
check("guard blocks an offer statement",
      agent.is_restricted_claim("We have a special discount offer.") is True)
check("guard blocks plot availability",
      agent.is_restricted_claim("Plot 12 is available.") is True)
check("guard allows a lead budget before the word budget",
      agent.is_restricted_claim("Got it, a 1.2 crore budget for your own use.") is False)
check("guard allows a lead budget after the word budget",
      agent.is_restricted_claim("Your budget is around 1.2 crore.") is False)
check("guard still blocks an explicit property price",
      agent.is_restricted_claim("The property price is 1.2 crore.") is True)
check("guard allows a confirmed site-visit slot",
      agent.is_restricted_claim("The 10 AM site-visit slot is available.") is False)
check("guard blocks Hindi property availability claim",
      agent.is_restricted_claim("यहाँ 3 और 4 BHK प्रीमियम अपार्टमेंट्स उपलब्ध हैं।") is True)
check("guard safe replacement does not create a human handoff",
      "I can't confirm current unit availability" in agent._safe_guard_reply(
          agent.Session(phone=phone), "Do you have a 3 BHK available?"
      ))
check("agent prompt distinguishes hesitant callers and sales consent",
      "avoid pressure" in agent.SYSTEM_PROMPT
      and "only when the caller explicitly asks for or agrees" in agent.SYSTEM_PROMPT)

# ---- retrieval math and chunking ----
check("cosine of identical vectors is 1", abs(cosine([1, 2, 3], [1, 2, 3]) - 1.0) < 1e-9)
check("cosine of orthogonal vectors is 0", abs(cosine([1, 0], [0, 1])) < 1e-9)
check("cosine with zero vector is 0, not a crash", cosine([0, 0], [1, 1]) == 0.0)

words = " ".join(f"w{i}" for i in range(300))
chunks = chunk_fixed(words, size=120, overlap=30)
check("fixed chunking: 300 words -> 3 chunks", len(chunks) == 3)
check("fixed chunking: 30-word overlap", chunks[1].split()[:30] == chunks[0].split()[-30:])

# ---- backward-compatible SQLite migration ----
legacy_path = os.path.join(tempfile.mkdtemp(), "legacy.db")
old_db_path = db.DB_PATH
try:
    import sqlite3
    legacy_conn = sqlite3.connect(legacy_path)
    legacy_conn.execute("""CREATE TABLE leads (
        phone TEXT PRIMARY KEY, name TEXT NOT NULL, language TEXT, source_ad TEXT,
        budget TEXT, timeline TEXT, purpose TEXT, status TEXT NOT NULL DEFAULT 'new'
    )""")
    legacy_conn.commit()
    legacy_conn.close()
    db.DB_PATH = legacy_path
    db.init_db()
    migrated_columns = {row[1] for row in db.connect().execute("PRAGMA table_info(leads)").fetchall()}
    check("existing database receives disposition migration",
          {"disposition", "disposition_reason", "callback_at", "disposition_updated_at"}.issubset(migrated_columns))
finally:
    db.DB_PATH = old_db_path

# ---- tracer ----
t = Tracer()
t.record("llm_call", "chat", {}, {}, 1.0)
check("tracer assigns seq and kind", t.events[0]["seq"] == 1 and t.events[0]["kind"] == "llm_call")


# ---- hardening: sticky opt-out, callback validation, guard gaps, language, post-call record ----
def scripted_chat(replies):
    """Return a fake model that answers the nth call with replies[n] (last one repeats)."""
    state = {"i": 0}

    def _fake(_messages, _tools):
        index = min(state["i"], len(replies) - 1)
        state["i"] += 1
        return replies[index]
    return _fake


def text_reply(content):
    return {"role": "assistant", "content": content, "tool_calls": []}


def tool_reply(name, arguments):
    return {"role": "assistant", "content": None, "tool_calls": [{
        "id": f"call_{name}", "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }]}


sticky_phone = leads[19]["phone"]
call("update_lead_disposition", {"disposition": "DO_NOT_CALL", "reason": "Caller asked to stop"}, sticky_phone)
overwrite_sales = call("update_lead_disposition",
                       {"disposition": "CONTACT_SALES", "reason": "Caller agreed to sales contact"}, sticky_phone)
check("opt-out cannot be overwritten by CONTACT_SALES",
      overwrite_sales.get("error") == "opted_out"
      and db.get_lead(sticky_phone)["disposition"] == "DO_NOT_CALL"
      and sticky_phone not in {lead["phone"] for lead in db.list_callable_leads()})

overwrite_callback = call("update_lead_disposition",
                          {"disposition": "CALL_AGAIN", "reason": "Caller wants a callback"}, sticky_phone)
check("opt-out cannot be overwritten by CALL_AGAIN",
      overwrite_callback.get("error") == "opted_out" and db.get_lead(sticky_phone)["disposition"] == "DO_NOT_CALL")

check("opted-out lead receives no brochure", call("send_brochure", {}, sticky_phone).get("error") == "do_not_call")

check("invalid callback time rejected",
      call("update_lead_disposition",
           {"disposition": "CALL_AGAIN", "reason": "Caller wants a later call", "callback_at": "tomorrow evening"},
           callback_phone).get("error") == "invalid_callback_time")

# Guard gaps found in review.
check("guard blocks BHK availability", agent.is_restricted_claim("Our 3 BHK is available.") is True)
check("guard blocks a price hidden next to the word budget",
      agent.is_restricted_claim("The flat is 1.2 crore and fits your budget.") is True)
check("guard allows site-visit wording that mentions the property",
      agent.is_restricted_claim("Your site visit to the property is booked for 10 AM.") is False)
check("guard allows seat wording for a visit",
      agent.is_restricted_claim("Two seats left for the property visit on Monday.") is False)
check("guard blocks a numbered plot even inside a visit sentence",
      agent.is_restricted_claim("Plot 12 is available for a site visit.") is True)

# Caller language for canned confirmations: a real booking through run_turn with a Hindi message.
hindi_phone = leads[15]["phone"]
hindi_slot = db.open_slots(7)[0]["id"]
hindi_session = agent.Session(phone=hindi_phone)
agent.chat = scripted_chat([
    text_reply("आपकी visit 26 दिसंबर 2026 को 10 बजे के लिए बुक करूँ? कृपया confirm करें।"),
    tool_reply("book_visit", {"slot_id": hindi_slot}),
    text_reply("ok"),
])
try:
    agent.run_turn(hindi_session, "मुझे site visit बुक करनी है")
    hindi_reply = agent.run_turn(hindi_session, "हाँ, ठीक है")
finally:
    agent.chat = original_chat
check("Hindi caller gets a Hindi booking confirmation after saying yes",
      "सफलतापूर्वक बुक" in hindi_reply and db.get_lead(hindi_phone)["status"] == "visit_booked")

# Booking gate: a model that books straight after a request is stopped until the caller confirms.
gate_phone = leads[11]["phone"]
gate_slot = db.open_slots(7)[0]["id"]
gate_session = agent.Session(phone=gate_phone)
agent.chat = scripted_chat([
    tool_reply("book_visit", {"slot_id": gate_slot}),
    text_reply("Shall I book 24 December 2026 at 10:00 AM? Please confirm."),
    tool_reply("book_visit", {"slot_id": gate_slot}),
    text_reply("ok"),
])
try:
    early_reply = agent.run_turn(gate_session, "I'd like a site visit on 24 December at 10 AM")
    booked_too_early = db.connect().execute(
        "SELECT COUNT(*) FROM visits WHERE phone = ?", (gate_phone,)).fetchone()[0] > 0
    agent.run_turn(gate_session, "Yes, please confirm that booking")
finally:
    agent.chat = original_chat
check("booking is refused until the caller confirms a repeated date and time",
      not booked_too_early and "Shall I book" in early_reply
      and db.get_lead(gate_phone)["status"] == "visit_booked")

# Step limit with no completed action: retry message, no human handoff.
limit_phone = leads[13]["phone"]
agent.chat = scripted_chat([tool_reply("get_lead", {})])
try:
    limit_reply = agent.run_turn(agent.Session(phone=limit_phone), "Hello")
finally:
    agent.chat = original_chat
check("step limit asks the caller to repeat, without a handoff",
      limit_reply == agent.CONFIRMATIONS[False]["retry"]
      and db.dashboard_lead_detail(limit_phone).get("handoff_reason") is None)

# Post-call record: outcome comes from the database, summary from the model.
summary_phone = leads[14]["phone"]
summary_session = agent.Session(phone=summary_phone)
summary_session.history = [
    {"role": "user", "content": "[Outbound call connected. Greet the lead and state the purpose of the call.]"},
    {"role": "assistant", "content": "Hello, this is the project team."},
    {"role": "user", "content": "Is there a pool?"},
    {"role": "assistant", "content": "The brochure mentions a swimming pool."},
]
agent.chat = scripted_chat([text_reply(
    '```json\n{"summary": "Caller asked about the pool.", "interest_level": "medium", '
    '"questions": ["Is there a pool?"], "objections": []}\n```'
)])
try:
    saved = agent.finish_conversation(summary_session)
finally:
    agent.chat = original_chat
check("post-call record saved with outcome, interest and questions",
      saved["outcome"] == "undecided" and saved["interest_level"] == "medium"
      and saved["questions"] == ["Is there a pool?"] and saved["error"] is None
      and any(row["phone"] == summary_phone for row in db.latest_conversation_records()))

bad_session = agent.Session(phone=leads[12]["phone"])
bad_session.history = [{"role": "user", "content": "Hi"}]
agent.chat = scripted_chat([text_reply("this is not json")])
try:
    bad_record = agent.finish_conversation(bad_session)
finally:
    agent.chat = original_chat
check("malformed summary is still saved, with an error note",
      bad_record["error"] is not None and bad_record["interest_level"] == "none"
      and bad_record["outcome"] in {"visit_booked", "callback", "transferred", "not_interested", "undecided"})

# A summary with a raw line break inside a string value must still be saved (this broke two real records).
line_break_session = agent.Session(phone=leads[18]["phone"])
line_break_session.history = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}]
agent.chat = scripted_chat([text_reply('{"summary": "Caller asked about\nthe pool.", "interest_level": "low", '
                                       '"questions": ["Is there a pool?"], "objections": []}')])
try:
    line_break_record = agent.finish_conversation(line_break_session)
finally:
    agent.chat = original_chat
check("summary with a line break inside the text is saved, not blanked",
      line_break_record["error"] is None and "pool" in line_break_record["summary"]
      and line_break_record["interest_level"] == "low")

print()
if all(RESULTS):
    print(f"ALL OFFLINE CHECKS PASSED ({len(RESULTS)}/{len(RESULTS)})")
else:
    print(f"{RESULTS.count(False)} CHECK(S) FAILED of {len(RESULTS)}")
raise SystemExit(0 if all(RESULTS) else 1)
