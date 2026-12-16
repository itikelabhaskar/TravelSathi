"""Run the server: python -m app. PORT and HOST override 127.0.0.1:8000."""

import os

import uvicorn

from app.main import create_app


def main() -> None:
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    if host == "0.0.0.0":
        print(f"TravelSathi on port {port}, open to the local network: a phone on the same Wi-Fi can use http://<this computer's address>:{port}")
    else:
        print(f"TravelSathi on http://{host}:{port} (set HOST=0.0.0.0 to open it to a phone on the same Wi-Fi)")
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
