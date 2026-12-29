"""Google Calendar tool - list upcoming events and create new ones."""
import datetime
import google_auth


def list_upcoming_events(max_results: int = 10) -> dict:
    service = google_auth.get_service("calendar", "v3")
    now = datetime.datetime.utcnow().isoformat() + "Z"
    events_result = service.events().list(
        calendarId="primary",
        timeMin=now,
        maxResults=max_results,
        singleEvents=True,
        orderBy="startTime",
    ).execute()

    events = events_result.get("items", [])
    return {
        "events": [
            {
                "summary": e.get("summary", "(no title)"),
                "start": e["start"].get("dateTime", e["start"].get("date")),
                "end": e["end"].get("dateTime", e["end"].get("date")),
                "id": e["id"],
            }
            for e in events
        ]
    }


def _with_offset(value: str) -> str:
    """Adds this computer's UTC offset to a local time, using the offset in force on that date."""
    if len(value) <= 10:
        raise ValueError(f"'{value}' needs a time as well as a date.")
    # Python 3.10 can't parse a trailing Z
    parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (parsed if parsed.tzinfo else parsed.astimezone()).isoformat()


def create_event(summary: str, start_iso: str, end_iso: str, description: str = "", attendees: list[str] = None) -> dict:
    """Create a calendar event. start_iso/end_iso are ISO 8601 datetimes, in local time unless they have a UTC offset."""
    service = google_auth.get_service("calendar", "v3")
    event_body = {
        "summary": summary,
        "description": description,
        "start": {"dateTime": _with_offset(start_iso)},
        "end": {"dateTime": _with_offset(end_iso)},
    }
    if attendees:
        event_body["attendees"] = [{"email": a} for a in attendees]

    created = service.events().insert(calendarId="primary", body=event_body).execute()
    return {
        "id": created["id"],
        "link": created.get("htmlLink"),
        "start": event_body["start"]["dateTime"],
        "end": event_body["end"]["dateTime"],
    }
