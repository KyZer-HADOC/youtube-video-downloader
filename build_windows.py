from __future__ import annotations

import shutil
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


def main() -> int:
    create_windows_icon()
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed", "--onedir",
        "--name", "KyZer YouBe",
        "--icon", str(ICO_ICON),
        "--add-data", "{};.".format(PNG_ICON),
        # TikTok needs curl_cffi browser impersonation; include its native DLLs and package data.
        "--collect-all", "curl_cffi",
        "--hidden-import", "curl_cffi",
        "--hidden-import", "curl_cffi.requests",
        # yt-dlp loads extractors and EJS challenge solvers dynamically.
        "--collect-all", "yt_dlp",
        "--collect-all", "yt_dlp_ejs",
        # FFmpeg is loaded dynamically by the downloader; include its runtime and binary.
        "--collect-all", "imageio_ffmpeg",
        "--hidden-import", "imageio_ffmpeg",
        "--hidden-import", "PySide6.QtMultimedia",
        "--hidden-import", "PySide6.QtMultimediaWidgets",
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

    # Bundle Node.js so YouTube's yt-dlp-ejs challenge solver works on PCs
    # that do not have a separate Node.js installation.
    node_exe = shutil.which("node") or shutil.which("node.exe")
    if not node_exe:
        raise RuntimeError(
            "Node.js 22+ was not found. Install Node.js 22+ before building KyZer YouBe."
        )
    node_version = subprocess.run(
        [node_exe, "--version"], capture_output=True, text=True, check=True
    ).stdout.strip()
    try:
        node_major = int(node_version.lstrip("v").split(".", 1)[0])
    except ValueError as exc:
        raise RuntimeError("Could not determine the installed Node.js version.") from exc
    if node_major < 22:
        raise RuntimeError(
            "Node.js 22+ is required by current yt-dlp; found {}.".format(node_version)
        )
    bundled_node = expected.parent / "node.exe"
    shutil.copy2(node_exe, bundled_node)
    print("Bundled JavaScript runtime: Node.js {}".format(node_version), flush=True)
    print("Build ready: {}".format(expected), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
