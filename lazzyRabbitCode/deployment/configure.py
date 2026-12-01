"""Install configuration and optionally update the protected DeepSeek key."""

import getpass
import json
import os
import sys
from pathlib import Path

src, dst = map(Path, sys.argv[1:3])
setup_ai = os.environ.get("LAZY_SETUP_DEEPSEEK") == "1"
if dst.exists() and not setup_ai:
    print("沿用已有服务配置")
    sys.exit(0)
if dst.exists():
    source = dst
else:
    source = Path(
        os.environ.get("LAZY_CONFIG_SOURCE", str(src / ".private/config.json"))
    )
    if not source.exists():
        source = src / "config.example.json"
config = json.loads(source.read_text("utf-8-sig"))
if setup_ai:
    key = getpass.getpass("DeepSeek API 密钥（输入不可见）: ").strip()
    if not key:
        raise SystemExit("未输入 DeepSeek 密钥，配置未写入")
    config.setdefault("deepseek", {})["api_key"] = key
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
