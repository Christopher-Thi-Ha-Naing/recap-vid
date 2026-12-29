"""Start the web app: python -m webapp [--port 8000] [--local-only]"""
import argparse
import socket

import uvicorn

from webapp.server import access_code, app


def lan_ip() -> str:
    """This PC's address on the home network (nothing is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main() -> None:
    parser = argparse.ArgumentParser(description="Recap web app")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--local-only", action="store_true", help="Allow this PC only, not phones")
    args = parser.parse_args()
    host = "127.0.0.1" if args.local_only else "0.0.0.0"
    print(f"\n  On this PC:    http://127.0.0.1:{args.port}")
    if not args.local_only:
        print(f"  On your phone: http://{lan_ip()}:{args.port}  (same Wi-Fi)")
    print(f"  Access code:   {access_code()}")
    print("\n  Press Ctrl+C to stop. This also stops a running job.\n", flush=True)
    uvicorn.run(app, host=host, port=args.port, log_level="warning", timeout_graceful_shutdown=3)


if __name__ == "__main__":
    main()
