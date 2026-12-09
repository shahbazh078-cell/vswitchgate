# Phase 1 — Evidence walkthrough

Follow this in order with both laptops on the same Wi-Fi/hotspot, and screenshot each block for the report.
`SERVER` = the server laptop's LAN IP. The curl commands are for **Git Bash** on Windows (installed with Git) or any Linux/macOS shell. In PowerShell, type `curl.exe`, not `curl`.

---

## 1. Socket tests (manual §3.3)

Run these in `sockets/`.

| Test | Server laptop | Client | Command on client | Expected |
|---|---|---|---|---|
| 1 | `python server.py --host 127.0.0.1` | same PC | `python client.py 127.0.0.1` | `LOCAL`, client IP 127.0.0.1 |
| 2 | `python server.py --host 127.0.0.1` | partner | `python client.py SERVER` | `Connection refused` |
| 3 | `python server.py --host 0.0.0.0` | same PC | `python client.py SERVER` | `LOCAL`, client IP = your LAN IP |
| 4 | `python server.py --host 0.0.0.0` | partner | `python client.py SERVER` | `REMOTE`, client IP = partner's IP |

Screenshot the **server window** for each test. It prints the client IP:port, LOCAL/REMOTE, and the full 4-tuple. Fill in the table with the real IPs you saw.

**Connection evidence while a client is connected.** Keep a connection open by attaching a switch host (step 5), or run `python -c "import socket;s=socket.create_connection(('SERVER',9000));input()"` on the partner laptop. Then on the server:

```
ss -tnp | grep 9000              # Linux
netstat -ano | findstr :9000     # Windows
```

You should see one `LISTEN` line on `0.0.0.0:9000` (the listening socket) and one `ESTABLISHED` line `SERVER:9000 <-> PARTNER:port` (the connected socket).

## 2. whoami (manual §3.4)

```bash
curl -s http://127.0.0.1:8000/api/v1/whoami          # on your PC      -> "locality": "local"
curl -s http://SERVER:8000/api/v1/whoami             # on partner's PC -> "locality": "remote"
```

## 3. Backend ↔ database link (manual §3.5)

```bash
curl -s http://127.0.0.1:8000/api/v1/health          # "database": true
ss -tnp | grep 5432        # Windows: netstat -ano | findstr :5432
#   -> ESTABLISHED 127.0.0.1:xxxxx <-> 127.0.0.1:5432  (both ends loopback)
```

From the **partner's** PC:

```bash
nc -vz SERVER 5432                                     # Linux/macOS -> refused
Test-NetConnection SERVER -Port 5432                   # PowerShell  -> TcpTestSucceeded : False
```

Then stop PostgreSQL (Windows: Services → postgresql-x64-16 → Stop; Ubuntu: `sudo systemctl stop postgresql`) and call `/health` again. It shows `"database": false`. Start PostgreSQL again.

## 4. REST API, status codes, JWT, RBAC, encryption (manual §3.1, §3.6)

```bash
B=http://127.0.0.1:8000/api/v1
J='content-type: application/json'

# 400 - validation (FastAPI's 422 converted)
curl -v -X POST $B/auth/register -H "$J" -d '{"name":"x","email":"bad","password":"short"}'

# 201 - register two users (phone is encrypted at rest)
curl -v -X POST $B/auth/register -H "$J" -d '{"name":"Shahbaz","email":"shahbaz@itu.edu.pk","password":"Shahbaz2026","phone":"+923001234567"}'
curl -v -X POST $B/auth/register -H "$J" -d '{"name":"Partner","email":"partner@itu.edu.pk","password":"Partner2026","phone":"+923111234567"}'

# 401 - wrong password
curl -v -X POST $B/auth/login -H "$J" -d '{"email":"shahbaz@itu.edu.pk","password":"wrong1234"}'

# 200 + Set-Cookie: token=...; HttpOnly; SameSite=strict; Max-Age=1800   <- screenshot these flags
curl -v -c me.jar -X POST $B/auth/login -H "$J" -d '{"email":"shahbaz@itu.edu.pk","password":"Shahbaz2026"}'
curl -s -c admin.jar -X POST $B/auth/login -H "$J" -d '{"email":"<ADMIN_EMAIL>","password":"<ADMIN_PASSWORD>"}'

curl -s -b me.jar $B/auth/me                                   # 200: user + role, phone decrypted
curl -s -o /dev/null -w "%{http_code}\n" $B/admin/users        # 401: no cookie
curl -s -o /dev/null -w "%{http_code}\n" -b me.jar $B/admin/users     # 403: user role
curl -s -b admin.jar $B/admin/users                            # 200: admin
curl -s -o /dev/null -w "%{http_code}\n" -b me.jar $B/ports/999       # 404

# change password, then logout
curl -s -b me.jar -c me.jar -X PUT $B/auth/password -H "$J" -d '{"current_password":"Shahbaz2026","new_password":"Shahbaz2027"}'
curl -v -b me.jar -X POST $B/auth/logout          # Set-Cookie: token=""; Max-Age=0
```

The backend terminal (uvicorn) prints every request with its status code. Screenshot that too.

**Decoded JWT.** Copy the `token` value from `me.jar` and paste it at jwt.io, or run:

```bash
python -c "import sys,base64,json;h,p,_=sys.argv[1].split('.');d=lambda s:json.loads(base64.urlsafe_b64decode(s+'='*(-len(s)%4)));print(d(h));print(d(p))" <TOKEN>
```

