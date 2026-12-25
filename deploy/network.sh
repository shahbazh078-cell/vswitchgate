#!/bin/bash
# Sets the hostname and the static lab IP. Run it on both VMs, then reboot.
#   VM1:  sudo bash network.sh web
#   VM2:  sudo bash network.sh api
set -e

case "$1" in
  web) NAME=bscs25130-web; IP=192.168.30.10 ;;
  api) NAME=bscs25130-api; IP=192.168.30.20 ;;
  *) echo "usage: sudo bash network.sh web|api"; exit 1 ;;
esac

# enp0s3 = NAT (internet), enp0s8 = host-only (lab network). Check with: ip link
LAB_CARD=${2:-enp0s8}
if [ ! -e /sys/class/net/$LAB_CARD ]; then
  echo "There is no network card called $LAB_CARD. Your cards are:"; ls /sys/class/net
  echo "Run again with the right name: sudo bash network.sh $1 <card>"
  exit 1
fi

# 1. hostname
echo "$NAME" > /etc/hostname
sed -i '/^127\.0\.1\.1/d' /etc/hosts
echo "127.0.1.1 $NAME" >> /etc/hosts

# 2. VM1 finds VM2 by name
if [ "$1" = web ] && ! grep -q api.lab.local /etc/hosts; then
  echo "192.168.30.20 api.lab.local" >> /etc/hosts
fi

# 3. static IP on the lab card. There is no gateway, so internet still goes through NAT.
cat > /etc/netplan/60-lab.yaml <<NETPLAN
network:
  version: 2
  ethernets:
    $LAB_CARD:
      dhcp4: false
      addresses: [$IP/24]
NETPLAN
chmod 600 /etc/netplan/60-lab.yaml
netplan generate

echo "Done. $NAME will have $IP after a reboot: sudo reboot"
