import argparse
import sys
import webbrowser

import uvicorn


def _setup(data_dir=None, provider=None, api_key=None):
    from pathlib import Path
    from jobhunt.config import Config, DEFAULT_DATA_DIR

    target = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    config = Config(data_dir=target)

    print(f"JobHunt setup — data directory: {target}")
    print()

    current_provider = config.get("llm.provider") or "claude"

    if provider is None:
        provider = input(f"LLM provider [{current_provider}]: ").strip() or current_provider
    config.set("llm.provider", provider)

    if provider in ("claude", "openai"):
        current_key = config.get("llm.api_key") or ""
        if api_key is None:
            masked = f"{current_key[:4]}...{current_key[-4:]}" if len(current_key) > 8 else "(not set)"
            key = input(f"API key [{masked}]: ").strip()
        else:
            key = api_key
        if key:
            config.set("llm.api_key", key)

    if provider == "claude":
        current_url = config.get("llm.claude_url") or ""
        if provider is not None and api_key is not None:
            # non-interactive: skip URL prompt
            pass
        else:
            url = input(f"Claude API URL [{current_url or 'default'}]: ").strip()
            if url:
                config.set("llm.claude_url", url)

    config.save()
    print()
    print("Configuration saved!")
    print(f"Run 'jobhunt serve' to start the platform.")


def main():
    parser = argparse.ArgumentParser(prog="jobhunt")
    sub = parser.add_subparsers(dest="command")

    serve_p = sub.add_parser("serve", help="Start the web server")
    serve_p.add_argument("--port", type=int, default=8580)
    serve_p.add_argument("--no-open", action="store_true")
    serve_p.add_argument("--dev", action="store_true")

    setup_p = sub.add_parser("setup", help="First-time setup wizard")
    setup_p.add_argument("--data-dir", type=str, default=None)
    setup_p.add_argument("--provider", type=str, default=None, help="LLM provider (claude/openai)")
    setup_p.add_argument("--api-key", type=str, default=None, help="API key")

    args = parser.parse_args()

    if args.command == "serve":
        if not args.no_open:
            webbrowser.open(f"http://localhost:{args.port}")
        uvicorn.run(
            "jobhunt.app:create_app",
            factory=True,
            host="127.0.0.1",
            port=args.port,
            reload=args.dev,
        )
    elif args.command == "setup":
        _setup(args.data_dir, provider=args.provider, api_key=args.api_key)
    else:
        parser.print_help()
