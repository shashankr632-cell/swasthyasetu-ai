from __future__ import annotations

import os
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from app.database import init_db
from app.generate_samples import generate_sample_pdfs
from app.reminder_service import get_configured_providers


def _load_dotenv(env_path: Path) -> None:
    """Loads key=value pairs from .env without requiring python-dotenv."""
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val


def _open_browser_later(url: str) -> None:
    time.sleep(1.3)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    os.chdir(base_dir)
    _load_dotenv(base_dir / ".env")

    init_db(reset=False)
    samples = generate_sample_pdfs(base_dir / "sample_documents")
    provider = get_configured_providers()

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    url = f"http://{host}:{port}"

    print("=" * 62)
    print("  SwasthyaSetu AI — Rural & Connected Health Companion")
    print("=" * 62)
    print(f"  App URL      : {url}")
    print(f"  API Docs     : {url}/docs")
    print(f"  Sample PDFs  : {len(samples)} ready in ./sample_documents/")
    print(f"  Reminders    : {provider['active_provider']}")
    print("  Press Ctrl+C to stop the server.")
    print("=" * 62)

    if os.getenv("NO_BROWSER", "0") != "1":
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()

    reload_mode = os.getenv("NO_RELOAD", "0") != "1"
    if reload_mode:
        uvicorn.run("app.main:app", host=host, port=port, reload=True, reload_dirs=["app"])
    else:
        uvicorn.run("app.main:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
