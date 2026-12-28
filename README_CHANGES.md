# Changes in pyvscpws1

Every change that goes into a release is listed here, newest release first.
Add each change under **Unreleased** when it is made. When a release is
tagged, rename **Unreleased** to the version and date, and start a new
**Unreleased** section above it.

## Unreleased

- Ws1Client: ws1 client for vscpl2drv-websocksrv and VSCP devices: AES encrypted login, NOOP, CHALLENGE, OPEN, CLOSE, SETFILTER, CLRQUEUE, VERSION, COPYRIGHT, sending events and receiving them (queue or callback), with the event string of the current VSCP library (empty datetime, nanosecond timestamp). Tested against vscpl2drv-websocksrv's testapp
- Packaging: version 1.0.0, Python 3.8 or later, depends on pyvscp, pycryptodome and websocket-client; the template sample package (which installed a `sample` command), its data file and the tests copied from pyvscp are removed, and pytest tests are added
- Docs: the README and the GitHub Pages manual (docs/index.md) describe the package
- Docs: link to the documentation at the top of the README
- Initial checkin (af9247a)
- Initial commit (b5551a1)

No release has been tagged yet.
