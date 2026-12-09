"""VSwitchGate data plane: a TCP server on port 9000 that is also a virtual switch.

Phase 1 behaviour (the 4 socket tests)
    A client connects and sends any line  ->  the server prints the client's IP:port and
    replies LOCAL or REMOTE, then closes.
        LOCAL  = client IP is 127.0.0.1 or one of this PC's own IPs
        REMOTE = any other IP

Switch behaviour (a client sends "ATTACH <port access key>" as its first line)
    The key is checked with the FastAPI control plane. If approved, the connection becomes a
    host plugged into that switch port, and from then on it exchanges JSON frames:
        ACCESS port  - untagged frames, one VLAN
        TRUNK  port  - every frame carries a VLAN tag that must be in the allowed list
        same VLAN    - Layer 2: delivered by MAC/port table lookup
        other VLAN   - Layer 3: only through the destination port's gateway, only if the
                       sender holds GATEWAY permission (or owns that port / is admin); TTL - 1
        anything else is DROPPED and logged to PostgreSQL through the API.

Usage
    python server.py --host 127.0.0.1      # tests 1 and 2
    python server.py --host 0.0.0.0        # tests 3 and 4, and the two-laptop switch demo
"""
import argparse
import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime

from common import DEFAULT_PORT, MTU, LineReader, load_env, own_ips, send_json

MAC_RE = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")
BROADCAST = "ff:ff:ff:ff:ff:ff"
RECHECK_SECONDS = 5           # how often attached sessions are re-authorized (revocations bite fast)
ROUTE_CACHE_SECONDS = 3


def now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def port_mac(port_number: int) -> str:
    return f"02:56:47:00:00:{port_number:02x}"      # 02 = locally administered, 56:47 = "VG"


def gateway_mac(vlan_id: int) -> str:
    return f"02:56:47:ff:{vlan_id >> 8:02x}:{vlan_id & 0xFF:02x}"


