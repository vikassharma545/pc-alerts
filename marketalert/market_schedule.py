"""NSE/BSE equity session schedule: what to announce and when.

Timings reflect the rules in force from 7 December 2026 (NSE circulars of
3 December implementing SEBI's framework of 15 October 2026):
  - Regular trading runs 09:15-15:30 for every stock. The Closing Auction
    Session (CAS) runs 15:30-15:40: market and limit orders 15:31-15:36,
    limit only after that, order entry closing at random 15:38-15:40.
  - Equity derivatives trade until 15:45, except expiring index contracts,
    which stop at 15:30 on their expiry day.
  - Post-close session 15:50-16:00. Pre-open rules as revised 2026-09-07.
"""
from datetime import date, datetime, timedelta

TUESDAY = 1   # NSE weekly/monthly expiry (moved from Thursday on 2025-09-02)
THURSDAY = 3  # BSE Sensex weekly/monthly expiry


class Event:
    """One spoken announcement at a fixed time on a trading day."""

    def __init__(self, key, hour, minute, text):
        self.key = key
        self.hour = hour
        self.minute = minute
        self.text = text

    def at(self, day):
        return datetime(day.year, day.month, day.day, self.hour, self.minute)

    def __repr__(self):
        return f"<Event {self.key} {self.hour:02d}:{self.minute:02d}>"


# Wording is deliberately terse. These fire during live trading, so an
# announcement that takes several seconds is still playing when the next
# thing needs attention.
EVENTS = [
    Event("pre_open", 9, 0,
          "Pre-open started."),
    Event("pre_open_limit", 9, 5,
          "Market orders closed. Limit only."),
    # A personal prep reminder rather than an exchange event. It rides on
    # this schedule so it is skipped on holidays and weekends like the rest.
    Event("stock_action_csv", 9, 7,
          "Update Stock Action CSV."),
    Event("pre_open_close", 9, 10,
          "Pre-open closed. Price discovery."),
    Event("market_open", 9, 15,
          "Market open."),
    # Expiry days only: index contracts expiring today stop at 15:30, while
    # the rest of F&O trades on to 15:45. announcement() is silent on any
    # other day.
    Event("expiry_close", 15, 30, ""),
    # Regular trading ends for every stock at 15:30 and the closing auction
    # session starts at once. Its first minute only sets a reference price;
    # orders are taken 15:31 until a random close between 15:38 and 15:40.
    # On expiry days this follows expiry_close in the same minute.
    Event("cas_start", 15, 30,
          "Auction session start."),
    Event("cas_limit", 15, 36,
          "Auction limit orders only."),
    # Order entry closes at a random moment between 15:38 and 15:40.
    Event("cas_end", 15, 40,
          "Auction session end."),
    Event("fno_close", 15, 45,
          "Market close."),
    # On by default and silent until holidays.txt is about to run out: a
    # warning only written to the log went unheard. After close, so it never
    # talks over live trading.
    Event("calendar_check", 15, 45, ""),
    Event("post_close_start", 15, 50,
          "Post close started."),
    Event("market_closed", 16, 0,
          "Post close ended. Market closed."),
    # A personal reminder like stock_action_csv: it rides on the NSE
    # calendar, so it is skipped on NSE holidays even if MCX trades.
    Event("mcx_start", 16, 0,
          "MCX session start."),
    # Fires only on the last trading day before an exchange holiday; on any
    # other day announcement() returns None and the loop stays silent.
    Event("holiday_eve", 17, 0, ""),
]

EVENTS_BY_KEY = {e.key: e for e in EVENTS}
ORDER = {e.key: i for i, e in enumerate(EVENTS)}


def parse_holidays(text):
    """Read the holidays file into {date: name}. Names come from the trailing
    comment and are used in the holiday-eve announcement."""
    days = {}
    for line in text.splitlines():
        stamp, _, comment = line.partition("#")
        stamp = stamp.strip()
        if not stamp:
            continue
        try:
            day = datetime.strptime(stamp, "%Y-%m-%d").date()
        except ValueError:
            continue  # ignore malformed lines rather than refusing to start
        days[day] = comment.strip()
    return days


def coverage_warning(holidays, today, min_days=60):
    """Warn when the hand-maintained holiday list is about to run out.

    Past the last listed holiday every real one looks like an ordinary
    trading day: the tool would announce an open market that is actually
    shut, and the holiday-eve reminder would never fire again. Being wrong
    while sounding confident is the failure this whole tool exists to avoid,
    so it says so out loud instead.
    """
    if not holidays:
        return ("holidays.txt lists no holidays: every day will be treated as "
                "a trading day. Add the exchange calendar.")
    last = max(holidays)
    left = (last - today).days
    if left < 0:
        return (f"holidays.txt expired on {last:%Y-%m-%d}: holidays after that "
                "date are being treated as trading days. Add the new calendar.")
    if left <= min_days:
        return (f"holidays.txt runs out on {last:%Y-%m-%d} ({left} days left). "
                "Add next year's exchange calendar.")
    return None


