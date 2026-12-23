REAL-ESTATE AI LEAD AGENT — MILESTONE 3 PATCH
Lead dispositions + adaptive caller handling

FILES INCLUDED
- agent.py         Updated caller-handling instructions, explicit disposition rules,
                   Hindi availability guard, and confirmed disposition responses.
- db.py            SQLite disposition fields + safe migration for existing databases,
                   callback storage, sales handoff record, and DO_NOT_CALL booking block.
- tools.py         New update_lead_disposition tool.
- ui.py            Disposition/callback columns, outbound dropdown filtering, and
                   a second guard that prevents starting a call to an opted-out lead.
- test_offline.py  Regression tests for the new behaviour and old-database migration.

INSTALL
1. Stop the running Gradio app (Ctrl+C in the terminal).
2. Make a backup copy of these five files in C:\lead_agent:
   agent.py, db.py, tools.py, ui.py, test_offline.py
3. Extract this ZIP into C:\lead_agent and allow the five files to be replaced.
4. Do NOT delete leads.db. The app adds the new columns automatically when it starts.
5. Do NOT replace or edit .env as part of this patch.

VERIFY
From PowerShell:
  cd C:\lead_agent
  .\.venv\Scripts\Activate.ps1
  python test_offline.py

Expected result for this patch's offline test copy:
  ALL OFFLINE CHECKS PASSED (43/43)

Then start the UI:
  python ui.py

DISPOSITION RULES
- CALL_AGAIN: caller asks for a later callback or agrees to one. The requested
  callback time is stored only if the caller supplied it. This patch records the
  request in SQLite; it does not create a real calendar reminder or place a call.
- DO_NOT_CALL: only on an explicit request to stop/remove future calls. The lead
  is hidden from the outbound caller dropdown and cannot be started/booked via
  this outbound flow. Existing lead and booking data are preserved.
- CONTACT_SALES: only when caller explicitly asks for or agrees to sales follow-up.
  Saving this disposition also creates a handoff record for the sales team.
- An unanswered brochure question, price question, or angry tone alone is not
  consent for CONTACT_SALES or DO_NOT_CALL.

PRICE-ONLY CALLERS
The agent can answer relevant brochure questions. If the caller is willing to
hear project details, it can answer around 3–4 relevant questions before offering
sales follow-up. It must not force unrelated questions or delay a direct request
to speak to sales. Exact prices/offers/current inventory remain restricted.

NOTE
The project still uses local/demo data. CALL_AGAIN and CONTACT_SALES are saved in
SQLite for the dashboard; external CRM, calendar, WhatsApp, email, and telephony
integrations are not added by this patch.
