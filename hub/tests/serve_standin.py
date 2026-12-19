#!/usr/bin/env python3
"""A stand-in for Tailscale Serve in front of a lab hub, for curl checks and the iPhone simulator (docs/design/ios/plan.md).

It does for the lab what Serve does for the installed hub, and nothing more: it takes each request on its own port,
drops every `Tailscale-User-*` header the client sent, sets `Tailscale-User-Login` to the lab's login and `Host` to
the lab origin's host, and passes the rest on, both ways, byte for byte, with nothing buffered (a stream's events
reach the client as the hub writes them). The hub has no test-only path for it: to the hub it is Serve.

  /usr/bin/python3 tests/serve_standin.py --port 8882 --to 127.0.0.1:8880 --login you@example.com --origin http://127.0.0.1:8880

Loopback only. One request per connection, as the hub answers (Connection: close).
"""
import argparse, asyncio, sys
from urllib.parse import urlsplit


def rewrite(head: bytes, login: str, host: str) -> bytes:
    lines = head.decode("latin-1").split("\r\n")
    out = [lines[0]]
    for line in lines[1:]:
        if not line:
            continue
        name = line.split(":", 1)[0].strip().lower()
        if name.startswith("tailscale-user-") or name == "host":
            continue
        out.append(line)
    out += [f"Host: {host}", f"Tailscale-User-Login: {login}"]
    return ("\r\n".join(out) + "\r\n\r\n").encode("latin-1")


async def pipe(reader, writer):
    try:
        while True:
            chunk = await reader.read(65536)
            if not chunk:
                break
            writer.write(chunk)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        try:  # the end of one side is passed on as an end, so the hub sees a client that went (and a stream ends)
            writer.write_eof() if writer.can_write_eof() else writer.close()
        except (RuntimeError, OSError):
            pass


def serve(port: int, to: str, login: str, origin: str):
    up_host, _, up_port = to.rpartition(":")
    host = urlsplit(origin).netloc

    async def handle(reader, writer):
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            writer.close()
            return
        try:
            up_reader, up_writer = await asyncio.open_connection(up_host, int(up_port))
        except OSError:
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()
            return
        up_writer.write(rewrite(head, login, host))
        await up_writer.drain()
        await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))
        for w in (writer, up_writer):
            w.close()

    async def main():
        server = await asyncio.start_server(handle, "127.0.0.1", port, limit=65536)
        print(f"Serve stand-in on 127.0.0.1:{port} -> {to} as {login}", flush=True)
        async with server:
            await server.serve_forever()

    asyncio.run(main())


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    args.add_argument("--port", type=int, default=8882)
    args.add_argument("--to", default="127.0.0.1:8880")
    args.add_argument("--login", default="you@example.com")
    args.add_argument("--origin", default="http://127.0.0.1:8880")
    a = args.parse_args()
    try:
        serve(a.port, a.to, a.login, a.origin)
    except KeyboardInterrupt:
        sys.exit(0)
