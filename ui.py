"""Gradio UI: pick an outbound lead, start the call, chat, and watch the trace beside it."""
from pathlib import Path

import gradio as gr

import db
import json
from datetime import datetime
import kb as kb_mod
import tools
from agent import Session, run_turn
from config import BROCHURE_PATH


def load_kb():
    if not Path(BROCHURE_PATH).exists():
        print(f"[warn] brochure not found at {BROCHURE_PATH}; search_project_info will return an error")
        return
    text = kb_mod.extract_text(BROCHURE_PATH)
    tools.set_kb(kb_mod.KnowledgeBase.build(kb_mod.chunk_fixed(text)))
    print("[info] knowledge base ready")


def start_call(phone):
    """Outbound call: the agent speaks first, with the lead's phone bound to the session."""
    if not phone:
        return None, [], []
    session = Session(phone=phone)
    opening = run_turn(session, "[Outbound call connected. Greet the lead and state the purpose of the call.]")
    return session, [{"role": "assistant", "content": opening}], session.tracer.events


def send(message, chat_history, session):
    if session is None or not message.strip():
        return "", chat_history, session, session.tracer.events if session else []
    reply = run_turn(session, message)
    chat_history = chat_history + [
        {"role": "user", "content": message},
        {"role": "assistant", "content": reply},
    ]
    return "", chat_history, session, session.tracer.events



def run_full_slot_test(session):
    """Attempt a booking against a seeded full slot and append the result to the trace."""
    if session is None:
        return []
    full = db.full_slots(7)
    test_phone = db.first_unbooked_lead_phone()
    if not full or not test_phone:
        session.tracer.record(
            "test", "full_slot_demo",
            {"message": "No full slot or unused fake lead available"},
            {"ok": False, "error": "demo_precondition_not_met"},
        )
        return session.tracer.events

    slot_id = full[0]["id"]
    raw_args = json.dumps({"slot_id": slot_id})
    result = json.loads(tools.dispatch("book_visit", raw_args, test_phone))
    session.tracer.record(
        "tool_call", "book_visit",
        {"test_only": True, "phone": test_phone, "arguments": raw_args},
        result,
    )
    return session.tracer.events



def save_trace(session):
    """Persist the current session trace as JSON under evidence/."""
    if session is None:
        return "Start a call before saving a trace."
    evidence_dir = Path(__file__).resolve().parent / "evidence"
    evidence_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = evidence_dir / f"trace_{stamp}.json"
    output_path.write_text(json.dumps(session.tracer.events, indent=2), encoding="utf-8")
    return f"Trace saved: {output_path.name}"


def build_ui():
    leads = [(f"{l['name']} ({l['phone']})", l["phone"]) for l in db.list_leads()]
    with gr.Blocks(title="Project lead agent") as demo:
        session_state = gr.State(None)
        with gr.Row():
            lead = gr.Dropdown(choices=leads, label="Outbound lead")
            start = gr.Button("Start call")
        with gr.Row():
            with gr.Column(scale=3):
                chatbot = gr.Chatbot(height=480)
                box = gr.Textbox(label="Lead says", placeholder="Type as the lead, then press Enter")
            with gr.Column(scale=2):
                trace = gr.JSON(label="Trace (every model and tool call)")
                full_slot_test = gr.Button("Run full-slot rejection test (demo)")
                save_trace_button = gr.Button("Save trace to evidence/")
                save_status = gr.Textbox(label="Trace save status", interactive=False)

        start.click(start_call, [lead], [session_state, chatbot, trace])
        box.submit(send, [box, chatbot, session_state], [box, chatbot, session_state, trace])
        full_slot_test.click(run_full_slot_test, [session_state], [trace])
        save_trace_button.click(save_trace, [session_state], [save_status])
    return demo


if __name__ == "__main__":
    db.init_db()
    load_kb()
    build_ui().launch()
