#!/usr/bin/env bash
# AV LAB: установка и обновление одной командой (Ubuntu 24.04).
# Повторный запуск безопасен: данные, картинки и пароли сохраняются.
set -Eeuo pipefail
trap 'echo; echo "Установка прервалась на строке $LINENO. Пришлите текст выше разработчику."' ERR
DOMAIN="${DOMAIN:-avlab-digital.ru}"; DIR=/var/www/avlab; DATA=$DIR/data; PORT=8090
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
[ "$(id -u)" = 0 ] || { echo "Запустите от root"; exit 1; }
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ "$SRC" = "$DIR" ] || { echo "Архив нужно распаковать в $DIR"; exit 1; }
say(){ printf '\n\033[1;32m%s\033[0m\n' "$*"; }

say "1/5. Ставим программы"
APT="apt-get -y -qq -o DPkg::Lock::Timeout=600 -o Dpkg::Options::=--force-confold"
PKGS="nginx certbot python3 python3-flask python3-pil gunicorn curl ca-certificates tzdata"
$APT update
if systemctl is-active --quiet apache2 2>/dev/null; then systemctl disable --now apache2; echo "Apache отключён: он занимал порт сайта"; fi
$APT install $PKGS || { $APT install software-properties-common; add-apt-repository -y universe; $APT update; $APT install $PKGS; }

say "2/5. Готовим сайт и базу"
mkdir -p "$DATA" /var/www/letsencrypt/.well-known/acme-challenge
if [ -f "$DATA/avlab.db" ]; then
  systemctl stop avlab 2>/dev/null || true
  mkdir -p "$DATA/backups"; cp "$DATA/avlab.db" "$DATA/backups/avlab-before-update-$(date +%Y%m%d-%H%M%S).db"
fi
chown -R root:root "$DIR/app" "$DIR/assets"; chmod -R u=rwX,go=rX "$DIR/app" "$DIR/assets"
chown -R www-data:www-data "$DATA"; chmod 755 "$DIR"; chmod 750 "$DATA"
NEW=$(cd "$DIR/app" && runuser -u www-data -- env PYTHONDONTWRITEBYTECODE=1 AVLAB_DATA="$DATA" python3 manage.py init)
if [[ "$NEW" == NEW* ]]; then
  read -r _ LOGIN PASS <<<"$NEW"
  ( umask 077; printf 'Вход:   https://%s/admin\nЛогин:  %s\nПароль: %s\n' "$DOMAIN" "$LOGIN" "$PASS" > /root/avlab-access.txt )
fi

if [ -n "${COA_KEY:-}" ]; then printf '%s\n' "$COA_KEY" | runuser -u www-data -- env PYTHONDONTWRITEBYTECODE=1 AVLAB_DATA="$DIR/data" sh -c "cd $DIR/app && python3 manage.py aikey" || echo "Ключ не сохранился, добавьте его в админке"; fi
say "3/5. Запускаем службу"
cat > /etc/systemd/system/avlab.service <<UNIT
[Unit]
Description=AV LAB: сайт и CRM
After=network.target
[Service]
User=www-data
Group=www-data
WorkingDirectory=$DIR/app
Environment=AVLAB_DATA=$DATA AVLAB_ORIGIN=https://$DOMAIN PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ExecStart=/usr/bin/gunicorn --workers 1 --worker-class gthread --threads 100 --bind 127.0.0.1:$PORT --timeout 120 --graceful-timeout 5 --chdir $DIR/app server:app
Restart=always
RestartSec=2
UMask=0027
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$DATA
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload; systemctl enable -q avlab; systemctl restart avlab
OK=0; for _ in $(seq 1 40); do curl -fsS -o /dev/null "http://127.0.0.1:$PORT/health" 2>/dev/null && { OK=1; break; }; sleep 0.5; done
[ $OK = 1 ] || { echo "Служба не запустилась. Журнал:"; journalctl -u avlab -n 40 --no-pager; exit 1; }

