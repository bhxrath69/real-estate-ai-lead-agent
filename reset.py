"""Reset the test database to fresh made-up data.

Steps:
1. Copies the current leads.db to leads_backup_<date-time>.db (nothing is lost).
2. Deletes leads.db and creates a new one with the 20 fabricated leads and
   site-visit slots from db.py.

Close ui.py before running this. Run from the project folder:
    python reset_db.py
"""
import shutil
from datetime import datetime
from pathlib import Path

import db
from config import DB_PATH


def main():
    path = Path(DB_PATH)
    if path.exists():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = path.with_name(f"leads_backup_{stamp}.db")
        shutil.copy2(path, backup)
        print(f"Backed up old database to {backup.name}")
        path.unlink()
    db.init_db()
    print(f"Fresh database ready: {path.name}")
    print(f"Leads: {len(db.list_leads())}, open slots next 7 days: {len(db.open_slots(7))}")


if __name__ == "__main__":
    main()
