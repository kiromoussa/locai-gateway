"""locai-gateway CLI — serve the proxy, verify the audit chain, manage virtual keys."""
from __future__ import annotations

import argparse
import json
import sys

from locai_gateway.audit import AuditChain
from locai_gateway.config import load_settings


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    from locai_gateway.app import create_app

    settings = load_settings(args.config)
    app = create_app(settings)
    uvicorn.run(app, host=settings.host, port=settings.port)


def cmd_verify(args: argparse.Namespace) -> None:
    settings = load_settings(args.config)
    chain = AuditChain(settings.db_path)
    result = chain.verify()
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["chain_intact"] else 1)


def cmd_stats(args: argparse.Namespace) -> None:
    settings = load_settings(args.config)
    chain = AuditChain(settings.db_path)
    print(json.dumps(chain.stats(), indent=2))


def cmd_events(args: argparse.Namespace) -> None:
    settings = load_settings(args.config)
    chain = AuditChain(settings.db_path)
    print(json.dumps(chain.recent(args.limit), indent=2, default=str))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="locai-gateway")
    parser.add_argument("--config", help="Path to config.yaml (virtual keys, optional).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Run the gateway server.")
    p_serve.set_defaults(func=cmd_serve)

    p_verify = sub.add_parser("verify", help="Verify the audit hash chain.")
    p_verify.set_defaults(func=cmd_verify)

    p_stats = sub.add_parser("stats", help="Show aggregate token/session stats.")
    p_stats.set_defaults(func=cmd_stats)

    p_events = sub.add_parser("events", help="Show recent audit events.")
    p_events.add_argument("--limit", type=int, default=50)
    p_events.set_defaults(func=cmd_events)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
