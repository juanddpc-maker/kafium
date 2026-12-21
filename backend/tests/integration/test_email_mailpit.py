from __future__ import annotations

import time
import uuid

import httpx

from app.core.config import Settings
from app.integrations.email import OutgoingEmail, get_email


def test_email_is_delivered_to_mailpit(settings: Settings) -> None:
    marker = uuid.uuid4().hex
    get_email().send(
        OutgoingEmail(
            to=["owner@casacafe.test"],
            subject=f"Prueba Kafium {marker}",
            text="Hola desde Kafium",
            html="<p>Hola desde <strong>Kafium</strong></p>",
        )
    )
    api = f"http://localhost:{settings.mailpit_ui_port}/api/v1"
    found = None
    for _ in range(20):
        r = httpx.get(f"{api}/search", params={"query": f"subject:{marker}"}, timeout=5)
        r.raise_for_status()
        messages = r.json().get("messages", [])
        if messages:
            found = messages[0]
            break
        time.sleep(0.25)
    assert found is not None, "message did not arrive in Mailpit"
    assert found["To"][0]["Address"] == "owner@casacafe.test"
    body = httpx.get(f"{api}/message/{found['ID']}", timeout=5).json()
    assert "Hola desde Kafium" in body["Text"]
    httpx.request("DELETE", f"{api}/messages", json={"IDs": [found["ID"]]}, timeout=5)
