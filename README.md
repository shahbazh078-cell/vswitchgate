# VSwitchGate — Managed Virtual Switch & Gateway Access Control

CN Project 01 (Secure Full-Stack Web Application), ITU Lahore — **Phase 1: Backend, Database & Sockets**

A software network switch. Ports run in **ACCESS** (one untagged VLAN) or **TRUNK** (802.1Q-style tagged, several VLANs) mode, each VLAN has a **gateway** for inter-VLAN routing, and every port has an **owner**. Nobody can plug into, trunk through, or route via someone else's port until that port's owner (or the admin) approves an access request. Approval issues a **Fernet-encrypted port access key**. `client.py` on either laptop then plugs into the switch over TCP port 9000, and `server.py` forwards real frames between the two laptops (or drops them).

```
 Your laptop                                                         Partner's laptop
 ┌─────────────────────────────────────────────────────────┐
 │ client.py ──TCP 9000──┐                                 │        client.py
 │                       ▼                                 │   ┌──TCP 9000 (REMOTE)
 │              sockets/server.py  0.0.0.0:9000  ◄─────────┼───┘
 │              (data plane: switch + gateways)            │
 │                       │ HTTP + X-Switch-Secret          │        curl / browser
 │                       ▼                                 │   ┌──HTTP 8000
 │ curl / /docs ──► FastAPI  0.0.0.0:8000  ◄───────────────┼───┘
 │              (control plane: auth, RBAC, ports, ACL)    │
 │                       │ SQLAlchemy over TCP             │        :5432 ✗ refused
 │                       ▼                                 │
 │              PostgreSQL 16  127.0.0.1:5432 only         │
 └─────────────────────────────────────────────────────────┘
```

## Repository layout

```
backend/app/
  main.py            FastAPI app, middleware, routers under /api/v1
  config.py          .env loading (python-dotenv); nothing secret in code
  database.py        engine, session, atomic() transaction helper, DB health check
  models.py          users, vlans, switch_ports, port_allowed_vlans, access_requests,
                     port_permissions (the ACL), packet_logs
  schemas.py         Pydantic input validation (errors -> 400)
  security.py        bcrypt, HS256 JWT, Fernet, port keys
  deps.py            JWT cookie middleware, 401/403 role checks
  responses.py       one JSON envelope + 422->400 / 404 / 500 handlers
  routers/           system, auth, vlans, ports, access_requests, permissions, logs, admin, switch
  seed.py            first admin + starter VLANs/ports
sockets/
  server.py          LOCAL/REMOTE tests + live virtual switch (standard library only)
  client.py          one-shot test client + interactive switch host
  common.py          line framing, .env reader, own-IP detection
scripts/setup_postgres.sql
docs/PHASE1_EVIDENCE.md   every evidence item from the manual, with exact commands
```

## Setup (do this on the laptop that runs the server)

**1. Python 3.12 and PostgreSQL 16**

* Windows: install Python 3.12 (tick "Add to PATH") and PostgreSQL 16 from the EnterpriseDB installer.
* Ubuntu: `sudo apt install python3.12-venv postgresql-16`

**2. Make PostgreSQL listen on loopback only.** This matters: the Windows installer listens on `*` by default.

Open `postgresql.conf` (Windows: `C:\Program Files\PostgreSQL\16\data\postgresql.conf`, Ubuntu: `/etc/postgresql/16/main/postgresql.conf`) and set:

```
listen_addresses = 'localhost'
port = 5432
```

Restart PostgreSQL. On Windows, open Services and restart "postgresql-x64-16". On Ubuntu, run `sudo systemctl restart postgresql`.

**3. Create the database user**: edit the password in `scripts/setup_postgres.sql`, then:

```bash
psql -U postgres -f scripts/setup_postgres.sql          # Windows
sudo -u postgres psql -f scripts/setup_postgres.sql     # Ubuntu
```

**4. Create `.env`**: copy `.env.example` to `.env` and fill in every `CHANGE_ME`. The generator commands are at the top of the file. Set `SERVER_IP` to this laptop's LAN IP (`ipconfig` / `ip -4 addr`).

