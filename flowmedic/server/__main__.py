"""python -m flowmedic.server [--port 8765]  (binds 127.0.0.1 only)."""
import argparse

import uvicorn


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    uvicorn.run("flowmedic.server.app:app", host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
