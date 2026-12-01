#!/usr/bin/env bash
set -Eeuo pipefail
trap 'printf "部署失败：步骤 [%s]，行 %s，状态 %s。请检查上方错误。\n" "$step" "$LINENO" "$?" >&2' ERR
step=预检
role="${1:?缺少部署角色}"
case "$role" in game|workbench) ;; *) exit 2;; esac
(( EUID == 0 )) || { echo '请使用 sudo bash 执行部署脚本' >&2; exit 1; }
src="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
command -v systemctl >/dev/null && [[ -d /run/systemd/system ]] || { echo '需要已启动 systemd 的 Linux 服务器' >&2; exit 1; }
exec 9>/run/lazy-rabbit-deploy.lock
flock -w 60 9 || { echo '其他部署正在执行'; exit 1; }
if command -v apt-get >/dev/null; then
  install_pkgs(){ DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"; }
  apt-get update -qq
  install_pkgs python3 python3-venv curl iproute2 ca-certificates
elif command -v dnf >/dev/null || command -v yum >/dev/null; then
  mgr="$(command -v dnf || command -v yum)"
  install_pkgs(){ "$mgr" install -y "$@"; }
  install_pkgs python3 curl iproute ca-certificates
else echo '未识别的包管理器'; exit 1; fi
if [[ "${LAZY_EXTERNAL_PROXY:-0}" != 1 ]];then install_pkgs nginx;fi
pick_python(){
  for exe in python3.12 python3.11 python3.10 python3.9 python3; do
    if command -v "$exe" >/dev/null && "$exe" -c 'import sys;sys.exit(sys.version_info<(3,9))'; then command -v "$exe";return 0;fi
  done
  return 1
}
if ! py="$(pick_python)"; then install_pkgs python3.11;py="$(pick_python)" || { echo '需要 Python 3.9 或以上'; exit 1; };fi
step=写入配置
getent group lazyrabbit >/dev/null || groupadd --system lazyrabbit
id lazyrabbit >/dev/null 2>&1 || useradd --system -g lazyrabbit -M -s /sbin/nologin lazyrabbit
install -d -m 0750 -o root -g lazyrabbit /etc/lazy-rabbit
export LAZY_CONFIG=/etc/lazy-rabbit/config.json
"$py" "$src/deployment/configure.py" "$src" "$LAZY_CONFIG"
chown root:lazyrabbit "$LAZY_CONFIG"; chmod 0640 "$LAZY_CONFIG"
port="$("$py" -c 'import json,os,sys;print(json.load(open(os.environ["LAZY_CONFIG"]))[sys.argv[1]+"_port"])' "$role")"
[[ "$role" != game || "$port" == 1818 ]] || { echo '游戏服务必须使用 1818';exit 1; }
unit="lazy-rabbit-$role"
if ss -Hlnpt "sport = :$port" | grep -q .; then
  pid="$(systemctl show -p MainPID --value "$unit.service" 2>/dev/null || true)"
  [[ "$pid" =~ ^[1-9][0-9]*$ ]] && ss -Hlnpt "sport = :$port" | grep -Fq "pid=$pid," || { echo "端口 $port 已由其他进程占用，请释放该端口后重试"; exit 1; }
fi
step=安装工程和依赖
base="/opt/lazy-rabbit/$role"
release="$base/releases/$(date +%Y%m%d%H%M%S)-$$"
install -d -m 0755 "$release"
cp -R "$src/common" "$release/common"
cp "$src/serve.py" "$src/requirements.txt" "$release/"
if [[ "$role" == game ]]; then
  mkdir "$release/game"; cp "$src/game/__init__.py" "$release/game/";cp -R "$src/game/backend" "$release/game/backend"
else cp -R "$src/workbench" "$release/workbench"; fi
"$py" -m venv "$release/.venv"
"$release/.venv/bin/python" -m pip install --disable-pip-version-check -r "$release/requirements.txt"
step=初始化数据库
cd "$release"
if [[ "$role" == workbench ]]; then
  bootstrap=/etc/lazy-rabbit/initial-admin-password
  if [[ ! -f "$bootstrap" ]]; then (umask 077; "$py" -c 'import secrets;print(secrets.token_urlsafe(24))' >"$bootstrap");fi
  LAZY_BOOTSTRAP_PASSWORD="$(cat "$bootstrap")" "$release/.venv/bin/python" -m common.init --admin
else "$release/.venv/bin/python" -m common.init; fi
step=注册系统服务
prev="$(readlink "$base/current" || true)"
ln -s "$release" "$base/new-$$"; mv -Tf "$base/new-$$" "$base/current"
write_unit(){
  local name="$1" args="$2"
  cat >"/etc/systemd/system/$name.service" <<EOF
[Unit]
Description=Lazy Rabbit $name
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
User=lazyrabbit
Group=lazyrabbit
WorkingDirectory=$base/current
Environment=LAZY_CONFIG=/etc/lazy-rabbit/config.json
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=$base/current/.venv/bin/python $args
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
UMask=0027
[Install]
WantedBy=multi-user.target
EOF
}
write_unit "$unit" "serve.py $role"
if [[ "$role" == game ]]; then write_unit lazy-rabbit-points '-m game.backend.worker'; fi
systemctl daemon-reload;systemctl enable "$unit.service"
systemctl restart "$unit.service"
ok=0
for n in {1..15};do if curl -fsS --max-time 3 "http://127.0.0.1:$port/api/health" >/dev/null;then ok=1;break;fi;sleep 1;done
if [[ "$ok" != 1 ]];then
  journalctl -u "$unit" -n 15 --no-pager
  if [[ -n "$prev" && -d "$prev" ]];then ln -s "$prev" "$base/restore-$$";mv -Tf "$base/restore-$$" "$base/current";systemctl restart "$unit";fi
  echo '健康检查失败';exit 1
fi
if [[ "$role" == game ]]; then systemctl enable lazy-rabbit-points;systemctl restart lazy-rabbit-points;systemctl is-active --quiet lazy-rabbit-points;fi
if [[ "$role" == game ]]; then
  step=发布手机页面
  install -d /var/www/lazy-rabbit
  cp -R "$src/game/frontend/." /var/www/lazy-rabbit/
fi
step=公网入口
if [[ "${LAZY_EXTERNAL_PROXY:-0}" != 1 ]];then bash "$src/deployment/https.sh";fi
echo "$unit 已运行，监听 $port，已设置开机自启"
if [[ "$role" == workbench ]];then echo '工作台 /console/；首次管理员 admin，初始口令在 /etc/lazy-rabbit/initial-admin-password（仅 root 可读）';fi
