# FILE: ws1.py
#
# VSCP websocket ws1 (text protocol) client
#
# This file is part of the VSCP (https://www.vscp.org)
#
# The MIT License (MIT)
#
# Copyright (c) 2000-2027 Ake Hedman, Grodans Paradis AB <info@grodansparadis.com>
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""VSCP websocket ws1, the semicolon separated text protocol.

Messages::

    C;command[;arguments]           command
    +;command[;result...]           positive reply
    -;command;error-code;error-text negative reply
    E;head,class,type,obid,datetime,timestamp,GUID,data...   event

Events are written as vscp_convertEventToString() in the vscp repository
does: the head has frame version 1 (bit 8), the datetime field is empty and
the timestamp is nanoseconds since the Unix epoch. Received events with a
datetime use it, plus the timestamp as microseconds.
"""

import base64
import time

from . import _common
from ._wsbase import Reply, WsClient, WsError, parse_iso_seconds

_NS = 1000000000


def _number(text):
    """Read a number as vscp_readStringValue() (0x.. hex, else decimal)."""
    value = text.strip().lower()
    if not value:
        return 0
    if value.startswith("0x"):
        return int(value, 16)
    if value.startswith("0b"):
        return int(value, 2)
    return int(float(value)) if "." in value else int(value, 10)


def event_to_string(event):
    """Return the ws1 event string (without the leading "E;")."""
    head = (int(event.head) & ~_common.FRAME_VERSION_MASK & 0xFFFF) | _common.FRAME_VERSION_UNIX_NS
    text = "{},{},{},{},,{},{}".format(head, int(event.vscpclass), int(event.vscptype),
                                       int(event.obid), _common.event_timestamp_ns(event),
                                       _common.format_guid(event.guid))
    data = _common.event_data(event)
    if data:
        text += "," + ",".join("0x{:02X}".format(b) for b in data)
    return text


def event_from_string(text):
    """Return a vscp.vscpEventEx from a ws1 event string (without "E;")."""
    tokens = text.split(",")
    if len(tokens) < 7:
        raise ValueError("Too few fields in event: " + text)
    head, vscp_class, vscp_type, obid = (_number(t) for t in tokens[:4])
    datetime_text = tokens[4].strip()
    timestamp = _number(tokens[5])
    guid = _common.parse_guid(tokens[6])
    data = [_number(t) & 0xFF for t in tokens[7:]]
    if len(data) > _common.MAX_DATA:
        raise ValueError("Too much data in event")
    if datetime_text:
        seconds = parse_iso_seconds(datetime_text)
        if seconds is None:
            raise ValueError("Bad date/time in event: " + datetime_text)
        timestamp_ns = seconds * _NS
        if 0 < timestamp < _NS:
            timestamp_ns += timestamp * 1000
    else:
        timestamp_ns = timestamp if timestamp > 0 else time.time_ns()
    return _common.new_event(head, vscp_class, vscp_type, guid, data,
                             timestamp_ns=timestamp_ns, obid=obid)


def _filter_string(flt):
    return "{},{},{},{};{},{},{},{}".format(
        flt.filter_priority, flt.filter_class, flt.filter_type, _common.format_guid(flt.filter_guid),
        flt.mask_priority, flt.mask_class, flt.mask_type, _common.format_guid(flt.mask_guid))


def _user_info(fields):
    names = ("userid", "username", "password", "fullname", "filter", "mask", "rights",
             "remotes", "events", "note")
    info = dict(zip(names, fields))
    if info.get("note"):
        try:
            info["note"] = base64.b64decode(info["note"]).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            pass
    return info


class Ws1Client(WsClient):
    """VSCP websocket client for the ws1 (text) protocol.

    Arguments:

    url
        Default ``ws://localhost:8884/ws1``. Use ``wss://`` for TLS and
        ``sslopt`` for websocket-client TLS options.
    username, password
        The VSCP user.
    key
        The shared vscpkey (32 hex digits, AES-128) that encrypts the
        credentials.
    timeout
        Seconds to wait for a reply.
    open_channel
        Send OPEN after a successful authentication (default True).
    filter
        Server side filter, set after authentication.

    Example::

        from vscpws1 import Ws1Client, new_event

        with Ws1Client("ws://localhost:8884/ws1", "admin", "secret",
                       key="2DBB079A38985AF00EBEEFE22F9FFA0E") as client:
            client.send(new_event(vscp_class=10, vscp_type=6,
                                  data=[0x89, 0x02, 0x00, 0xE6]))
            event = client.receive(timeout=5)
    """

    _default_url = "ws://localhost:8884/ws1"

    def _dispatch(self, message):
        kind = message[:1]
        if kind == "E":
            body = message[2:] if message[1:2] == ";" else message[1:]
            try:
                event = event_from_string(body)
            except ValueError as error:
                self._log_bad_event(message, error)
                return
            self._put_event(event)
            return
        if kind not in "+-":
            return
        fields = message.split(";")
        command = fields[1].strip().upper() if len(fields) > 1 else None
        if kind == "+":
            if command == "AUTH0":
                payload = fields[2].strip() if len(fields) > 2 else None
            elif command == "AUTH1":
                payload = _user_info(fields[2:])
            elif command == "VERSION":
                # +;VERSION;<software version>;<protocol version>
                payload = fields[-1].strip() if len(fields) > 2 else ""
            elif command == "COPYRIGHT":
                payload = ";".join(fields[2:])
            else:
                payload = fields[2:]
            self._put_reply(Reply(True, command, payload))
            return
        # -;command;code;text, -;code;text (events) or -;code,text
        if command and not command.split(",")[0].isdigit():
            rest = fields[2:]
        else:
            rest = fields[1:]
            command = None
        code, text = None, ""
        if rest:
            first = rest[0].split(",", 1)
            try:
                code = int(first[0])
            except ValueError:
                code = None
            text = ";".join(([first[1]] if len(first) > 1 else []) + rest[1:])
        self._put_reply(Reply(False, command, code=code, message=text.strip()))

    def _log_bad_event(self, message, error):
        import logging
        logging.getLogger(__name__).debug("Bad event %r: %s", message, error)

    def _command_message(self, command, args):
        if command == "AUTH":
            return "C;AUTH;{};{}".format(args["iv"], args["crypto"])
        if args is None:
            return "C;" + command
        if isinstance(args, (list, tuple)):
            return "C;" + command + ";" + ";".join(str(a) for a in args)
        return "C;" + command + ";" + str(args)

    def _event_message(self, event):
        return "E;" + event_to_string(event)

    def _filter_args(self, flt):
        return _filter_string(flt)


__all__ = ["Ws1Client", "WsError", "event_to_string", "event_from_string"]
