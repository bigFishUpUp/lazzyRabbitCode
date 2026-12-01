#!/usr/bin/env bash
set -Eeuo pipefail
domain=lazy-rabbit.online
file=/etc/nginx/conf.d/lazy-rabbit.conf
cert="${LAZY_CERT_FILE:-/etc/letsencrypt/live/$domain/fullchain.pem}"
key="${LAZY_CERT_KEY:-/etc/letsencrypt/live/$domain/privkey.pem}"
[[ "$cert" =~ ^/[a-zA-Z0-9_./-]+$ && "$key" =~ ^/[a-zA-Z0-9_./-]+$ ]] || { echo '证书路径无效';exit 1; }
[[ ! -e "$file" ]] || grep -qx '# managed by lazy-rabbit' "$file" || { echo "已有自定义 $file，请使用 LAZY_EXTERNAL_PROXY=1";exit 1; }
if nginx -T 2>/dev/null | awk -v ours="$file:" ' /^# configuration file / {f=$4} f!=ours && /server_name/ && /lazy-rabbit[.]online/ {found=1} END{exit !found}';then
  echo '域名已有 Nginx 站点。请使用现有反代并设置 LAZY_EXTERNAL_PROXY=1，配置见 README。';exit 1
fi
mkdir -p /var/www/lazy-rabbit /etc/nginx/conf.d
draft="$(mktemp)";backup="$(mktemp)"
if [[ -f "$file" ]];then cp "$file" "$backup";fi
trap 'rm -f "$draft" "$backup"' EXIT
apply_site(){
  install -m 0644 "$draft" "$file"
  if ! nginx -t;then
    if [[ -s "$backup" ]];then cp "$backup" "$file";else rm -f "$file";fi
    echo 'Nginx 配置检查失败，已恢复此前配置';exit 1
  fi
  systemctl enable --now nginx
  systemctl reload nginx
}
cat >"$draft" <<'EOF'
# managed by lazy-rabbit
server {
 listen 80;
 server_name lazy-rabbit.online;
 location /.well-known/acme-challenge/ { root /var/www/lazy-rabbit; }
 location / { return 301 https://$host$request_uri; }
}
EOF
if [[ ! -s "$cert" || ! -s "$key" ]];then
  apply_site
  if ! command -v certbot >/dev/null;then
    if command -v apt-get >/dev/null;then apt-get install -y certbot;else
      pm="$(command -v dnf || command -v yum)";"$pm" install -y epel-release;"$pm" install -y certbot
    fi
  fi
  # Certbot obtains agreement and contact details interactively on first use.
  certbot certonly --webroot -w /var/www/lazy-rabbit -d "$domain" --keep-until-expiring
fi
[[ -s "$cert" && -s "$key" ]] || { echo '未取得域名证书，请检查 DNS、80/443 和证书路径';exit 1; }
cat >>"$draft" <<EOF
server {
 listen 443 ssl;
 server_name $domain;
 ssl_certificate $cert;
 ssl_certificate_key $key;
 root /var/www/lazy-rabbit;
 index index.html;
 client_max_body_size 7m;
 location /api/ { proxy_pass http://127.0.0.1:1818; proxy_set_header Host \$host; }
 location = /console { return 301 /console/; }
 location /console/ { proxy_pass http://127.0.0.1:1819/; proxy_set_header Host \$host; }
 location / { try_files \$uri \$uri/ =404; }
}
EOF
apply_site
if command -v getenforce >/dev/null && [[ "$(getenforce)" == Enforcing ]];then
  setsebool -P httpd_can_network_connect 1
  restorecon -R /var/www/lazy-rabbit
fi
if [[ "$cert" == /etc/letsencrypt/* ]];then
 mkdir -p /etc/letsencrypt/renewal-hooks/deploy
 printf '#!/usr/bin/env sh\nnginx -t && systemctl reload nginx\n' >/etc/letsencrypt/renewal-hooks/deploy/lazy-rabbit-reload
 chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/lazy-rabbit-reload
 if systemctl cat certbot.timer >/dev/null 2>&1;then systemctl enable --now certbot.timer;elif systemctl cat certbot-renew.timer >/dev/null 2>&1;then systemctl enable --now certbot-renew.timer;fi
fi