def calendar_notice(day, holidays):
    """Spoken nudge while coverage_warning() applies, else None."""
    if not coverage_warning(holidays, day):
        return None
    if not holidays:
        return "Holiday list is empty. Update it."
    last = max(holidays)
    return f"Holiday list {'ended' if last < day else 'ends'} {last:%d %B}. Update it."


def next_trading_day(day, holidays, limit=15):
    day += timedelta(days=1)
    for _ in range(limit):
        if is_trading_day(day, holidays):
            return day
        day += timedelta(days=1)
    return day


def holiday_notice(day, holidays):
    """Announcement for the last working day before an exchange holiday.

    Returns None on any other day. The reminder lands on the day before the
    holiday when that is a working day, and skips back over the weekend
    otherwise - a Monday holiday is announced on the Friday before.
    """
    if not is_trading_day(day, holidays):
        return None          # the reminder belongs on the previous trading day

    closed, cursor = [], day + timedelta(days=1)
    for _ in range(15):
        if is_trading_day(cursor, holidays):
            break
        # A holiday landing on a weekend costs no trading day, so it is not
        # worth announcing.
        if cursor in holidays and cursor.weekday() < 5:
            closed.append(cursor)
        cursor += timedelta(days=1)
    if not closed:
        return None

    parts = []
    for d in closed:
        when = "tomorrow" if (d - day).days == 1 else d.strftime("%A")
        name = holidays.get(d) if isinstance(holidays, dict) else ""
        parts.append(f"{when}, {d.strftime('%d %B')}" + (f", {name}" if name else ""))
    return ("Closed " + ", and ".join(parts)
            + f". Resumes {cursor.strftime('%A %d %B')}.")


def is_trading_day(day, holidays):
    return day.weekday() < 5 and day not in holidays


def _shift_back_to_trading_day(day, holidays):
    """Expiry moves to the previous trading day when it lands on a holiday."""
    for _ in range(10):
        if is_trading_day(day, holidays):
            return day
        day -= timedelta(days=1)
    return day


def _last_weekday_of_month(day, weekday):
    last = date(day.year, day.month, 1) + timedelta(days=32)
    last = date(last.year, last.month, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _weekly_expiry_for(day, weekday, holidays):
    """The actual expiry of the next scheduled `weekday` on or after `day`.

    Looking forward rather than within the calendar week matters when the
    shift crosses a weekend: Monday and Tuesday both holidays put Tuesday's
    expiry on the Friday before, which belongs to the previous week.
    """
    scheduled = day + timedelta(days=(weekday - day.weekday()) % 7)
    return _shift_back_to_trading_day(scheduled, holidays)


def expiry_labels(day, holidays, nse=True, bse=True):
    """Human labels for any expiries falling on `day` (may be empty)."""
    labels = []
    for enabled, weekday, index in ((nse, TUESDAY, "Nifty"), (bse, THURSDAY, "Sensex")):
        if not enabled:
            continue
        monthly = _shift_back_to_trading_day(
            _last_weekday_of_month(day, weekday), holidays)
        if day == monthly:
            labels.append(f"{index} monthly expiry")
        elif day == _weekly_expiry_for(day, weekday, holidays):
            labels.append(f"{index} weekly expiry")
    return labels


def announcement(event, day, holidays, expiry_nse=True, expiry_bse=True):
    """Spoken text for an event, or None when it has nothing to say today."""
    if event.key == "holiday_eve":
        return holiday_notice(day, holidays)
    if event.key == "calendar_check":
        return calendar_notice(day, holidays)
    if event.key == "expiry_close":
        labels = expiry_labels(day, holidays, expiry_nse, expiry_bse)
        if not labels:
            return None
        stopped = [label.split()[0] for label in labels]
        running = [name for name, on in (("Nifty", expiry_nse), ("Sensex", expiry_bse))
                   if on and name not in stopped]
        text = " and ".join(stopped) + " options stop trading."
        return text + (f" {' and '.join(running)} running." if running else "")
    text = event.text
    if event.key == "market_open":
        labels = expiry_labels(day, holidays, expiry_nse, expiry_bse)
        if labels:
            text += " " + " and ".join(labels) + "."
    return text


def next_event(after, enabled, holidays, horizon_days=30, after_key=None):
    """The first enabled event after `after`, or None.

    `enabled` is a set of event keys. Non-trading days are skipped. An event
    at exactly `after` counts only if it comes later in EVENTS than
    `after_key` (the one just announced): two events in the same minute
    both fire, where a plain "strictly after" silently dropped the second.
    """
    if not enabled:
        return None
    last = (after, ORDER.get(after_key, len(EVENTS)))
    day = after.date()
    for _ in range(horizon_days):
        if not is_trading_day(day, holidays):
            day += timedelta(days=1)
            continue
        for event in EVENTS:
            if event.key not in enabled:
                continue
            when = event.at(day)
            if (when, ORDER[event.key]) > last:
                return when, event
        day += timedelta(days=1)
    return None
