"""Production WSGI server entrypoint powered by Waitress."""

import os
from pathlib import Path

from dotenv import load_dotenv
from waitress import serve

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

from config.wsgi import application  # noqa: E402


def main() -> None:
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    threads = int(os.getenv("WAITRESS_THREADS", "4"))
    print(f"Starting IntelliTraffic AI (Waitress WSGI) on http://{host}:{port} (threads={threads})")
    serve(application, host=host, port=port, threads=threads)


if __name__ == "__main__":
    main()
