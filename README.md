# VSwitchGate

Group 4 – Computer Networks Project 01, Phase 2 (Frontend, Integration & VM Deployment)

- Shahbaz Hussain (BSCS25130)
- Abdul Moiz (BSCS25134)

VSwitchGate is a network switch made in software. Hosts connect to it over TCP on port 9000 instead of cables. Each port is ACCESS (one VLAN) or TRUNK (many VLANs) and has an owner. To use someone else's port or route through its gateway, you send an access request, and the owner or admin has to approve it first.

## What is in this folder

```
backend/    FastAPI backend (port 8000) + PostgreSQL models
frontend/   Vue 3 + Vite website
deploy/     scripts and config files for the two VMs
sockets/    server.py and client.py (port 9000)
scripts/    SQL to create the database user
.env.example   copy this to .env and fill in your own values
```

## How to run (Windows)

1. Install Python 3.12 and PostgreSQL 16.
2. In `postgresql.conf` set `listen_addresses = 'localhost'` and restart PostgreSQL.
3. Create the database user and database (change the password first):
   ```
   psql -U postgres -h 127.0.0.1 -f scripts/setup_postgres.sql
   ```
4. Copy `.env.example` to `.env` and fill in the values.
5. Install and seed:
   ```
   cd backend
   py -3.12 -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   .venv\Scripts\python.exe -m app.seed
   ```
6. Start the backend:
   ```
   .venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
7. Start the socket server in another window:
   ```
   cd sockets
   py -3.12 server.py --host 0.0.0.0
   ```

API docs: http://127.0.0.1:8000/docs

8. Start the website in a third window, then open http://localhost:5173
   ```
   cd frontend
   npm install
   npm run dev
   ```

## Phase 2: two VMs

The browser only talks to VM1. Nginx on VM1 gives it the website and sends every `/api/` request to VM2.

| Machine | IP | What runs there |
| --- | --- | --- |
| Laptop | 192.168.30.1 | browser |
| VM1 `bscs25130-web` | 192.168.30.10 | Nginx (port 80) + Vue build in `/var/www/app` |
| VM2 `bscs25130-api` | 192.168.30.20 | FastAPI with gunicorn (port 8000), PostgreSQL (127.0.0.1:5432), switch server (port 9000) |

**Quick way (Vagrant).** `Vagrantfile` creates both VMs in VirtualBox with the right hostnames, NAT + host-only adapters and static IPs, and runs the setup scripts below:

```
vagrant up
cd frontend
npm run build
scp -r dist/* vagrant@192.168.30.10:/var/www/app/
```

Open a VM with `vagrant ssh web` or `vagrant ssh api`.

**By hand.** On both VMs, get the project first: `git clone https://github.com/shahbazh078-cell/vswitchgate.git && cd vswitchgate`

| Step | Where | Command |
| --- | --- | --- |
| 1 | VM1 | `sudo bash deploy/network.sh web`, then `sudo reboot` |
| 2 | VM2 | `sudo bash deploy/network.sh api`, then `sudo reboot` |
| 3 | VM2 | `sudo bash deploy/setup-vm2.sh` |
| 4 | VM1 | `sudo bash deploy/setup-vm1.sh` |
| 5 | laptop, in `frontend/` | `npm run build`, then `scp -r dist/* <user>@192.168.30.10:/var/www/app/` |

Then open http://192.168.30.10

Backend log: `sudo journalctl -u vswitchgate-api -f`. It shows the IP of Nginx as `client` and the laptop's IP as `X-Real-IP`.

## Website pages

| Page | What it does |
| --- | --- |
| Ports | live picture of the switch, shows who is connected. Owners can turn the gateway on/off or shut the port down |
| Request access | the form (port, type of access, VLANs, reason) |
| Requests | list of the requests you sent |
| Approvals | the port owner or admin approves or rejects |
| My keys | shows your port key and the command to connect |
| Traffic | what the switch sent, routed or blocked |
| Profile | change your name and phone |
| Users | admin only |

## Socket tests

| Test | Server | Client connects to | Expected |
| --- | --- | --- | --- |
| 1 | `server.py --host 127.0.0.1` | 127.0.0.1 (same PC) | LOCAL |
| 2 | `server.py --host 127.0.0.1` | LAN IP (other device) | refused |
| 3 | `server.py --host 0.0.0.0` | LAN IP (same PC) | LOCAL |
| 4 | `server.py --host 0.0.0.0` | LAN IP (other device) | REMOTE |

Client: `py -3.12 client.py <server ip>`

## Main API routes (`/api/v1`)

| Route | Who |
| --- | --- |
| `GET /health`, `GET /whoami` | anyone (`whoami` also shows `X-Real-IP` from Nginx) |
| `POST /auth/register`, `POST /auth/login`, `POST /auth/logout` | anyone |
| `GET /auth/me`, `PUT /auth/password` | logged in |
| `GET /ports`, `GET /vlans` | logged in |
| `POST /access-requests`, `POST /access-requests/{id}/approve` | logged in (approve: port owner or admin) |
| `GET /permissions/{id}/key` | only the key owner |
| `GET /admin/users` | admin only |

## Security

- Passwords are hashed with bcrypt.
- Login gives a JWT (HS256, 30 minutes) in an HttpOnly, SameSite=Strict cookie.
- Phone numbers and port keys are encrypted with Fernet in the database.
- All secrets are in `.env`, which is not uploaded to GitHub.
- PostgreSQL only listens on 127.0.0.1.
- The backend only believes `X-Real-IP` when the request comes from our Nginx (`TRUSTED_PROXY`), because anyone can fake that header.
