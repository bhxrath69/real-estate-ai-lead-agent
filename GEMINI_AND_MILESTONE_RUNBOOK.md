# Milestone 1 runbook (Gemini)

## Provider change
- The Groq HTTP adapter has been replaced by `google-genai` in `llm.py`.
- The handwritten loop remains in `agent.py`: `run_turn()` calls `chat()`, handles returned function-call requests, and routes them through `dispatch()`.
- Python still executes tools. Gemini does not directly access SQLite.
- The adapter uses Gemini's `models.generate_content()` function-calling interface with automatic function execution disabled, so the project's own dispatcher remains in control.

## Install (PowerShell, from the project folder)
```powershell
# Activate your existing virtual environment
.\venv\Scripts\Activate.ps1

# Install project dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Configure Gemini
Create a Gemini API key in Google AI Studio, then set it in the current PowerShell window:
```powershell
$env:GEMINI_API_KEY = "PASTE_YOUR_GEMINI_API_KEY"
$env:GEMINI_MODEL = "gemini-3.8-flash"
```
Do not commit your key or paste it into source files. `.env.example` is a template only; the current project reads environment variables directly.

## Offline checks
```powershell
python test_offline.py
```
Expected result after these changes:
`ALL OFFLINE CHECKS PASSED (27/27)`

The new checks cover:
1. A handler that raises an exception is converted into a structured `tool_error`.
2. `run_turn()` processes a deterministic fake tool call, dispatches it, receives its result, and returns a final fake-model response.
3. The safety guard rejects a price statement, an offer statement and a plot-availability statement, while allowing a site-visit slot statement.

These tests verify Python orchestration and deterministic guard logic. They do not measure whether Gemini itself chooses the right tool or consistently follows the system prompt.

## Live UI check
```powershell
python ui.py
```
Select a fabricated lead, start a call, and complete a short conversation. The trace panel records model calls, tool calls, inputs, outputs and latency.

The UI now includes **Run full-slot rejection test (demo)**. Click it after starting a session. It selects a seeded full appointment slot and a fabricated lead with no existing booking, attempts `book_visit`, and appends the expected `slot_full` result to the trace. This is explicitly a demo/test action, not a customer-facing booking option.

Click **Save trace to evidence/** to write the current trace as a timestamped JSON file. Also save a screenshot of the conversation and trace panel in the `evidence/` folder. Also save:
- terminal output from `python test_offline.py`;
- a screenshot of the live conversation;
- the trace showing the full-slot rejection;
- the before/after guard examples.

## Guard examples
| Text | Expected |
|---|---:|
| `The property price is ₹50 lakh.` | True (restricted) |
| `We have a special discount offer.` | True (restricted) |
| `Plot 12 is available.` | True (restricted) |
| `The 10 AM site-visit slot is available.` | False (allowed) |

The guard is a conservative last-line text check, not a complete natural-language safety guarantee. System instructions, tool policy and human handoff remain necessary. The property-availability rule must not be confused with appointment-slot availability.

## Important limitation
Gradio compatibility and a real Gemini API call have not been executed in this offline environment. Verify both in your own virtual environment with your API key before reporting the live check as passed.
