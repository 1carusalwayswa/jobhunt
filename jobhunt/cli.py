import argparse
import webbrowser

import uvicorn


def main():
    parser = argparse.ArgumentParser(prog="jobhunt")
    sub = parser.add_subparsers(dest="command")

    serve_p = sub.add_parser("serve", help="Start the web server")
    serve_p.add_argument("--port", type=int, default=8580)
    serve_p.add_argument("--no-open", action="store_true")
    serve_p.add_argument("--dev", action="store_true")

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
    else:
        parser.print_help()