# ----------------------------------------------------------------------------------------------
# Control plane client (FastAPI over HTTP, standard library only)
# ----------------------------------------------------------------------------------------------
class ControlPlane:
    def __init__(self, base_url: str, secret: str | None):
        self.base = base_url.rstrip("/") + "/api/v1/switch"
        self.secret = secret
        self.logs: deque = deque(maxlen=10_000)
        self.route_cache: dict[tuple, tuple[float, dict]] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.secret)

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.base + path, data=data, method=method,
            headers={"Content-Type": "application/json", "X-Switch-Secret": self.secret or ""},
        )
        try:
            with urllib.request.urlopen(req, timeout=4) as resp:
                return json.loads(resp.read())["data"]
        except urllib.error.HTTPError as e:
            raise ConnectionError(f"control plane HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ConnectionError("control plane unreachable") from e

    def topology(self) -> dict:
        return self._call("GET", "/topology")

    def authorize(self, key: str) -> dict:
        return self._call("POST", "/authorize", {"port_key": key})

    def route_check(self, user_id: int, src_vlan: int, dst_vlan: int, dst_port: int) -> dict:
        cache_key = (user_id, src_vlan, dst_vlan, dst_port)
        hit = self.route_cache.get(cache_key)
        if hit and time.monotonic() - hit[0] < ROUTE_CACHE_SECONDS:
            return hit[1]
        try:
            result = self._call("POST", "/route-check", {
                "user_id": user_id, "src_vlan": src_vlan, "dst_vlan": dst_vlan, "dst_port_number": dst_port,
            })
        except ConnectionError:
            return {"allowed": False, "reason": "ERR_CONTROL_PLANE_UNREACHABLE: failing closed"}
        self.route_cache[cache_key] = (time.monotonic(), result)
        return result

    def log(self, **entry) -> None:
        if self.enabled:
            self.logs.append({k: v for k, v in entry.items() if v is not None})

    def flush_logs_forever(self) -> None:
        while True:
            time.sleep(1)
            if not self.logs:
                continue
            batch = [self.logs.popleft() for _ in range(min(len(self.logs), 500))]
            try:
                self._call("POST", "/logs", {"entries": batch})
            except ConnectionError:
                self.logs.extendleft(reversed(batch))   # keep them, retry next second
                time.sleep(4)


# ----------------------------------------------------------------------------------------------
# One host plugged into one switch port
# ----------------------------------------------------------------------------------------------
class HostSession:
    def __init__(self, sock: socket.socket, addr: tuple, locality: str, key: str, auth: dict):
        self.sock = sock
        self.client_addr = f"{addr[0]}:{addr[1]}"
        self.locality = locality
        self.key = key
        self.send_lock = threading.Lock()
        self.alive = True
        self.apply_auth(auth)
        self.mac = port_mac(self.port_number)
        self.ips: dict[int, str] = {}

    def apply_auth(self, auth: dict) -> None:
        self.user = auth["user"]
        self.port_number = auth["port"]["port_number"]
        self.port_name = auth["port"]["name"]
        self.mode = auth["port"]["mode"]
        self.vlans: list[int] = auth["vlans"]

    def send(self, obj: dict) -> bool:
        try:
            with self.send_lock:
                send_json(self.sock, obj)
            return True
        except OSError:
            self.alive = False
            return False

    def label(self) -> str:
        return f"port {self.port_number} ({self.mode} {self.vlans}) {self.user['email']}"


# ----------------------------------------------------------------------------------------------
# The switch
# ----------------------------------------------------------------------------------------------
class VirtualSwitch:
    def __init__(self, cp: ControlPlane):
        self.cp = cp
        self.lock = threading.RLock()
        self.by_port: dict[int, HostSession] = {}
        self.by_mac: dict[str, HostSession] = {}
        self.vlans: dict[int, dict] = {}            # vlan_id -> {subnet(ip_network), gateway_ip, ...}

    # ---------- topology ----------
    def refresh_topology(self) -> None:
        topo = self.cp.topology()
        vlans = {}
        for v in topo["vlans"]:
            vlans[v["vlan_id"]] = {**v, "network": ipaddress.ip_network(v["subnet"])}
        with self.lock:
            self.vlans = vlans
            for s in self.by_port.values():
                self.assign_ips(s)

    def assign_ips(self, s: HostSession) -> None:
        """Host address per VLAN = .100 + port number (e.g. port 1 on 10.10.10.0/24 -> 10.10.10.101)."""
        s.ips = {}
        for vid in s.vlans:
            v = self.vlans.get(vid)
            if not v:
                continue
            hosts = list(v["network"].hosts()) if v["network"].num_addresses <= 4096 else None
            if hosts:
                idx = 99 + s.port_number if len(hosts) > 160 else s.port_number
                addr = str(hosts[idx % len(hosts)])
                if addr == v["gateway_ip"]:
                    addr = str(hosts[(idx + 1) % len(hosts)])
            else:
                addr = str(v["network"].network_address + 100 + s.port_number)
            s.ips[vid] = addr

    def vlan_for_ip(self, ip: str) -> int | None:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return None
        for vid, v in self.vlans.items():
            if addr in v["network"]:
                return vid
        return None

    # ---------- attach / detach ----------
    def attach(self, s: HostSession) -> str | None:
        with self.lock:
            current = self.by_port.get(s.port_number)
            if current and current.alive:
                return f"ERR_PORT_IN_USE: port {s.port_number} already has a host ({current.client_addr}); port-security allows 1"
            self.by_port[s.port_number] = s
            self.by_mac[s.mac] = s
            self.assign_ips(s)
        return None

    def detach(self, s: HostSession) -> None:
        with self.lock:
            if self.by_port.get(s.port_number) is s:
                del self.by_port[s.port_number]
                self.by_mac.pop(s.mac, None)

    def kick(self, s: HostSession, reason: str) -> None:
        print(f"[{now()}] [KICK] {s.label()}: {reason}")
        s.send({"type": "kicked", "reason": reason})
        self.cp.log(action="KICKED", reason=reason[:200], user_id=s.user["id"], client_addr=s.client_addr,
                    locality=s.locality, src_port=s.port_number, src_mac=s.mac)
        s.alive = False
        self.detach(s)
        try:
            s.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def recheck_forever(self) -> None:
        """Live ACL: revoked keys, rotated keys, shut-down ports and shrunk trunks take effect within seconds."""
        while True:
            time.sleep(RECHECK_SECONDS)
            try:
                self.refresh_topology()
            except ConnectionError:
                continue
            with self.lock:
                sessions = list(self.by_port.values())
            for s in sessions:
                try:
                    auth = self.cp.authorize(s.key)
                except ConnectionError:
                    break
                if not auth["allowed"]:
                    self.kick(s, auth["reason"])
                elif auth["vlans"] != s.vlans:
                    with self.lock:
                        s.apply_auth(auth)
                        self.assign_ips(s)
                    s.send({"type": "info", "message": f"port VLANs changed to {s.vlans}", "ips": s.ips})

    # ---------- forwarding ----------
    def hosts_view(self, me: HostSession) -> list[dict]:
        with self.lock:
            return [
                {"port": s.port_number, "mode": s.mode, "vlans": s.vlans, "mac": s.mac,
                 "ips": {str(k): v for k, v in s.ips.items()}, "user": s.user["name"],
                 "shares_vlan_with_you": bool(set(s.vlans) & set(me.vlans)), "you": s is me}
                for s in sorted(self.by_port.values(), key=lambda x: x.port_number)
            ]

    def _deliver(self, dst: HostSession, vlan: int, frame: dict) -> bool:
        frame = {**frame, "type": "frame", "dst_mac": dst.mac,
                 "vlan": vlan if dst.mode == "TRUNK" else None}   # egress: tagged on trunks only
        return dst.send(frame)

    def handle_frame(self, s: HostSession, f: dict) -> dict:
        seq = f.get("seq")
        payload = str(f.get("payload", ""))
        tag = f.get("vlan")
        dst = str(f.get("dst", "")).strip().lower()
        base = dict(user_id=s.user["id"], client_addr=s.client_addr, locality=s.locality,
                    src_port=s.port_number, src_mac=s.mac, payload_bytes=len(payload.encode()))

        def drop(reason: str, **extra) -> dict:
            print(f"[{now()}] [DROP] port {s.port_number} -> {dst or '?'}: {reason}")
            self.cp.log(action="DROPPED", reason=reason[:200], **base, **extra)
            return {"type": "result", "seq": seq, "status": "DROPPED", "reason": reason}

        # 1. ingress VLAN classification
        try:
            tag = None if tag in (None, "") else int(tag)
        except (TypeError, ValueError):
            return drop("ERR_BAD_TAG: VLAN tag must be a number")
        if s.mode == "ACCESS":
            in_vlan = s.vlans[0]
            if tag is not None and tag != in_vlan:
                return drop(f"ERR_VLAN_NOT_ALLOWED: VLAN {tag} not allowed on access port {s.port_number} (VLAN {in_vlan})",
                            src_vlan=tag)
        else:
            if tag is None:
                return drop("ERR_UNTAGGED_ON_TRUNK: frames on a trunk port need a VLAN tag (send -v <vlan> ...)")
            if tag not in s.vlans:
                return drop(f"ERR_VLAN_NOT_ALLOWED_ON_TRUNK: VLAN {tag} not in your allowed list {s.vlans}",
                            src_vlan=tag)
            in_vlan = tag
        base["src_vlan"] = in_vlan
        src_ip = s.ips.get(in_vlan)

        if len(payload.encode()) > MTU:
            return drop(f"ERR_MTU_EXCEEDED: payload is {len(payload.encode())} bytes, MTU is {MTU}")
        try:
            ttl = int(f.get("ttl", 64))
        except (TypeError, ValueError):
            ttl = 64
        if not 1 <= ttl <= 255:
            return drop("ERR_BAD_TTL: TTL must be 1-255")

        frame = {"src_mac": s.mac, "src_ip": src_ip, "from_port": s.port_number, "ttl": ttl,
                 "payload": payload, "from_user": s.user["name"]}

        with self.lock:
            # 2a. broadcast: flood within the VLAN only
            if dst in ("broadcast", BROADCAST):
                targets = [d for d in self.by_port.values() if d is not s and in_vlan in d.vlans]
                for d in targets:
                    self._deliver(d, in_vlan, {**frame, "dst_ip": None, "path": f"L2 broadcast VLAN {in_vlan}"})
                print(f"[{now()}] [FLOOD] port {s.port_number} VLAN {in_vlan} -> {len(targets)} host(s)")
                self.cp.log(action="FLOODED", reason=f"{len(targets)} receivers", dst_mac=BROADCAST,
                            dst_vlan=in_vlan, **base)
                return {"type": "result", "seq": seq, "status": "FLOODED", "receivers": len(targets)}

            # 2b. destination by MAC -> pure Layer 2
            if MAC_RE.match(dst):
                d = self.by_mac.get(dst)
                if d is None:
                    return drop(f"ERR_UNKNOWN_MAC: {dst} is not in the MAC table", dst_mac=dst)
                if d is s:
                    return drop("ERR_SELF: that MAC is you")
                if in_vlan not in d.vlans:
                    return drop(f"ERR_DIFFERENT_VLAN: {dst} is on VLAN {d.vlans}, you sent on VLAN {in_vlan}. "
                                f"Layer 2 cannot cross VLANs - address the host by IP to use a gateway",
                                dst_mac=dst, dst_port=d.port_number)
                return self._forward_l2(s, d, in_vlan, frame, base, seq)

            # 2c. destination by IP
            dst_vlan = self.vlan_for_ip(dst)
            if dst_vlan is None:
                return drop(f"ERR_NO_ROUTE: {dst or '(empty)'} is not a MAC or an address in any VLAN", dst_ip=dst or None)
            gw = self.vlans[dst_vlan]["gateway_ip"]
            if dst == gw:
                if dst_vlan != in_vlan:
                    return drop(f"ERR_NO_ROUTE: you can only ping your own gateway ({self.vlans[in_vlan]['gateway_ip']})",
                                dst_ip=dst)
                s.send({"type": "frame", "src_mac": gateway_mac(in_vlan), "src_ip": gw, "dst_mac": s.mac,
                        "dst_ip": src_ip, "vlan": in_vlan if s.mode == "TRUNK" else None, "ttl": 64,
                        "payload": f"echo-reply from gateway {gw}: {payload}", "path": f"gateway VLAN {in_vlan}",
                        "from_user": "gateway"})
                self.cp.log(action="GATEWAY_REPLY", dst_ip=dst, dst_vlan=in_vlan, src_ip=src_ip, **base)
                return {"type": "result", "seq": seq, "status": "GATEWAY_REPLY"}
            d = next((h for h in self.by_port.values() if h.ips.get(dst_vlan) == dst), None)
            if d is None:
                return drop(f"ERR_HOST_UNREACHABLE: no attached host has {dst}", dst_ip=dst, dst_vlan=dst_vlan)
            if d is s and dst_vlan == in_vlan:
                return drop("ERR_SELF: that IP is you")
            if dst_vlan == in_vlan:
                return self._forward_l2(s, d, in_vlan, {**frame, "dst_ip": dst}, base, seq)

        # 3. different VLAN -> Layer 3 through the gateway (API call made outside the lock)
        if ttl <= 1:
            return drop("ERR_TTL_EXPIRED: TTL would reach 0 at the gateway", dst_ip=dst, dst_vlan=dst_vlan)
        decision = self.cp.route_check(s.user["id"], in_vlan, dst_vlan, d.port_number)
        if not decision["allowed"]:
            return drop(decision["reason"], dst_ip=dst, dst_vlan=dst_vlan, dst_port=d.port_number)
        in_gw = self.vlans[in_vlan]["gateway_ip"]
        path = f"L3 VLAN {in_vlan} -> {dst_vlan} via {in_gw} -> {gw} ({decision.get('basis')})"
        ok = self._deliver(d, dst_vlan, {**frame, "src_mac": gateway_mac(dst_vlan), "dst_ip": dst,
                                         "ttl": ttl - 1, "path": path})
        print(f"[{now()}] [L3] port {s.port_number} {src_ip} -> port {d.port_number} {dst} | {path} | TTL {ttl}->{ttl - 1}")
        self.cp.log(action="ROUTED_L3", reason=path[:200], dst_port=d.port_number, dst_vlan=dst_vlan,
                    dst_mac=d.mac, src_ip=src_ip, dst_ip=dst, **base)
        return {"type": "result", "seq": seq, "status": "ROUTED_L3" if ok else "DROPPED",
                "to_port": d.port_number, "path": path, "ttl": ttl - 1}

    def _forward_l2(self, s: HostSession, d: HostSession, vlan: int, frame: dict, base: dict, seq) -> dict:
        dst_ip = frame.get("dst_ip") or d.ips.get(vlan)
        ok = self._deliver(d, vlan, {**frame, "dst_ip": dst_ip, "path": f"L2 VLAN {vlan}"})
        print(f"[{now()}] [L2] port {s.port_number} {s.mac} -> port {d.port_number} {d.mac} | VLAN {vlan}")
        self.cp.log(action="FORWARDED_L2", dst_port=d.port_number, dst_vlan=vlan, dst_mac=d.mac,
                    src_ip=frame.get("src_ip"), dst_ip=dst_ip, **base)
        return {"type": "result", "seq": seq, "status": "FORWARDED_L2" if ok else "DROPPED",
                "to_port": d.port_number, "path": f"L2 VLAN {vlan}"}


# ----------------------------------------------------------------------------------------------
# TCP server
# ----------------------------------------------------------------------------------------------
class Server:
    def __init__(self, host: str, port: int, server_ip: str | None, cp: ControlPlane):
        self.host, self.port = host, port
        self.local_ips = own_ips(server_ip)
        self.cp = cp
        self.switch = VirtualSwitch(cp)

    def locality(self, ip: str) -> str:
        return "LOCAL" if ip in self.local_ips else "REMOTE"

    def serve_forever(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)      # the LISTENING socket
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((self.host, self.port))
        listener.listen(16)
        listener.settimeout(1.0)          # lets Ctrl+C work on Windows while waiting in accept()
        print(f"[{now()}] server.py listening on {self.host}:{self.port}")
        print(f"           this PC's addresses (=> LOCAL): {', '.join(sorted(self.local_ips))}")
        if self.host == "127.0.0.1":
            print("           bound to loopback: other PCs CANNOT connect (test 1 / test 2)")
        elif self.host == "0.0.0.0":
            print("           bound to all interfaces: other PCs CAN connect (test 3 / test 4)")
        if self.cp.enabled:
            try:
                self.switch.refresh_topology()
                print(f"           switch mode ON  - control plane {self.cp.base} reachable, "
                      f"{len(self.switch.vlans)} VLANs loaded")
            except ConnectionError as e:
                print(f"           switch mode ON  - but {e}; ATTACH will fail until the API is up")
            threading.Thread(target=self.cp.flush_logs_forever, daemon=True).start()
            threading.Thread(target=self.switch.recheck_forever, daemon=True).start()
        else:
            print("           switch mode OFF - SWITCH_SHARED_SECRET not set (basic LOCAL/REMOTE only)")
        try:
            while True:
                try:
                    conn, addr = listener.accept()    # returns a NEW connected socket per client
                except socket.timeout:
                    continue
                threading.Thread(target=self.handle, args=(conn, addr), daemon=True).start()
        except KeyboardInterrupt:
            print("\nshutting down")
        finally:
            listener.close()

    def handle(self, conn: socket.socket, addr: tuple) -> None:
        ip, cport = addr[0], addr[1]
        where = self.locality(ip)
        local_ip, local_port = conn.getsockname()[:2]
        print(f"[{now()}] [+] connection from {ip}:{cport} -> {where}   "
              f"(4-tuple: {ip}:{cport} <-> {local_ip}:{local_port})")
        reader = LineReader(conn)
        try:
            conn.settimeout(30)
            first = reader.readline()
            if first is None:
                return
            if first.startswith("ATTACH "):
                self.switch_session(conn, addr, where, reader, first[7:].strip())
                return
            reply = (f"{where} | client {ip}:{cport} | server {local_ip}:{local_port} | "
                     f"you said: {first[:200]}")
            conn.sendall((reply + "\n").encode())
            print(f"[{now()}]     message: {first[:200]!r} -> replied {where}")
        except (OSError, ValueError) as e:
            print(f"[{now()}] [!] {ip}:{cport} error: {e}")
        finally:
            conn.close()
            print(f"[{now()}] [-] {ip}:{cport} closed")

    def switch_session(self, conn, addr, where, reader: LineReader, key: str) -> None:
        ip, cport = addr[0], addr[1]

        def refuse(code: str) -> None:
            print(f"[{now()}]     ATTACH refused: {code}")
            self.cp.log(action="ATTACH_DENIED", reason=code[:200], client_addr=f"{ip}:{cport}", locality=where)
            send_json(conn, {"type": "error", "locality": where, "reason": code})

        if not self.cp.enabled:
            return refuse("ERR_SWITCH_DISABLED: server has no SWITCH_SHARED_SECRET")
        try:
            auth = self.cp.authorize(key)
            if not self.switch.vlans:
                self.switch.refresh_topology()
        except ConnectionError as e:
            return refuse(f"ERR_CONTROL_PLANE_UNREACHABLE: {e}")
        if not auth["allowed"]:
            return refuse(auth["reason"])

        s = HostSession(conn, addr, where, key, auth)
        err = self.switch.attach(s)
        if err:
            return refuse(err)
        print(f"[{now()}]     ATTACHED {s.label()} mac {s.mac} ips {s.ips}")
        self.cp.log(action="ATTACHED", user_id=s.user["id"], client_addr=s.client_addr, locality=where,
                    src_port=s.port_number, src_mac=s.mac, src_vlan=s.vlans[0] if s.vlans else None)
        gateways = {str(v): self.switch.vlans[v]["gateway_ip"] for v in s.vlans if v in self.switch.vlans}
        s.send({"type": "attached", "locality": where, "client": f"{ip}:{cport}", "port": s.port_number,
                "port_name": s.port_name, "mode": s.mode, "vlans": s.vlans, "mac": s.mac,
                "ips": {str(k): v for k, v in s.ips.items()}, "gateways": gateways, "user": s.user["name"]})

        conn.settimeout(None)
        try:
            while s.alive:
                line = reader.readline()
                if line is None:
                    break
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    s.send({"type": "error", "reason": "ERR_BAD_FRAME: expected one JSON object per line"})
                    continue
                kind = msg.get("type")
                if kind == "frame":
                    s.send(self.switch.handle_frame(s, msg))
                elif kind == "hosts":
                    s.send({"type": "hosts", "hosts": self.switch.hosts_view(s)})
                elif kind == "bye":
                    break
                else:
                    s.send({"type": "error", "reason": f"ERR_UNKNOWN_TYPE: {kind}"})
        except (OSError, ValueError):
            pass
        finally:
            if s.alive:
                self.cp.log(action="DETACHED", user_id=s.user["id"], client_addr=s.client_addr,
                            locality=where, src_port=s.port_number, src_mac=s.mac)
            s.alive = False
            self.switch.detach(s)
            print(f"[{now()}]     DETACHED port {s.port_number}")


def main() -> None:
    load_env()
    p = argparse.ArgumentParser(description="VSwitchGate socket server / virtual switch")
    p.add_argument("--host", default="127.0.0.1", help="127.0.0.1 = this PC only, 0.0.0.0 = every interface")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--server-ip", default=None, help="this PC's LAN IP if auto-detection is wrong")
    p.add_argument("--api", default=os.getenv("CONTROL_PLANE_URL", "http://127.0.0.1:8000"))
    args = p.parse_args()
    cp = ControlPlane(args.api, os.getenv("SWITCH_SHARED_SECRET"))
    Server(args.host, args.port, args.server_ip, cp).serve_forever()


if __name__ == "__main__":
    main()
