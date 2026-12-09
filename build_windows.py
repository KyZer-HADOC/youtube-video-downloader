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


def bundle_node_runtime(app_dir: Path) -> None:
    """Copy the configured Node.js 22+ executable beside the packaged app."""
    node_source = shutil.which("node")
    if not node_source:
        raise FileNotFoundError(
            "Node.js 22 or newer is required to build KyZer YouBe. "
            "Install Node.js and make sure node.exe is on PATH."
        )

    version_result = subprocess.run(
        [node_source, "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    if version_result.returncode != 0:
        raise RuntimeError(
            "The Node.js executable could not start: {}".format(
                version_result.stderr.strip() or version_result.returncode
            )
        )

    version = version_result.stdout.strip()
    try:
        major_version = int(version.lstrip("v").split(".", 1)[0])
    except (TypeError, ValueError):
        raise RuntimeError("Could not parse the Node.js version: {}".format(version))

    if major_version < 22:
        raise RuntimeError(
            "KyZer YouBe requires Node.js 22 or newer; found {}.".format(version)
        )

    node_target = app_dir / "node.exe"
    shutil.copy2(node_source, node_target)

    verify_result = subprocess.run(
        [str(node_target), "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    if verify_result.returncode != 0:
        raise RuntimeError(
            "The bundled Node.js executable failed to start: {}".format(
                verify_result.stderr.strip() or verify_result.returncode
            )
        )

    print(
        "Bundled Node.js runtime: {} ({})".format(node_target, verify_result.stdout.strip()),
        flush=True,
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
        # yt-dlp loads extractors dynamically, so keep its extractor package.
        "--collect-all", "yt_dlp",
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
    bundle_node_runtime(expected.parent)
    print("Build ready: {}".format(expected), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
