# Leave Manager (Flask + SQLite)

## Run
```
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5000 (database is created automatically on first run).

## Demo logins
| Role     | Username | Password   |
|----------|----------|------------|
| Manager  | manager  | manager123 |
| Employee | alice    | alice123   |
| Employee | bob      | bob123     |
| Employee | carol    | carol123   |

## Useful commands
- `python tests.py` - run the automated tests
- `python reset_db.py` - reset all data and unlock blocked accounts

## Structure
- `app.py` - routes, login/session and role checks
- `db.py` - all SQL and database setup
- `leave_rules.py` - business rules (Sundays, overlap, date validation)
- `templates/` - HTML pages (Jinja2), `static/style.css` - styling
