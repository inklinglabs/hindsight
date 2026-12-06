#!/usr/bin/env python3

"""Checks for the counting rules. Run: python -m tests.test_metrics"""
from datetime import date, datetime, timedelta, timezone

from collect.merge import active_seconds, dedupe, is_late, longest_streak

t0 = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
at = lambda *mins: [t0 + timedelta(minutes=m) for m in mins]

# Gaps of 2 and 4 minutes count; the 5 minute and 30 minute gaps do not.
assert active_seconds(at(0, 2, 6, 11, 41)) == 360
assert active_seconds(at(0)) == 0

days = [date(2026, 1, d) for d in (1, 2, 3, 5, 6, 10)]
assert longest_streak(days) == (3, (date(2026, 1, 1), date(2026, 1, 3)))
assert longest_streak([])[0] == 0

assert is_late(datetime(2026, 1, 1, 22, 0)) and is_late(datetime(2026, 1, 1, 4, 59))
assert not is_late(datetime(2026, 1, 1, 5, 0)) and not is_late(datetime(2026, 1, 1, 21, 59))

rec = lambda sid, start, h, n: {"session_id": sid, "start": start, "first_message_hash": h, "message_timestamps": [0] * n}
kept, dropped = dedupe([
    rec("a", "2026-03-01T12:00:05Z", "h1", 3),
    rec("a", "2026-03-01T12:00:05Z", "h1", 9),   # same id, fuller copy wins
    rec("b", "2026-03-01T12:00:40Z", "h1", 2),   # different id, same minute and first message
    rec("c", "2026-03-01T12:00:40Z", "h2", 2),
])
assert dropped == 2 and sorted(r["session_id"] for r in kept) == ["a", "c"]
assert len(kept[0]["message_timestamps"]) == 9

from insights.rules import DASHES, has_secret, is_sensitive

assert is_sensitive("appointment with the podiatrist") and is_sensitive("update my resume")
assert is_sensitive("family health app") and not is_sensitive("fix the date picker on mobile")
assert has_secret("sk-ant-api03-" + "a1" * 20) and has_secret("password: hunter2hunter2")
assert not has_secret("merged and tagged, workflow is running")
assert DASHES.search("a \u2014 b") and not DASHES.search("a - b")

print("ok")
