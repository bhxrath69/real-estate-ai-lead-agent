"""Gradio UI: outbound lead simulator with a live sales dashboard."""
from pathlib import Path
import json
from datetime import datetime

import gradio as gr

import db
import kb as kb_mod
import tools
from agent import Session, finish_conversation, run_turn
from config import BROCHURE_PATH

ANALYTICS_HEADERS = ["Name", "Phone", "Outcome", "Interest", "Summary", "Questions", "Objections", "Saved at"]


def load_kb():
    if not Path(BROCHURE_PATH).exists():
        print(f"[warn] brochure not found at {BROCHURE_PATH}; search_project_info will return an error")
        return
    text = kb_mod.extract_text(BROCHURE_PATH)
    tools.set_kb(kb_mod.KnowledgeBase.build(kb_mod.chunk_fixed(text)))
    print("[info] knowledge base ready")


def lead_choices():
    """The outbound selector must never include opted-out leads."""
    return [(f"{l['name']} ({l['phone']})", l["phone"]) for l in db.list_callable_leads()]


def refresh_dashboard(phone=None):
    detail, callers, slots = dashboard_values(phone)
    valid_phones = {value for _label, value in lead_choices()}
    selected = phone if phone in valid_phones else None
    return gr.update(choices=lead_choices(), value=selected), detail, callers, slots


def dashboard_values(phone=None):
    lead = db.dashboard_lead_detail(phone) if phone else None
    if lead:
        detail = (
            f"### {lead['name']}\n"
            f"- **Phone:** {lead['phone']}\n"
            f"- **Budget:** {lead.get('budget') or 'Not provided'}\n"
            f"- **Timeline:** {lead.get('timeline') or 'Not provided'}\n"
            f"- **Purpose:** {lead.get('purpose') or 'Not provided'}\n"
            f"- **Status:** {lead.get('status') or 'new'}\n"
            f"- **Disposition:** {lead.get('disposition') or 'UNASSIGNED'}\n"
            f"- **Disposition reason:** {lead.get('disposition_reason') or 'None'}\n"
            f"- **Callback:** {lead.get('callback_at') or 'Not scheduled'}\n"
            f"- **Site visit:** {lead.get('visit_time') or 'Not booked'}\n"
            f"- **Latest handoff:** {lead.get('handoff_reason') or 'None'}"
        )
    else:
        detail = "Select a caller to view their details."

    lead_headers = ["Name", "Phone", "Budget", "Timeline", "Purpose", "Status", "Disposition", "Callback", "Disposition reason", "Visit time", "Latest handoff"]
    lead_rows = [[r[k] for k in ("name", "phone", "budget", "timeline", "purpose", "status", "disposition", "callback_at", "disposition_reason", "visit_time", "latest_handoff")] for r in db.dashboard_leads()]
    slot_headers = ["Slot ID", "Date / time", "Capacity", "Booked", "Remaining", "Status"]
    slot_rows = [[r["id"], r["starts_at"], r["capacity"], r["booked"], r["remaining"], r["status"]] for r in db.dashboard_slots(7)]
    return detail, gr.update(value=lead_rows, headers=lead_headers), gr.update(value=slot_rows, headers=slot_headers)


def start_call(phone):
    if not phone:
        detail, callers, slots = dashboard_values()
        return None, [], [], detail, callers, slots, gr.update(choices=lead_choices(), value=None)

    lead_record = db.get_lead(phone)
    if not lead_record or lead_record.get("disposition") == "DO_NOT_CALL":
        detail, callers, slots = dashboard_values(phone)
        return None, [], [], detail, callers, slots, gr.update(choices=lead_choices(), value=None)

    session = Session(phone=phone)
    opening = run_turn(session, "[Outbound call connected. Greet the lead and state the purpose of the call.]")
    detail, callers, slots = dashboard_values(phone)
    return session, [{"role": "assistant", "content": opening}], session.tracer.events, detail, callers, slots, gr.update(choices=lead_choices(), value=phone)


def send(message, chat_history, session):
    if session is None or not message.strip():
        phone = session.phone if session else None
        detail, callers, slots = dashboard_values(phone)
        return "", chat_history, session, session.tracer.events if session else [], detail, callers, slots, gr.update(choices=lead_choices(), value=phone)

    phone = session.phone
    reply = run_turn(session, message)
    chat_history = chat_history + [
        {"role": "user", "content": message},
        {"role": "assistant", "content": reply},
    ]
    detail, callers, slots = dashboard_values(phone)
    lead_record = db.get_lead(phone)
    opted_out = bool(lead_record and lead_record.get("disposition") == "DO_NOT_CALL")
    next_session = None if opted_out else session
    selected_phone = None if opted_out else phone
    return "", chat_history, next_session, session.tracer.events, detail, callers, slots, gr.update(choices=lead_choices(), value=selected_phone)


