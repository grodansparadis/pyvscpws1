---
layout: default
title: pyvscpws1 - VSCP websocket ws1 client for Python
---

# pyvscpws1

A Python client for the VSCP websocket interface **ws1**, the semicolon
separated text protocol. Servers are the
[vscpl2drv-websocksrv](https://github.com/grodansparadis/vscpl2drv-websocksrv)
driver and devices that export the interface. For the JSON protocol use
[pyvscpws2](https://grodansparadis.github.io/pyvscpws2/).

- Connects with `ws://` or `wss://` (TLS) and logs in with the encrypted
  credentials the server asks for.
- Sends events, and gets events as they arrive (queue or callback).
- All commands: NOOP, CHALLENGE, AUTH, OPEN, CLOSE, SETFILTER, CLRQUEUE,
  VERSION and COPYRIGHT.
- The event format of the current VSCP library (nanosecond Unix timestamps).

It has been tested against vscpl2drv-websocksrv (its `testapp`, built from
the current sources): login, every command, events both ways and a wrong
password.

## Install

```bash
pip install pyvscpws1
```

Python 3.8 or later. It installs [pyvscp](https://github.com/grodansparadis/pyvscp)
(the event classes), [pycryptodome](https://pypi.org/project/pycryptodome/)
(AES) and [websocket-client](https://pypi.org/project/websocket-client/).

## Quick start

```python
from vscpws1 import Ws1Client, new_event

with Ws1Client("ws://localhost:8884/ws1", "admin", "secret",
               key="2DBB079A38985AF00EBEEFE22F9FFA0E") as client:
    print(client.version())
    # CLASS1.MEASUREMENT, TYPE=6 temperature
    client.send(new_event(vscp_class=10, vscp_type=6,
                          data=[0x89, 0x02, 0x00, 0xE6]))
    event = client.receive(timeout=5)     # None if nothing came in 5 s
    if event:
        print(event.vscpclass, event.vscptype, bytes(event.data[:event.sizedata]))
```

The key is the server's `vscpkey`. The one above is the default key of
vscpl2drv-websocksrv; a real server should have its own.

## Ws1Client

```python
Ws1Client(url="ws://localhost:8884/ws1", username="admin", password="secret",
          key=None, timeout=5.0, sslopt=None, open_channel=True, filter=None)
```

| Argument | Meaning |
| --- | --- |
| `url` | `ws://host:port/ws1`, or `wss://...` for TLS. The default port of vscpl2drv-websocksrv is 8884. |
| `username`, `password` | The VSCP user. |
| `key` | The shared `vscpkey` as hex (32 digits for vscpl2drv-websocksrv, AES-128) or bytes. |
| `timeout` | Seconds to wait for a reply. |
| `sslopt` | TLS options for websocket-client, for example `{"ca_certs": "/etc/vscp/certs/ca.pem"}`. |
| `open_channel` | Send OPEN after the login, so that events start to arrive. |
| `filter` | A filter to set after the login (see `set_filter()`). |

Other keyword arguments go to `websocket.create_connection()` (for example
`header`, `origin` or `http_proxy_host`).

`connect()` connects, waits for the challenge (`+;AUTH0;sid`), sends
`C;AUTH;sid;crypto` and, with `open_channel`, `C;OPEN`. It returns the user
information from the server's `+;AUTH1` reply as a dict with `userid`,
`username`, `fullname`, `filter`, `mask`, `rights`, `remotes`, `events`
and `note`. The dict is also in `client.user`.

Methods:

| Method | Command | Description |
| --- | --- | --- |
| `connect()` / `disconnect()` | | Connect and log in / close. The client is also a context manager. |
| `is_connected()` | | True while connected. |
| `send(event)` | `E;...` | Send an event and wait for `+;EVENT`. |
| `receive(timeout=None)` | | The next received event, or `None` after `timeout` seconds (`None` waits for ever, `0` does not wait). |
| `count()`, `clear()` | | Events in the local queue (at most 2000) / empty it. |
| `on_event` | | Set to a function `f(event)` to get events in the reader thread instead of the queue. |
| `noop()` | NOOP | |
| `open()`, `close()` | OPEN, CLOSE | Start / stop getting events. The server queues events while the channel is closed. |
| `set_filter(filter)` | SETFILTER | Server side filter: a `vscp.vscpEventFilter` or a dict (`class-filter`, `class-mask`, ... as in `make_filter()`). |
| `clear_queue()` | CLRQUEUE | Clear the server's queue and the local one. |
| `version()` | VERSION | The protocol version, for example `"1.0.0.0"`. |
| `copyright()` | COPYRIGHT | |
| `challenge()` | CHALLENGE | Get a new session id, for example to log in again after a failed AUTH. |
| `authenticate(sid=None)` | AUTH | Log in with the session id. |
| `command(name, args=None)` | any | Send a command; returns the reply. |

A negative reply raises `WsError`; its `code` is the error code
(1 syntax error, 2 unknown command, 5 not authorized, 6 not allowed to send
events, 7 not allowed to do that, 8 parse error). A timeout or a closed
connection also raises `WsError`.

## Events

Events are `vscp.vscpEventEx` objects from pyvscp. Create one with
`new_event(head=0, vscp_class=0, vscp_type=0, guid=None, data=b"", timestamp_ns=None, obid=0)`.
`guid` is a string (`"FF:FF:...:01"`) or 16 bytes; a server gives an
all-zero GUID the GUID of the interface. `data` is up to 512 bytes.

On the wire an event is

```
E;head,class,type,obid,datetime,timestamp,GUID,data...
```

as `vscp_convertEventToString()` writes it: the head has frame version 1
(bit 8), the datetime field is empty, the timestamp is nanoseconds since the
Unix epoch and the data bytes are hex (`0x89,0x02`). Received events with a
datetime use it plus the timestamp as microseconds.

Received events have the time in the date fields (`year` ... `second`) plus
`timestamp` in microseconds; `event_timestamp_ns(event)` gives nanoseconds.
The time is kept to the microsecond.

## Authentication

The server sends a session id (sid, 16 random bytes as hex) when a client
connects. The client encrypts `username:password` with AES-CBC, the
`vscpkey` as key and the sid as IV, zero padded to whole 16-byte blocks,
and sends the hex result. `encrypt_credentials(username, password, key, sid)`
does this. Use `wss://` so that the session cannot be read.

## Tests

```bash
pip install pytest
pytest
```

The tests use a fake server connection, so no server is needed.

## Links

- [Source code](https://github.com/grodansparadis/pyvscpws1)
- [Changes](https://github.com/grodansparadis/pyvscpws1/blob/main/README_CHANGES.md)
- [The websocket protocols in the VSCP specification](https://grodansparadis.github.io/vscp-doc-spec/#/vscp_websocket)
- [vscpl2drv-websocksrv](https://github.com/grodansparadis/vscpl2drv-websocksrv)
- [VSCP project](https://www.vscp.org)
