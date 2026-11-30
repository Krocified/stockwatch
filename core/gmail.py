import base64
from email.mime.text import MIMEText
from typing import Callable

from google.oauth2.credentials import Credentials

TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


def build_raw_message(from_addr: str, to_addr: str, subject: str, body: str) -> str:
    msg = MIMEText(body, "plain", "utf-8")
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg["Subject"] = subject
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


def _default_service_factory(creds: Credentials):
    from googleapiclient.discovery import build

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def send_gmail(
    *,
    client_id: str,
    client_secret: str,
    refresh_token: str,
    from_addr: str,
    to_addr: str,
    subject: str,
    body: str,
    service_factory: Callable[[Credentials], object] | None = None,
) -> None:
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=TOKEN_URI,
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )
    factory = service_factory or _default_service_factory
    service = factory(creds)
    raw = build_raw_message(from_addr, to_addr, subject, body)
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
