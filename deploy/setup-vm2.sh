#!/bin/bash
# VM2: PostgreSQL + FastAPI backend + systemd services.
# Run from the project folder on VM2:  sudo bash deploy/setup-vm2.sh
set -e
cd "$(dirname "$0")/.."
IP=192.168.30.20
APP=/opt/vswitchgate

echo "== 1. Install packages"
apt-get update -q
apt-get install -y -q postgresql python3-venv curl openssl

echo "== 2. Copy the project to $APP"
id vsgapp >/dev/null 2>&1 || useradd --system --home $APP --shell /usr/sbin/nologin vsgapp
mkdir -p $APP
cp -r backend sockets .env.example $APP/

echo "== 3. PostgreSQL: only on localhost, app user only from 127.0.0.1"
PGCONF=$(ls -d /etc/postgresql/*/main | tail -1)
echo "listen_addresses = 'localhost'" > $PGCONF/conf.d/lab.conf
if ! grep -q "VSwitchGate" $PGCONF/pg_hba.conf; then
  # pg_hba.conf is read from top to bottom and the first match wins, so our rules go first
  { echo "# VSwitchGate: the app user may only connect from 127.0.0.1"
    echo "host   vswitchgate  vswitch  127.0.0.1/32  scram-sha-256"
    echo "host   all          vswitch  all           reject"
    echo "local  all          vswitch                reject"
    cat $PGCONF/pg_hba.conf; } > /tmp/pg_hba.new
  cat /tmp/pg_hba.new > $PGCONF/pg_hba.conf
  rm /tmp/pg_hba.new
fi
systemctl enable postgresql
systemctl restart postgresql

echo "== 4. Python packages"
[ -d $APP/backend/.venv ] || python3 -m venv $APP/backend/.venv
$APP/backend/.venv/bin/pip install -q -r $APP/backend/requirements.txt

if [ ! -f $APP/.env ]; then
  echo "== 5. Database user and .env with new random secrets"
  while [ ${#ADMIN_PASS} -lt 8 ]; do
    read -rp "Choose the admin password for the website (8 or more letters and numbers): " ADMIN_PASS
  done
  DB_PASS=$(openssl rand -hex 16)
  cd /tmp
  if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='vswitch'" | grep -q 1; then
    sudo -u postgres psql -qc "CREATE ROLE vswitch LOGIN"
  fi
  sudo -u postgres psql -qc "ALTER ROLE vswitch PASSWORD '$DB_PASS'"
  if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='vswitchgate'" | grep -q 1; then
    sudo -u postgres psql -qc "CREATE DATABASE vswitchgate OWNER vswitch"
  fi
  PY=$APP/backend/.venv/bin/python
  cat > $APP/.env <<ENV
DATABASE_URL=postgresql+psycopg2://vswitch:$DB_PASS@127.0.0.1:5432/vswitchgate
JWT_SECRET=$(openssl rand -hex 32)
JWT_EXPIRE_MINUTES=30
COOKIE_SECURE=false
FERNET_KEY=$($PY -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
SERVER_IP=$IP
TRUSTED_PROXY=192.168.30.10
SWITCH_SHARED_SECRET=$(openssl rand -hex 32)
CONTROL_PLANE_URL=http://$IP:8000
ADMIN_EMAIL=admin@vswitchgate.app
ADMIN_PASSWORD=$ADMIN_PASS
ADMIN_NAME=Network Admin
ENV
  cd - >/dev/null
fi
chown -R vsgapp:vsgapp $APP
chmod 600 $APP/.env      # only the app user can read the secrets

echo "== 6. Tables and starting data"
(cd $APP/backend && sudo -u vsgapp .venv/bin/python -m app.seed)

echo "== 7. Services that start by themselves after a reboot"
cp deploy/vswitchgate-api.service deploy/vswitchgate-switch.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable vswitchgate-api vswitchgate-switch
systemctl restart vswitchgate-api vswitchgate-switch
sleep 4

echo "== 8. Check"
ss -tulnp | grep -E ':(8000|9000|5432) ' || true
curl -s http://$IP:8000/api/v1/health; echo
