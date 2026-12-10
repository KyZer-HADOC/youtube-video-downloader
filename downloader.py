"""Download and media-information layer for KyZer YouBe.

Uses yt-dlp for public YouTube, TikTok and Facebook URLs. WhatsApp Status
media is handled as local files made available on this PC by the user.
"""

from __future__ import annotations

import hashlib
import logging
import logging.handlers
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit


class DownloadCancelled(Exception):
    """Raised when the user cancels an active transfer."""


PLATFORM_HOSTS = {
    "YouTube": ("youtube.com", "youtu.be"),
    "TikTok": ("tiktok.com",),
    "Facebook": ("facebook.com", "fb.watch"),
}

# A Chrome 145 UA is a documented fallback for TikTok's short challenge page.
TIKTOK_COMPAT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/145.0.0.0 Safari/537.36"
)


def get_app_logger() -> logging.Logger:
    """Return the shared rotating diagnostic logger."""
    logger = logging.getLogger("kyzer_yoube")
    if not logger.handlers:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        folder = base / "KyZer YouBe"
        folder.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            folder / "log.txt",
            maxBytes=5 * 1024 * 1024,
            backupCount=2,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s | %(levelname)s | %(threadName)s | %(message)s"
        ))
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
    return logger


class _YtDlpLogger:
    """Forward yt-dlp diagnostics into KyZer YouBe's log.txt."""

    def debug(self, message: str) -> None:
        get_app_logger().debug("yt-dlp: %s", message)

    def warning(self, message: str) -> None:
        get_app_logger().warning("yt-dlp: %s", message)

    def error(self, message: str) -> None:
        get_app_logger().error("yt-dlp: %s", message)


def _safe_url_label(url: str) -> str:
    try:
        parsed = urlsplit(url)
        return "{}{}".format(parsed.netloc, parsed.path[:100])
    except Exception:
        return "<invalid URL>"


def _browser_cookie_option(browser: str | None) -> dict[str, Any]:
    """Only read browser cookies when the user explicitly selected a browser."""
    name = (browser or "").strip().lower()
    if name in ("none", "off", "disabled", ""):
        return {}
    allowed = {"chrome", "edge", "firefox", "brave", "opera", "vivaldi"}
    if name not in allowed:
        return {}
    return {"cookiesfrombrowser": (name,)}


def _cookie_options(
    browser: str | None,
    cookies_file: str | Path | None,
) -> dict[str, Any]:
    """Prefer an explicitly selected Netscape cookies file over browser extraction."""
    selected_file = str(cookies_file or "").strip()
    if selected_file:
        path = Path(selected_file).expanduser()
        if not path.is_file():
            raise FileNotFoundError(
                "The selected cookies.txt file could not be found: {}".format(path)
            )
        return {"cookiefile": str(path.resolve())}
    return _browser_cookie_option(browser)


def _run_with_cookie_fallback(
    options: dict[str, Any],
    operation: Callable[[dict[str, Any]], Any],
    label: str,
    success: Callable[[Any], bool] | None = None,
) -> Any:
    """Retry once without optional cookies when they break an otherwise public request."""
    cookie_keys = ("cookiefile", "cookiesfrombrowser")
    has_cookies = any(key in options for key in cookie_keys)

    try:
        result = operation(options)
        if success is not None and not success(result):
            raise RuntimeError("{} returned an unsuccessful result.".format(label))
        return result
    except DownloadCancelled:
        raise
    except Exception as first_error:
        if not has_cookies:
            raise

        fallback_options = dict(options)
        for key in cookie_keys:
            fallback_options.pop(key, None)

        get_app_logger().warning(
            "%s failed with configured cookies; retrying once without cookies: %s",
            label, first_error,
        )
        try:
            result = operation(fallback_options)
            if success is not None and not success(result):
                raise RuntimeError("{} returned an unsuccessful result without cookies.".format(label))
            options.clear()
            options.update(fallback_options)
            get_app_logger().info("%s succeeded after retrying without cookies.", label)
            return result
        except DownloadCancelled:
            raise
        except Exception as fallback_error:
            raise RuntimeError(
                "{} failed with the selected cookies and also failed without cookies. "
                "For public videos, disable cookies in Settings or remove an expired "
                "cookies.txt file. For login-restricted videos, export fresh cookies for "
                "the same platform and try again.\n\nWith cookies: {}\nWithout cookies: {}"
                .format(label, first_error, fallback_error)
            ) from fallback_error


