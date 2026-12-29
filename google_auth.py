"""Shared Google OAuth2 flow for Calendar + Gmail tools.

First run opens a browser window for consent and caches a token file so
subsequent runs are silent. If Google stops accepting the saved token, the
window opens again. See README.md for how to obtain credentials.json.
"""
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
import os
import threading

import config

SIGN_IN_TIMEOUT_SECONDS = 180

_sign_in_lock = threading.Lock()


def get_credentials() -> Credentials:
    creds = None
    if os.path.exists(config.GOOGLE_TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(config.GOOGLE_TOKEN_FILE, config.GOOGLE_SCOPES)
    if creds and creds.valid:
        return creds

    refreshed = False
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            refreshed = True
        except RefreshError as e:
            if e.retryable:
                raise
            # The saved sign-in has expired or been revoked, so ask for a new one.
    if not refreshed:
        creds = _sign_in()

    with open(config.GOOGLE_TOKEN_FILE, "w") as token_file:
        token_file.write(creds.to_json())
    return creds


def _sign_in() -> Credentials:
    if not os.path.exists(config.GOOGLE_CREDENTIALS_FILE):
        raise FileNotFoundError(
            f"Missing {config.GOOGLE_CREDENTIALS_FILE}. Download OAuth client "
            "credentials from Google Cloud Console (see README.md)."
        )
    # The agent stops waiting before most people finish signing in. Without this,
    # each retry would open another browser window.
    if not _sign_in_lock.acquire(blocking=False):
        raise RuntimeError("Google sign-in is already open in the browser. Ask the user to finish it, then try again.")
    try:
        flow = InstalledAppFlow.from_client_secrets_file(config.GOOGLE_CREDENTIALS_FILE, config.GOOGLE_SCOPES)
        try:
            return flow.run_local_server(port=0, timeout_seconds=SIGN_IN_TIMEOUT_SECONDS)
        except AttributeError:
            # How this version of google-auth-oauthlib fails when nobody signs in
            raise RuntimeError("Google sign-in was not completed. Ask the user to try again.")
    finally:
        _sign_in_lock.release()


def get_service(name: str, version: str):
    """Returns a Google API service client, e.g. get_service('calendar', 'v3').

    Built for each call: a cached client would keep using a sign-in that has since expired.
    """
    return build(name, version, credentials=get_credentials())
