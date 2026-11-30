#!/usr/bin/env bash
# Prepara un Ubuntu 24.04 recien creado para ORBIT LEGAL: actualizaciones de seguridad automaticas, Docker oficial,
# firewall local (ademas del de la nube) y SSH solo con llave. Idempotente: se puede volver a correr.
# Uso (como un usuario con sudo): sudo bash infra/prod/server-setup.sh <usuario_que_despliega>
set -euo pipefail

deploy_user="${1:?Indica el usuario que despliega (por ejemplo deploy)}"
export DEBIAN_FRONTEND=noninteractive

apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl gnupg ufw unattended-upgrades fail2ban gpg git

# Parches de seguridad sin intervencion; el reinicio queda para una ventana elegida por el operador.
dpkg-reconfigure -f noninteractive unattended-upgrades

if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
usermod -aG docker "$deploy_user"

# Las imagenes Ubuntu de Oracle Cloud traen reglas iptables que rechazan todo salvo SSH; ufw las reemplaza.
if [ -f /etc/iptables/rules.v4 ]; then
  systemctl disable --now netfilter-persistent 2>/dev/null || true
  rm -f /etc/iptables/rules.v4 /etc/iptables/rules.v6
  iptables -D INPUT -j REJECT --reject-with icmp-host-prohibited 2>/dev/null || true
  iptables -D FORWARD -j REJECT --reject-with icmp-host-prohibited 2>/dev/null || true
fi

# Docker publica puertos saltandose ufw; el Compose de produccion solo publica 80 y 443 (Caddy).
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

cat > /etc/ssh/sshd_config.d/90-orbit.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
systemctl reload ssh

install -d -o "$deploy_user" -g "$deploy_user" /opt/orbit
install -d -m 700 /etc/orbit /var/backups/orbit
echo "Servidor listo. Vuelve a entrar por SSH para que $deploy_user quede en el grupo docker."
