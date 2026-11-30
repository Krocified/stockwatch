import base64
from email import message_from_bytes
from email.header import decode_header, make_header
from core.gmail import build_raw_message, send_gmail


def test_build_raw_message_encodes_headers_and_body():
    raw = build_raw_message("me@gmail.com", "you@gmail.com", "StockWatch — 1 signal(s)", "NVDA BUY")
    msg = message_from_bytes(base64.urlsafe_b64decode(raw.encode("ascii")))
    assert msg["From"] == "me@gmail.com"
    assert msg["To"] == "you@gmail.com"
    assert str(make_header(decode_header(msg["Subject"]))) == "StockWatch — 1 signal(s)"
    assert "NVDA BUY" in msg.get_payload(decode=True).decode("utf-8")


def test_send_gmail_calls_users_messages_send():
    sent = {}

    class FakeMessages:
        def send(self, userId, body):
            sent["userId"] = userId
            sent["body"] = body
            return self

        def execute(self):
            sent["executed"] = True
            return {"id": "123"}

    class FakeUsers:
        def messages(self):
            return FakeMessages()

    class FakeService:
        def users(self):
            return FakeUsers()

    send_gmail(
        client_id="cid",
        client_secret="csec",
        refresh_token="rtok",
        from_addr="me@gmail.com",
        to_addr="me@gmail.com",
        subject="Subj",
        body="Body",
        service_factory=lambda creds: FakeService(),
    )

    assert sent["userId"] == "me"
    assert sent["executed"] is True
    assert "raw" in sent["body"]
