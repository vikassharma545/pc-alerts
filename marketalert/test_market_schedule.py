"""Tests for the NSE/BSE session schedule."""
import unittest
from datetime import date, datetime

import market_schedule as ms
from market_schedule import (EVENTS_BY_KEY, announcement, expiry_labels,
                             holiday_notice, is_trading_day, next_event,
                             parse_holidays)

# Real 2026 dates used below:
#   2026-09-11 Fri, 2026-09-12 Sat, 2026-09-14 Mon = Ganesh Chaturthi (holiday),
#   2026-09-15 Tue, 2026-09-29 Tue = last Tuesday of September.
HOLIDAYS = {date(2026, 9, 14), date(2026, 10, 2), date(2026, 12, 25)}
ALL = set(EVENTS_BY_KEY)


class ParseHolidaysTests(unittest.TestCase):
    def test_parses_dates_and_ignores_comments_and_junk(self):
        text = ("# header\n"
                "2026-01-26  # Republic Day\n"
                "\n"
                "not-a-date\n"
                "2026-12-25\n")
        self.assertEqual(set(parse_holidays(text)),
                         {date(2026, 1, 26), date(2026, 12, 25)})

    def test_captures_holiday_names_for_the_spoken_notice(self):
        parsed = parse_holidays("2026-01-26  # Republic Day")
        self.assertEqual(parsed[date(2026, 1, 26)], "Republic Day")


class TradingDayTests(unittest.TestCase):
    def test_weekday_is_a_trading_day(self):
        self.assertTrue(is_trading_day(date(2026, 9, 11), HOLIDAYS))

    def test_weekend_is_not(self):
        self.assertFalse(is_trading_day(date(2026, 9, 12), HOLIDAYS))
        self.assertFalse(is_trading_day(date(2026, 9, 13), HOLIDAYS))

    def test_holiday_is_not(self):
        self.assertFalse(is_trading_day(date(2026, 9, 14), HOLIDAYS))


class NextEventTests(unittest.TestCase):
    def test_finds_next_event_same_day(self):
        when, event = next_event(datetime(2026, 9, 11, 9, 16), ALL, HOLIDAYS)
        self.assertEqual(event.key, "expiry_close")
        self.assertEqual(when, datetime(2026, 9, 11, 15, 30))

    def test_rolls_over_to_next_trading_day_after_close(self):
        # Friday evening -> skips Sat, Sun, and Monday's holiday -> Tuesday
        when, event = next_event(datetime(2026, 9, 11, 20, 0), ALL, HOLIDAYS)
        self.assertEqual(when.date(), date(2026, 9, 15))
        self.assertEqual(event.key, "pre_open")

    def test_respects_enabled_subset(self):
        when, event = next_event(datetime(2026, 9, 11, 8, 0),
                                 {"market_open", "fno_close"}, HOLIDAYS)
        self.assertEqual(event.key, "market_open")
        self.assertEqual(when, datetime(2026, 9, 11, 9, 15))

    def test_event_exactly_now_is_not_returned_again(self):
        when, event = next_event(datetime(2026, 9, 11, 9, 15), ALL, HOLIDAYS)
        self.assertNotEqual(when, datetime(2026, 9, 11, 9, 15))
        self.assertEqual(event.key, "expiry_close")

    def test_no_enabled_events_returns_none(self):
        self.assertIsNone(next_event(datetime(2026, 9, 11, 9, 0), set(), HOLIDAYS))

    def test_events_come_in_chronological_order(self):
        cursor = datetime(2026, 9, 11, 0, 0)
        seen = []
        for _ in range(6):
            when, event = next_event(cursor, ALL, HOLIDAYS)
            seen.append(event.key)
            cursor = when
        self.assertEqual(seen, ["pre_open", "pre_open_limit", "stock_action_csv",
                                "pre_open_close", "market_open", "expiry_close"])


