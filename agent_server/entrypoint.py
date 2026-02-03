import os
import subprocess
from pathlib import Path

import uvicorn


def build_ui_if_needed() -> None:
    root = Path(__file__).resolve().parents[1]
    dist_dir = root / "app" / "dist"
    if dist_dir.exists():
        return

    app_dir = root / "app"
    if not app_dir.exists():
        return

    try:
        subprocess.run(["npm", "install"], cwd=app_dir, check=True)
        subprocess.run(["npm", "run", "build"], cwd=app_dir, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        # If Node isn't available, keep running without static assets.
        return


def main() -> None:
    build_ui_if_needed()

    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("agent_server.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