# Packaged engines are used directly; source installs retain a verified download fallback.
NODE_VERSION = "v22.23.5"
NODE_RUNTIME_URL = "https://nodejs.org/dist/v22.23.5/node-v22.23.5-win-x64.zip"
NODE_RUNTIME_SHA256 = "4a191082e9706866830379d577d2cc8a50c776fcd9436a8d061b063ed0d9a0e3"

FFMPEG_PACKAGE_VERSION = "0.8.2"
FFMPEG_WHEEL_URL = (
    "https://files.pythonhosted.org/packages/d9/07/73b19acba7237928a8199c5526d9370b842bf51db457c4cbe835d7d2b9cd/"
    "imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl"
)
FFMPEG_WHEEL_SHA256 = "c5d528e1daa9c17c71d7a600c31e1a0983ca739a20dd014159b2b7431b0b1ea7"


def _engine_directory() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    directory = base / "KyZer YouBe" / "engines"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _bundled_engine_path(filename: str) -> Path | None:
    """Find an engine shipped inside the PyInstaller application folder."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    candidates = (
        bundle_root / "engines" / filename,
        Path(__file__).resolve().parent / "bundled_engines" / filename,
    )
    return next((path.resolve() for path in candidates if path.is_file()), None)


def _download_verified(url: str, destination: Path, expected_sha256: str) -> Path:
    """Download an engine to a temporary file and verify its pinned SHA-256."""
    temporary = destination.with_name(destination.name + ".download")
    digest = hashlib.sha256()
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "KyZer-YouBe/2.0.10"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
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
                "Engine download failed SHA-256 verification. "
                "The downloaded file was rejected."
            )
        temporary.replace(destination)
        return destination
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _run_engine_version(executable: Path) -> str:
    result = subprocess.run(
        [str(executable), "--version"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.strip() or "The downloaded runtime could not start."
        )
    return result.stdout.strip()


def _ensure_node_runtime() -> str:
    """Use system Node 22+, or extract the official compressed Node archive once."""
    directory = _engine_directory()
    cache_path = directory / "node.exe"

    bundled_node = _bundled_engine_path("node.exe")
    if bundled_node is not None:
        try:
            version = _run_engine_version(bundled_node)
            major = int(version.lstrip("v").split(".", 1)[0])
            if major >= 22:
                return str(bundled_node)
        except Exception as exc:
            get_app_logger().warning("Bundled Node.js runtime could not start; checking fallback runtimes: %s", exc)

    if cache_path.is_file():
        try:
            version = _run_engine_version(cache_path)
            major = int(version.lstrip("v").split(".", 1)[0])
            if major >= 22:
                return str(cache_path.resolve())
        except Exception:
            cache_path.unlink(missing_ok=True)

    system_node = shutil.which("node")
    if system_node:
        try:
            version = _run_engine_version(Path(system_node))
            major = int(version.lstrip("v").split(".", 1)[0])
            if major >= 22:
                return str(Path(system_node).resolve())
        except Exception:
            pass

    archive_path = directory / "node-{}-win-x64.zip".format(NODE_VERSION)
    get_app_logger().info(
        "Downloading optional compressed Node.js %s runtime for YouTube.", NODE_VERSION
    )
    try:
        _download_verified(NODE_RUNTIME_URL, archive_path, NODE_RUNTIME_SHA256)
        try:
            with zipfile.ZipFile(archive_path, "r") as archive:
                node_members = [
                    name for name in archive.namelist()
                    if name.replace("\\", "/").lower().endswith("/node.exe")
                    and name.replace("\\", "/").count("/") == 1
                ]
                if len(node_members) != 1:
                    raise RuntimeError(
                        "The verified Node.js archive did not contain one root node.exe."
                    )
                temporary = cache_path.with_name(cache_path.name + ".download")
                with archive.open(node_members[0], "r") as source, temporary.open("wb") as target:
                    shutil.copyfileobj(source, target)

                # Retain the Node.js license alongside the extracted runtime.
                for member in archive.namelist():
                    normalized = member.replace("\\", "/")
                    if normalized.count("/") == 1 and Path(normalized).name.upper() == "LICENSE":
                        with archive.open(member, "r") as source:
                            (directory / "Node-LICENSE.txt").write_bytes(source.read())
                        break
                temporary.replace(cache_path)
        finally:
            archive_path.unlink(missing_ok=True)

        version = _run_engine_version(cache_path)
        major = int(version.lstrip("v").split(".", 1)[0])
        if major < 22:
            raise RuntimeError("The downloaded Node.js version is older than 22.")
        get_app_logger().info("Installed optional Node.js runtime: %s", version)
        return str(cache_path.resolve())
    except Exception as exc:
        cache_path.unlink(missing_ok=True)
        raise RuntimeError(
            "YouTube needs the Node.js JavaScript engine. KyZer YouBe could not "
            "download it from the official Node.js server. Check your internet "
            "connection and retry. Technical details: {}".format(exc)
        ) from exc

def _js_runtime_options() -> dict[str, Any]:
    """Enable the securely installed Node runtime for yt-dlp's YouTube solver."""
    node_path = _ensure_node_runtime()
    return {"js_runtimes": {"node": {"path": node_path}}}