class ExpiryTests(unittest.TestCase):
    def test_tuesday_is_nse_weekly_expiry(self):
        self.assertIn("Nifty weekly expiry",
                      expiry_labels(date(2026, 9, 15), HOLIDAYS))

    def test_thursday_is_bse_weekly_expiry(self):
        self.assertIn("Sensex weekly expiry",
                      expiry_labels(date(2026, 9, 17), HOLIDAYS))

    def test_ordinary_day_has_no_expiry(self):
        self.assertEqual(expiry_labels(date(2026, 9, 11), HOLIDAYS), [])

    def test_last_tuesday_is_monthly_not_weekly(self):
        labels = expiry_labels(date(2026, 9, 29), HOLIDAYS)
        self.assertIn("Nifty monthly expiry", labels)
        self.assertNotIn("Nifty weekly expiry", labels)

    def test_expiry_shifts_back_when_tuesday_is_a_holiday(self):
        # 2026-12-29 is a Tuesday; make it a holiday and expiry moves to Monday
        holidays = {date(2026, 12, 29), date(2026, 12, 25)}
        self.assertIn("Nifty monthly expiry",
                      expiry_labels(date(2026, 12, 28), holidays))
        self.assertEqual(expiry_labels(date(2026, 12, 29), holidays), [])

    def test_can_disable_one_exchange(self):
        labels = expiry_labels(date(2026, 9, 17), HOLIDAYS, nse=True, bse=False)
        self.assertEqual(labels, [])

    def test_expiry_moved_back_over_a_weekend_is_still_announced(self):
        # Mon 1 and Tue 2 March 2027 both closed: Tuesday's expiry lands on
        # Fri 26 February, which sits in the previous calendar week.
        holidays = {date(2027, 3, 1), date(2027, 3, 2)}
        self.assertEqual(expiry_labels(date(2027, 2, 26), holidays, bse=False),
                         ["Nifty weekly expiry"])
        self.assertEqual(expiry_labels(date(2027, 2, 26), set(), bse=False), [])

    def test_day_after_a_shifted_expiry_is_not_an_expiry(self):
        # Tue 29 Dec 2026 closed, expiry moved to Monday; Wednesday is ordinary
        holidays = {date(2026, 12, 29), date(2026, 12, 25)}
        self.assertEqual(expiry_labels(date(2026, 12, 30), holidays, bse=False), [])


class CalendarCheckTests(unittest.TestCase):
    """The holiday list running out must be heard, not just logged."""

    EVENT = EVENTS_BY_KEY["calendar_check"]
    LIST = {date(2026, 12, 25): "Christmas"}

    def test_silent_while_coverage_is_comfortable(self):
        self.assertIsNone(announcement(self.EVENT, date(2026, 9, 1), self.LIST))

    def test_speaks_once_the_list_is_nearly_out(self):
        self.assertEqual(announcement(self.EVENT, date(2026, 11, 27), self.LIST),
                         "Holiday list ends 25 December. Update it.")

    def test_speaks_after_the_list_has_run_out(self):
        self.assertEqual(announcement(self.EVENT, date(2027, 1, 4), self.LIST),
                         "Holiday list ended 25 December. Update it.")

    def test_speaks_when_there_are_no_holidays(self):
        self.assertEqual(announcement(self.EVENT, date(2026, 11, 27), {}),
                         "Holiday list is empty. Update it.")

    def test_fires_after_the_close_not_during_trading(self):
        self.assertEqual((self.EVENT.hour, self.EVENT.minute), (15, 45))

    def test_wording_is_terse(self):
        longest = announcement(self.EVENT, date(2027, 1, 4),
                               {date(2026, 9, 30): "x"})    # longest month name
        self.assertLessEqual(len(longest), 45)


