import argparse
from waitress import serve
from common.core import CONFIG

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("service", choices=["workbench", "game"])
    args = p.parse_args()
    if args.service == "workbench":
        from workbench.app import app
    else:
        from game.backend.app import app
    serve(
        app,
        host=CONFIG[args.service + "_bind"],
        port=CONFIG[args.service + "_port"],
        threads=8,
        channel_timeout=45,
        max_request_body_size=7 * 1024 * 1024,
        expose_tracebacks=False,
    )
