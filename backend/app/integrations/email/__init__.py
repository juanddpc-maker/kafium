"""Email port. Locally every message goes to Mailpit (http://localhost:8025)."""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import make_msgid
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    to: list[str]
    subject: str
    text: str
    html: str | None = None
    headers: dict[str, str] = field(default_factory=dict)


class EmailPort(Protocol):
    def send(self, message: OutgoingEmail) -> str: ...


class SmtpEmailProvider:
    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        username: str | None = None,
        password: str | None = None,
        use_tls: bool = False,
        timeout: float = 10.0,
    ) -> None:
        self.host, self.port, self.sender = host, port, sender
        self.username, self._password = username, password
        self.use_tls, self.timeout = use_tls, timeout

    def send(self, message: OutgoingEmail) -> str:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = ", ".join(message.to)
        msg["Subject"] = message.subject
        message_id = make_msgid(domain="kafium.local")
        msg["Message-ID"] = message_id
        for name, value in message.headers.items():
            msg[name] = value
        msg.set_content(message.text)
        if message.html:
            msg.add_alternative(message.html, subtype="html")
        with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
            if self.use_tls:
                smtp.starttls(context=ssl.create_default_context())
            if self.username and self._password:
                smtp.login(self.username, self._password)
            smtp.send_message(msg)
        return message_id


@lru_cache
def get_email() -> EmailPort:
    s = get_settings()
    if s.email_provider != "smtp":
        raise ValueError(f"Unknown EMAIL_PROVIDER {s.email_provider!r}")
    return SmtpEmailProvider(
        host=s.smtp_host,
        port=s.effective_smtp_port,
        sender=s.email_from,
        username=s.smtp_username,
        password=s.smtp_password.get_secret_value() if s.smtp_password else None,
        use_tls=s.smtp_use_tls,
    )