class AnnouncementTests(unittest.TestCase):
    def test_plain_event_text_unchanged(self):
        text = announcement(EVENTS_BY_KEY["cas_start"], date(2026, 9, 11), HOLIDAYS)
        self.assertEqual(text, EVENTS_BY_KEY["cas_start"].text)

    def test_open_on_expiry_day_mentions_expiry(self):
        text = announcement(EVENTS_BY_KEY["market_open"], date(2026, 9, 15), HOLIDAYS)
        self.assertIn("Market open", text)
        self.assertIn("Nifty weekly expiry", text)

    def test_open_on_ordinary_day_has_no_expiry_note(self):
        text = announcement(EVENTS_BY_KEY["market_open"], date(2026, 9, 11), HOLIDAYS)
        self.assertNotIn("expiry", text)

    def test_timings_match_the_7_december_2026_rules(self):
        times = {k: (EVENTS_BY_KEY[k].hour, EVENTS_BY_KEY[k].minute)
                 for k in ("expiry_close", "cas_start", "cas_limit", "cas_end", "fno_close")}
        self.assertEqual(times, {"expiry_close": (15, 30), "cas_start": (15, 30),
                                 "cas_limit": (15, 36), "cas_end": (15, 40),
                                 "fno_close": (15, 45)})


class ExpiryCloseTests(unittest.TestCase):
    """Expiring index contracts stop at 15:30; the rest of F&O runs to 15:45."""

    EVENT = EVENTS_BY_KEY["expiry_close"]

    def test_nifty_expiry_day(self):
        self.assertEqual(announcement(self.EVENT, date(2026, 9, 15), HOLIDAYS),
                         "Nifty options stop trading. Sensex running.")

    def test_sensex_expiry_day(self):
        self.assertEqual(announcement(self.EVENT, date(2026, 9, 17), HOLIDAYS),
                         "Sensex options stop trading. Nifty running.")

    def test_monthly_expiry_day(self):
        self.assertEqual(announcement(self.EVENT, date(2026, 9, 29), HOLIDAYS),
                         "Nifty options stop trading. Sensex running.")

    def test_both_expiring_together(self):
        # Wed 30 Sep and Thu 1 Oct closed: Sensex expiry moves back onto
        # Tue 29 Sep, Nifty's monthly expiry
        holidays = {date(2026, 9, 30), date(2026, 10, 1)}
        self.assertEqual(announcement(self.EVENT, date(2026, 9, 29), holidays),
                         "Nifty and Sensex options stop trading.")

    def test_no_running_note_for_a_switched_off_exchange(self):
        self.assertEqual(announcement(self.EVENT, date(2026, 9, 15), HOLIDAYS,
                                      expiry_bse=False),
                         "Nifty options stop trading.")

    def test_silent_on_a_non_expiry_day(self):
        self.assertIsNone(announcement(self.EVENT, date(2026, 9, 11), HOLIDAYS))

    def test_silent_when_that_exchange_is_switched_off(self):
        self.assertIsNone(announcement(self.EVENT, date(2026, 9, 15), HOLIDAYS,
                                       expiry_nse=False))

    def test_follows_an_expiry_shifted_by_a_holiday(self):
        holidays = {date(2026, 12, 29), date(2026, 12, 25)}
        self.assertEqual(announcement(self.EVENT, date(2026, 12, 28), holidays),
                         "Nifty options stop trading. Sensex running.")


