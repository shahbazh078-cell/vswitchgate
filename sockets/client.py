"""Client for our socket server.

Phase 1 test (connect, send one message, print the reply):
    python client.py 127.0.0.1
    python client.py 192.168.1.11 --message "hello"

Connect to a switch port with a port key:
    python client.py 192.168.1.11 --attach vsg_xxxxxxxx
"""
import argparse
import json
import shlex
import socket
import sys
import threading

from common import DEFAULT_PORT, LineReader, send_json

HELP = """
    hosts                          show who is connected (port, VLANs, MAC, IPs)
    send <dst> <text>              dst can be a MAC, an IP, or 'broadcast'
    send -v <vlan> <dst> <text>    on a trunk port, say which VLAN the frame is for
    ping                           ping your own gateway
    ttl <n>                        set the TTL for the next frames (default 64)
    info                           show your port, VLANs, MAC, IPs and gateways
    quit
"""


def basic(server_ip: str, port: int, message: str) -> None:
    # make a TCP socket (AF_INET = IPv4, SOCK_STREAM = TCP)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)
    try:
        sock.connect((server_ip, port))                     # the TCP 3-way handshake happens here
    except ConnectionRefusedError:
        print(f"Connection refused: nothing is listening on {server_ip}:{port}")
        sys.exit(1)
    except (socket.timeout, OSError) as e:
        print(f"Could not connect to {server_ip}:{port}: {e}  (firewall blocking port {port}?)")
        sys.exit(1)
    # our own IP and the port Windows picked for us
    me = sock.getsockname()
    print(f"Connected. local {me[0]}:{me[1]} -> server {server_ip}:{port}")
    # send one line, then wait for the server's reply line
    sock.sendall((message + "\n").encode())
    reply = LineReader(sock).readline()
    print(f"Server replied: {reply}")
    sock.close()


class SwitchHost:
    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.reader = LineReader(sock)
        self.info: dict = {}
        self.ttl = 64
        self.seq = 0
        self.running = True

    def show(self, text: str) -> None:
        print(f"\r{text}\n> ", end="", flush=True)

    def listen(self) -> None:
        while self.running:
            try:
                line = self.reader.readline()
            except (OSError, ValueError):
                line = None
            if line is None:
                self.show("[disconnected by server]")
                self.running = False
                break
            msg = json.loads(line)
            kind = msg.get("type")
            if kind == "frame":
                tag = f" [VLAN:{msg['vlan']}]" if msg.get("vlan") is not None else ""
                self.show(f"<<< FRAME{tag} from port {msg.get('from_port', '-')} ({msg.get('from_user')}) "
                          f"{msg.get('src_ip') or msg.get('src_mac')} TTL {msg.get('ttl')} | {msg.get('path')}\n"
                          f"    {msg.get('payload')}")
            elif kind == "result":
                if msg["status"] == "DROPPED":
                    self.show(f"[DROP] {msg.get('reason')}")
                else:
                    extra = msg.get("path") or (f"{msg.get('receivers')} receiver(s)" if "receivers" in msg else "")
                    self.show(f"[OK] {msg['status']} {extra}")
            elif kind == "hosts":
                rows = ["PORT MODE    VLANS        MAC                IPS                          USER"]
                for h in msg["hosts"]:
                    mark = " (you)" if h["you"] else ("" if h["shares_vlan_with_you"] else "  [other VLAN: needs gateway]")
                    ips = ",".join(h["ips"].values())
                    rows.append(f"{h['port']:<4} {h['mode']:<7} {str(h['vlans']):<12} {h['mac']}  {ips:<28} {h['user']}{mark}")
                self.show("\n".join(rows))
            elif kind == "kicked":
                self.show(f"[KICKED] {msg['reason']}")
                self.running = False
                break
            else:
                self.show(f"[{kind}] {msg}")

    def send_frame(self, dst: str, text: str, vlan: int | None) -> None:
        self.seq += 1
        send_json(self.sock, {"type": "frame", "seq": self.seq, "dst": dst, "vlan": vlan,
                              "ttl": self.ttl, "payload": text})

    def repl(self) -> None:
        threading.Thread(target=self.listen, daemon=True).start()
        print("type 'help' for commands")
        while self.running:
            try:
                line = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not line or not self.running:
                continue
            try:
                parts = shlex.split(line)
            except ValueError:
                parts = line.split()
            cmd, args = parts[0].lower(), parts[1:]
            try:
                if cmd in ("quit", "exit"):
                    break
                elif cmd == "help":
                    print(HELP)
                elif cmd == "hosts":
                    send_json(self.sock, {"type": "hosts"})
                elif cmd == "info":
                    print(json.dumps(self.info, indent=2))
                elif cmd == "ttl" and args:
                    self.ttl = int(args[0])
                    print(f"TTL = {self.ttl}")
                elif cmd == "ping":
                    vlan = self.info["vlans"][0]
                    tag = vlan if self.info["mode"] == "TRUNK" else None
                    self.send_frame(self.info["gateways"][str(vlan)], "ping", tag)
                elif cmd == "send":
                    vlan = None
                    if len(args) >= 2 and args[0] == "-v":
                        vlan, args = int(args[1]), args[2:]
                    if len(args) < 2:
                        print("usage: send [-v <vlan>] <dst> <text>")
                        continue
                    self.send_frame(args[0], " ".join(args[1:]), vlan)
                else:
                    print("unknown command - type 'help'")
            except (ValueError, KeyError, IndexError) as e:
                print(f"bad command: {e}")
            except OSError:
                print("connection lost")
                break
        self.running = False
        try:
            send_json(self.sock, {"type": "bye"})
        except OSError:
            pass
        self.sock.close()


def attach(server_ip: str, port: int, key: str) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)
    try:
        sock.connect((server_ip, port))
    except (ConnectionRefusedError, socket.timeout, OSError) as e:
        print(f"Could not connect to {server_ip}:{port}: {e}")
        sys.exit(1)
    sock.sendall(f"ATTACH {key}\n".encode())
    host = SwitchHost(sock)
    first = host.reader.readline()
    sock.settimeout(None)
    if first is None:
        print("Server closed the connection")
        sys.exit(1)
    msg = json.loads(first)
    if msg.get("type") != "attached":
        print(f"[{msg.get('locality', '?')}] ATTACH refused: {msg.get('reason')}")
        sys.exit(1)
    host.info = msg
    print(f"Connected ({msg['locality']}) as {msg['client']}")
    print(f"Plugged into port {msg['port']} '{msg['port_name']}' - {msg['mode']} VLANs {msg['vlans']}")
    print(f"  your MAC {msg['mac']}   your IPs {msg['ips']}   gateways {msg['gateways']}")
    host.repl()


def main() -> None:
    p = argparse.ArgumentParser(description="VSwitchGate client")
    p.add_argument("server_ip", help="127.0.0.1 or the server laptop's LAN IP")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--message", default=f"hello from {socket.gethostname()}")
    p.add_argument("--attach", metavar="PORT_KEY", help="plug into the switch port this key unlocks")
    args = p.parse_args()
    if args.attach:
        attach(args.server_ip, args.port, args.attach)
    else:
        basic(args.server_ip, args.port, args.message)


if __name__ == "__main__":
    main()
