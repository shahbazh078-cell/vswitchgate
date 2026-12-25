"""Small helpers used by both server.py and client.py. Only uses the standard library."""
import json
import os
import socket
from pathlib import Path

DEFAULT_PORT = 9000
MAX_LINE = 64 * 1024          # protects the server from a client that never sends "\n"
MTU = 1500                    # payload limit, like Ethernet


def load_env(path: Path | None = None) -> None:
    """Reads KEY=VALUE lines from .env, so the socket programs don't need python-dotenv.
    Real environment variables win over the file."""
    path = path or Path(__file__).resolve().parents[1] / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def detect_lan_ip() -> str | None:
    """Finds this PC's LAN / Wi-Fi IP. connect() on a UDP socket doesn't send anything,
    it only makes the OS choose which network card to use."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def own_ips(extra: str | None = None) -> set[str]:
    ips = {"127.0.0.1", "::1"}
    for candidate in (extra, os.getenv("SERVER_IP"), detect_lan_ip()):
        if candidate:
            ips.add(candidate)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return ips


class LineReader:
    """Reads one line at a time from a TCP socket. TCP is just a stream of bytes,
    so we keep reading until we find a newline."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.buf = b""

    def readline(self) -> str | None:
        while b"\n" not in self.buf:
            if len(self.buf) > MAX_LINE:
                raise ValueError("line too long")
            chunk = self.sock.recv(4096)
            if not chunk:                       # peer closed the connection
                return None
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("utf-8", errors="replace").rstrip("\r")


def send_json(sock: socket.socket, obj: dict) -> None:
    sock.sendall((json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8"))