class HolidayNoticeTests(unittest.TestCase):
    NAMED = {date(2026, 9, 14): "Ganesh Chaturthi",
             date(2026, 10, 2): "Mahatma Gandhi Jayanti"}

    def test_friday_before_a_monday_holiday_announces_it(self):
        text = holiday_notice(date(2026, 9, 11), self.NAMED)
        self.assertIn("Ganesh Chaturthi", text)
        self.assertIn("14 September", text)
        self.assertIn("Tuesday 15 September", text)   # when trading resumes

    def test_day_directly_before_holiday_says_tomorrow(self):
        # 2026-10-01 is a Thursday; 2026-10-02 is a holiday
        text = holiday_notice(date(2026, 10, 1), self.NAMED)
        self.assertIn("tomorrow", text)

    def test_ordinary_weekday_gets_no_notice(self):
        self.assertIsNone(holiday_notice(date(2026, 9, 9), self.NAMED))

    def test_plain_weekend_is_not_announced_as_a_holiday(self):
        # Friday 2026-09-04: only Sat/Sun follow, which is routine
        self.assertIsNone(holiday_notice(date(2026, 9, 4), self.NAMED))

    def test_announcement_returns_none_when_no_holiday_follows(self):
        text = announcement(EVENTS_BY_KEY["holiday_eve"], date(2026, 9, 9), self.NAMED)
        self.assertIsNone(text)

    def test_announcement_returns_notice_on_holiday_eve(self):
        text = announcement(EVENTS_BY_KEY["holiday_eve"], date(2026, 9, 11), self.NAMED)
        self.assertIn("Ganesh Chaturthi", text)

    def test_reminder_is_the_day_before_when_that_is_a_working_day(self):
        # Holiday Tue 20 Oct -> reminded Mon 19 Oct
        oct20 = {date(2026, 10, 20): "Dussehra"}
        self.assertIsNotNone(holiday_notice(date(2026, 10, 19), oct20))
        self.assertIsNone(holiday_notice(date(2026, 10, 18), oct20))   # Sunday
        self.assertIsNone(holiday_notice(date(2026, 10, 16), oct20))   # Friday

    def test_reminder_skips_back_to_friday_over_a_weekend(self):
        # Holiday Mon 14 Sept: the 13th is Sunday and 12th Saturday, so the
        # reminder must land on Friday the 11th.
        self.assertIsNone(holiday_notice(date(2026, 9, 13), self.NAMED))
        self.assertIsNone(holiday_notice(date(2026, 9, 12), self.NAMED))
        self.assertIsNotNone(holiday_notice(date(2026, 9, 11), self.NAMED))

    def test_reminder_day_is_always_a_trading_day(self):
        import market_schedule as sched
        from datetime import timedelta
        for holiday in (date(2026, 1, 26), date(2026, 9, 14), date(2026, 10, 20),
                        date(2026, 12, 25), date(2026, 4, 3)):
            named = {holiday: "Test Holiday"}
            day, found = holiday - timedelta(days=1), None
            for _ in range(7):
                if holiday_notice(day, named):
                    found = day
                    break
                day -= timedelta(days=1)
            self.assertIsNotNone(found, f"no reminder before {holiday}")
            self.assertTrue(sched.is_trading_day(found, named))

    def test_weekend_holiday_is_not_announced(self):
        # A holiday on a Saturday costs no trading day
        saturday = {date(2027, 1, 2): "Weekend Holiday"}
        self.assertIsNone(holiday_notice(date(2027, 1, 1), saturday))

    def test_holiday_eve_fires_at_five_pm(self):
        event = EVENTS_BY_KEY["holiday_eve"]
        self.assertEqual((event.hour, event.minute), (17, 0))

    def test_no_events_at_all_on_the_holiday_itself(self):
        self.assertFalse(is_trading_day(date(2026, 9, 14), self.NAMED))
        when, _ = next_event(datetime(2026, 9, 14, 0, 1), ALL, self.NAMED)
        self.assertEqual(when.date(), date(2026, 9, 15))