def run_full_slot_test(session):
    if session is None:
        return [], *dashboard_values()
    full = db.full_slots(7)
    test_phone = db.first_unbooked_lead_phone()
    if not full or not test_phone:
        session.tracer.record("test", "full_slot_demo", {"message": "No full slot or unused fake lead available"}, {"ok": False, "error": "demo_precondition_not_met"})
    else:
        slot_id = full[0]["id"]
        raw_args = json.dumps({"slot_id": slot_id})
        result = json.loads(tools.dispatch("book_visit", raw_args, test_phone))
        session.tracer.record("tool_call", "book_visit", {"test_only": True, "phone": test_phone, "arguments": raw_args}, result)
    detail, callers, slots = dashboard_values(session.phone)
    return session.tracer.events, detail, callers, slots


def save_trace(session):
    if session is None:
        return "Start a call before saving a trace."
    evidence_dir = Path(__file__).resolve().parent / "evidence"
    evidence_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = evidence_dir / f"trace_{stamp}.json"
    output_path.write_text(json.dumps(session.tracer.events, indent=2), encoding="utf-8")
    return f"Trace saved: {output_path.name}"


def analytics_data():
    """One row per lead from the most recent saved post-call record."""
    rows = []
    for item in db.latest_conversation_records():
        record = json.loads(item["record_json"])
        rows.append([
            item["name"],
            item["phone"],
            record.get("outcome", ""),
            record.get("interest_level", ""),
            record.get("summary", ""),
            "; ".join(record.get("questions", [])),
            "; ".join(record.get("objections", [])),
            item["created_at"],
        ])
    return rows


def analytics_rows():
    return gr.update(value=analytics_data(), headers=ANALYTICS_HEADERS)


def finish_call(session):
    if session is None:
        return "Start a call before finishing it.", analytics_rows(), []
    record = finish_conversation(session)
    status = f"Record saved. Outcome: {record['outcome']}"
    if record.get("error"):
        status += f" (summary failed: {record['error']})"
    return status, analytics_rows(), session.tracer.events


def build_ui():
    choices = lead_choices()
    initial_phone = choices[0][1] if choices else None
    initial_detail, initial_callers, initial_slots = dashboard_values(initial_phone)
    with gr.Blocks(title="Project lead agent") as demo:
        session_state = gr.State(None)
        gr.Markdown("# Real-estate lead agent dashboard")
        with gr.Row():
            lead = gr.Dropdown(choices=choices, value=initial_phone, label="Select outbound caller", scale=4)
            start = gr.Button("Start call", variant="primary", scale=1)
            refresh = gr.Button("Refresh dashboard", scale=1)
        with gr.Row():
            with gr.Column(scale=3):
                gr.Markdown("## Call simulation")
                chatbot = gr.Chatbot(height=390)
                box = gr.Textbox(label="Lead says", placeholder="Type as the lead, then press Enter")
                with gr.Row():
                    full_slot_test = gr.Button("Run full-slot rejection test (demo)")
                    save_trace_button = gr.Button("Save trace to evidence/")
                    finish_button = gr.Button("Finish call and save record", variant="primary")
                save_status = gr.Textbox(label="Trace save status", interactive=False)
                finish_status = gr.Textbox(label="Post-call record status", interactive=False)
                trace = gr.JSON(label="Trace (every model and tool call)")
            with gr.Column(scale=3):
                gr.Markdown("## Selected caller")
                detail_panel = gr.Markdown(value=initial_detail)
                gr.Markdown("## Site-visit slots (next 7 days)")
                slots_table = gr.Dataframe(value=initial_slots, headers=["Slot ID", "Date / time", "Capacity", "Booked", "Remaining", "Status"], interactive=False, wrap=True)
        gr.Markdown("## All callers")
        callers_table = gr.Dataframe(value=initial_callers, headers=["Name", "Phone", "Budget", "Timeline", "Purpose", "Status", "Disposition", "Callback", "Disposition reason", "Visit time", "Latest handoff"], interactive=False, wrap=True)
        gr.Markdown("## Call analytics (latest post-call record per lead)")
        analytics_table = gr.Dataframe(value=analytics_data(), headers=ANALYTICS_HEADERS, interactive=False, wrap=True)

        start.click(start_call, [lead], [session_state, chatbot, trace, detail_panel, callers_table, slots_table, lead])
        box.submit(send, [box, chatbot, session_state], [box, chatbot, session_state, trace, detail_panel, callers_table, slots_table, lead])
        lead.change(dashboard_values, [lead], [detail_panel, callers_table, slots_table])
        refresh.click(refresh_dashboard, [lead], [lead, detail_panel, callers_table, slots_table])
        full_slot_test.click(run_full_slot_test, [session_state], [trace, detail_panel, callers_table, slots_table])
        save_trace_button.click(save_trace, [session_state], [save_status])
        finish_button.click(finish_call, [session_state], [finish_status, analytics_table, trace])
    return demo


if __name__ == "__main__":
    db.init_db()
    load_kb()
    build_ui().launch()
