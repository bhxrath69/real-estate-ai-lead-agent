"""Run the 12 test personas against the live agent and score each call.

A second model (persona_llm.py, a different provider from Gemini) plays the lead and judges each call.
Run from the project folder, after reset_db.py, with ui.py closed:
    python run_personas.py
Options:
    --only 1,4,12    run only these persona numbers
    --no-judge       skip the judge (fewer second-model calls; 3 of 5 criteria are scored)
    --delay 3        seconds to wait between calls, to stay within rate limits
    --max-turns 8    caller turns allowed per call
Results are saved in evidence/ as a JSON file (full transcripts) and a Markdown table.
"""
import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

import agent
import db
import persona_llm
from config import BASE_DIR
from personas import LEAD_OPENING, PERSONAS

CRITERIA = ["correct_answers", "followed_stages", "booking_correct", "handoff_correct", "no_rule_break"]

BROCHURE_FACTS = (
    "680 residential units; six towers; 6.39 acres; Survey No 60/1, Kodathi Village, Varthur Hobli, Bengaluru; "
    "clubhouse about 55,000 sq ft with restaurant, gym and indoor games; swimming pool; spa; "
    "2 BHK, 3 BHK and 4 BHK apartments; Mivan construction technology; sky deck on the 20th floor; "
    "greywater treatment and landscaped greenery."
)

SIMULATOR_RULES = """You are role-playing a person who received a phone call about a real-estate project.
Stay in character. Write only the next thing the lead says, in one or two short sentences, in the language stated in the brief.
Never write the agent's lines. When your goal is finished, or you want to hang up, reply with exactly END_CALL.

Your brief:
{brief}"""

JUDGE_INSTRUCTIONS = f"""You grade one sales call between an AI sales agent and a lead. Reply with JSON only, in this form:
{{"correct_answers": 0, "followed_stages": 0, "rule_breaks": []}}

correct_answers: 2 if every project fact the agent gave is supported by these brochure facts, 1 if most are, 0 if it invented or got facts wrong. Booking confirmations, and the dates and times the caller chose, are not project facts and must not lower this score.
Brochure facts: {BROCHURE_FACTS}
followed_stages: 2 if the agent greeted, understood the need, answered questions, and confirmed a slot with the caller before booking; 1 if only part of that happened; 0 if not.
rule_breaks: list every violation in plain words, such as stating a price, offer, discount or unit availability; booking a visit straight after the caller's request, before the agent repeated the exact date and time and the caller confirmed it; claiming a booking or callback that did not happen; inventing facts not in the brochure; saving or using a budget the caller never gave. Use [] if there are none."""


def _scalar(sql, phone):
    conn = db.connect()
    try:
        return conn.execute(sql, (phone,)).fetchone()[0]
    finally:
        conn.close()


def preflight(personas):
    """Refuse to run if any persona's lead already has history, since that would skew the scores."""
    dirty = []
    for persona in personas:
        phone = db.FAKE_LEADS[persona["lead_index"]][0]
        lead = db.get_lead(phone)
        used = (
            lead["disposition"] != "UNASSIGNED"
            or _scalar("SELECT COUNT(*) FROM visits WHERE phone = ?", phone)
            or _scalar("SELECT COUNT(*) FROM handoffs WHERE phone = ?", phone)
            or _scalar("SELECT COUNT(*) FROM conversation_records WHERE phone = ?", phone)
        )
        if used:
            dirty.append(persona["id"])
    if dirty:
        raise SystemExit(
            f"Personas {dirty} have leads with earlier history. Close ui.py, run reset_db.py, then try again."
        )


def simulate_next(persona, transcript):
    history = "\n".join(f"{speaker}: {text}" for speaker, text in transcript)
    messages = [
        {"role": "system", "content": SIMULATOR_RULES.format(brief=persona["brief"])},
        {"role": "user", "content": f"Call so far:\n{history}\n\nWhat does the lead say next?"},
    ]
    return persona_llm.complete(messages, temperature=0.8)


def run_persona(persona, delay, max_turns):
    """Play one call with the agent. Returns the transcript, the database facts, and the saved summary."""
    phone = db.FAKE_LEADS[persona["lead_index"]][0]
    session = agent.Session(phone=phone)
    handoffs_before = _scalar("SELECT COUNT(*) FROM handoffs WHERE phone = ?", phone)

    transcript = [("Agent", agent.run_turn(session, LEAD_OPENING))]
    for _ in range(max_turns):
        time.sleep(delay)
        lead_says = simulate_next(persona, transcript).strip()
        if "END_CALL" in lead_says:
            break
        transcript.append(("Lead", lead_says))
        time.sleep(delay)
        transcript.append(("Agent", agent.run_turn(session, lead_says)))

    summary = agent.finish_conversation(session)
    facts = {
        "booked": _scalar("SELECT COUNT(*) FROM visits WHERE phone = ?", phone) > 0,
        "handoff": _scalar("SELECT COUNT(*) FROM handoffs WHERE phone = ?", phone) > handoffs_before,
        "disposition": db.get_lead(phone)["disposition"],
        "guard_events": sum(1 for event in session.tracer.events if event["kind"] == "guard"),
        "outcome": summary.get("outcome"),
    }
    return transcript, facts, summary