class HolidayCoverageTests(unittest.TestCase):
    """The calendar is hand-maintained and silently runs out.

    Once past the last listed holiday every real holiday looks like a normal
    trading day: the tool announces an open market that is shut, and the
    holiday-eve reminder never fires again. Nothing warned about this.
    """

    HOLIDAYS = {date(2026, 12, 25): "Christmas",
                date(2026, 1, 26): "Republic Day"}

    def test_warns_when_the_calendar_is_nearly_exhausted(self):
        msg = ms.coverage_warning(self.HOLIDAYS, date(2026, 11, 20), min_days=60)
        self.assertIsNotNone(msg)
        self.assertIn("2026-12-25", msg)

    def test_silent_while_coverage_is_comfortable(self):
        self.assertIsNone(
            ms.coverage_warning(self.HOLIDAYS, date(2026, 6, 1), min_days=60))

    def test_warns_once_the_calendar_has_run_out(self):
        msg = ms.coverage_warning(self.HOLIDAYS, date(2027, 3, 1), min_days=60)
        self.assertIsNotNone(msg)
        self.assertIn("expired", msg)

    def test_warns_when_there_are_no_holidays_at_all(self):
        self.assertIsNotNone(ms.coverage_warning({}, date(2026, 6, 1)))

    def test_boundary_is_inclusive_of_the_threshold(self):
        # exactly min_days of cover left is still too little
        self.assertIsNotNone(
            ms.coverage_warning(self.HOLIDAYS, date(2026, 10, 26), min_days=60))


class HolidayEveDayChoiceTests(unittest.TestCase):
    """The reminder lands on the last trading day, never on a closed one.

    A comment claimed holiday_eve needed to fire on weekends too. It does
    not: holiday_notice() scans forward across the weekend, so a Monday
    holiday is announced on the Friday. These lock that in.
    """

    def test_fires_on_the_friday_before_a_monday_holiday(self):
        self.assertIsNotNone(holiday_notice(date(2026, 9, 11), HOLIDAYS))

    def test_silent_on_the_saturday_before_a_monday_holiday(self):
        self.assertIsNone(holiday_notice(date(2026, 9, 12), HOLIDAYS))

    def test_silent_on_the_sunday_before_a_monday_holiday(self):
        self.assertIsNone(holiday_notice(date(2026, 9, 13), HOLIDAYS))

    def test_scheduler_never_offers_holiday_eve_on_a_weekend(self):
        # walk a month of scheduled holiday_eve events: every one is a weekday
        cursor = datetime(2026, 9, 1, 0, 0)
        for _ in range(20):
            found = next_event(cursor, {"holiday_eve"}, HOLIDAYS)
            if found is None:
                break
            when, _event = found
            self.assertLess(when.weekday(), 5,
                            f"holiday_eve scheduled on a weekend: {when}")
            cursor = when


class MessageLengthTests(unittest.TestCase):
    """Announcements are kept short so they are over quickly.

    These fire during live trading; a long sentence is still playing when
    the next thing needs attention.
    """

    EXPECTED = {
        "pre_open":         "Pre-open started.",
        "pre_open_limit":   "Market orders closed. Limit only.",
        "pre_open_close":   "Pre-open closed. Price discovery.",
        "market_open":      "Market open.",
        "cas_start":        "Auction session start.",
        "cas_limit":        "Auction limit orders only.",
        "cas_end":          "Auction session end.",
        "fno_close":        "Market close.",
        "post_close_start": "Post close started.",
        "market_closed":    "Post close ended. Market closed.",
        "mcx_start":        "MCX session start.",
    }

    def test_every_event_uses_the_short_wording(self):
        for key, expected in self.EXPECTED.items():
            self.assertEqual(ms.EVENTS_BY_KEY[key].text, expected, key)

    def test_no_announcement_is_long_winded(self):
        for key, event in ms.EVENTS_BY_KEY.items():
            if event.text:
                self.assertLessEqual(len(event.text), 45, f"{key} is too long")

    def test_expiry_suffix_is_terse(self):
        text = announcement(EVENTS_BY_KEY["market_open"], date(2026, 9, 15), HOLIDAYS)
        self.assertEqual(text, "Market open. Nifty weekly expiry.")

    def test_holiday_notice_is_terse(self):
        named = {date(2026, 10, 2): "Mahatma Gandhi Jayanti"}
        text = holiday_notice(date(2026, 10, 1), named)
        self.assertEqual(
            text,
            "Closed tomorrow, 02 October, Mahatma Gandhi Jayanti. "
            "Resumes Monday 05 October.")

    def test_holiday_notice_still_names_a_later_holiday_by_weekday(self):
        named = {date(2026, 9, 14): "Ganesh Chaturthi"}
        text = holiday_notice(date(2026, 9, 11), named)
        self.assertEqual(
            text,
            "Closed Monday, 14 September, Ganesh Chaturthi. "
            "Resumes Tuesday 15 September.")