def _ensure_ffmpeg_runtime() -> str:
    """Use the packaged FFmpeg engine, with a verified download fallback for source installs."""
    bundled_ffmpeg = _bundled_engine_path("ffmpeg.exe")
    if bundled_ffmpeg is not None:
        return str(bundled_ffmpeg)

    directory = _engine_directory()
    executable = directory / "ffmpeg.exe"
    if executable.is_file():
        return str(executable.resolve())

    wheel = directory / "imageio-ffmpeg-{}-win_amd64.whl".format(FFMPEG_PACKAGE_VERSION)
    get_app_logger().info(
        "Downloading optional FFmpeg engine package %s from PyPI.", FFMPEG_PACKAGE_VERSION
    )
    _download_verified(FFMPEG_WHEEL_URL, wheel, FFMPEG_WHEEL_SHA256)

    try:
        with zipfile.ZipFile(wheel, "r") as archive:
            candidates = [
                name for name in archive.namelist()
                if name.replace("\\", "/").startswith("imageio_ffmpeg/binaries/")
                and Path(name).name.startswith("ffmpeg-win-x86_64-")
                and name.lower().endswith(".exe")
            ]
            if len(candidates) != 1:
                raise RuntimeError(
                    "The verified FFmpeg package did not contain exactly one Windows x64 binary."
                )
            temporary = executable.with_name(executable.name + ".download")
            with archive.open(candidates[0], "r") as source, temporary.open("wb") as target:
                shutil.copyfileobj(source, target)

            # Retain the wrapper's BSD license and binary build notes beside the cached engine.
            for member, output_name in (
                ("imageio_ffmpeg-0.8.2.dist-info/licenses/LICENSE", "imageio-ffmpeg-LICENSE.txt"),
                (candidates[0].rsplit("/", 1)[0] + "/README.md", "FFmpeg-BINARY-README.txt"),
            ):
                try:
                    with archive.open(member, "r") as source:
                        (directory / output_name).write_bytes(source.read())
                except KeyError:
                    pass
            temporary.replace(executable)
    finally:
        wheel.unlink(missing_ok=True)

    try:
        version = _run_engine_version(executable)
    except Exception:
        executable.unlink(missing_ok=True)
        raise
    get_app_logger().info("Installed optional FFmpeg runtime: %s", version)
    return str(executable.resolve())


