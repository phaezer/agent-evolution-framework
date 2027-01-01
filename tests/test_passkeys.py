"""A passkey opens the same signing key as the passphrase, and only the owner can add one."""

from __future__ import annotations

import json
import os
import socket
import stat
import subprocess
import sys
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aef.api.app import build
from aef.core.governance.keys import Passkey, WrongPassphrase
from aef.demo import PASSPHRASE
from aef.service import Service

TOUCH = Passkey("touch-id", "ab" * 32)
INPUT = "cd" * 32


def waiting(service: Service) -> dict[str, Any]:
    return service.proposals("proposed")[0]


def test_a_passkey_approves_and_old_approvals_stay_valid(service: Service) -> None:
    first = waiting(service)
    service.decide(first["id"], "approve", PASSPHRASE, first["content_hash"])
    service.add_passkey(PASSPHRASE, TOUCH, INPUT)
    second = waiting(service)
    service.decide(second["id"], "approve", TOUCH, second["content_hash"])
    assert service.verify() == []
    assert len(service.proposals("approved")) == 2


@pytest.mark.parametrize("bad", ["not the passphrase", Passkey("touch-id", "ab" * 32)])
def test_nobody_adds_a_passkey_without_the_owner(service: Service, bad: Any) -> None:
    with pytest.raises(WrongPassphrase):
        service.add_passkey(bad, TOUCH, INPUT)
    assert service.key.passkeys() == []


def test_wrong_secret_wrong_name_and_removed_passkeys_are_refused(service: Service) -> None:
    service.add_passkey(PASSPHRASE, TOUCH, INPUT)
    for bad in (Passkey("touch-id", "00" * 32), Passkey("other", TOUCH.secret)):
        with pytest.raises(WrongPassphrase):
            service.key.unlock(bad)
    service.remove_passkey(TOUCH, "touch-id")
    with pytest.raises(WrongPassphrase):
        service.key.unlock(TOUCH)
    service.key.unlock(PASSPHRASE)


def test_an_entry_moved_to_another_passkey_does_not_open(service: Service) -> None:
    service.add_passkey(PASSPHRASE, TOUCH, INPUT)
    data = json.loads(service.key.path.read_text())
    data["passkeys"][0]["id"] = "attacker"
    service.key.path.write_text(json.dumps(data))
    with pytest.raises(WrongPassphrase):
        service.key.unlock(Passkey("attacker", TOUCH.secret))


def test_a_swapped_public_half_is_noticed(service: Service, make: Any) -> None:
    data = json.loads(service.key.path.read_text())
    data["public"] = json.loads(make().key.path.read_text())["public"]
    service.key.path.write_text(json.dumps(data))
    with pytest.raises(WrongPassphrase, match="altered"):
        service.key.unlock(PASSPHRASE)


def test_a_passkey_replaces_a_lost_passphrase(service: Service) -> None:
    first = waiting(service)
    service.decide(first["id"], "approve", PASSPHRASE, first["content_hash"])
    service.add_passkey(PASSPHRASE, TOUCH, INPUT)
    service.set_passphrase(TOUCH, "a whole new passphrase")
    with pytest.raises(WrongPassphrase):
        service.key.unlock(PASSPHRASE)
    service.key.unlock("a whole new passphrase")
    service.key.unlock(TOUCH)
    assert service.verify() == []


def test_the_key_file_stays_private_and_holds_no_secret(service: Service) -> None:
    service.add_passkey(PASSPHRASE, TOUCH, INPUT)
    assert stat.S_IMODE(service.key.path.stat().st_mode) == 0o600
    assert TOUCH.secret not in service.key.path.read_text()
    assert TOUCH.secret not in json.dumps(service.overview(), default=str)


def test_the_page_asks_for_exactly_one_proof(service: Service) -> None:
    client = TestClient(build(service, 8377), base_url="http://localhost:8377", headers={"origin": "http://localhost:8377"})
    key = {"id": TOUCH.id, "secret": TOUCH.secret}
    assert client.post("/api/passkeys/begin", json={"passphrase": "not the passphrase"}).status_code == 403
    assert client.post("/api/passkeys", json={"new": key, "input": INPUT}).status_code == 422
    assert client.post("/api/passkeys", json={"passphrase": PASSPHRASE, "new": key, "input": INPUT}).status_code == 200
    item = waiting(service)
    body = {"action": "approve", "content_hash": item["content_hash"]}
    assert client.post(f"/api/proposals/{item['id']}/decide", json=body).status_code == 422
    assert client.post(f"/api/proposals/{item['id']}/decide", json=body | {"passphrase": PASSPHRASE, "passkey": key}).status_code == 422
    assert client.post(f"/api/proposals/{item['id']}/decide", json=body | {"passkey": key | {"secret": "00" * 32}}).status_code == 403
    assert client.post(f"/api/proposals/{item['id']}/decide", json=body | {"passkey": key}, headers={"origin": "http://localhost:9999"}).status_code == 403
    assert client.post(f"/api/proposals/{item['id']}/decide", json=body | {"passkey": key}).status_code == 200


def test_the_address_leads_to_the_name(service: Service) -> None:
    client = TestClient(build(service, 8377), base_url="http://127.0.0.1:8377", follow_redirects=False)
    assert client.get("/").headers["location"] == "http://localhost:8377/"


def test_the_page_does_not_start_when_the_other_address_is_taken(service: Service) -> None:
    """Otherwise another program could answer for localhost on ::1 and show a page of its own."""
    try:
        other = socket.create_server(("::1", 0), family=socket.AF_INET6)
    except OSError:
        pytest.skip("No IPv6 here")
    with other:
        port = str(other.getsockname()[1])
        done = subprocess.run([sys.executable, "-m", "aef", "ui", "--port", port], env={**os.environ, "AEF_HOME": str(service.home)}, capture_output=True, text=True, check=False, timeout=30)
    assert done.returncode == 1
    assert "in use" in done.stderr