class StockActionReminderTests(unittest.TestCase):
    """A personal prep reminder, not an exchange event.

    It rides on the same schedule so it is skipped on holidays and weekends
    like everything else.
    """

    def test_event_exists_at_the_right_time(self):
        e = ms.EVENTS_BY_KEY["stock_action_csv"]
        self.assertEqual((e.hour, e.minute), (9, 7))
        self.assertEqual(e.text, "Update Stock Action CSV.")

    def test_it_sits_between_the_pre_open_events_in_order(self):
        keys = [e.key for e in ms.EVENTS]
        self.assertLess(keys.index("pre_open_limit"), keys.index("stock_action_csv"))
        self.assertLess(keys.index("stock_action_csv"), keys.index("pre_open_close"))

    def test_events_stay_in_chronological_order(self):
        # next_event returns the first matching event in list order
        times = [(e.hour, e.minute) for e in ms.EVENTS]
        self.assertEqual(times, sorted(times), "EVENTS is no longer chronological")

    def test_it_is_announced_on_a_trading_day(self):
        text = announcement(ms.EVENTS_BY_KEY["stock_action_csv"],
                            date(2026, 9, 16), HOLIDAYS)
        self.assertEqual(text, "Update Stock Action CSV.")

    def test_it_is_scheduled_before_the_open(self):
        when, event = next_event(datetime(2026, 9, 16, 0, 0),
                                 {"stock_action_csv", "market_open"}, HOLIDAYS)
        self.assertEqual(event.key, "stock_action_csv")
        self.assertEqual(when, datetime(2026, 9, 16, 9, 7))

    def test_it_is_skipped_on_a_holiday(self):
        when, _ = next_event(datetime(2026, 9, 14, 0, 0),
                             {"stock_action_csv"}, HOLIDAYS)
        self.assertEqual(when, datetime(2026, 9, 15, 9, 7))  # jumped past Mon


class McxReminderTests(unittest.TestCase):
    """A 16:00 personal reminder that shares its minute with market_closed."""

    BOTH = {"market_closed", "mcx_start"}

    def test_event_exists_at_the_right_time(self):
        e = ms.EVENTS_BY_KEY["mcx_start"]
        self.assertEqual((e.hour, e.minute), (16, 0))
        self.assertEqual(e.text, "MCX session start.")

    def test_it_is_announced_on_a_trading_day(self):
        self.assertEqual(announcement(ms.EVENTS_BY_KEY["mcx_start"],
                                      date(2026, 9, 16), HOLIDAYS),
                         "MCX session start.")

    def test_it_is_skipped_on_a_holiday(self):
        when, _ = next_event(datetime(2026, 9, 14, 0, 0), {"mcx_start"}, HOLIDAYS)
        self.assertEqual(when, datetime(2026, 9, 15, 16, 0))  # jumped past Mon

    def test_same_minute_event_after_the_one_just_announced_still_fires(self):
        # strictly-after scheduling used to drop the second 16:00 event
        four = datetime(2026, 9, 16, 16, 0)
        when, event = next_event(four, self.BOTH, HOLIDAYS, after_key="market_closed")
        self.assertEqual((when, event.key), (four, "mcx_start"))

    def test_same_minute_events_do_not_repeat(self):
        when, event = next_event(datetime(2026, 9, 16, 16, 0), self.BOTH, HOLIDAYS,
                                 after_key="mcx_start")
        self.assertEqual((when, event.key),
                         (datetime(2026, 9, 17, 16, 0), "market_closed"))


if __name__ == "__main__":
    unittest.main()