def _log_tiktok_impersonation_status() -> None:
    """Record whether curl_cffi browser impersonation is available for TikTok."""
    try:
        import curl_cffi
        version = getattr(curl_cffi, "__version__", "available")
        get_app_logger().info(
            "TikTok browser impersonation support available: curl_cffi=%s", version
        )
    except Exception as exc:
        get_app_logger().warning(
            "TikTok browser impersonation support is unavailable: %s", exc
        )


def is_tiktok_challenge_error(error: object) -> bool:
    """Identify the short anti-bot/challenge-page failures reported by yt-dlp."""
    message = str(error).lower()
    return any(marker in message for marker in (
        "unexpected response from webpage request",
        "unable to extract challenge data",
        "unable to extract universal data for rehydration",
    ))


def _tiktok_challenge_message(error: object) -> str:
    return (
        "TikTok returned a short anti-bot/challenge page instead of video data. "
        "Update to the latest KyZer YouBe build, open the post in your browser, "
        "and make sure it plays there. Then open Settings > Browser Session, "
        "select that same browser, and retry. If it still fails, TikTok may be "
        "temporarily blocking this network/IP, or the post may require login. "
        "Try again later or on another network.\n\nTechnical details: "
        + str(error)
    )


def detect_platform(url: str) -> str:
    """Return the supported platform name, or 'Unsupported'."""
    try:
        host = (urlsplit(url.strip()).hostname or "").lower()
    except ValueError:
        return "Unsupported"

    for platform, domains in PLATFORM_HOSTS.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return platform
    return "Unsupported"


def is_http_url(url: str) -> bool:
    """Accept a syntactically valid HTTP(S) URL for generic website extraction."""
    try:
        parsed = urlsplit(url.strip())
        return (
            parsed.scheme.lower() in ("http", "https")
            and bool(parsed.hostname)
            and not any(char.isspace() for char in url.strip())
        )
    except (ValueError, TypeError):
        return False


def is_supported_url(url: str) -> bool:
    return is_http_url(url) and detect_platform(url) != "Unsupported"


def format_bytes(value: Any) -> str:
    try:
        amount = max(0.0, float(value))
    except (TypeError, ValueError):
        return "Unknown"
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            return "{:.1f} {}".format(amount, unit)
        amount /= 1024
    return "Unknown"


def format_duration(value: Any) -> str:
    try:
        seconds = max(0, int(float(value)))
    except (TypeError, ValueError):
        return "--:--"
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return "{:02d}:{:02d}:{:02d}".format(hours, minutes, secs)
    return "{:02d}:{:02d}".format(minutes, secs)


