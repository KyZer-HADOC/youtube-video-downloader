from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
PNG_ICON = ROOT / "KyZer YouBe.png"
ICO_ICON = ROOT / "KyZer YouBe.ico"


def create_windows_icon() -> None:
    if not PNG_ICON.is_file():
        raise FileNotFoundError("The root icon image 'KyZer YouBe.png' is missing.")
    image = Image.open(PNG_ICON).convert("RGBA")
    image.save(
        ICO_ICON,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


def prune_unused_translations(app_dir: Path) -> None:
    """Remove unused Qt language packs; this build's interface is English."""
    removed = 0
    for folder in app_dir.rglob("translations"):
        if not folder.is_dir():
            continue
        for translation in folder.glob("*.qm"):
            if translation.name not in {"qtbase_en.qm", "qtmultimedia_en.qm"}:
                translation.unlink(missing_ok=True)
                removed += 1
    print("Removed {} unused Qt translation files.".format(removed), flush=True)

def main() -> int:
    create_windows_icon()
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed", "--onedir",
        "--optimize", "2",
        "--name", "KyZer YouBe",
        "--icon", str(ICO_ICON),
        "--add-data", "{};.".format(PNG_ICON),
        # TikTok needs curl_cffi browser impersonation; include its native DLLs and package data.
        "--collect-all", "curl_cffi",
        # yt-dlp loads extractors dynamically, so keep its extractor package.
        "--collect-all", "yt_dlp",
        # Media engines are downloaded and SHA-256 verified only when a user needs them.
        "--hidden-import", "certifi",
        str(ROOT / "app.py"),
    ]
    print("Building size-optimised KyZer YouBe for Windows…", flush=True)
    completed = subprocess.run(args, cwd=ROOT, check=False)
    if completed.returncode != 0:
        return completed.returncode
    expected = ROOT / "dist" / "KyZer YouBe" / "KyZer YouBe.exe"
    if not expected.is_file():
        raise FileNotFoundError("PyInstaller finished without creating {}".format(expected))
    prune_unused_translations(expected.parent)
    print("Build ready: {}".format(expected), flush=True)
    print(
        "Optional Node.js and FFmpeg engines are securely installed on first use.",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
