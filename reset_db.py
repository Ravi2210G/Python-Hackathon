"""Delete the database and recreate it with fresh demo data (also unlocks blocked accounts)."""
import os

import db

if os.path.exists(db.DATABASE):
    os.remove(db.DATABASE)
db.init_db()
print("Database reset. Demo users recreated with 12 leave days each.")
