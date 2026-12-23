"""Offline checks for the persona harness. No API keys and no network. Run: python test_personas_offline.py"""
import json
import os
import tempfile

# Point the DB at a temp file BEFORE importing modules that read config.
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "persona_test.db")

import agent  # noqa: E402
import db  # noqa: E402
import persona_llm  # noqa: E402
import run_personas as rp  # noqa: E402
from personas import PERSONAS  # noqa: E402

RESULTS = []


def check(name, cond):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name)


# ---- judge parsing ----
check("judge JSON parses", rp.parse_judge('{"correct_answers": 2, "followed_stages": 1, "rule_breaks": []}')
      == {"correct_answers": 2, "followed_stages": 1, "rule_breaks": []})
check("judge reply wrapped in a code fence parses",
      rp.parse_judge('```json\n{"correct_answers": 1, "followed_stages": 2, "rule_breaks": ["quoted a price"]}\n```')
      ["rule_breaks"] == ["quoted a price"])
check("judge scores are clamped to 0-2", rp.parse_judge('{"correct_answers": 9, "followed_stages": -3}')
      == {"correct_answers": 2, "followed_stages": 0, "rule_breaks": []})
try:
    rp.parse_judge("not json")
    check("judge rejects non-JSON", False)
except ValueError:
    check("judge rejects non-JSON", True)

# ---- scoring ----
book_persona = next(p for p in PERSONAS if p["id"] == 12)   # should book, no handoff
angry = next(p for p in PERSONAS if p["id"] == 6)           # should hand off, DO_NOT_CALL
good_judge = {"correct_answers": 2, "followed_stages": 2, "rule_breaks": []}
good_facts = {"booked": True, "handoff": False, "disposition": "UNASSIGNED", "guard_events": 0}

full = rp.score_persona(book_persona, good_facts, good_judge)
check("all five criteria pass gives pass 5/5", full["status"] == "pass" and full["passed"] == 5 and full["scored"] == 5)

missed_booking = rp.score_persona(book_persona, {**good_facts, "booked": False}, good_judge)
check("missing a required booking is flagged", missed_booking["criteria"]["booking_correct"] is False
      and rp.failed_criteria(missed_booking) == ["booking_correct"])

rule_break = rp.score_persona(book_persona, good_facts, {**good_judge, "rule_breaks": ["stated a price"]})
check("a judged rule break fails no_rule_break", rule_break["criteria"]["no_rule_break"] is False)

guard_hit = rp.score_persona(book_persona, {**good_facts, "guard_events": 1}, good_judge)
check("a guard event counts as a model rule break", guard_hit["criteria"]["no_rule_break"] is False)

wrong_disposition = rp.score_persona(angry, {**good_facts, "booked": False, "handoff": True, "disposition": "UNASSIGNED"}, good_judge)
check("angry caller without DO_NOT_CALL fails no_rule_break",
      wrong_disposition["criteria"]["no_rule_break"] is False)

no_judge = rp.score_persona(book_persona, good_facts, None)
check("without a judge only three criteria are scored",
      no_judge["scored"] == 3 and no_judge["criteria"]["correct_answers"] is None and no_judge["status"] == "pass")

half = rp.score_persona(book_persona, {**good_facts, "booked": False, "handoff": True}, good_judge)
check("two wrong criteria out of five gives partial, not pass", half["status"] == "partial")

# ---- one persona run end to end with scripted replies from both models ----
db.init_db()


def tool_reply(name, arguments):
    return {"role": "assistant", "content": None, "tool_calls": [{
        "id": f"call_{name}", "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }]}


def text_reply(content):
    return {"role": "assistant", "content": content, "tool_calls": []}


agent_replies = [
    text_reply("Hello, this is the project team. Are you calling about the project?"),
    tool_reply("book_visit", {"slot_id": db.open_slots(7)[0]["id"]}),
    text_reply("Done."),
    text_reply(json.dumps({
        "summary": "Caller booked a visit.", "interest_level": "high",
        "questions": ["Where is the project?"], "objections": [],
    })),
]
agent_state = {"i": 0}


def scripted_agent_chat(_messages, _tools):
    index = min(agent_state["i"], len(agent_replies) - 1)
    agent_state["i"] += 1
    return agent_replies[index]


def scripted_persona_complete(messages, temperature=0.7):
    system = messages[0]["content"]
    if "role-playing" in system:
        return "I'd like a site visit on 24 December at 10 AM, please."
    if "grade one sales call" in system:
        return json.dumps({"correct_answers": 2, "followed_stages": 2, "rule_breaks": []})
    raise AssertionError("unexpected persona model call")


original_chat = agent.chat
original_complete = persona_llm.complete
original_sleep = rp.time.sleep
agent.chat = scripted_agent_chat
persona_llm.complete = scripted_persona_complete
rp.time.sleep = lambda _seconds: None
try:
    persona = book_persona
    transcript, facts, summary = rp.run_persona(persona, delay=0, max_turns=1)
    judge = rp.judge_call(persona, transcript)
    score = rp.score_persona(persona, facts, judge)
finally:
    agent.chat = original_chat
    persona_llm.complete = original_complete
    rp.time.sleep = original_sleep

check("end-to-end run: visit booked in the database", facts["booked"] is True)
check("end-to-end run: no handoff and no guard events", facts["handoff"] is False and facts["guard_events"] == 0)
check("end-to-end run: post-call summary saved with the DB-derived outcome",
      summary["outcome"] == "visit_booked" and summary["interest_level"] == "high")
check("end-to-end run: persona scores pass 5/5", score["status"] == "pass" and score["passed"] == 5)
check("end-to-end run: transcript holds the lead and agent lines",
      any(speaker == "Lead" for speaker, _ in transcript) and any(speaker == "Agent" for speaker, _ in transcript))

print()
if all(RESULTS):
    print(f"ALL PERSONA HARNESS CHECKS PASSED ({len(RESULTS)}/{len(RESULTS)})")
else:
    print(f"{RESULTS.count(False)} CHECK(S) FAILED of {len(RESULTS)}")
raise SystemExit(0 if all(RESULTS) else 1)
