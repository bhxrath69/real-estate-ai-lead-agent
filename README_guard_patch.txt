Mana Dale lead-agent guard patch

1. Extract this ZIP into C:\\lead_agent (the folder containing agent.py and test_offline.py).
2. Open PowerShell in C:\\lead_agent with your virtual environment active.
3. Run:
   python apply_guard_patch.py
   python test_offline.py

The script makes timestamped backups before changing either file. It stops without
changing files if the expected code sections are not found.
