"""ws1 client tests against a fake server connection."""

import queue

import pytest
import websocket
from Crypto.Cipher import AES

from vscpws1 import Ws1Client, WsError, new_event, encrypt_credentials, format_guid, event_timestamp_ns
from vscpws1.ws1 import event_from_string, event_to_string

KEY = "2DBB079A38985AF00EBEEFE22F9FFA0E"
SID = "55BCA4DC7C1FD9C3E6967F37C8747698"
GUID = "FF:FF:FF:FF:FF:FF:FF:FE:00:26:55:CA:00:06:00:01"


class FakeServer(object):
    """Answers like vscpl2drv-websocksrv does for ws1."""

    def __init__(self, url, timeout=None, **kwargs):
        self.url = url
        self.incoming = queue.Queue()
        self.sent = []
        self.closed = False
        self.incoming.put("+;AUTH0;" + SID)

    def settimeout(self, value):
        pass

    def recv(self):
        message = self.incoming.get()
        if message is None:
            raise websocket.WebSocketConnectionClosedException("closed")
        return message

    def close(self):
        self.closed = True
        self.incoming.put(None)

    def send(self, text):
        self.sent.append(text)
        if text.startswith("E;"):
            ev = event_from_string(text[2:])
            self.incoming.put("+;EVENT" if ev.vscpclass != 512 else "-;6;Not allowed to send events")
            return
        fields = text.split(";")
        command = fields[1]
        if command == "AUTH":
            plain = AES.new(bytes.fromhex(KEY), AES.MODE_CBC, iv=bytes.fromhex(fields[2])).decrypt(
                bytes.fromhex(fields[3])).rstrip(b"\x00")
            if fields[2] == SID and plain == b"admin:secret":
                self.incoming.put("+;AUTH1;0;admin;******;Full Name;0,0,0,-;0,0,0,-;0xffffffff;;;"
                                  "QSBub3Rl")
            else:
                self.incoming.put("-;AUTH;5;Not authorized")
        elif command == "VERSION":
            self.incoming.put("+;VERSION;16.0.0;1.0.0.0")
        elif command == "COPYRIGHT":
            self.incoming.put("+;COPYRIGHT;Copyright (C) Grodans Paradis AB")
        elif command == "CHALLENGE":
            self.incoming.put("+;AUTH0;" + SID)
        elif command in ("SETFILTER", "SF"):
            self.incoming.put("+;SF")
        elif command in ("CLRQUEUE", "CLRQ"):
            self.incoming.put("+;CLRQ")
        elif command in ("NOOP", "OPEN", "CLOSE"):
            self.incoming.put("+;" + command)
        else:
            self.incoming.put("-;{};2;Unknown command".format(command))


@pytest.fixture
def server(monkeypatch):
    servers = []

    def create(url, timeout=None, **kwargs):
        servers.append(FakeServer(url, timeout, **kwargs))
        return servers[-1]

    monkeypatch.setattr(websocket, "create_connection", create)
    return servers


def test_event_string_format():
    ev = new_event(head=0x60, vscp_class=10, vscp_type=6, guid=GUID, data=[0x89, 2, 0, 0xE6],
                   timestamp_ns=1767000000123456000, obid=7)
    text = event_to_string(ev)
    assert text == "352,10,6,7,,1767000000123456000," + GUID + ",0x89,0x02,0x00,0xE6"
    back = event_from_string(text)
    assert (back.vscpclass, back.vscptype, back.obid, format_guid(back.guid)) == (10, 6, 7, GUID)
    assert event_timestamp_ns(back) == 1767000000123456000


def test_event_string_with_datetime():
    ev = event_from_string("0,30,5,0,2000-01-01T12:33:14Z,250,"
                           "FF:FF:FF:FF:FF:FF:FF:FE:00:26:55:CA:00:06:00:00,1,0x02")
    assert (ev.year, ev.month, ev.day, ev.hour, ev.minute, ev.second, ev.timestamp) == \
        (2000, 1, 1, 12, 33, 14, 250)
    assert bytes(ev.data[:ev.sizedata]) == b"\x01\x02"


def test_credentials_zero_padded():
    crypto = encrypt_credentials("admin", "secret", KEY, SID)
    assert len(crypto) == 32 and crypto == crypto.upper()
    plain = AES.new(bytes.fromhex(KEY), AES.MODE_CBC, iv=bytes.fromhex(SID)).decrypt(bytes.fromhex(crypto))
    assert plain == b"admin:secret" + bytes(4)
    assert len(encrypt_credentials("a" * 10, "b" * 5, KEY, SID)) == 32  # exactly one block
    with pytest.raises(WsError):
        encrypt_credentials("admin", "secret", "0011", SID)


def test_session(server):
    received = []
    with Ws1Client("ws://example:8884/ws1", "admin", "secret", key=KEY) as client:
        assert client.user["username"] == "admin"
        assert client.user["note"] == "A note"
        assert server[0].sent[0].startswith("C;AUTH;" + SID + ";")
        assert server[0].sent[1] == "C;OPEN"
        assert client.version() == "1.0.0.0"
        assert client.copyright().startswith("Copyright")
        assert client.challenge() == SID
        client.noop()
        client.set_filter({"class-filter": 10, "class-mask": 0xFFFF})
        assert server[0].sent[-1] == "C;SETFILTER;0,10,0,{0};0,65535,0,{0}".format(":".join(["00"] * 16))
        client.clear_queue()
        client.send(new_event(vscp_class=10, vscp_type=6))
        with pytest.raises(WsError) as error:
            client.send(new_event(vscp_class=512, vscp_type=6))
        assert error.value.code == 6
        with pytest.raises(WsError) as error:
            client.command("NOSUCH")
        assert error.value.code == 2
        server[0].incoming.put("E;352,20,3,0,,1767000000123456000," + GUID + ",0x01")
        ev = client.receive(timeout=2)
        assert (ev.vscpclass, ev.vscptype) == (20, 3)
        client.on_event = received.append
        server[0].incoming.put("E;352,20,4,0,,0," + GUID)
        import time
        deadline = time.monotonic() + 2
        while not received and time.monotonic() < deadline:
            time.sleep(0.01)
        assert received[0].vscptype == 4
    assert server[0].closed


def test_wrong_password(server):
    client = Ws1Client("ws://example:8884/ws1", "admin", "wrong", key=KEY)
    with pytest.raises(WsError) as error:
        client.connect()
    assert error.value.code == 5
    assert not client.is_connected()


def test_needs_key(server):
    with pytest.raises(WsError):
        Ws1Client(username="admin", password="secret").connect()
