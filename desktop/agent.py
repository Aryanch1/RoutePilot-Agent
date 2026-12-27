"""RoutePilot Agent engine. Author: Aryanmouli Cherupalli. MIT License.

A Jarvis like travel helper assistant. Plain language commands in, a
clear plan, real tools, and a verified report back. Trip planning with
dates and budgets, a day by day itinerary with clash warnings, packing
lists scaled to trip length and kind, a documents checklist, trip
spending against budget, timezone and currency maths with your own
rates, flight time maths, preference memory you can view and clear, an
approval inbox for destructive actions, reminders, follow up tracking,
and a daily travel briefing. Gemini governs general questions when a
key is present in the environment; with no key the agent says plainly
that it is in offline demo mode and every local tool still works.
RoutePilot never books, buys, or sends anything.
"""

import json
import math
import os
import re
import urllib.request
from datetime import date, datetime, time, timedelta, timezone

GEMINI_MODEL = "gemini-2.0-flash"
APPROVAL_EXPIRY_HOURS = 48

HELP_TEXT = """RoutePilot commands, in plain words:
Trips: plan trip to Lisbon from 2027-03-10 to 2027-03-14 budget 1200 | trips | next trip | countdown
Itinerary: on 2027-03-11 at 10:00 visit the museum | itinerary
Packing: packing list for a beach trip 5 days | pack passport | packed passport | packing
Documents: documents | document done passport
Money: spent 80 on hotel | trip budget | convert 100 USD to EUR at rate 0.92
Time: time difference between UTC+1 and UTC-5 | convert 09:00 from UTC-5 to UTC+1 | flight time 3500 miles at 500 mph
Memory: remember home airport is EWR | what do you remember | forget everything
Approvals: approvals | approve 1 | reject 1 | snooze approval 1 | delete all trips
Reminders: remind me tomorrow to check in online | reminders | done reminder 1
Follow ups: follow up on visa appointment | follow ups | resolve follow up 1
Also: briefing | voice | help
RoutePilot never books, buys, or sends anything."""

PACKING_KINDS = {
    "beach": ["swimsuit", "sunscreen", "sandals", "sunglasses", "beach towel", "dry bag"],
    "cold": ["heavy coat", "gloves", "warm hat", "thermal layers", "waterproof boots", "lip balm"],
    "business": ["blazer", "dress shoes", "laptop", "laptop charger", "presentation notes", "wrinkle spray"],
    "hiking": ["hiking boots", "rain jacket", "water bottle", "trail snacks", "headlamp", "first aid kit"],
    "city": ["comfortable walking shoes", "small day bag", "umbrella", "power bank", "city map notes"],
}
PACKING_BASE = ["passport or ID", "phone charger", "toothbrush", "medicines", "wallet", "headphones"]
DEFAULT_DOCUMENTS = ["passport or ID", "booking confirmations", "travel insurance details",
                     "payment card", "emergency contacts", "copies of documents"]


def blank_state():
    return {
        "preferences": {},
        "trips": [],
        "itinerary": [],
        "packing": [],
        "documents": [],
        "expenses": [],
        "approvals": [],
        "reminders": [],
        "followUps": [],
        "counters": {"trip": 0, "item": 0, "expense": 0, "approval": 0,
                     "reminder": 0, "followUp": 0},
    }


def load_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        state = blank_state()
        state.update(data)
        return state
    except (OSError, ValueError):
        return blank_state()


def save_state(path, state):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)


def _now(now):
    if now is None:
        return datetime.now(timezone.utc)
    if isinstance(now, str):
        return datetime.fromisoformat(now.replace("Z", "+00:00"))
    return now


def _money(value):
    return f"{value:,.2f}"


