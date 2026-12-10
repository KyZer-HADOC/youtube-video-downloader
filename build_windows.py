from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

from PIL import Image

from downloader import (
    FFMPEG_WHEEL_SHA256,
    FFMPEG_WHEEL_URL,
    NODE_RUNTIME_SHA256,
    NODE_RUNTIME_URL,
    NODE_VERSION,
)

ROOT = Path(__file__).resolve().parent
PNG_ICON = ROOT / "KyZer YouBe.png"
ICO_ICON = ROOT / "KyZer YouBe.ico"
BUNDLED_ENGINE_DIR = ROOT / "bundled_engines"
BUILD_ASSETS_DIR = ROOT / "build-assets"


def create_windows_icon() -> None:
    if not PNG_ICON.is_file():
        raise FileNotFoundError("The root icon image 'KyZer YouBe.png' is missing.")
    image = Image.open(PNG_ICON).convert("RGBA")
    image.save(
        ICO_ICON,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


def download_verified(url: str, destination: Path, expected_sha256: str) -> Path:
    """Download a build dependency and reject it unless its pinned hash matches."""
    temporary = destination.with_name(destination.name + ".download")
    digest = hashlib.sha256()
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "KyZer-YouBe-build/2.0.10"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            with temporary.open("wb") as output:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
                    output.write(chunk)

        actual = digest.hexdigest()
        if actual.lower() != expected_sha256.lower():
            raise RuntimeError(
                "SHA-256 verification failed for {}. Expected {}, received {}."
                .format(destination.name, expected_sha256, actual)
            )
        temporary.replace(destination)
        return destination
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def prepare_bundled_engines() -> None:
    """Place verified Node.js 22 and FFmpeg binaries inside the app distribution."""
    shutil.rmtree(BUILD_ASSETS_DIR, ignore_errors=True)
    shutil.rmtree(BUNDLED_ENGINE_DIR, ignore_errors=True)
    BUILD_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    BUNDLED_ENGINE_DIR.mkdir(parents=True, exist_ok=True)

    node_archive_path = BUILD_ASSETS_DIR / "node-runtime.zip"
    download_verified(NODE_RUNTIME_URL, node_archive_path, NODE_RUNTIME_SHA256)
    with zipfile.ZipFile(node_archive_path, "r") as archive:
        node_members = [
            name for name in archive.namelist()
            if name.replace("\\", "/").lower().endswith("/node.exe")
            and name.replace("\\", "/").count("/") == 1
        ]
        if len(node_members) != 1:
            raise RuntimeError("The verified Node.js archive must contain one root node.exe.")

        node_path = BUNDLED_ENGINE_DIR / "node.exe"
        with archive.open(node_members[0], "r") as source, node_path.open("wb") as target:
            shutil.copyfileobj(source, target)

        license_member = next(
            (
                name for name in archive.namelist()
                if name.replace("\\", "/").count("/") == 1
                and Path(name.replace("\\", "/")).name.upper() == "LICENSE"
            ),
            None,
        )
        if license_member:
            with archive.open(license_member, "r") as source:
                (BUNDLED_ENGINE_DIR / "Node-LICENSE.txt").write_bytes(source.read())

    node_check = subprocess.run(
        [str(node_path), "--version"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if node_check.returncode != 0 or not node_check.stdout.strip().startswith("v22."):
        raise RuntimeError(
            "Bundled Node.js runtime validation failed: {}"
            .format(node_check.stderr.strip() or node_check.stdout.strip())
        )

    ffmpeg_wheel_path = BUILD_ASSETS_DIR / "imageio-ffmpeg-win_amd64.whl"
    download_verified(FFMPEG_WHEEL_URL, ffmpeg_wheel_path, FFMPEG_WHEEL_SHA256)
    ffmpeg_member = ""
    with zipfile.ZipFile(ffmpeg_wheel_path, "r") as archive:
        candidates = [
            name for name in archive.namelist()
            if name.replace("\\", "/").startswith("imageio_ffmpeg/binaries/")
            and Path(name).name.startswith("ffmpeg-win-x86_64-")
            and name.lower().endswith(".exe")
        ]
        if len(candidates) != 1:
            raise RuntimeError(
                "The verified FFmpeg package must contain exactly one Windows x64 executable."
            )
        ffmpeg_member = candidates[0]
        ffmpeg_path = BUNDLED_ENGINE_DIR / "ffmpeg.exe"
        with archive.open(ffmpeg_member, "r") as source, ffmpeg_path.open("wb") as target:
            shutil.copyfileobj(source, target)

        for member, output_name in (
            ("imageio_ffmpeg-0.8.2.dist-info/licenses/LICENSE", "imageio-ffmpeg-LICENSE.txt"),
            (ffmpeg_member.rsplit("/", 1)[0] + "/README.md", "FFmpeg-BINARY-README.txt"),
        ):
            try:
                with archive.open(member, "r") as source:
                    (BUNDLED_ENGINE_DIR / output_name).write_bytes(source.read())
            except KeyError:
                pass

    ffmpeg_check = subprocess.run(
        [str(ffmpeg_path), "-version"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if ffmpeg_check.returncode != 0:
        raise RuntimeError(
            "Bundled FFmpeg runtime validation failed: {}"
            .format(ffmpeg_check.stderr.strip() or ffmpeg_check.stdout.strip())
        )

    print("Verified bundled engines:", flush=True)
    print("  Node.js: {}".format(node_check.stdout.strip()), flush=True)
    print("  FFmpeg: {}".format((ffmpeg_check.stdout or ffmpeg_check.stderr).splitlines()[0]), flush=True)
    for engine in sorted(BUNDLED_ENGINE_DIR.glob("*")):
        if engine.is_file():
            print("  {:>8.1f} MiB  {}".format(engine.stat().st_size / (1024 * 1024), engine.name), flush=True)

    # The archives are only build inputs; the compact extracted binaries go into the installer.
    shutil.rmtree(BUILD_ASSETS_DIR, ignore_errors=True)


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
    prepare_bundled_engines()
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed", "--onedir",
        "--optimize", "2",
        "--name", "KyZer YouBe",
        "--icon", str(ICO_ICON),
        "--add-data", "{};.".format(PNG_ICON),
        "--add-data", "{};engines".format(BUNDLED_ENGINE_DIR),
        # TikTok needs curl_cffi browser impersonation; include its native DLLs and package data.
        "--collect-all", "curl_cffi",
        # yt-dlp loads extractors dynamically, so keep its extractor package.
        "--collect-all", "yt_dlp",
        "--hidden-import", "certifi",
        str(ROOT / "app.py"),
    ]
    print("Building KyZer YouBe with Node.js and FFmpeg already included…", flush=True)
    completed = subprocess.run(args, cwd=ROOT, check=False)
    if completed.returncode != 0:
        return completed.returncode
    expected = ROOT / "dist" / "KyZer YouBe" / "KyZer YouBe.exe"
    if not expected.is_file():
        raise FileNotFoundError("PyInstaller finished without creating {}".format(expected))
    prune_unused_translations(expected.parent)
    print("Build ready: {}".format(expected), flush=True)
    print("Both media engines are bundled; no first-use engine download is required.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
