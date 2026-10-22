"""Start the companion service: ``python -m companion``."""

from __future__ import annotations

import argparse
import webbrowser

import uvicorn

from .server import DATA_DIR, PORT, create_app, load_token


def main() -> None:
    parser = argparse.ArgumentParser(prog="voxfix", description="VoxFix companion service")
    parser.add_argument("--preview", action="store_true", help="open the panel in your browser")
    args = parser.parse_args()

    app = create_app()
    # The token travels in the fragment, which browsers never send over the network.
    preview = f"http://localhost:{PORT}/panel/#token={load_token(DATA_DIR)}"
    print(f"VoxFix companion is listening on http://localhost:{PORT}")
    print(f"Browser preview: {preview}", flush=True)
    if args.preview:
        webbrowser.open(preview)
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
