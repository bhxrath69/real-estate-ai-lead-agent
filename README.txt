REAL-ESTATE LEAD AGENT DASHBOARD PATCH

Files in this patch:
- db.py: adds read-only dashboard queries for leads, selected lead details, and all upcoming slots.
- ui.py: adds the live caller/slot dashboard to the existing Gradio interface.

Important:
1. Stop the running Gradio app before replacing files.
2. Back up your current db.py and ui.py if you want a quick rollback.
3. Copy these two files into C:\lead_agent, replacing the existing db.py and ui.py.
4. Do NOT delete or replace leads.db. This patch does not change the database schema or seed logic.
5. Start the app as usual: python ui.py

Dashboard behavior:
- Select a caller to see their budget, timeline, purpose, status, site-visit time, and latest handoff reason.
- The all-callers table shows every lead and its current qualification/booking information.
- The site-visit table shows all upcoming slots, including full slots, with capacity, booked count, and remaining seats.
- Caller and slot tables refresh after a simulated call turn, a new call, or the Refresh dashboard button.
- Existing trace saving and full-slot demo button are retained.