You'll see header `{"alg":"HS256","typ":"JWT"}` and claims `sub, role, tv, iat, exp, jti`. Note for the report: the JWT is **signed, not encrypted**. Anyone can base64-decode and read the claims. The HMAC-SHA256 signature only proves the server issued it and nobody changed it. Never put secrets in a JWT.

**Encryption at rest**: put the database row next to the API output:

```bash
psql -h 127.0.0.1 -U vswitch vswitchgate -c "select id,email,password_hash,phone_encrypted from users;"
curl -s -b admin.jar $B/admin/users
```

The row shows `$2b$12$...` (bcrypt) and `gAAAAA...` (Fernet). The API shows the real phone number.

## 5. The project domain working end-to-end (switch demo)

This goes beyond the Phase 1 minimum. It proves the "full-fledged" requirement.

```bash
# admin gives port 1 (VLAN 10) to you and port 2 (VLAN 20) to your partner   (user ids from /admin/users)
curl -s -b admin.jar -X PATCH $B/ports/1 -H "$J" -d '{"owner_id":2}'
curl -s -b admin.jar -X PATCH $B/ports/2 -H "$J" -d '{"owner_id":3}'

# each owner self-issues a key for their own port (auto-approved because they own it)
curl -s -b me.jar -X POST $B/access-requests -H "$J" -d '{"port_id":1,"request_type":"ACCESS","reason":"my laptop"}'
curl -s -b me.jar $B/permissions                       # find the permission id
curl -s -b me.jar $B/permissions/<ID>/key              # your port key (decrypted only for you)
```

Your partner does the same with their own cookie (from their laptop, against `http://SERVER:8000`) for port 2.

```bash
python client.py 127.0.0.1 --attach <YOUR_KEY>        # your laptop    -> LOCAL, port 1, 10.10.10.101
python client.py SERVER --attach <PARTNER_KEY>        # partner laptop -> REMOTE, port 2, 10.10.20.102
```

1. You: `send 10.10.20.102 hello` → **DROP** `ERR_NO_GATEWAY_PERMISSION` (default deny).
2. You request gateway access on the partner's port:
   `curl -s -b me.jar -X POST $B/access-requests -H "$J" -d '{"port_id":2,"request_type":"GATEWAY","requested_vlans":[20],"reason":"send reports to engineering"}'`
3. Partner approves: `GET /access-requests?box=inbox` → `POST /access-requests/<id>/approve`.
4. You: `send 10.10.20.102 hello` → **ROUTED_L3** via 10.10.10.1 → 10.10.20.1, and the partner receives it with TTL 63.
5. Trunk: request `TRUNK` on port 4 with `[10,20]`. Admin approves. Attach, then try `send x` (untagged → drop), `send -v 30 broadcast x` (drop), `send -v 10 broadcast hi` (flood).
6. Revoke: `DELETE /permissions/<id>`. The attached client is **KICKED** within 5 seconds.
7. `GET /logs` shows every decision stored in PostgreSQL.

## 6. Done-when checklist (manual §6)

- [ ] server.py and client.py pass all 4 tests (§1 above)
- [ ] whoami local from your PC, remote from partner's (§2)
- [ ] register, login, logout, change password through the API (§4)
- [ ] form records saved and returned, sensitive field encrypted in DB and decrypted by API (§4: phone, plus port keys)
- [ ] admin-only route: 403 for a user, 401 when logged out (§4)
- [ ] health `database: true`; 5432 refused from outside (§3)
- [ ] no secrets in code or repo (`.env` is in `.gitignore`); **both partners have commits**

---

## 7. Answers to the Phase 1 questions (draft: rewrite in your own words)

**Q1. What is a socket? Which 4 values identify one TCP connection?**
A socket is one endpoint of a network connection: an IP address plus a port, which the OS gives to a program as a handle for sending and receiving. A TCP connection is identified by the 4-tuple (client IP, client port, server IP, server port). `server.py` prints this tuple for every connection.

**Q2. Listening socket vs connected socket?**
The listening socket is created with `socket()`, `bind()` and `listen()` on `host:9000`. It never carries data; it only accepts new connections. Each `accept()` returns a **new connected socket** for one specific client (one specific 4-tuple), and all `recv()`/`send()` happens on that one. One listening socket can produce many connected sockets. That is how `server.py` serves several hosts at once, one thread per connected socket.

**Q3. Tests 1 and 3 run on the same PC. Why 127.0.0.1 in one and the LAN IP in the other?**
The source IP the OS picks depends on the destination. In test 1 the client connects to 127.0.0.1, so the packet goes out the loopback interface with source 127.0.0.1. In test 3 the client connects to the LAN IP, so the OS uses the LAN interface's address as the source. The packet still never leaves the PC; the kernel routes it back locally. The server sees its own LAN IP, so it is still LOCAL.

**Q4. Why was test 2 refused? 127.0.0.1 vs 0.0.0.0?**
Binding to 127.0.0.1 means the server listens only on the loopback interface. A SYN arriving on the Wi-Fi interface for LAN-IP:9000 finds no listening socket, so the OS replies with RST, which the client reports as "connection refused". Binding to 0.0.0.0 means "listen on every interface", so connections to any of the PC's addresses (loopback and LAN) are accepted.

**Q5. Why should the database accept connections only from 127.0.0.1?**
Only the backend, on the same machine, needs the database. Listening on loopback removes the whole network attack surface: nobody on the Wi-Fi can even try passwords or exploit PostgreSQL bugs, because port 5432 is refused at the TCP level. Clients must go through the API, which enforces authentication, RBAC and validation. VSwitchGate follows the same rule for the switch: `server.py` asks the API rather than opening its own database connection.
