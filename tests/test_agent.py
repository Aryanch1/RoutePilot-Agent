"""RoutePilot tests. Author: Aryanmouli Cherupalli."""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "desktop"))
from agent import blank_state, handle  # noqa: E402

NOW = datetime(2027, 3, 1, 9, 0, tzinfo=timezone.utc)


def run(state, command):
    return handle(state, command, now=NOW)


def with_trip():
    state = blank_state()
    run(state, "plan trip to Lisbon from 2027-03-10 to 2027-03-14 budget 1200")
    return state


def test_help():
    assert "plan trip to Lisbon" in run(blank_state(), "help")["reply"]


def test_trip_saved_with_documents():
    state = with_trip()
    assert len(state["trips"]) == 1
    assert len(state["documents"]) == 6


def test_trip_nights_and_budget_reply():
    reply = run(blank_state(),
                "plan trip to Lisbon from 2027-03-10 to 2027-03-14 budget 1200")["reply"]
    assert "4 nights" in reply and "1,200.00" in reply


def test_duplicate_trip_refused():
    state = with_trip()
    reply = run(state, "plan trip to Lisbon from 2027-03-10 to 2027-03-14")["reply"]
    assert "already saved" in reply and len(state["trips"]) == 1


def test_end_before_start_refused():
    state = blank_state()
    result = run(state, "plan trip to Lisbon from 2027-03-14 to 2027-03-10")
    assert not result["verified"] and state["trips"] == []


def test_countdown():
    assert "starts in 9 days" in run(with_trip(), "countdown")["reply"]


def test_itinerary_add_and_clash():
    state = with_trip()
    run(state, "on 2027-03-11 at 10:00 visit the museum")
    reply = run(state, "on 2027-03-11 at 10:00 boat tour")["reply"]
    assert "clash" in reply


def test_itinerary_grouped():
    state = with_trip()
    run(state, "on 2027-03-11 at 10:00 visit the museum")
    reply = run(state, "itinerary")["reply"]
    assert "2027-03-11" in reply and "visit the museum" in reply


def test_packing_beach_scaled():
    state = with_trip()
    run(state, "packing list for a beach trip 5 days")
    items = [p["item"] for p in state["packing"]]
    assert "swimsuit" in items and "5 tops" in items and "3 bottoms" in items


def test_packing_unknown_kind():
    result = run(with_trip(), "packing list for a moon trip 5 days")
    assert not result["verified"]


def test_pack_and_packed():
    state = with_trip()
    run(state, "pack travel pillow")
    reply = run(state, "packed travel pillow")["reply"]
    assert "Packed: travel pillow" in reply


def test_document_done():
    state = with_trip()
    reply = run(state, "document done passport")["reply"]
    assert "5 document item(s) still open" in reply


def test_expense_and_budget_left():
    state = with_trip()
    reply = run(state, "spent 80 on hotel")["reply"]
    assert "Budget left: 1,120.00" in reply


def test_over_budget_named():
    state = with_trip()
    reply = run(state, "spent 1300 on flights")["reply"]
    assert "100.00 over budget" in reply


def test_trip_budget_per_night():
    state = with_trip()
    run(state, "spent 200 on hotel")
    assert "250.00 per night" in run(state, "trip budget")["reply"]


def test_currency_user_rate_only():
    reply = run(blank_state(), "convert 100 USD to EUR at rate 0.92")["reply"]
    assert "92.00 EUR" in reply


def test_time_difference():
    reply = run(blank_state(),
                "time difference between UTC+1 and UTC-5")["reply"]
    assert "6 hour(s) 0 minute(s)" in reply


def test_time_convert_next_day():
    reply = run(blank_state(),
                "convert 22:00 from UTC-5 to UTC+1")["reply"]
    assert "04:00" in reply and "next day" in reply


def test_flight_time():
    reply = run(blank_state(), "flight time 3500 miles at 500 mph")["reply"]
    assert "7 hour(s) 0 minute(s)" in reply


def test_memory_round_trip():
    state = blank_state()
    run(state, "remember home airport is EWR")
    assert "home airport: EWR" in run(state, "what do you remember")["reply"]


def test_delete_trips_needs_approval_then_works():
    state = with_trip()
    run(state, "delete all trips")
    assert len(state["trips"]) == 1
    reply = run(state, "approve 1")["reply"]
    assert "verified empty" in reply and state["trips"] == []


def test_reject_keeps_trips():
    state = with_trip()
    run(state, "delete all trips")
    run(state, "reject 1")
    assert len(state["trips"]) == 1


def test_snooze_and_edit_approval():
    state = with_trip()
    run(state, "delete all trips")
    assert "Snoozed" in run(state, "snooze approval 1")["reply"]
    assert "Note saved" in run(state, "edit approval 1 check first")["reply"]


def test_reminder_and_done():
    state = blank_state()
    run(state, "remind me tomorrow to check in online")
    assert state["reminders"][0]["due"] == "2027-03-02"
    assert "Done" in run(state, "done reminder 1")["reply"]


def test_follow_up_lifecycle():
    state = blank_state()
    run(state, "follow up on visa appointment")
    assert "visa appointment" in run(state, "follow ups")["reply"]
    run(state, "resolve follow up 1")
    assert "No open follow ups" in run(state, "follow ups")["reply"]


def test_briefing():
    reply = run(with_trip(), "briefing")["reply"]
    assert "Lisbon" in reply and "Documents still open: 6" in reply


def test_demo_mode_honest():
    os.environ.pop("GEMINI_API_KEY", None)
    result = run(blank_state(), "what is the best hotel in Lisbon")
    assert result["tool"] == "demo" and not result["verified"]
    assert "Offline demo mode" in result["reply"]


def test_gemini_text_used():
    result = handle(blank_state(), "any tips", now=NOW,
                    gemini_text="Pack light.")
    assert result["mode"] == "live" and result["reply"] == "Pack light."
