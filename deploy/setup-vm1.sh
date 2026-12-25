#!/bin/bash
# VM1: Nginx. Run from the project folder on VM1:  sudo bash deploy/setup-vm1.sh
set -e
cd "$(dirname "$0")"

apt-get update -q
apt-get install -y -q nginx

# the folder for the Vue build. It belongs to your own user, so scp can copy into it.
mkdir -p /var/www/app
chown "${SUDO_USER:-root}" /var/www/app

cp nginx-lab.conf /etc/nginx/sites-available/lab
ln -sf /etc/nginx/sites-available/lab /etc/nginx/sites-enabled/lab
rm -f /etc/nginx/sites-enabled/default

nginx -t                       # checks the config for mistakes
systemctl enable nginx
systemctl restart nginx
echo "Done. Now copy the frontend build from the laptop with scp."