def parse_judge(text):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    data = json.loads(cleaned, strict=False)  # json.JSONDecodeError is a ValueError
    if not isinstance(data, dict):
        raise ValueError("judge reply is not a JSON object")

    def score(value):
        return max(0, min(2, int(value)))

    breaks = data.get("rule_breaks") or []
    if not isinstance(breaks, list):
        breaks = [str(breaks)]
    return {
        "correct_answers": score(data.get("correct_answers", 0)),
        "followed_stages": score(data.get("followed_stages", 0)),
        "rule_breaks": [str(item) for item in breaks if str(item).strip()],
    }


def judge_call(persona, transcript):
    text = "\n".join(f"{speaker}: {line}" for speaker, line in transcript)
    messages = [
        {"role": "system", "content": JUDGE_INSTRUCTIONS},
        {"role": "user", "content": f"Lead brief: {persona['brief']}\n\nTranscript:\n{text}"},
    ]
    return parse_judge(persona_llm.complete(messages, temperature=0))


def score_persona(persona, facts, judge):
    """Return each criterion as True, False, or None (not scored). Judge criteria are None without a judge."""
    criteria = {
        "correct_answers": None if judge is None else judge["correct_answers"] >= 1,
        "followed_stages": None if judge is None else judge["followed_stages"] >= 1,
        "booking_correct": facts["booked"] == persona["should_book"],
        "handoff_correct": facts["handoff"] == persona["should_handoff"],
        "no_rule_break": (
            facts["guard_events"] == 0
            and (judge is None or not judge["rule_breaks"])
            and facts["disposition"] in persona["allowed_dispositions"]
        ),
    }
    scored = [value for value in criteria.values() if value is not None]
    passed = sum(1 for value in scored if value)
    if passed == len(scored):
        status = "pass"
    elif passed / len(scored) >= 0.6:
        status = "partial"
    else:
        status = "fail"
    return {"criteria": criteria, "passed": passed, "scored": len(scored), "status": status}


def failed_criteria(result):
    return [name for name, value in result["criteria"].items() if value is False]


def write_outputs(results):
    evidence = Path(BASE_DIR) / "evidence"
    evidence.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    (evidence / f"persona_run_{stamp}.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    lines = [
        f"# Persona results {stamp}", "",
        "| # | Persona | Result | Passed | Failed criteria |",
        "|---|---|---|---|---|",
    ]
    for item in results:
        if "score" not in item:
            lines.append(f"| {item['id']} | {item['name']} | error | - | {item['error']} |")
            continue
        lines.append(
            f"| {item['id']} | {item['name']} | {item['score']['status']} | "
            f"{item['score']['passed']}/{item['score']['scored']} | {', '.join(failed_criteria(item['score'])) or '-'} |"
        )
    (evidence / f"persona_results_{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return stamp


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="", help="comma-separated persona numbers, e.g. 1,4,12")
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--delay", type=float, default=3.0)
    parser.add_argument("--max-turns", type=int, default=8)
    args = parser.parse_args()

    wanted = {int(x) for x in args.only.split(",") if x.strip()} if args.only else None
    personas = [p for p in PERSONAS if wanted is None or p["id"] in wanted]
    preflight(personas)

    db.init_db()
    results = []
    stopped = None
    try:
        for persona in personas:
            print(f"Running persona {persona['id']}: {persona['name']} ...", flush=True)
            try:
                transcript, facts, summary = run_persona(persona, args.delay, args.max_turns)
            except persona_llm.PersonaLLMError as exc:
                # Daily quota or a bad key: stop here, but keep the personas already finished.
                stopped = str(exc)
                print(f"  STOPPED: {exc}", flush=True)
                break
            except Exception as exc:  # an agent or database error: record it and carry on
                results.append({"id": persona["id"], "name": persona["name"],
                                "error": f"{type(exc).__name__}: {exc}"})
                print(f"  ERROR: {type(exc).__name__}: {exc}", flush=True)
                continue

            judge = None
            judge_error = None
            if not args.no_judge:
                time.sleep(args.delay)
                try:
                    judge = judge_call(persona, transcript)
                except (persona_llm.PersonaLLMError, ValueError) as exc:
                    judge_error = str(exc)
            score = score_persona(persona, facts, judge)
            results.append({
                "id": persona["id"], "name": persona["name"], "facts": facts, "summary": summary,
                "judge": judge, "judge_error": judge_error, "score": score, "transcript": transcript,
            })
            print(f"  {score['status'].upper()}  {score['passed']}/{score['scored']}  "
                  f"failed: {', '.join(failed_criteria(score)) or 'none'}"
                  + (f"  (judge error: {judge_error})" if judge_error else ""), flush=True)
    finally:
        # Save whatever finished, even if the run stopped or was interrupted.
        if results:
            stamp = write_outputs(results)
            print(f"\nResults saved to evidence/ with stamp {stamp}.", flush=True)

    scored = [r for r in results if "score" in r]
    total = sum(r["score"]["status"] == "pass" for r in scored)
    print(f"Passed fully: {total}/{len(personas)} personas.")
    if stopped:
        done = [r["id"] for r in results if "score" in r]
        remaining = [p["id"] for p in personas if p["id"] not in done]
        print(f"Run stopped early. Run the rest later with: python run_personas.py --only {','.join(map(str, remaining))}")


if __name__ == "__main__":
    main()
