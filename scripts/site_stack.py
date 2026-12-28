"""Compass in Docker on a throwaway stack with demo data, for the portfolio page's screenshots and video.

Own compose project (own volume, own port), settings from .env.example, never the user's .env or data.
The AI answers come from the scripted model of scripts/screenshots.py, which runs on the host; a small relay
shares the app's network so the app sees it on 127.0.0.1, like a real local model.
"""

import json
import subprocess
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path

import screenshots as s  # the scripted model and the demo seed

ROOT = s.ROOT
PROJECT = "compass-demo"
PORT, STUB_PORT, RELAY_PORT = 18011, 18434, 11434
URL = f"http://127.0.0.1:{PORT}"
PASSWORD = "compass-demo-only"  # pragma: allowlist secret (the app refuses the .env.example placeholder)

RELAY = f"""
import socket, threading
def pipe(a, b):
    while data := a.recv(65536):
        b.sendall(data)
    b.shutdown(socket.SHUT_WR)
server = socket.create_server(("127.0.0.1", {RELAY_PORT}))
while True:
    a = server.accept()[0]
    b = socket.create_connection(("host.docker.internal", {STUB_PORT}))
    for pair in ((a, b), (b, a)):
        threading.Thread(target=pipe, args=pair, daemon=True).start()
"""


@contextmanager
def stack() -> Iterator[str]:
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "relay.py").write_text(RELAY, "utf-8")
        override = Path(tmp) / "override.yml"
        override.write_text(
            f"""services:
  compass:
    container_name: {PROJECT}-app
    env_file: !override [{json.dumps(str(ROOT / ".env.example"))}]
    environment:
      COMPASS_PASSWORD: {PASSWORD}
      COMPASS_SECRET_KEY: compass-demo-only-0123456789abcdef0123456789
    ports: !override ["127.0.0.1:{PORT}:8011"]
  relay:
    container_name: {PROJECT}-relay
    image: python:3.12-slim-bookworm
    network_mode: service:compass
    volumes: [{json.dumps(f"{tmp}/relay.py:/relay.py:ro")}]
    command: python /relay.py
""",
            "utf-8",
        )
        compose = [
            "docker",
            "compose",
            "-p",
            PROJECT,
            "-f",
            str(ROOT / "docker-compose.yml"),
            "-f",
            str(override),
        ]
        stub = ThreadingHTTPServer(("127.0.0.1", STUB_PORT), s.FakeModel)
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        try:
            subprocess.run(
                [*compose, "down", "-v"], check=True
            )  # leftovers of an interrupted run
            subprocess.run([*compose, "up", "-d", "--build", "--wait"], check=True)
            s.PASSWORD = PASSWORD
            s.seed(URL, RELAY_PORT)
            yield URL
        finally:
            subprocess.run([*compose, "down", "-v"], check=False)
            stub.shutdown()
