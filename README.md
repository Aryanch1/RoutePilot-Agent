# RoutePilot Agent

A Jarvis like travel helper assistant built by Aryanmouli Cherupalli.
You speak in plain words. RoutePilot plans the step, uses its tools,
verifies the result against what it stored, and reports back plainly.
It never books, buys, or sends anything.

## What it does

- Trips in plain words: destination, dates, budget, nights counted,
  duplicate trips refused, end before start refused, countdown to the
  next trip.
- A day by day itinerary with a warning when two plans clash at the
  same time.
- Packing lists for beach, cold, business, hiking, and city trips,
  scaled to the number of days, with packed check offs.
- A documents checklist created with every trip. RoutePilot never
  guesses visa or entry rules; it tells you to check official sources.
- Trip spending against budget, with budget left and per night figures.
- Currency conversion with your own rate only, never a guessed live
  rate. Timezone difference and conversion, flight time maths.
- Preference memory that persists between sessions and can be viewed
  and cleared: home airport, seat preference, and anything else.
- An approval inbox for destructive actions (delete all trips, clear
  memory) with risk labels, a plain consequence line, approve, edit,
  reject, and snooze, and 48 hour expiry for stale requests.
- Reminders and follow up tracking, closed only when you resolve them.
- A daily travel briefing: next trip, budget, packing and documents
  still open, reminders due, follow ups, approvals waiting.
- Voice input and output where the platform allows, typed fallback
  everywhere else, said plainly.
- Gemini governs general questions when a key is present. With no
  key, or a key that does not work, RoutePilot says plainly that it is
  in offline demo mode and every local tool still works. It never
  invents prices, schedules, or visa rules.

## Example session

Real output from a local run. The full 28 command trial is in
`examples/trial-session.txt`.

```text
you> plan trip to Lisbon from 2027-03-10 to 2027-03-14 budget 1200
[demo] plan: save trip to Lisbon
Trip saved: Lisbon, 2027-03-10 to 2027-03-14 (4 nights), budget 1,200.00. A documents checklist is ready; say documents. Nothing was booked.

you> on 2027-03-11 at 10:00 boat tour
[demo] plan: add itinerary item
Added to Lisbon itinerary: 2027-03-11 10:00 boat tour. Warning: visit the museum is already at that time, so the two clash.

you> spent 80 on hotel
[demo] plan: log trip expense
Logged 80.00 on hotel for Lisbon. Trip spending so far: 80.00. Budget left: 1,120.00.

you> convert 22:00 from UTC-5 to UTC+1
[demo] plan: convert time
22:00 at UTC-5 is 04:00 at UTC+1 the next day.
```

## Run it

### Windows desktop (exe)

Download `RoutePilot.exe` from the Releases page
(tag `exe-v1.0.0`) and double click it. No install needed. The exe is
unsigned, so Windows SmartScreen may ask you to confirm the first
time. Choose More info, then Run anyway.

For live Gemini answers, set your free Gemini key as an environment
variable before launching:

```powershell
$env:GEMINI_API_KEY="your-key-here"
.\RoutePilot.exe
```

Without a key the app runs in clearly labelled offline demo mode.

### Desktop from source (Python 3.12, standard library only)

```bash
python desktop/cli.py "next trip"
python desktop/cli.py            # interactive, type help
python desktop/app.py            # desktop window
```

State lives in `routepilot-state.json`, or set `ROUTEPILOT_STATE`.

### Mobile and web (Expo)

Download `RoutePilot.apk` from the Releases page (tag `apk-v1.0.0`),
or run from source:

```bash
npm install
npm run web        # web app
npm run android    # Android
```

On mobile you can paste your own free Gemini key in the app; it stays
on the device. On web, the `/api/ask` endpoint reads `GEMINI_API_KEY`
from the server environment. No key anywhere means offline demo mode.

## How it works

One agent loop everywhere: understand the request, plan the step, call
the tool, verify against stored state, report back. The Python engine
(`desktop/agent.py`) and the JavaScript engine (`lib/engine.js`)
mirror each other command for command. Destructive actions never run
directly; they wait in the approval inbox for a human yes. The Gemini
key lives only in an environment variable or on your own device, never
in code.

## Tests

```bash
python -m pytest tests/test_agent.py -q   # 28 passed
npm test                                  # 14 passed
npm run typecheck && npm run lint         # clean
```

## Tech

Python standard library (desktop, CLI, Tkinter window, PyInstaller
exe), Expo and React Native (Android APK and web), Gemini for general
questions with offline demo fallback, GitHub Actions for the exe and
APK release builds.

## License

MIT License. Copyright (c) 2026 Aryanmouli Cherupalli.
