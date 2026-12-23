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

# ---- retrieval math and chunking ----
check("cosine of identical vectors is 1", abs(cosine([1, 2, 3], [1, 2, 3]) - 1.0) < 1e-9)
check("cosine of orthogonal vectors is 0", abs(cosine([1, 0], [0, 1])) < 1e-9)
check("cosine with zero vector is 0, not a crash", cosine([0, 0], [1, 1]) == 0.0)

words = " ".join(f"w{i}" for i in range(300))
chunks = chunk_fixed(words, size=120, overlap=30)
check("fixed chunking: 300 words -> 3 chunks", len(chunks) == 3)
check("fixed chunking: 30-word overlap", chunks[1].split()[:30] == chunks[0].split()[-30:])

# ---- tracer ----
t = Tracer()
t.record("llm_call", "chat", {}, {}, 1.0)
check("tracer assigns seq and kind", t.events[0]["seq"] == 1 and t.events[0]["kind"] == "llm_call")

print()
if all(RESULTS):
    print(f"ALL OFFLINE CHECKS PASSED ({len(RESULTS)}/{len(RESULTS)})")
else:
    print(f"{RESULTS.count(False)} CHECK(S) FAILED of {len(RESULTS)}")
raise SystemExit(0 if all(RESULTS) else 1)
