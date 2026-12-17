"""One activity-log layout and vocabulary for every aym-gtm skill that reads or writes log/activity.csv.

This file is copied, byte for byte, into the scripts folder of crm-sync, daily-plan,
funnel-review, outreach-draft and play-build, because each skill installs on its own.
tests/test_gtm_shared.py fails if the copies differ. Change all five.

- BASE_COLUMNS: the 14 columns every log has. A log with only these keeps working.
- OPTIONAL_COLUMNS: evidence (a message id or link for a send), due_date (the agreed
  date of a callback) and meeting_source (where a booked meeting came from). A blank
  or missing optional column means "not recorded".
- A touch is an outbound email, call or LinkedIn row whose outcome is not held or
  closed_admin. A held or admin-closed task did not reach the person. A row with a
  blank channel still counts as a touch: it is a logging gap, and counting it keeps a
  person from being touched again too soon. A meeting row is never a touch.
- invite_sent is a touch, but it is a LinkedIn invitation, not a message.
"""

BASE_COLUMNS = ["activity_id", "timestamp", "person_id", "account_id", "channel", "direction", "sequence",
                "step", "play_id", "angle", "opener", "outcome", "notes", "source"]
OPTIONAL_COLUMNS = ["evidence", "due_date", "meeting_source"]
COLUMNS = BASE_COLUMNS + OPTIONAL_COLUMNS

CHANNELS = ["email", "call", "linkedin", "meeting"]
TOUCH_CHANNELS = ["email", "call", "linkedin"]
DIRECTIONS = ["out", "in"]

OUTCOMES = ["sent", "connected", "no_answer", "voicemail", "bad_number", "gatekeeper", "replied",
            "interested", "not_now", "not_interested", "booked", "bounced", "opt_out", "wrong_person", "left",
            "invite_sent", "invite_accepted", "held", "closed_admin", "callback", "out_of_office"]

# A planned task that ended without reaching the person, and what to call it in a report.
NOT_A_TOUCH = {"held": "held, not done", "closed_admin": "closed as admin, not done"}
INVITE_SENT = "invite_sent"
INVITE_ACCEPTED = "invite_accepted"
CALLBACK = "callback"


def _clean(value):
    return (value or "").strip().lower()


def is_touch(channel, direction, outcome):
    """True for an outbound email, call or LinkedIn row (or one with a blank channel) that was
    not held or closed as admin. The caller passes the direction it uses for a blank cell."""
    ch = _clean(channel)
    return ((ch == "" or ch in TOUCH_CHANNELS) and _clean(direction) == "out"
            and _clean(outcome) not in NOT_A_TOUCH)


def not_a_touch(outcome):
    """The report label for a held or admin-closed task, or '' for any other outcome."""
    return NOT_A_TOUCH.get(_clean(outcome), "")


def write_header(existing):
    """The columns to write when adding rows to a log whose header is `existing`.
    A new log (no header) gets every column. An existing log keeps its own header,
    optional and extra columns included, so appended rows line up with it.
    Raises ValueError when an existing header lacks one of the 14 base columns."""
    if not existing:
        return list(COLUMNS)
    missing = [c for c in BASE_COLUMNS if c not in existing]
    if missing:
        raise ValueError("log/activity.csv is missing columns: " + ", ".join(missing))
    return list(existing)