say "4/5. Настраиваем nginx и HTTPS"
cat > /usr/local/sbin/avlab-web <<'WEB'
#!/usr/bin/env bash
# Пишет конфиг nginx; получает сертификат, как только домен начнёт указывать на этот сервер.
set -uo pipefail
DOMAIN="@DOMAIN@"; DIR=/var/www/avlab; LE=/etc/letsencrypt/live/$DOMAIN
V6=""; [ -s /proc/net/if_inet6 ] && V6=1
common(){ cat <<N
    client_max_body_size 256m;
    gzip on; gzip_vary on; gzip_proxied any; gzip_comp_level 5; gzip_min_length 800;
    gzip_types text/css application/javascript text/javascript application/json image/svg+xml application/xml text/plain;
    add_header X-Content-Type-Options nosniff always;
    add_header X-Frame-Options SAMEORIGIN always;
    add_header Referrer-Policy strict-origin-when-cross-origin always;
$1
    location ^~ /.well-known/acme-challenge/ { root /var/www/letsencrypt; default_type text/plain; }
    location /assets/ { alias $DIR/assets/; expires 30d; access_log off; }
    location /uploads/ {
        alias $DIR/data/uploads/; expires 30d; access_log off;
        add_header X-Content-Type-Options nosniff always;
        add_header Content-Security-Policy "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; media-src 'self'; sandbox" always;
    }
    location = /api/stream {
        proxy_pass http://127.0.0.1:8090; proxy_http_version 1.1; proxy_set_header Connection "";
        proxy_buffering off; proxy_cache off; gzip off; proxy_read_timeout 1h;
        proxy_set_header Host \$host; proxy_set_header X-Real-IP \$remote_addr; proxy_set_header X-Forwarded-Proto \$scheme;
    }
    location / {
        proxy_pass http://127.0.0.1:8090; proxy_http_version 1.1; proxy_set_header Connection ""; proxy_read_timeout 120s;
        proxy_set_header Host \$host; proxy_set_header X-Real-IP \$remote_addr; proxy_set_header X-Forwarded-Proto \$scheme;
    }
N
}
listen(){ echo "    listen $1; ${V6:+listen [::]:$1;}"; }
write(){
  local new; new=$(mktemp)
  if [ -f "$LE/fullchain.pem" ]; then
    local names="$DOMAIN" ; openssl x509 -in "$LE/fullchain.pem" -noout -text | grep -q "DNS:www.$DOMAIN" && names="$DOMAIN www.$DOMAIN"
    { echo "server {"; listen "80 default_server"; echo "    server_name $DOMAIN www.$DOMAIN;
    location ^~ /.well-known/acme-challenge/ { root /var/www/letsencrypt; default_type text/plain; }
    location / { return 301 https://$DOMAIN\$request_uri; }
}
server {"; listen "443 ssl http2"; echo "    server_name $names;
    ssl_certificate $LE/fullchain.pem; ssl_certificate_key $LE/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3; ssl_session_cache shared:AV:10m; ssl_session_timeout 1d;
    if (\$host != $DOMAIN) { return 301 https://$DOMAIN\$request_uri; }"; common '    add_header Strict-Transport-Security "max-age=15552000" always;'; echo "}"; } > "$new"
  else { echo "server {"; listen "80 default_server"; echo "    server_name $DOMAIN www.$DOMAIN _;"; common ""; echo "}"; } > "$new"; fi
  local f=/etc/nginx/sites-available/avlab old=""; [ -f $f ] && { old=$(mktemp); cp $f "$old"; }
  install -m 644 "$new" $f; ln -sf $f /etc/nginx/sites-enabled/avlab; rm -f /etc/nginx/sites-enabled/default "$new"
  if nginx -t 2>/tmp/avlab-nginx.log; then systemctl enable -q nginx; systemctl reload-or-restart nginx; else cat /tmp/avlab-nginx.log; [ -n "$old" ] && cp "$old" $f; return 1; fi
}
ips(){ { hostname -I | tr ' ' '\n'; curl -4 -fsS -m 6 https://api.ipify.org 2>/dev/null; echo; curl -4 -fsS -m 6 https://ifconfig.me/ip 2>/dev/null; echo; } | grep -E '^[0-9.]+$' | sort -u; }
here(){ local a; a=$(getent ahostsv4 "$1" | awk '{print $1}' | sort -u); [ -n "$a" ] && grep -qxF -f <(ips) <<<"$a"; }
write || exit 1
if [ ! -f "$LE/fullchain.pem" ]; then
  here "$DOMAIN" || { echo "DNS"; exit 2; }
  args=(-d "$DOMAIN"); here "www.$DOMAIN" && args+=(-d "www.$DOMAIN")
  certbot certonly --webroot -w /var/www/letsencrypt --cert-name "$DOMAIN" "${args[@]}" -n --agree-tos --register-unsafely-without-email --deploy-hook "systemctl reload nginx" || { echo "CERT"; exit 3; }
  write || exit 1
fi
systemctl disable -q --now avlab-web.timer 2>/dev/null || true
WEB
sed -i "s/@DOMAIN@/$DOMAIN/" /usr/local/sbin/avlab-web; chmod 755 /usr/local/sbin/avlab-web
printf '[Unit]\nDescription=AV LAB: сертификат HTTPS\nAfter=network-online.target\n[Service]\nType=oneshot\nExecStart=/usr/local/sbin/avlab-web\n' > /etc/systemd/system/avlab-web.service
printf '[Unit]\nDescription=AV LAB: ждём домен и выпускаем сертификат\n[Timer]\nOnBootSec=5min\nOnUnitActiveSec=20min\n[Install]\nWantedBy=timers.target\n' > /etc/systemd/system/avlab-web.timer
cat > /usr/local/bin/avlab <<CLI
#!/usr/bin/env bash
case "\${1:-}" in
  password) cd $DIR/app && runuser -u www-data -- env PYTHONDONTWRITEBYTECODE=1 AVLAB_DATA=$DATA python3 manage.py password | awk '{print "Логин: "\$2"\nНовый пароль: "\$3}';;
  restart) systemctl restart avlab && echo "Готово";;
  logs) journalctl -u avlab -n 80 --no-pager;;
  ssl) /usr/local/sbin/avlab-web;;
  *) systemctl --no-pager status avlab | head -5; echo "Команды: avlab password | restart | logs | ssl";;
esac
CLI
chmod 755 /usr/local/bin/avlab
if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "^Status: active"; then ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; fi
systemctl daemon-reload
RC=0; /usr/local/sbin/avlab-web || RC=$?
[ $RC = 1 ] && { echo "nginx не принял настройки"; exit 1; }
[ $RC = 0 ] || systemctl enable -q --now avlab-web.timer

say "5/5. Готово"
IP=$(hostname -I | awk '{print $1}')
if [ $RC = 0 ]; then echo "Сайт:    https://$DOMAIN"; else
  echo "Сайт работает: http://$IP"
  [ $RC = 2 ] && echo "Домен $DOMAIN пока не указывает на этот сервер. У регистратора создайте A-записи @ и www со значением $IP."
  [ $RC = 3 ] && echo "Сертификат HTTPS пока не выпустился."
  echo "Дальше само: каждые 20 минут сервер проверяет домен и включит HTTPS."
fi
echo; [ -f /root/avlab-access.txt ] && cat /root/avlab-access.txt
echo; echo "Эти данные сохранены в /root/avlab-access.txt. Забыли пароль: команда  avlab password"
