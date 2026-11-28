"""Pure business rules for leave. No database or Flask code here, so it is easy to test."""
from datetime import date, datetime, timedelta

SUNDAY = 6  # date.weekday(): Monday = 0 ... Sunday = 6


def parse_date(text):
    """Convert 'YYYY-MM-DD' to a date. Returns None if the text is not a valid date."""
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def count_leave_days(from_date, to_date):
    """Count days from from_date to to_date inclusive, skipping Sundays."""
    total = 0
    current = from_date
    while current <= to_date:
        if current.weekday() != SUNDAY:
            total += 1
        current += timedelta(days=1)
    return total


def dates_overlap(start_a, end_a, start_b, end_b):
    """True if the two inclusive date ranges share at least one day."""
    return start_a <= end_b and start_b <= end_a


def find_overlap(from_date, to_date, existing_leaves):
    """Return True if the new range overlaps any (Pending/Approved) existing leave."""
    for leave in existing_leaves:
        old_from = parse_date(leave["from_date"])
        old_to = parse_date(leave["to_date"])
        if dates_overlap(from_date, to_date, old_from, old_to):
            return True
    return False


def validate_leave_request(from_text, to_text, reason, existing_leaves, today=None):
    """Check every rule for a new request.

    Returns (error_message, from_date, to_date, days). error_message is None when valid.
    """
    today = today or date.today()
    from_date, to_date = parse_date(from_text), parse_date(to_text)

    if from_date is None or to_date is None:
        return "Please enter valid From and To dates.", None, None, 0
    if not reason or not reason.strip():
        return "Please enter a reason for the leave.", None, None, 0
    if from_date < today:
        return "The From date cannot be in the past.", None, None, 0
    if to_date < from_date:
        return "The To date cannot be before the From date.", None, None, 0
    if find_overlap(from_date, to_date, existing_leaves):
        return ("These dates overlap with an existing Pending or Approved leave.",
                None, None, 0)

    days = count_leave_days(from_date, to_date)
    if days == 0:
        return "The selected dates only contain Sundays, which are not counted as leave.", None, None, 0
    return None, from_date, to_date, days
