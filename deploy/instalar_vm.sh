#!/usr/bin/env bash
# Instala o ValeFruta numa VM Ubuntu (20.04 ou mais nova) com Gunicorn + Nginx.
#
# Uso, dentro da pasta do projeto clonado:
#   sudo bash deploy/instalar_vm.sh            # instala ou atualiza
#   sudo bash deploy/instalar_vm.sh 1.2.3.4    # informa o IP/domínio público
#
# Pode rodar de novo sempre que fizer git pull: ele atualiza dependências,
# migrations e estáticos e reinicia o serviço.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Rode com sudo: sudo bash deploy/instalar_vm.sh" >&2
    exit 1
fi

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_USER="${SUDO_USER:-$(stat -c %U "$APP_DIR")}"
STATIC_DIR="/var/www/valefruta/static"
ENDERECO="${1:-}"

echo "==> Projeto em $APP_DIR (usuário $APP_USER)"

echo "==> Pacotes do sistema"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip nginx curl >/dev/null

if [ -z "$ENDERECO" ]; then
    ENDERECO="$(curl -s --max-time 5 https://api.ipify.org || true)"
    [ -z "$ENDERECO" ] && ENDERECO="$(hostname -I | awk '{print $1}')"
fi
echo "==> Endereço público: $ENDERECO"

echo "==> Arquivo .env"
if [ ! -f "$APP_DIR/.env" ]; then
    CHAVE="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
    sed -e "s|^SECRET_KEY=.*|SECRET_KEY=$CHAVE|" \
        -e "s|^ALLOWED_HOSTS=.*|ALLOWED_HOSTS=$ENDERECO,localhost,127.0.0.1|" \
        -e "s|^CSRF_TRUSTED_ORIGINS=.*|CSRF_TRUSTED_ORIGINS=http://$ENDERECO,https://$ENDERECO|" \
        -e "s|^STATIC_ROOT=.*|STATIC_ROOT=$STATIC_DIR|" \
        "$APP_DIR/deploy/env.example" > "$APP_DIR/.env"
    chown "$APP_USER":"$APP_USER" "$APP_DIR/.env"
    chmod 600 "$APP_DIR/.env"
    echo "    criado (chave secreta nova, DEBUG=0)"
else
    echo "    já existe, mantido"
fi

echo "==> Ambiente virtual e dependências"
sudo -u "$APP_USER" python3 -m venv "$APP_DIR/.venv"
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install -q --upgrade pip
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

echo "==> Banco, estáticos e dados do dia"
mkdir -p "$STATIC_DIR"
chown -R "$APP_USER":www-data "$(dirname "$STATIC_DIR")"
cd "$APP_DIR"
PY="$APP_DIR/.venv/bin/python"
sudo -u "$APP_USER" "$PY" manage.py migrate --noinput
sudo -u "$APP_USER" "$PY" manage.py collectstatic --noinput -v 0
sudo -u "$APP_USER" "$PY" manage.py renovar_lotes || true
sudo -u "$APP_USER" "$PY" manage.py atualizar_cotacoes || true
sudo -u "$APP_USER" "$PY" manage.py check --deploy --fail-level ERROR

echo "==> Serviços do systemd"
for f in valefruta.service valefruta-tarefas.service valefruta-tarefas.timer; do
    sed -e "s|__APP_DIR__|$APP_DIR|g" -e "s|__APP_USER__|$APP_USER|g" \
        "$APP_DIR/deploy/$f" > "/etc/systemd/system/$f"
done
systemctl daemon-reload
systemctl enable --now valefruta.service valefruta-tarefas.timer >/dev/null
systemctl restart valefruta.service

echo "==> Nginx"
sed -e "s|__STATIC_ROOT__|$STATIC_DIR|g" "$APP_DIR/deploy/nginx-valefruta.conf" \
    > /etc/nginx/sites-available/valefruta
ln -sf /etc/nginx/sites-available/valefruta /etc/nginx/sites-enabled/valefruta
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx

if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
    ufw allow 'Nginx Full' >/dev/null && echo "==> Firewall (ufw): portas 80/443 liberadas"
fi

sleep 2
if curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/ | grep -qE "200|302"; then
    echo
    echo "Pronto! Acesse: http://$ENDERECO/"
else
    echo
    echo "O Nginx não recebeu resposta do Django. Veja o log com:"
    echo "  sudo journalctl -u valefruta -n 50"
fi
echo "Lembre de liberar a porta 80 no firewall/grupo de segurança do provedor de nuvem."