def _parse_day(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _next_trip(state, today):
    upcoming = [t for t in state["trips"] if _parse_day(t["end"]) >= today]
    upcoming.sort(key=lambda t: t["start"])
    return upcoming[0] if upcoming else None


def _find_trip(state, name):
    name = name.strip().lower()
    for trip in state["trips"]:
        if trip["destination"].lower() == name:
            return trip
    for trip in state["trips"]:
        if name in trip["destination"].lower():
            return trip
    return None


def _expire_approvals(state, now):
    for approval in state["approvals"]:
        if approval["status"] != "pending":
            continue
        created = datetime.fromisoformat(approval["createdAt"])
        if now - created > timedelta(hours=APPROVAL_EXPIRY_HOURS):
            approval["status"] = "expired"


def _add_approval(state, kind, title, risk, consequence, now):
    state["counters"]["approval"] += 1
    approval = {
        "id": state["counters"]["approval"], "kind": kind, "title": title,
        "risk": risk, "consequence": consequence, "status": "pending",
        "createdAt": now.isoformat(), "snoozedUntil": None, "note": "",
    }
    state["approvals"].append(approval)
    return approval


def _approval_reply(approval):
    return (f"Approval needed (#{approval['id']}, risk: {approval['risk']}): "
            f"{approval['title']}. {approval['consequence']} "
            f"Say approve {approval['id']}, reject {approval['id']}, or "
            f"snooze approval {approval['id']}. It expires in "
            f"{APPROVAL_EXPIRY_HOURS} hours if you do nothing.")


def briefing(state, now):
    today = now.date()
    lines = [f"Travel briefing for {today.isoformat()}."]
    trip = _next_trip(state, today)
    if trip:
        start = _parse_day(trip["start"])
        days = (start - today).days
        when = "starts today" if days == 0 else (
            "is under way" if days < 0 else f"starts in {days} day{'s' if days != 1 else ''}")
        lines.append(f"Next trip: {trip['destination']} {trip['start']} to "
                     f"{trip['end']} ({when}).")
        spent = sum(e["amount"] for e in state["expenses"] if e["tripId"] == trip["id"])
        if trip["budget"]:
            lines.append(f"Trip budget {_money(trip['budget'])}, spent "
                         f"{_money(spent)}, left {_money(trip['budget'] - spent)}.")
        unpacked = [p for p in state["packing"]
                    if p["tripId"] == trip["id"] and not p["packed"]]
        if unpacked:
            lines.append(f"Still to pack: {len(unpacked)} item(s).")
        open_docs = [d for d in state["documents"]
                     if d["tripId"] == trip["id"] and not d["done"]]
        if open_docs:
            lines.append(f"Documents still open: {len(open_docs)}.")
    else:
        lines.append("No upcoming trip saved. Say: plan trip to Lisbon "
                     "from 2027-03-10 to 2027-03-14 budget 1200.")
    due = [r for r in state["reminders"] if not r["done"]
           and _parse_day(r["due"]) <= today]
    if due:
        lines.append("Reminders due: " + "; ".join(r["title"] for r in due) + ".")
    open_follow = [f for f in state["followUps"] if not f["done"]]
    if open_follow:
        lines.append("Open follow ups: " +
                     "; ".join(f["title"] for f in open_follow) + ".")
    pending = [a for a in state["approvals"] if a["status"] == "pending"]
    if pending:
        lines.append(f"{len(pending)} approval(s) waiting. Say approvals.")
    return "\n".join(lines)


def gemini_answer(command, preferences):
    """Live Gemini answer, or None. Key from environment only."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    prompt = (
        "You are RoutePilot, a travel assistant built by Aryanmouli "
        "Cherupalli. Answer plainly and briefly. Never invent prices, "
        "schedules, or visa rules; say when a fact must be checked with "
        "an official source. Preferences: "
        + json.dumps(preferences) + "\nUser: " + command)
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent",
        data=body, headers={"Content-Type": "application/json",
                            "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.load(response)
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return None


def handle(state, command, now=None, gemini_text=None):
    now = _now(now)
    today = now.date()
    _expire_approvals(state, now)
    text = " ".join(str(command).strip().split())
    low = text.lower()

    def result(tool, plan, reply, verified=True, mode="demo"):
        return {"state": state, "tool": tool, "plan": plan, "reply": reply,
                "verified": verified, "mode": mode}

    if not text or low in ("help", "commands"):
        return result("help", "show commands", HELP_TEXT)

    if low == "voice":
        return result("voice", "voice fallback",
                      "Voice input is not available in this desktop route, "
                      "so typed input stays on. The web app offers voice "
                      "buttons where the browser speech tools exist.")

    # Memory
    match = re.match(r"remember (.+?) is (.+)$", text, re.I)
    if match:
        key = match.group(1).strip().lower()
        state["preferences"][key] = match.group(2).strip()
        verified = state["preferences"].get(key) == match.group(2).strip()
        return result("memory", f"remember {key}",
                      f"Remembered: {key} is {state['preferences'][key]}.",
                      verified)
    if low in ("what do you remember", "memory", "preferences"):
        if not state["preferences"]:
            return result("memory", "show memory",
                          "Nothing remembered yet. Say: remember home "
                          "airport is EWR.")
        lines = [f"{k}: {v}" for k, v in sorted(state["preferences"].items())]
        return result("memory", "show memory",
                      "What I remember:\n" + "\n".join(lines))
    if low in ("forget everything", "clear memory"):
        approval = _add_approval(
            state, "clear-memory", "Clear all remembered preferences",
            "medium", "Every remembered preference is deleted. Trips stay.",
            now)
        return result("approval", "request approval to clear memory",
                      _approval_reply(approval))

    # Trips
    match = re.match(
        r"(?:plan|add) trip to (.+?) from (\d{4}-\d{2}-\d{2}) to "
        r"(\d{4}-\d{2}-\d{2})(?: budget ([\d,]+(?:\.\d+)?))?$", text, re.I)
    if match:
        destination = match.group(1).strip()
        start, end = _parse_day(match.group(2)), _parse_day(match.group(3))
        if not start or not end:
            return result("trip", "validate dates",
                          "Those dates do not look real. Use YYYY-MM-DD.",
                          False)
        if end < start:
            return result("trip", "validate dates",
                          "The end date is before the start date, so I "
                          "saved nothing. Check the dates and try again.",
                          False)
        for trip in state["trips"]:
            if (trip["destination"].lower() == destination.lower()
                    and trip["start"] == match.group(2)):
                return result("trip", "check duplicate",
                              f"A trip to {destination} starting "
                              f"{match.group(2)} is already saved, so I "
                              "did not add a duplicate.")
        budget = float(match.group(4).replace(",", "")) if match.group(4) else 0
        state["counters"]["trip"] += 1
        trip = {"id": state["counters"]["trip"], "destination": destination,
                "start": match.group(2), "end": match.group(3),
                "budget": budget}
        state["trips"].append(trip)
        for doc in DEFAULT_DOCUMENTS:
            state["counters"]["item"] += 1
            state["documents"].append(
                {"id": state["counters"]["item"], "tripId": trip["id"],
                 "item": doc, "done": False})
        nights = (end - start).days
        verified = _find_trip(state, destination) is not None
        reply = (f"Trip saved: {destination}, {trip['start']} to "
                 f"{trip['end']} ({nights} night{'s' if nights != 1 else ''})")
        if budget:
            reply += f", budget {_money(budget)}"
        reply += (". A documents checklist is ready; say documents. "
                  "Nothing was booked.")
        return result("trip", f"save trip to {destination}", reply, verified)
    if low in ("trips", "my trips", "list trips"):
        if not state["trips"]:
            return result("trip", "list trips",
                          "No trips saved yet. Say: plan trip to Lisbon "
                          "from 2027-03-10 to 2027-03-14 budget 1200.")
        lines = []
        for trip in sorted(state["trips"], key=lambda t: t["start"]):
            lines.append(f"{trip['destination']}: {trip['start']} to "
                         f"{trip['end']}" +
                         (f", budget {_money(trip['budget'])}"
                          if trip["budget"] else ""))
        return result("trip", "list trips", "\n".join(lines))
    if low in ("next trip", "countdown"):
        trip = _next_trip(state, today)
        if not trip:
            return result("trip", "find next trip",
                          "No upcoming trip saved yet.")
        days = (_parse_day(trip["start"]) - today).days
        when = ("starts today" if days == 0 else "is under way" if days < 0
                else f"starts in {days} day{'s' if days != 1 else ''}")
        return result("trip", "countdown",
                      f"Next trip: {trip['destination']} {when} "
                      f"({trip['start']} to {trip['end']}).")
    if low == "delete all trips":
        if not state["trips"]:
            return result("approval", "check trips",
                          "There are no trips to delete.")
        approval = _add_approval(
            state, "delete-trips", f"Delete all {len(state['trips'])} trip(s)",
            "high",
            "Every trip, itinerary item, packing item, document and trip "
            "expense is deleted. This cannot be undone.", now)
        return result("approval", "request approval to delete trips",
                      _approval_reply(approval))

    # Itinerary
    match = re.match(r"on (\d{4}-\d{2}-\d{2})(?: at (\d{1,2}:\d{2}))? (.+)$",
                     text, re.I)
    if match and _parse_day(match.group(1)):
        trip = _next_trip(state, today)
        if not trip:
            return result("itinerary", "find trip",
                          "Save a trip first, then add itinerary items.",
                          False)
        day, at, title = match.group(1), match.group(2) or "", match.group(3).strip()
        clash = [i for i in state["itinerary"]
                 if i["tripId"] == trip["id"] and i["day"] == day
                 and at and i["time"] == at]
        state["counters"]["item"] += 1
        state["itinerary"].append(
            {"id": state["counters"]["item"], "tripId": trip["id"],
             "day": day, "time": at, "title": title})
        verified = any(i["title"] == title and i["day"] == day
                       for i in state["itinerary"])
        reply = f"Added to {trip['destination']} itinerary: {day}" + \
            (f" {at}" if at else "") + f" {title}."
        if clash:
            reply += (f" Warning: {clash[0]['title']} is already at that "
                      "time, so the two clash.")
        return result("itinerary", "add itinerary item", reply, verified)
    if low in ("itinerary", "show itinerary"):
        trip = _next_trip(state, today)
        if not trip:
            return result("itinerary", "show itinerary",
                          "No upcoming trip saved yet.")
        items = sorted([i for i in state["itinerary"]
                        if i["tripId"] == trip["id"]],
                       key=lambda i: (i["day"], i["time"]))
        if not items:
            return result("itinerary", "show itinerary",
                          f"No itinerary items yet for {trip['destination']}. "
                          "Say: on 2027-03-11 at 10:00 visit the museum.")
        lines = [f"{trip['destination']} itinerary:"]
        current = None
        for item in items:
            if item["day"] != current:
                current = item["day"]
                lines.append(current)
            lines.append(f"  {item['time'] or '--:--'} {item['title']}")
        return result("itinerary", "show itinerary", "\n".join(lines))

    # Packing
    match = re.match(r"packing list for (?:a |an )?(\w+) trip (\d+) days?$",
                     low)
    if match:
        kind, days = match.group(1), int(match.group(2))
        if kind not in PACKING_KINDS:
            return result("packing", "check kind",
                          "I know these packing kinds: " +
                          ", ".join(sorted(PACKING_KINDS)) + ".", False)
        trip = _next_trip(state, today)
        trip_id = trip["id"] if trip else 0
        shirts = min(days, 7)
        items = (PACKING_BASE + PACKING_KINDS[kind] +
                 [f"{shirts} tops", f"{min(days, 7)} sets of underwear",
                  f"{max(1, math.ceil(days / 2))} bottoms"])
        existing = {p["item"].lower() for p in state["packing"]
                    if p["tripId"] == trip_id}
        added = 0
        for item in items:
            if item.lower() in existing:
                continue
            state["counters"]["item"] += 1
            state["packing"].append(
                {"id": state["counters"]["item"], "tripId": trip_id,
                 "item": item, "packed": False})
            added += 1
        verified = added == len([i for i in items
                                 if i.lower() not in existing])
        return result("packing", f"build {kind} packing list",
                      f"{kind.capitalize()} packing list for {days} day(s) "
                      f"ready: {added} new item(s) added"
                      + (f" for {trip['destination']}" if trip else "")
                      + ". Say packing to see it, and packed <item> as "
                      "you pack.", verified)
    match = re.match(r"pack (.+)$", text, re.I)
    if match and not low.startswith("packing"):
        item = match.group(1).strip()
        trip = _next_trip(state, today)
        trip_id = trip["id"] if trip else 0
        if any(p["tripId"] == trip_id and p["item"].lower() == item.lower()
               for p in state["packing"]):
            return result("packing", "check duplicate",
                          f"{item} is already on the packing list.")
        state["counters"]["item"] += 1
        state["packing"].append(
            {"id": state["counters"]["item"], "tripId": trip_id,
             "item": item, "packed": False})
        return result("packing", "add packing item",
                      f"Added to packing list: {item}.")
    match = re.match(r"packed (.+)$", text, re.I)
    if match:
        item = match.group(1).strip().lower()
        for entry in state["packing"]:
            if item in entry["item"].lower():
                entry["packed"] = True
                left = len([p for p in state["packing"] if not p["packed"]])
                return result("packing", "mark packed",
                              f"Packed: {entry['item']}. {left} item(s) "
                              "still to pack.", entry["packed"])
        return result("packing", "find item",
                      "That item is not on the packing list.", False)
    if low in ("packing", "packing list"):
        if not state["packing"]:
            return result("packing", "show packing",
                          "No packing list yet. Say: packing list for a "
                          "beach trip 5 days.")
        lines = [("x " if p["packed"] else "- ") + p["item"]
                 for p in state["packing"]]
        done = len([p for p in state["packing"] if p["packed"]])
        return result("packing", "show packing",
                      f"Packing ({done} of {len(state['packing'])} packed):\n"
                      + "\n".join(lines))

    # Documents
    match = re.match(r"document done (.+)$", text, re.I)
    if match:
        item = match.group(1).strip().lower()
        for entry in state["documents"]:
            if item in entry["item"].lower():
                entry["done"] = True
                left = len([d for d in state["documents"] if not d["done"]])
                return result("documents", "mark document done",
                              f"Done: {entry['item']}. {left} document "
                              "item(s) still open.", entry["done"])
        return result("documents", "find document",
                      "That item is not on the documents checklist.", False)
    if low in ("documents", "documents checklist"):
        if not state["documents"]:
            return result("documents", "show documents",
                          "No documents checklist yet. Save a trip first "
                          "and one is created for you.")
        lines = [("x " if d["done"] else "- ") + d["item"]
                 for d in state["documents"]]
        return result("documents", "show documents",
                      "Documents checklist:\n" + "\n".join(lines) +
                      "\nSay document done <item> as you sort each one. "
                      "Check official sources for visa and entry rules; "
                      "I never guess those.")

    # Money
    match = re.match(r"spent ([\d,]+(?:\.\d+)?) on (.+)$", text, re.I)
    if match:
        trip = _next_trip(state, today)
        if not trip:
            return result("expense", "find trip",
                          "Save a trip first, then log trip spending.",
                          False)
        amount = float(match.group(1).replace(",", ""))
        label = match.group(2).strip()
        state["counters"]["expense"] += 1
        state["expenses"].append(
            {"id": state["counters"]["expense"], "tripId": trip["id"],
             "amount": amount, "label": label})
        spent = sum(e["amount"] for e in state["expenses"]
                    if e["tripId"] == trip["id"])
        verified = any(e["label"] == label and e["amount"] == amount
                       for e in state["expenses"])
        reply = (f"Logged {_money(amount)} on {label} for "
                 f"{trip['destination']}. Trip spending so far: "
                 f"{_money(spent)}.")
        if trip["budget"]:
            left = trip["budget"] - spent
            reply += (f" Budget left: {_money(left)}." if left >= 0 else
                      f" That is {_money(-left)} over budget.")
        return result("expense", "log trip expense", reply, verified)
    if low in ("trip budget", "budget"):
        trip = _next_trip(state, today)
        if not trip:
            return result("expense", "trip budget",
                          "No upcoming trip saved yet.")
        spent = sum(e["amount"] for e in state["expenses"]
                    if e["tripId"] == trip["id"])
        nights = max(1, (_parse_day(trip["end"]) - _parse_day(trip["start"])).days)
        if not trip["budget"]:
            return result("expense", "trip budget",
                          f"{trip['destination']}: spent {_money(spent)} "
                          "so far. No budget was set for this trip.")
        left = trip["budget"] - spent
        return result("expense", "trip budget",
                      f"{trip['destination']} budget {_money(trip['budget'])}, "
                      f"spent {_money(spent)}, left {_money(left)} "
                      f"({_money(left / nights)} per night over "
                      f"{nights} night(s)).")
    match = re.match(
        r"convert ([\d,]+(?:\.\d+)?) ([A-Za-z]{3}) to ([A-Za-z]{3}) "
        r"at rate ([\d.]+)$", text, re.I)
    if match:
        amount = float(match.group(1).replace(",", ""))
        rate = float(match.group(4))
        return result("currency", "convert with your rate",
                      f"{_money(amount)} {match.group(2).upper()} at your "
                      f"rate {rate} is {_money(amount * rate)} "
                      f"{match.group(3).upper()}. I use only the rate you "
                      "give me, never a guessed live rate.")

    # Time maths
    def offset(value):
        sign = 1 if value[0] == "+" else -1
        hours = int(value[1:].split(":")[0])
        minutes = int(value.split(":")[1]) if ":" in value else 0
        return sign * (hours * 60 + minutes)

    match = re.match(
        r"time difference between utc([+-]\d{1,2}(?::\d{2})?) and "
        r"utc([+-]\d{1,2}(?::\d{2})?)$", low)
    if match:
        diff = abs(offset(match.group(1)) - offset(match.group(2)))
        return result("timezone", "time difference",
                      f"The difference is {diff // 60} hour(s) "
                      f"{diff % 60} minute(s).")
    match = re.match(
        r"convert (\d{1,2}):(\d{2}) from utc([+-]\d{1,2}(?::\d{2})?) to "
        r"utc([+-]\d{1,2}(?::\d{2})?)$", low)
    if match:
        start = int(match.group(1)) * 60 + int(match.group(2))
        shifted = start - offset(match.group(3)) + offset(match.group(4))
        day_note = ""
        if shifted >= 1440:
            day_note = " the next day"
        elif shifted < 0:
            day_note = " the previous day"
        shifted %= 1440
        return result("timezone", "convert time",
                      f"{int(match.group(1)):02d}:{match.group(2)} at "
                      f"UTC{match.group(3)} is {shifted // 60:02d}:"
                      f"{shifted % 60:02d} at UTC{match.group(4)}{day_note}.")
    match = re.match(
        r"flight time ([\d,]+(?:\.\d+)?) miles at ([\d,]+(?:\.\d+)?) mph$",
        low)
    if match:
        miles = float(match.group(1).replace(",", ""))
        speed = float(match.group(2).replace(",", ""))
        if speed <= 0:
            return result("flight", "flight time",
                          "Speed must be above zero.", False)
        hours = miles / speed
        whole = int(hours)
        minutes = round((hours - whole) * 60)
        if minutes == 60:
            whole, minutes = whole + 1, 0
        return result("flight", "flight time",
                      f"{_money(miles)} miles at {_money(speed)} mph is "
                      f"about {whole} hour(s) {minutes} minute(s) in the "
                      "air, before taxi, climb, descent and wind.")

    # Approvals
    if low == "approvals":
        pending = [a for a in state["approvals"] if a["status"] == "pending"]
        if not pending:
            return result("approval", "list approvals",
                          "No approvals waiting.")
        lines = [f"#{a['id']} [{a['risk']}] {a['title']} - "
                 f"{a['consequence']}" for a in pending]
        return result("approval", "list approvals", "\n".join(lines))
    match = re.match(r"(approve|reject) (\d+)$", low)
    if match:
        approval = next((a for a in state["approvals"]
                         if a["id"] == int(match.group(2))), None)
        if not approval or approval["status"] != "pending":
            return result("approval", "find approval",
                          "No pending approval with that number.", False)
        if match.group(1) == "reject":
            approval["status"] = "rejected"
            return result("approval", "reject",
                          f"Rejected: {approval['title']}. Nothing changed.",
                          approval["status"] == "rejected")
        approval["status"] = "approved"
        if approval["kind"] == "delete-trips":
            count = len(state["trips"])
            state["trips"], state["itinerary"] = [], []
            state["packing"], state["documents"] = [], []
            state["expenses"] = []
            return result("approval", "delete trips",
                          f"Approved and done: {count} trip(s) and their "
                          "items deleted, verified empty.",
                          len(state["trips"]) == 0)
        if approval["kind"] == "clear-memory":
            state["preferences"] = {}
            return result("approval", "clear memory",
                          "Approved and done: remembered preferences "
                          "cleared, verified empty.",
                          len(state["preferences"]) == 0)
        return result("approval", "approve",
                      f"Approved: {approval['title']}.")
    match = re.match(r"snooze approval (\d+)$", low)
    if match:
        approval = next((a for a in state["approvals"]
                         if a["id"] == int(match.group(1))), None)
        if not approval or approval["status"] != "pending":
            return result("approval", "find approval",
                          "No pending approval with that number.", False)
        approval["snoozedUntil"] = (now + timedelta(hours=24)).isoformat()
        approval["createdAt"] = now.isoformat()
        return result("approval", "snooze approval",
                      f"Snoozed approval #{approval['id']} for 24 hours. "
                      "It stays pending and nothing has changed.")
    match = re.match(r"edit approval (\d+) (.+)$", text, re.I)
    if match:
        approval = next((a for a in state["approvals"]
                         if a["id"] == int(match.group(1))), None)
        if not approval or approval["status"] != "pending":
            return result("approval", "find approval",
                          "No pending approval with that number.", False)
        approval["note"] = match.group(2).strip()
        return result("approval", "edit approval note",
                      f"Note saved on approval #{approval['id']}: "
                      f"{approval['note']}. It is still pending your yes.")

    # Reminders
    match = re.match(r"remind me (tomorrow|today) to (.+)$", text, re.I)
    if match:
        due = today + timedelta(days=1 if match.group(1).lower() == "tomorrow" else 0)
        title = match.group(2).strip()
        state["counters"]["reminder"] += 1
        state["reminders"].append(
            {"id": state["counters"]["reminder"], "title": title,
             "due": due.isoformat(), "done": False})
        return result("reminder", "add reminder",
                      f"Reminder set for {due.isoformat()}: {title}.")
    if low == "reminders":
        open_items = [r for r in state["reminders"] if not r["done"]]
        if not open_items:
            return result("reminder", "list reminders", "No open reminders.")
        return result("reminder", "list reminders", "\n".join(
            f"#{r['id']} {r['due']} {r['title']}" for r in open_items))
    match = re.match(r"done reminder (\d+)$", low)
    if match:
        item = next((r for r in state["reminders"]
                     if r["id"] == int(match.group(1))), None)
        if not item:
            return result("reminder", "find reminder",
                          "No reminder with that number.", False)
        item["done"] = True
        return result("reminder", "complete reminder",
                      f"Done: {item['title']}.", item["done"])

    # Follow ups
    match = re.match(r"follow up on (.+)$", text, re.I)
    if match:
        title = match.group(1).strip()
        state["counters"]["followUp"] += 1
        state["followUps"].append(
            {"id": state["counters"]["followUp"], "title": title,
             "done": False, "createdAt": now.isoformat()})
        return result("followup", "add follow up",
                      f"Follow up saved: {title}. It stays open until "
                      "you resolve it.")
    if low in ("follow ups", "followups"):
        open_items = [f for f in state["followUps"] if not f["done"]]
        if not open_items:
            return result("followup", "list follow ups",
                          "No open follow ups.")
        return result("followup", "list follow ups", "\n".join(
            f"#{f['id']} {f['title']}" for f in open_items))
    match = re.match(r"resolve follow up (\d+)$", low)
    if match:
        item = next((f for f in state["followUps"]
                     if f["id"] == int(match.group(1))), None)
        if not item:
            return result("followup", "find follow up",
                          "No follow up with that number.", False)
        item["done"] = True
        return result("followup", "resolve follow up",
                      f"Resolved: {item['title']}.", item["done"])

    if low in ("briefing", "daily briefing"):
        return result("briefing", "daily travel briefing",
                      briefing(state, now))

    # General questions: Gemini governs when available.
    answer = gemini_text if gemini_text is not None else gemini_answer(
        text, state["preferences"])
    if answer:
        return result("gemini", "ask Gemini", answer, True, "live")
    return result(
        "demo", "offline demo fallback",
        "Offline demo mode: no working Gemini key, so I cannot answer "
        "general questions or invent travel facts. Every local tool "
        "still works. Type help to see them, or set GEMINI_API_KEY in "
        "the environment for live answers.", False)
