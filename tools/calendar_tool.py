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


def create_event(summary: str, start_iso: str, end_iso: str, description: str = "", attendees: list[str] = None) -> dict:
    """Create a calendar event. start_iso/end_iso are ISO 8601 datetimes, e.g. 2026-07-21T15:00:00-07:00."""
    service = google_auth.get_service("calendar", "v3")
    event_body = {
        "summary": summary,
        "description": description,
        "start": {"dateTime": start_iso},
        "end": {"dateTime": end_iso},
    }
    if attendees:
        event_body["attendees"] = [{"email": a} for a in attendees]

    created = service.events().insert(calendarId="primary", body=event_body).execute()
    return {"id": created["id"], "link": created.get("htmlLink")}
