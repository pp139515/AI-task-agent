"""Gmail tool - list recent messages and send email."""
import base64
from email.mime.text import MIMEText

import google_auth


def list_recent_emails(max_results: int = 10, query: str = "is:unread") -> dict:
    service = google_auth.get_service("gmail", "v1")
    resp = service.users().messages().list(userId="me", maxResults=max_results, q=query).execute()
    message_ids = resp.get("messages", [])

    emails = []
    for m in message_ids:
        msg = service.users().messages().get(
            userId="me", id=m["id"], format="metadata", metadataHeaders=["From", "Subject", "Date"]
        ).execute()
        headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
        emails.append({
            "id": m["id"],
            "from": headers.get("From", ""),
            "subject": headers.get("Subject", "(no subject)"),
            "date": headers.get("Date", ""),
            "snippet": msg.get("snippet", ""),
        })

    return {"emails": emails}


def send_email(to: str, subject: str, body: str) -> dict:
    service = google_auth.get_service("gmail", "v1")
    message = MIMEText(body)
    message["to"] = to
    message["subject"] = subject
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()

    sent = service.users().messages().send(userId="me", body={"raw": raw}).execute()
    return {"id": sent["id"], "status": "sent"}
