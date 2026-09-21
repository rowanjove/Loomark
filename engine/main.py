import argparse
import sys
import uvicorn
from engine.config import DEFAULT_HOST, DEFAULT_PORT, setup_logging, get_data_dir

def main():
    parser = argparse.ArgumentParser(description="Loomark Crawler Engine")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Host to bind to")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Port to bind to")
    parser.add_argument("--reload", action="store_true", help="Enable reload mode")
    args = parser.parse_args()

    log_path = setup_logging()
    print(f"[*] Starting Loomark Engine on http://{args.host}:{args.port}")
    print(f"[*] Data directory: {get_data_dir()}")
    print(f"[*] Log file: {log_path}")

    frozen = getattr(sys, "frozen", False)
    if frozen:
        from engine.api.app import app
        uvicorn.run(app, host=args.host, port=args.port, reload=False)
    else:
        uvicorn.run("engine.api.app:app", host=args.host, port=args.port, reload=args.reload)

if __name__ == "__main__":
    main()
