"""Install once, leaving existing shop credentials and settings intact on upgrade."""

import getpass
import json
import os
import sys
from pathlib import Path

src, dst = map(Path, sys.argv[1:3])
if dst.exists():
    print("沿用已有服务配置")
    sys.exit(0)
source = (
    Path(os.environ["LAZY_CONFIG_SOURCE"])
    if os.environ.get("LAZY_CONFIG_SOURCE")
    else src / ".private/config.json"
)
config = json.loads(
    (source if source.exists() else src / "config.example.json").read_text("utf-8-sig")
)
if not config["mysql"]["password"]:
    config["mysql"]["password"] = getpass.getpass("MySQL 密码: ")
if not config["mysql"]["password"]:
    raise SystemExit("未设置 MySQL 密码")
config.setdefault("admin_origin", config["public_origin"])
dst.parent.mkdir(parents=True, exist_ok=True)
temp = dst.with_suffix(".new")
with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
    json.dump(config, f, ensure_ascii=False, indent=2)
os.replace(temp, dst)