**5. Install and seed**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows   (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
python -m app.seed                # tables + admin from .env + VLANs 10/20/30/99 + ports 1-8
```

**6. Run.** Use two terminals:

```bash
# terminal 1 (backend/)
uvicorn app.main:app --host 0.0.0.0 --port 8000

# terminal 2 (sockets/)
python server.py --host 0.0.0.0
```

Open http://127.0.0.1:8000/docs for the interactive API.

**7. Firewall** (only needed if your partner can't connect). Run in an Administrator terminal:

```
netsh advfirewall firewall add rule name="VSwitchGate 9000" dir=in action=allow protocol=TCP localport=9000
netsh advfirewall firewall add rule name="VSwitchGate 8000" dir=in action=allow protocol=TCP localport=8000
```

Never open 5432.

The partner laptop needs **only** Python and the `sockets/` folder. `client.py` uses the standard library only.

## API (`/api/v1`)

Every response is `{"success": bool, "data": ..., "error": {"code","message","details"} | null}`.

| Method & path | Who | What |
|---|---|---|
| `GET /health` | public | hostname, IP (from `.env`), `database: true/false` |
| `GET /whoami` | public | client IP, server IP, `local`/`remote` |
| `POST /auth/register` | public | 201; phone encrypted with Fernet; role is always `user` |
| `POST /auth/login` | public | sets `token` cookie: HttpOnly, SameSite=Strict, Secure from `.env`, 30 min |
| `POST /auth/logout` | public | clears the cookie |
| `GET /auth/me` · `PATCH /auth/me` | user | current user (phone decrypted) / update name, phone |
| `PUT /auth/password` | user | change password; all older tokens stop working |
| `GET /vlans` · `GET /vlans/{id}` | user | VLANs, subnets, gateways |
| `POST/PATCH/DELETE /vlans…` | **admin** | manage VLANs |
| `GET /ports` · `GET /ports/{id}` | user | all ports + your grants on each |
| `POST /ports` · `DELETE /ports/{id}` | **admin** | create/delete a port, assign an owner |
| `PATCH /ports/{id}` | owner/admin | mode, VLANs, gateway on/off, shutdown (owner change: admin) |
| `GET /ports/{id}/acl` | owner/admin | who may use this port |
| `POST /access-requests` | user | ask for `ACCESS`, `TRUNK` (with VLANs) or `GATEWAY` on a port |
| `GET /access-requests?box=mine\|inbox\|all` | user/admin | your requests / requests for your ports / all |
| `POST /access-requests/{id}/approve` · `/reject` | owner/admin | atomic: lock request → ACL row → encrypted key → APPROVED |
| `DELETE /access-requests/{id}` | requester | cancel a pending request |
| `GET /permissions` | user | your active grants (no keys) |
| `GET /permissions/{id}/key` | **holder only** | decrypts your port key (owner and admin get 403) |
| `POST /permissions/{id}/rotate-key` · `DELETE /permissions/{id}` | holder/owner/admin | rotate / revoke (kicks live sessions within 5 s) |
| `GET /logs` | user/admin | packet decisions (admin: all; user: own hosts and ports) |
| `GET /admin/users` · `PATCH /admin/users/{id}/role` · `GET /admin/stats` | **admin** | admin-only routes |
| `/switch/*` | server.py only | `X-Switch-Secret` header; topology, authorize key, route check, logs |

Status codes: 200, 201, 400 (validation, including what FastAPI would call 422, and conflicts), 401 (not logged in), 403 (wrong role or not your port), 404, 500.

## The switch (`client.py --attach`)

```
python client.py <SERVER_LAN_IP> --attach vsg_xxxxxxxxxxxx
> hosts                                   # MAC table: ports, VLANs, MACs, IPs
> send 10.10.10.105 hello                 # same VLAN -> L2
> send 10.10.20.102 hello                 # other VLAN -> L3 via gateway, needs GATEWAY grant
> send 02:56:47:00:00:02 hello            # by MAC: L2 only, never crosses VLANs
> send -v 20 broadcast hi                 # trunk ports must tag every frame
> ping                                    # echo from your own gateway
> ttl 1                                   # then send cross-VLAN -> ERR_TTL_EXPIRED
```

Addressing: host MAC = `02:56:47:00:00:<port>`, host IP = `.100 + port` in each VLAN it carries (port 1 on VLAN 10 is `10.10.10.101`), gateway = `.1`.

| What happens | Result |
|---|---|
| Unknown or revoked key | `ERR_PORT_ACCESS_DENIED` (attach refused, logged) |
| Port already has a host | `ERR_PORT_IN_USE` (port security, max 1) |
| Tagged frame with another VLAN on an access port | `ERR_VLAN_NOT_ALLOWED` |
| Untagged frame on a trunk | `ERR_UNTAGGED_ON_TRUNK` |
| Tag not in the trunk's allowed list | `ERR_VLAN_NOT_ALLOWED_ON_TRUNK` |
| MAC on another VLAN | `ERR_DIFFERENT_VLAN` |
| IP on another VLAN, no grant | `ERR_NO_GATEWAY_PERMISSION` |
| VLAN with routing disabled (Guest, VLAN 30) | `ERR_ROUTING_DISABLED` |
| TTL 1 at the gateway | `ERR_TTL_EXPIRED` |
| Payload > 1500 bytes | `ERR_MTU_EXCEEDED` |
| API down | `ERR_CONTROL_PLANE_UNREACHABLE` (fails closed) |

`server.py` never reads the database itself. Every decision comes from the API, so the database stays on 127.0.0.1 only.

## Known limits (planned for later phases)

* Port keys travel over plain TCP on 9000. Wrapping 9000 in TLS (Python `ssl` module) fits Phase 3.
* Behind Nginx (Phase 2), `/whoami` must read `X-Forwarded-For`, because `request.client.host` will be Nginx itself.
* Tables are made by `create_all` (no migrations). If you change a model, drop and re-seed the dev database.