class YouTubeDownloader:
    """yt-dlp wrapper shared by the GUI workers."""

    def __init__(self, output_dir: str | Path = "downloads") -> None:
        self.output_dir = Path(output_dir).expanduser()
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def ffmpeg_path() -> str | None:
        """Find an already-installed FFmpeg; never download it for an ordinary video."""
        system_ffmpeg = shutil.which("ffmpeg")
        if system_ffmpeg and Path(system_ffmpeg).is_file():
            return str(Path(system_ffmpeg).resolve())

        bundled = _bundled_engine_path("ffmpeg.exe")
        if bundled is not None:
            return str(bundled)

        cached = _engine_directory() / "ffmpeg.exe"
        if cached.is_file():
            return str(cached.resolve())
        return None

    @staticmethod
    def fetch_thumbnail(info: dict[str, Any]) -> bytes | None:
        """Fetch a thumbnail with source-page headers and a browser-like User-Agent."""
        candidates = info.get("thumbnail_candidates") or []
        if not candidates and info.get("thumbnail"):
            candidates = [{"url": info["thumbnail"], "http_headers": {}}]

        for candidate in candidates:
            image_url = candidate.get("url")
            if not image_url:
                continue
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/130.0.0.0 Safari/537.36"
                ),
                "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
                "Referer": info.get("webpage_url") or "",
            }
            headers.update(candidate.get("http_headers") or {})
            try:
                request = urllib.request.Request(image_url, headers=headers)
                with urllib.request.urlopen(request, timeout=15) as response:
                    data = response.read(8 * 1024 * 1024 + 1)
                if data and len(data) <= 8 * 1024 * 1024:
                    get_app_logger().info(
                        "Loaded thumbnail (%s bytes) for %s",
                        len(data), _safe_url_label(info.get("webpage_url", "")),
                    )
                    return data
            except Exception as exc:
                get_app_logger().warning("Thumbnail request failed: %s", exc)
        return None

    def get_video_info(
        self,
        url: str,
        cookies_browser: str | None = None,
        allow_generic: bool = False,
        cookies_file: str | Path | None = None,
    ) -> dict[str, Any]:
        """Fetch metadata for supported platforms or an arbitrary HTTP(S) page."""
        valid = is_supported_url(url) or (allow_generic and is_http_url(url))
        if not valid:
            raise ValueError(
                "Enter a valid HTTP or HTTPS video/page link. "
                "Use Other DL for sites outside YouTube, TikTok and Facebook."
            )

        try:
            import yt_dlp
        except ImportError as exc:
            raise RuntimeError("The yt-dlp engine is missing. Reinstall KyZer YouBe.") from exc

        platform = detect_platform(url)
        if platform == "Unsupported" and allow_generic:
            platform = "Other Website"
        get_app_logger().info(
            "Fetching video information: platform=%s url=%s browser_cookies=%s manual_cookies=%s",
            platform, _safe_url_label(url), cookies_browser or "off", bool(cookies_file),
        )
        if platform == "TikTok":
            _log_tiktok_impersonation_status()
        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": False,
            "logger": _YtDlpLogger(),
            "skip_download": True,
            "noplaylist": True,
            "ignoreerrors": False,
            "socket_timeout": 25,
            "extract_flat": False,
            "retries": 5,
            "extractor_retries": 4,
            "retry_sleep": {
                "http": "linear=1::2",
                "extractor": "linear=1::2",
                "fragment": "linear=1::2",
            },
            "verbose": True,
        }
        options.update(_cookie_options(cookies_browser, cookies_file))
        if platform == "YouTube":
            options.update(_js_runtime_options())
        if platform == "TikTok":
            options.setdefault("http_headers", {})["User-Agent"] = TIKTOK_COMPAT_USER_AGENT

        def extract_info_with_options(current_options: dict[str, Any]) -> dict[str, Any] | None:
            with yt_dlp.YoutubeDL(current_options) as ydl:
                return ydl.extract_info(url, download=False)

        try:
            info = _run_with_cookie_fallback(
                options,
                extract_info_with_options,
                "Video information request",
                success=lambda result: result is not None,
            )
        except Exception as exc:
            get_app_logger().exception(
                "Video info extraction failed: platform=%s url=%s",
                platform, _safe_url_label(url),
            )
            message = str(exc)
            if platform == "TikTok" and is_tiktok_challenge_error(message):
                raise RuntimeError(_tiktok_challenge_message(message)) from exc
            if "429" in message or "Too Many Requests" in message:
                raise RuntimeError(
                    "The platform is rate-limiting requests (HTTP 429). Wait a while and retry. "
                    "For a CAPTCHA/verification block, open the post in your browser, solve it, "
                    "then select that browser under Settings > Browser cookies and retry. "
                    "The same network/IP must be used. See log.txt for technical details.\n\n"
                    + message
                ) from exc
            raise RuntimeError(
                "Could not read this post. It may be private, unavailable, or temporarily blocked. "
                "Update the app and check log.txt for the exact extractor error.\n\n" + message
            ) from exc

        if not info:
            raise RuntimeError("The platform did not return video information.")
        if info.get("_type") == "playlist" or info.get("entries"):
            first = next((entry for entry in info.get("entries", []) if entry), None)
            if not first:
                raise RuntimeError("No playable videos were found in this playlist.")
            info = first
            if not info.get("title"):
                with yt_dlp.YoutubeDL(options) as ydl:
                    info = ydl.extract_info(info.get("url") or url, download=False)

        formats = info.get("formats") or []
        video_formats = [
            item for item in formats
            if item.get("url")
            and item.get("vcodec") not in (None, "none")
            and not item.get("has_drm")
        ]
        progressive = [
            item for item in video_formats
            if item.get("acodec") not in (None, "none")
        ]
        preview_candidates = progressive or video_formats
        preview_candidates.sort(
            key=lambda item: (
                int(item.get("height") or 0),
                float(item.get("tbr") or 0),
            )
        )
        preview = preview_candidates[-1] if preview_candidates else None

        thumbnails = info.get("thumbnails") or []
        thumbnails = sorted(
            (item for item in thumbnails if item.get("url")),
            key=lambda item: (
                int(item.get("width") or 0) * int(item.get("height") or 0),
                int(item.get("preference") or 0),
            ),
            reverse=True,
        )
        thumbnail_url = str(info.get("thumbnail") or "")
        if thumbnail_url and all(item.get("url") != thumbnail_url for item in thumbnails):
            thumbnails.insert(0, {"url": thumbnail_url, "http_headers": {}})

        size = info.get("filesize") or info.get("filesize_approx")
        if not size and preview:
            size = preview.get("filesize") or preview.get("filesize_approx")

        get_app_logger().info(
            "Video info loaded: platform=%s title=%r formats=%d thumbnail_candidates=%d preview=%s",
            platform, str(info.get("title") or "")[:100], len(formats),
            len(thumbnails), bool(preview),
        )
        return {
            "id": str(info.get("id") or ""),
            "title": str(info.get("title") or "Untitled video"),
            "uploader": str(info.get("uploader") or info.get("channel") or "Unknown creator"),
            "duration": info.get("duration"),
            "duration_text": format_duration(info.get("duration")),
            "view_count": info.get("view_count"),
            "description": str(info.get("description") or "")[:3000],
            "thumbnail": thumbnail_url or (thumbnails[0].get("url") if thumbnails else ""),
            "thumbnail_candidates": thumbnails,
            "webpage_url": str(info.get("webpage_url") or url),
            "platform": platform,
            "filesize": size,
            "filesize_text": format_bytes(size),
            "width": (preview or {}).get("width") or info.get("width"),
            "height": (preview or {}).get("height") or info.get("height"),
            "preview_url": (preview or {}).get("url"),
            "preview_headers": (preview or {}).get("http_headers") or info.get("http_headers") or {},
        }

    def download_video(
        self,
        url: str,
        quality: str = "best",
        output_template: str | None = None,
        audio_only: bool = False,
        audio_quality: str = "192",
        download_subtitles: bool = False,
        embed_thumbnail: bool = False,
        allow_playlist: bool = False,
        section: tuple[float, float] | None = None,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
        cancel_event: Any = None,
        cookies_browser: str | None = None,
        allow_generic: bool = False,
        cookies_file: str | Path | None = None,
    ) -> str:
        """Download supported platforms or a generic HTTP(S) page if enabled."""
        valid = is_supported_url(url) or (allow_generic and is_http_url(url))
        if not valid:
            raise ValueError(
                "Enter a valid HTTP or HTTPS video/page link. "
                "Use Other DL for websites outside YouTube, TikTok and Facebook."
            )

        try:
            import yt_dlp
        except ImportError as exc:
            raise RuntimeError("The yt-dlp engine is missing. Reinstall KyZer YouBe.") from exc

        ffmpeg = self.ffmpeg_path()
        quality = (quality or "best").lower()
        max_height = {
            "2160p": 2160, "1440p": 1440, "1080p": 1080,
            "720p": 720, "480p": 480, "360p": 360,
        }.get(quality)
        platform = detect_platform(url)
        if platform == "Unsupported" and allow_generic:
            platform = "Other Website"

        if progress_callback:
            progress_callback({
                "status": "connecting",
                "message": "Connecting to {} — waiting for the first media bytes. 0% is normal until data arrives.".format(platform),
            })

        needs_ffmpeg = (
            audio_only or quality == "audio" or section is not None
            or embed_thumbnail or download_subtitles
            or (max_height is not None and max_height >= 1080)
        )
        if needs_ffmpeg and not ffmpeg:
            if progress_callback:
                progress_callback({
                    "status": "preparing_engine",
                    "message": "Installing the optional FFmpeg engine once for this feature…",
                })
            try:
                ffmpeg = _ensure_ffmpeg_runtime()
                get_app_logger().info("Optional FFmpeg engine ready: %s", ffmpeg)
            except Exception as exc:
                get_app_logger().warning("Optional FFmpeg engine could not be installed: %s", exc)
                if audio_only or quality == "audio":
                    raise RuntimeError(
                        "MP3 conversion needs FFmpeg. KyZer YouBe could not install its "
                        "optional media engine. Check your connection and retry.\n\n{}".format(exc)
                    ) from exc
                if section is not None:
                    raise RuntimeError(
                        "Clip trimming needs FFmpeg. KyZer YouBe could not install its "
                        "optional media engine. Check your connection and retry.\n\n{}".format(exc)
                    ) from exc
                if download_subtitles:
                    download_subtitles = False
                    get_app_logger().warning(
                        "FFmpeg unavailable; subtitles will not be embedded in the video."
                    )
                if embed_thumbnail:
                    embed_thumbnail = False
                    get_app_logger().warning(
                        "FFmpeg unavailable; thumbnail will not be embedded in the video."
                    )

        if audio_only or quality == "audio":
            format_selector = "bestaudio/best"
            postprocessors = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": str(audio_quality or "192").replace(" kbps", ""),
            }]
        else:
            postprocessors = []
            if max_height:
                if ffmpeg:
                    format_selector = (
                        "bv*[height<={0}]+ba/b[height<={0}]/"
                        "bv*[height<={0}]/b".format(max_height)
                    )
                else:
                    # Single-file progressive formats start without downloading an extra engine.
                    format_selector = "b[height<={0}]/b".format(max_height)
            else:
                # Default downloads use a single-file stream until FFmpeg is already available.
                format_selector = "bv*+ba/b" if ffmpeg else "b"

        existing_files = {
            path.resolve() for path in self.output_dir.rglob("*") if path.is_file()
        }
        template = output_template or str(
            self.output_dir / "%(title).180B [%(id)s].%(ext)s"
        )
        options: dict[str, Any] = {
            "format": format_selector,
            "outtmpl": template,
            "noplaylist": not allow_playlist,
            "quiet": True,
            "no_warnings": False,
            "logger": _YtDlpLogger(),
            "noprogress": True,
            "windowsfilenames": True,
            "continuedl": True,
            "overwrites": False,
            "retries": 5,
            "fragment_retries": 5,
            "extractor_retries": 4,
            "retry_sleep": {
                "http": "linear=1::2",
                "extractor": "linear=1::2",
                "fragment": "linear=1::2",
            },
            "socket_timeout": 25,
            "merge_output_format": "mp4",
            "postprocessors": postprocessors,
        }
        options.update(_cookie_options(cookies_browser, cookies_file))
        if detect_platform(url) == "YouTube":
            if progress_callback:
                progress_callback({
                    "status": "preparing_engine",
                    "message": "Preparing the one-time YouTube JavaScript engine if this is the first run…",
                })
            options.update(_js_runtime_options())
        if detect_platform(url) == "TikTok":
            options.setdefault("http_headers", {})["User-Agent"] = TIKTOK_COMPAT_USER_AGENT

        if ffmpeg:
            options["ffmpeg_location"] = ffmpeg

        if download_subtitles:
            # Captions are optional; a subtitle endpoint returning HTTP 429
            # must not cancel an otherwise successful video/audio download.
            options["ignoreerrors"] = True
            options.update({
                "writesubtitles": True,
                "writeautomaticsub": True,
                "subtitleslangs": ["en.*", "si.*"],
                "subtitlesformat": "srt/best",
                "embedsubtitles": bool(ffmpeg),
                "sleep_interval_subtitles": 2.0,
                "skip_unavailable_fragments": True,
            })

        if embed_thumbnail:
            options["writethumbnail"] = True
            options["postprocessors"].append({
                "key": "EmbedThumbnail",
                "already_have_thumbnail": False,
            })

        if section is not None:
            if not ffmpeg:
                raise RuntimeError(
                    "Clip trimming needs FFmpeg. Reconnect to the internet and retry "
                    "so KyZer YouBe can install its optional media engine."
                )
            start, end = float(section[0]), float(section[1])
            if start < 0 or end <= start:
                raise ValueError("The clip end time must be after its start time.")
            options["download_ranges"] = (
                lambda _info, _ydl: [{"start_time": start, "end_time": end}]
            )
            options["force_keyframes_at_cuts"] = True

        def progress_hook(data: dict[str, Any]) -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled("Download cancelled by user.")

            if not progress_callback:
                return

            status = data.get("status")
            if status == "downloading":
                downloaded = data.get("downloaded_bytes") or 0
                total = data.get("total_bytes") or data.get("total_bytes_estimate")
                try:
                    downloaded_num = int(downloaded)
                    total_num = int(total) if total else 0
                except (TypeError, ValueError):
                    downloaded_num, total_num = 0, 0

                percent = (downloaded_num * 100 / total_num) if total_num else 0.0
                speed = data.get("speed")
                eta = data.get("eta")
                remaining = max(0, total_num - downloaded_num) if total_num else None
                progress_callback({
                    "status": "downloading",
                    "percent": max(0.0, min(100.0, percent)),
                    "downloaded": downloaded_num,
                    "total": total_num or None,
                    "remaining": remaining,
                    "downloaded_text": format_bytes(downloaded_num),
                    "total_text": format_bytes(total_num) if total_num else "Estimating…",
                    "remaining_text": format_bytes(remaining) if remaining is not None else "Estimating…",
                    "speed_text": format_bytes(speed) + "/s" if speed else "—",
                    "eta_text": format_duration(eta) if eta is not None else "—",
                })
            elif status == "finished":
                progress_callback({
                    "status": "processing",
                    "percent": 100.0,
                    "downloaded_text": "Download received",
                    "total_text": "Processing media…",
                    "remaining_text": "—",
                    "speed_text": "—",
                    "eta_text": "—",
                })

        options["progress_hooks"] = [progress_hook]
        platform = detect_platform(url)
        if platform == "Unsupported" and allow_generic:
            platform = "Other Website"
        get_app_logger().info(
            "Starting download: platform=%s url=%s audio_only=%s subtitles=%s browser_cookies=%s manual_cookies=%s",
            platform, _safe_url_label(url), audio_only,
            download_subtitles, cookies_browser or "off", bool(cookies_file),
        )
        if platform == "TikTok":
            _log_tiktok_impersonation_status()
        def download_with_options(current_options: dict[str, Any]) -> int:
            with yt_dlp.YoutubeDL(current_options) as ydl:
                return ydl.download([url])

        try:
            result = _run_with_cookie_fallback(
                options,
                download_with_options,
                "Video download",
                success=lambda value: value == 0,
            )
        except DownloadCancelled:
            raise
        except Exception as exc:
            get_app_logger().exception(
                "Download failed: platform=%s url=%s", detect_platform(url), _safe_url_label(url)
            )
            if platform == "TikTok" and is_tiktok_challenge_error(exc):
                raise RuntimeError(_tiktok_challenge_message(exc)) from exc
            raise

        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelled("Download cancelled by user.")
        if result != 0:
            raise RuntimeError(
                "The platform could not complete this download. The post may be private, "
                "unavailable, region-restricted, or temporarily blocked. "
                "Check log.txt for the exact error."
            )

        candidates = sorted(
            (
                path for path in self.output_dir.rglob("*")
                if path.is_file() and path.resolve() not in existing_files
                and not path.name.endswith((".part", ".ytdl"))
            ),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            return str(candidates[0])
        raise RuntimeError("yt-dlp finished but no new output file was found in the save folder.")
