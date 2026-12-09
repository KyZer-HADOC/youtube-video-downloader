import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from downloader import (
    _YtDlpLogger,
    _cookie_error_message,
    _cookie_options,
    _default_output_template,
    _javascript_runtime_options,
    detect_platform,
    format_bytes,
    format_duration,
    is_http_url,
    is_supported_url,
    is_tiktok_challenge_error,
)


class DownloadReliabilityTests(unittest.TestCase):
    def test_already_downloaded_path_is_captured_from_yt_dlp_log(self):
        logger = _YtDlpLogger()
        logger.debug(r"[download] C:\Downloads\clip.mp4 has already been downloaded")
        self.assertEqual(str(logger.already_downloaded[0]), r"C:\Downloads\clip.mp4")

    def test_cookie_file_takes_priority_over_browser_extraction(self):
        with TemporaryDirectory() as folder:
            cookie_path = Path(folder) / "cookies.txt"
            cookie_path.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
            options = _cookie_options("chrome", cookie_path)
        self.assertIn("cookiefile", options)
        self.assertNotIn("cookiesfrombrowser", options)

    def test_missing_cookie_file_is_reported(self):
        with TemporaryDirectory() as folder:
            missing = Path(folder) / "missing-cookies.txt"
            with self.assertRaisesRegex(ValueError, "does not exist"):
                _cookie_options(None, missing)

    def test_dpapi_failure_has_manual_cookie_file_guidance(self):
        message = _cookie_error_message("ERROR: Failed to decrypt with DPAPI", "chrome")
        self.assertIsNotNone(message)
        self.assertIn("cookies.txt", message)
        self.assertIn("keep the file private", message)

    def test_default_filename_template_is_bounded(self):
        template = _default_output_template("downloads")
        self.assertIn("%(title).80B", template)
        self.assertIn("[%(id)s]", template)

    def test_node_runtime_is_configured_when_binary_is_available(self):
        with TemporaryDirectory() as folder:
            node = Path(folder) / "node.exe"
            node.write_bytes(b"test")
            options = _javascript_runtime_options(node)
        self.assertEqual(options["js_runtimes"]["node"]["path"], str(node))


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
