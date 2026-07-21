"""Shared Google OAuth2 flow for Calendar + Gmail tools.

First run opens a browser window for consent and caches a token file so
subsequent runs are silent. See README.md for how to obtain credentials.json.
"""
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
import os

import config

_service_cache = {}


def get_credentials() -> Credentials:
    creds = None
    if os.path.exists(config.GOOGLE_TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(config.GOOGLE_TOKEN_FILE, config.GOOGLE_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(config.GOOGLE_CREDENTIALS_FILE):
                raise FileNotFoundError(
                    f"Missing {config.GOOGLE_CREDENTIALS_FILE}. Download OAuth client "
                    "credentials from Google Cloud Console (see README.md)."
                )
            flow = InstalledAppFlow.from_client_secrets_file(config.GOOGLE_CREDENTIALS_FILE, config.GOOGLE_SCOPES)
            creds = flow.run_local_server(port=0)

        with open(config.GOOGLE_TOKEN_FILE, "w") as token_file:
            token_file.write(creds.to_json())

    return creds


def get_service(name: str, version: str):
    """Returns a cached Google API service client, e.g. get_service('calendar', 'v3')."""
    key = f"{name}:{version}"
    if key not in _service_cache:
        _service_cache[key] = build(name, version, credentials=get_credentials())
    return _service_cache[key]
