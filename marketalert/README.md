# MarketAlert

Speaks NSE/BSE equity session events through the speakers. Runs hidden in the
background and starts automatically when you log in.

## Reminders

Enabled now (edit `config.json` to change):

| Time  | Announcement |
|-------|--------------|
| 09:07 | "Update Stock Action CSV." *(personal prep reminder, not an exchange event)* |
| 09:15 | "Market open." *(+ "Nifty/Sensex weekly/monthly expiry" when applicable)* |
| 15:30 | "Nifty options stop trading. Sensex running." (or the reverse on Sensex expiry) *(`expiry_close`: expiry days only, silent otherwise)* |
| 15:30 | "Auction session start." *(cash-market closing auction, every trading day; after the expiry message on expiry days)* |
| 15:45 | "Market close." *(F&O close, every day)* |
| 15:45 | "Holiday list ends 25 December. Update it." *(`calendar_check`: only once `holidays.txt` has 60 days or less left)* |
| 16:00 | "MCX session start." *(personal reminder; follows the NSE calendar, so it is skipped on NSE holidays even when MCX trades)* |

`calendar_check` is on even if your `config.json` does not mention it; set it
to `false` there to silence it.

Deliberately terse — these fire during live trading, so a long sentence is
still playing when the next thing needs attention. Edit the `text` of any
event in `market_schedule.py` to reword it.

Available but switched off — flip to `true` in `config.json` to enable:

| Key | Time | Announcement |
|-----|------|--------------|
| `pre_open` | 09:00 | "Pre-open started." |
| `pre_open_limit` | 09:05 | "Market orders closed. Limit only." |
| `pre_open_close` | 09:10 | "Pre-open closed. Price discovery." |
| `cas_limit` | 15:36 | "Auction limit orders only." |
| `cas_end` | 15:40 | "Auction session end." |
| `post_close_start` | 15:50 | "Post close started." |
| `market_closed` | 16:00 | "Post close ended. Market closed." |
| `holiday_eve` | 17:00 | "Closed tomorrow, 02 October, Mahatma Gandhi Jayanti. Resumes Monday 05 October." |

The enabled set is for an index options trader: of the closing auction only
its start is announced.

Nothing is announced on weekends or exchange holidays.

**Holiday reminder rule:** it speaks at 17:00 on the **previous trading day**.
That is the day before the holiday when the day before is a working day (holiday
Tue 20 Oct -> reminder Mon 19 Oct), and skips back over the weekend otherwise
(holiday Mon 14 Sep -> reminder Fri 11 Sep, because the 13th is a Sunday and the
12th a Saturday). Consecutive holidays are announced together, and a holiday
falling on a weekend is not announced since no trading day is lost.

## Timings source

Reflects the rules in force from 7 December 2026 (NSE circulars of
3 December implementing SEBI's framework of 15 October 2026):

- **Cash market:** every stock trades 09:15-15:30. The **Closing Auction
  Session** runs 15:30-15:40: reference price 15:30-15:31, market and limit
  orders 15:31-15:36, limit only after that, order entry closing at random
  between 15:38 and 15:40.
- **Derivatives close at 15:45**, except **expiring index contracts, which
  stop at 15:30** on their expiry day. Stock F&O runs to 15:45 even on expiry.
- **Post-close** 15:50-16:00.
- **Expiry:** NSE Nifty on Tuesday, BSE Sensex on Thursday (weekly), last
  Tuesday / last Thursday for monthly. Shifts to the previous trading day when
  it lands on a holiday.

## Controls

- `start_marketalert.vbs` — start it silently (also what runs at login)
- `stop_marketalert.bat` — stop it; also pauses its watchdog until the start
  script runs or you log in again
- `marketalert.log` — what was announced and when; rolls over at 512 KB,
  keeping one previous generation as `marketalert.log.1`
- `holidays.txt` — exchange holidays, one per line; the trailing comment is the
  name spoken in the holiday reminder. Read at startup, so stop and start
  MarketAlert after editing it.
- `config.json` — voice, which reminders are on, loudness

## Audio behaviour

- Plays on the speaker named in `config.json` regardless of which device
  Windows treats as default, so connected earbuds do not steal the
  announcement. If that speaker is missing it uses any other connected
  speaker (never Bluetooth earbuds or monitor audio), and only with no speaker
  at all falls back to the default output rather than staying silent.
- Low system volume cannot silence it: volume is raised to at least
  `volume_floor_percent` (90) and unmuted for the announcement, then put back
  exactly as it was. Speech is also loudness-processed (+7.6 dB) so it carries.
- `volume_max_percent` (default 100, minimum 10) caps the volume while
  speaking, for a speaker that is too loud at its normal level. Set it and
  `volume_floor_percent` to the same value for an exact level. It wins if
  the two clash.
- Raise `voice_gain` above 1.0 if you want it louder still.
- `speech_rate` (default `2`) sets the speaking speed on the System.Speech
  scale of -10 to 10, where 0 is normal. It is part of the cache key, so
  changing it re-renders every phrase on the next start.

## Known gaps

- **Muhurat trading** (Sunday 2026-11-08) is not scheduled — NSE publishes those
  timings by circular closer to the date. Add it manually once known.
- Holidays are a static list; update `holidays.txt` when NSE publishes 2027.
  Once it is within 60 days of running out, `calendar_check` says so at 15:45
  every trading day and each startup logs a warning — past the last listed
  date each real holiday would otherwise look like an ordinary trading day and
  be announced as an open market.
- A mistyped number in `config.json` is reported in the log and replaced with
  its default, rather than stopping the tool.

## Tests

```
python -m unittest discover -p "test_*.py"
```
