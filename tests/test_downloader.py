import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from downloader import (
    _cookie_options, _js_runtime_options, _run_with_cookie_fallback,
    _ensure_node_runtime, YouTubeDownloader,
    detect_platform, format_bytes, format_duration, is_http_url,
    is_supported_url, is_tiktok_challenge_error,
)


class RuntimeAndCookieTests(unittest.TestCase):
    def test_manual_cookie_file_takes_priority_over_browser(self):
        with tempfile.NamedTemporaryFile(suffix=".txt") as cookie_file:
            options = _cookie_options("chrome", cookie_file.name)
        self.assertEqual(
            options,
            {"cookiefile": str(Path(cookie_file.name).resolve())},
        )

    def test_missing_manual_cookie_file_is_reported(self):
        missing = str(Path(tempfile.gettempdir()) / "kyzer-yoube-no-such-cookies.txt")
        with self.assertRaises(FileNotFoundError):
            _cookie_options("edge", missing)

    def test_browser_cookie_fallback_is_preserved(self):
        self.assertEqual(
            _cookie_options("edge", None),
            {"cookiesfrombrowser": ("edge",)},
        )

    def test_bundled_node_path_is_explicitly_enabled_for_yt_dlp(self):
        node_path = str(Path(tempfile.gettempdir()) / "node.exe")
        with patch("downloader._ensure_node_runtime", return_value=node_path):
            self.assertEqual(
                _js_runtime_options(),
                {"js_runtimes": {"node": {"path": node_path}}},
            )


    def test_optional_engine_checksums_are_pinned(self):
        from downloader import (
            NODE_RUNTIME_SHA256,
            FFMPEG_WHEEL_SHA256,
        )
        self.assertEqual(len(NODE_RUNTIME_SHA256), 64)
        self.assertEqual(len(FFMPEG_WHEEL_SHA256), 64)
        self.assertTrue(all(ch in "0123456789abcdef" for ch in NODE_RUNTIME_SHA256))
        self.assertTrue(all(ch in "0123456789abcdef" for ch in FFMPEG_WHEEL_SHA256))

    def test_downloaded_node_runtime_is_selected_for_yt_dlp(self):
        node_path = str(Path(tempfile.gettempdir()) / "node.exe")
        with patch("downloader._ensure_node_runtime", return_value=node_path):
            self.assertEqual(
                _js_runtime_options(),
                {"js_runtimes": {"node": {"path": node_path}}},
            )



    def test_cookie_failure_retries_public_download_without_cookies(self):
        options = {"cookiefile": "expired-cookies.txt", "format": "best"}
        attempts = []

        def operation(current_options):
            has_cookie = "cookiefile" in current_options
            attempts.append(has_cookie)
            if has_cookie:
                raise RuntimeError("expired cookie session")
            return 0

        result = _run_with_cookie_fallback(
            options, operation, "Video download", success=lambda value: value == 0
        )
        self.assertEqual(result, 0)
        self.assertEqual(attempts, [True, False])
        self.assertNotIn("cookiefile", options)

    def test_cookie_fallback_is_not_used_when_no_cookies_are_selected(self):
        options = {"format": "best"}
        attempts = []

        def operation(current_options):
            attempts.append(dict(current_options))
            raise RuntimeError("network unavailable")

        with self.assertRaisesRegex(RuntimeError, "network unavailable"):
            _run_with_cookie_fallback(options, operation, "Video download")
        self.assertEqual(len(attempts), 1)

    def test_bundled_node_runtime_is_used_without_downloading(self):
        with tempfile.TemporaryDirectory() as directory:
            bundled_node = Path(directory) / "node.exe"
            bundled_node.touch()
            with patch("downloader._bundled_engine_path", return_value=bundled_node), \
                 patch("downloader._engine_directory", return_value=Path(directory) / "cache"), \
                 patch("downloader._run_engine_version", return_value="v22.23.5"), \
                 patch("downloader.shutil.which") as system_node:
                self.assertEqual(_ensure_node_runtime(), str(bundled_node.resolve()))
                system_node.assert_not_called()

    def test_bundled_ffmpeg_is_found_without_system_install(self):
        with tempfile.TemporaryDirectory() as directory:
            bundled_ffmpeg = Path(directory) / "ffmpeg.exe"
            bundled_ffmpeg.touch()
            with patch("downloader.shutil.which", return_value=None), \
                 patch("downloader._engine_directory", return_value=Path(directory) / "cache"), \
                 patch("downloader._bundled_engine_path", return_value=bundled_ffmpeg):
                self.assertEqual(
                    YouTubeDownloader.ffmpeg_path(),
                    str(bundled_ffmpeg.resolve()),
                )

    def test_normal_ffmpeg_lookup_does_not_download_engine(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("downloader.shutil.which", return_value=None), \
                 patch("downloader._engine_directory", return_value=Path(directory)), \
                 patch("downloader._ensure_ffmpeg_runtime") as ensure:
                self.assertIsNone(YouTubeDownloader.ffmpeg_path())
                ensure.assert_not_called()


class TikTokChallengeDetectionTests(unittest.TestCase):
    def test_known_tiktok_challenge_errors_are_recognised(self):
        self.assertTrue(is_tiktok_challenge_error("Unexpected response from webpage request"))
        self.assertTrue(is_tiktok_challenge_error("Unable to extract challenge data"))
        self.assertTrue(is_tiktok_challenge_error("Unable to extract universal data for rehydration"))

    def test_unrelated_errors_are_not_marked_as_tiktok_challenges(self):
        self.assertFalse(is_tiktok_challenge_error("HTTP Error 404: Not Found"))
        self.assertFalse(is_tiktok_challenge_error("This video is private"))


class PlatformDetectionTests(unittest.TestCase):
    def test_youtube_domains(self):
        self.assertEqual(detect_platform("https://www.youtube.com/watch?v=abc"), "YouTube")
        self.assertEqual(detect_platform("https://youtu.be/abc"), "YouTube")

    def test_tiktok_domains(self):
        self.assertEqual(detect_platform("https://www.tiktok.com/@user/video/123"), "TikTok")
        self.assertEqual(detect_platform("https://vm.tiktok.com/abc/"), "TikTok")

    def test_facebook_domains(self):
        self.assertEqual(detect_platform("https://www.facebook.com/watch/?v=123"), "Facebook")
        self.assertEqual(detect_platform("https://fb.watch/abc"), "Facebook")

    def test_reject_unknown_host_from_main_platform_filter(self):
        self.assertEqual(detect_platform("https://example.com/video"), "Unsupported")
        self.assertFalse(is_supported_url("https://example.com/video"))

    def test_other_dl_accepts_generic_http_websites(self):
        self.assertTrue(is_http_url("https://example.com/video"))
        self.assertTrue(is_http_url("https://cdn.example.com/media/clip.mp4"))
        self.assertFalse(is_supported_url("https://example.com/video"))
        self.assertFalse(is_http_url("file:///C:/video.mp4"))
        self.assertFalse(is_http_url("javascript:alert(1)"))
        self.assertFalse(is_http_url("not a url"))

    def test_reject_malformed_url(self):
        self.assertFalse(is_supported_url("not a url"))
        self.assertFalse(is_supported_url("ftp://youtube.com/watch?v=abc"))

    def test_supported_urls(self):
        self.assertTrue(is_supported_url("https://www.youtube.com/watch?v=abc"))
        self.assertTrue(is_supported_url("https://www.tiktok.com/@user/video/123"))
        self.assertTrue(is_supported_url("https://www.facebook.com/reel/123"))

    def test_byte_formatting(self):
        self.assertEqual(format_bytes(1024), "1.0 KB")
        self.assertEqual(format_bytes(1024 * 1024), "1.0 MB")
        self.assertEqual(format_bytes(None), "Unknown")

    def test_duration_formatting(self):
        self.assertEqual(format_duration(75), "01:15")
        self.assertEqual(format_duration(3661), "01:01:01")
        self.assertEqual(format_duration(None), "--:--")


if __name__ == "__main__":
    unittest.main()
