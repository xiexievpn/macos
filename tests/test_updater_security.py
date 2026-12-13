import hashlib
import os
import re
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

MAC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if MAC_DIR not in sys.path:
    sys.path.insert(0, MAC_DIR)

import main_macos  # noqa: E402


class TestMacUpdaterAllowlist(unittest.TestCase):
    def test_accepts_trusted_https_urls(self):
        valid_urls = [
            "https://xiexievpn.com/cn/macos/version.json",
            "https://xiexievpn.com/cn/macos/XieXieVPN-mac.zip",
            "https://www.xiexievpn.com/en/macos/XieXieVPN-mac.zip",
            "https://XIEXIEVPN.COM/cn/macos/XieXieVPN-mac.zip",
            "https://xiexievpn.com:443/cn/macos/XieXieVPN-mac.zip",
            "https://github.com/xiexievpn/macos/releases/download/v1.0.14/XieXieVPN-mac.zip",
            "https://github.com/XieXieVPN/macos/releases/download/v1.0.14/XieXieVPN-mac.zip",
            "https://objects.githubusercontent.com/github-production-release-asset-2e65be/12345/abc?X-Amz-Signature=deadbeef",
            "https://release-assets.githubusercontent.com/github-production-release-asset/12345/XieXieVPN-mac.zip",
        ]
        for url in valid_urls:
            with self.subTest(url=url):
                self.assertTrue(main_macos.is_allowed_update_url(url))

    def test_rejects_untrusted_http_spoofed_and_malformed_urls(self):
        invalid_urls = [
            "",
            None,
            "http://xiexievpn.com/cn/macos/XieXieVPN-mac.zip",
            "http://github.com/xiexievpn/macos/releases/download/v1.0.14/XieXieVPN-mac.zip",
            "file:///Applications/XiexieVPN.app",
            "ftp://xiexievpn.com/macos/XieXieVPN-mac.zip",
            "https://xiexievpn.com.evil.com/cn/macos/XieXieVPN-mac.zip",
            "https://evilxiexievpn.com/cn/macos/XieXieVPN-mac.zip",
            "https://evil.com/https://xiexievpn.com/XieXieVPN-mac.zip",
            "https://sub.xiexievpn.com/cn/macos/XieXieVPN-mac.zip",
            "https://xiexievpn.com@evil.com/XieXieVPN-mac.zip",
            "https://user:pass@xiexievpn.com/XieXieVPN-mac.zip",
            "https://xiexievpn.com\\@evil.com/XieXieVPN-mac.zip",
            "https://xiexievpn.com:8443/cn/macos/XieXieVPN-mac.zip",
            "https://xiexievpn.com./cn/macos/XieXieVPN-mac.zip",
            "https://xiexievpn.com/",
            "https://xiexievpn.com",
            "https://github.com/otherorg/macos/releases/download/v1.0/XieXieVPN-mac.zip",
            "https://github.com/xiexievpn",
            "https://github.com/xiexievpn/",
            "https://github.com/xiexievpn/../evil/repo/releases/download/v1/XieXieVPN-mac.zip",
            "https://github.com/xiexievpn/%2e%2e/evil/repo/releases/download/v1/XieXieVPN-mac.zip",
            "https://raw.githubusercontent.com/xiexievpn/macos/main/XieXieVPN-mac.zip",
            "https://objects.githubusercontent.com.evil.com/asset.zip",
            " https://xiexievpn.com/cn/macos/XieXieVPN-mac.zip",
            "https://xiexievpn.com/cn/macos/XieXieVPN-mac.zip\r\nEvil: header",
        ]
        for url in invalid_urls:
            with self.subTest(url=url):
                self.assertFalse(main_macos.is_allowed_update_url(url))

    def test_redirect_validation_and_hop_enforcement(self):
        gh_url = "https://github.com/xiexievpn/macos/releases/download/v1.0.14/XieXieVPN-mac.zip"
        self.assertEqual(
            main_macos.resolve_allowed_redirect(
                gh_url,
                "https://objects.githubusercontent.com/github-production-release-asset/123/XieXieVPN-mac.zip",
            ),
            "https://objects.githubusercontent.com/github-production-release-asset/123/XieXieVPN-mac.zip",
        )
        self.assertEqual(
            main_macos.resolve_allowed_redirect(
                "https://xiexievpn.com/cn/macos/latest",
                "/cn/macos/XieXieVPN-mac.zip",
            ),
            "https://xiexievpn.com/cn/macos/XieXieVPN-mac.zip",
        )
        self.assertIsNone(
            main_macos.resolve_allowed_redirect(gh_url, "http://objects.githubusercontent.com/asset.zip")
        )
        self.assertIsNone(
            main_macos.resolve_allowed_redirect(gh_url, "https://xiexievpn.com.evil.com/asset.zip")
        )
        self.assertIsNone(
            main_macos.resolve_allowed_redirect(gh_url, "https://github.com/attacker/repo/asset.zip")
        )

        # Multi-hop redirect validation: 302 to untrusted host must return None.
        fake_session = mock.MagicMock()
        resp_evil = mock.MagicMock(status_code=302, headers={"Location": "https://evil.example/payload.zip"})
        resp_evil.__enter__.return_value = resp_evil
        fake_session.get.return_value = resp_evil
        self.assertIsNone(
            main_macos._resolve_download_url(fake_session, gh_url, {"http": None, "https": None})
        )

        # Multi-hop redirect validation: 302 to objects.githubusercontent.com -> 206 succeeds.
        resp_redir = mock.MagicMock(
            status_code=302,
            headers={"Location": "https://objects.githubusercontent.com/asset/123/XieXieVPN-mac.zip"},
        )
        resp_redir.__enter__.return_value = resp_redir
        resp_ok = mock.MagicMock(status_code=206, headers={})
        resp_ok.__enter__.return_value = resp_ok
        fake_session.get.side_effect = [resp_redir, resp_ok]
        self.assertEqual(
            main_macos._resolve_download_url(fake_session, gh_url, {"http": None, "https": None}),
            "https://objects.githubusercontent.com/asset/123/XieXieVPN-mac.zip",
        )


class TestMacUpdaterSha256AndForceGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sample_path = os.path.join(self.tmp.name, "XieXieVPN-mac.zip")
        self.sample_bytes = b"PK\x03\x04" + b"XiexieVPN-macOS-payload" * 4096
        with open(self.sample_path, "wb") as f:
            f.write(self.sample_bytes)
        self.expected_sha = hashlib.sha256(self.sample_bytes).hexdigest()

    def tearDown(self):
        self.tmp.cleanup()

    def test_sha256_accepts_matching_lowercase_and_uppercase(self):
        ok, reason, actual = main_macos.verify_file_sha256(self.sample_path, self.expected_sha)
        self.assertTrue(ok)
        self.assertEqual(reason, "ok")
        self.assertEqual(actual, self.expected_sha)

        ok_upper, reason_upper, _ = main_macos.verify_file_sha256(self.sample_path, self.expected_sha.upper())
        self.assertTrue(ok_upper)
        self.assertEqual(reason_upper, "ok")

    def test_sha256_fails_closed_on_mismatch_missing_or_malformed(self):
        ok, reason, actual = main_macos.verify_file_sha256(self.sample_path, "0" * 64)
        self.assertFalse(ok)
        self.assertEqual(reason, "sha256_mismatch")
        self.assertEqual(actual, self.expected_sha)

        for bad_hash in (None, "", "   ", "deadbeef", "g" * 64, self.expected_sha + "0"):
            with self.subTest(bad_hash=bad_hash):
                ok_bad, reason_bad, _ = main_macos.verify_file_sha256(self.sample_path, bad_hash)
                self.assertFalse(ok_bad)
                self.assertEqual(reason_bad, "missing_or_invalid_sha256")

        ok_missing, reason_missing, _ = main_macos.verify_file_sha256(
            os.path.join(self.tmp.name, "missing.zip"), self.expected_sha
        )
        self.assertFalse(ok_missing)
        self.assertEqual(reason_missing, "file_missing")

    def test_download_file_rejects_disallowed_url_and_bad_sha_without_network(self):
        out_path = os.path.join(self.tmp.name, "blocked.zip")
        with mock.patch.object(main_macos.requests, "Session") as mock_sess:
            self.assertFalse(
                main_macos.download_file(
                    "https://xiexievpn.com.evil.com/XieXieVPN-mac.zip",
                    out_path,
                    expected_sha256=self.expected_sha,
                )
            )
            self.assertFalse(
                main_macos.download_file(
                    "https://xiexievpn.com/cn/macos/XieXieVPN-mac.zip",
                    out_path,
                    expected_sha256="not-a-sha256",
                )
            )
            mock_sess.assert_not_called()

    def test_download_file_deletes_artifact_on_sha256_mismatch(self):
        out_path = os.path.join(self.tmp.name, "downloaded.zip")
        fake_sess = mock.MagicMock()

        probe_resp = mock.MagicMock(status_code=200, headers={})
        probe_resp.__enter__.return_value = probe_resp

        stream_resp = mock.MagicMock(
            status_code=200,
            headers={"Content-Length": str(len(self.sample_bytes))},
        )
        stream_resp.__enter__.return_value = stream_resp
        stream_resp.raise_for_status.return_value = None
        stream_resp.iter_content.return_value = [self.sample_bytes]

        # Calls: _resolve_download_url -> range probe -> attempt 0 stream -> attempt 1 stream
        fake_sess.get.side_effect = [probe_resp, probe_resp, stream_resp, stream_resp]

        with mock.patch.object(main_macos.requests, "Session", return_value=fake_sess), \
             mock.patch.object(main_macos.time, "sleep"):
            ok = main_macos.download_file(
                "https://xiexievpn.com/cn/macos/XieXieVPN-mac.zip",
                out_path,
                expected_sha256="0" * 64,
            )
        self.assertFalse(ok)
        self.assertFalse(os.path.exists(out_path))

    def test_show_update_dialog_fails_closed_without_sha256_or_untrusted_url(self):
        with mock.patch.object(main_macos, "is_updating", False), \
             mock.patch.object(main_macos, "messagebox") as mock_mb, \
             mock.patch.object(main_macos, "download_and_replace") as mock_dl, \
             mock.patch.object(main_macos, "_exit_for_mandatory_update") as mock_exit:
            main_macos.show_update_dialog({
                "version": "9.9.9",
                "downloadUrl": "https://xiexievpn.com/cn/macos/XieXieVPN-mac.zip",
                "updateType": "force",
            })
            mock_dl.assert_not_called()
            mock_mb.showerror.assert_called_once()
            mock_exit.assert_called_once()

            mock_mb.reset_mock()
            mock_exit.reset_mock()
            main_macos.show_update_dialog({
                "version": "9.9.9",
                "downloadUrl": "https://xiexievpn.com.evil.com/XieXieVPN-mac.zip",
                "sha256": self.expected_sha,
                "updateType": "force",
            })
            mock_dl.assert_not_called()
            mock_mb.showerror.assert_called_once()
            mock_exit.assert_called_once()

    def test_force_update_gate_exits_on_decline_and_downloads_on_accept(self):
        manifest = {
            "version": "9.9.9",
            "downloadUrl": "https://xiexievpn.com/cn/macos/XieXieVPN-mac.zip",
            "sha256": self.expected_sha,
            "updateType": "force",
            "releaseNotes": "Mandatory macOS security update",
        }
        with mock.patch.object(main_macos, "is_updating", False), \
             mock.patch.object(main_macos, "messagebox") as mock_mb, \
             mock.patch.object(main_macos, "download_and_replace") as mock_dl, \
             mock.patch.object(main_macos, "_exit_for_mandatory_update") as mock_exit:
            # Declining a force update cleanly exits the outdated app.
            mock_mb.askyesno.return_value = False
            main_macos.show_update_dialog(manifest)
            mock_mb.askyesno.assert_called_once()
            mock_dl.assert_not_called()
            mock_exit.assert_called_once()

            # Accepting a force update calls download_and_replace with sha256 and is_force=True.
            mock_mb.reset_mock()
            mock_exit.reset_mock()
            mock_mb.askyesno.return_value = True
            main_macos.show_update_dialog(manifest)
            mock_dl.assert_called_once_with(manifest["downloadUrl"], self.expected_sha, is_force=True)
            mock_exit.assert_not_called()

            # Declining an optional update does NOT exit.
            mock_mb.reset_mock()
            mock_dl.reset_mock()
            mock_exit.reset_mock()
            mock_mb.askyesno.return_value = False
            main_macos.show_update_dialog(dict(manifest, updateType="optional"))
            mock_dl.assert_not_called()
            mock_exit.assert_not_called()

    def test_download_and_replace_fails_closed_on_force_update(self):
        with mock.patch.object(main_macos, "messagebox") as mock_mb, \
             mock.patch.object(main_macos, "_exit_for_mandatory_update") as mock_exit:
            main_macos.download_and_replace("http://xiexievpn.com/cn/macos/XieXieVPN-mac.zip", self.expected_sha, is_force=True)
            mock_mb.showerror.assert_called_once()
            mock_exit.assert_called_once()

            mock_mb.reset_mock()
            mock_exit.reset_mock()
            main_macos.download_and_replace("https://xiexievpn.com/cn/macos/XieXieVPN-mac.zip", "", is_force=True)
            mock_mb.showerror.assert_called_once()
            mock_exit.assert_called_once()

    def test_safe_extract_zip_blocks_zip_slip(self):
        bad_zip = os.path.join(self.tmp.name, "slip.zip")
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("../escape.txt", "pwned")
        out_dir = os.path.join(self.tmp.name, "extract")
        os.makedirs(out_dir, exist_ok=True)
        with self.assertRaises(RuntimeError):
            main_macos._safe_extract_zip(bad_zip, out_dir)


class TestMacVersionAndPackagingContract(unittest.TestCase):
    def test_tongbu_current_version_regex_and_branding_contract(self):
        with open(os.path.join(MAC_DIR, "main_macos.py"), "r", encoding="utf-8") as f:
            main_src = f.read()
        # Exact regex used by tongbu-cli/macBuild.js (readMacVersion / bumpMacVersion)
        m = re.search(r'(CURRENT_VERSION\s*=\s*["\'])([^"\']+)(["\'])', main_src)
        self.assertIsNotNone(m)
        parts = m.group(2).split(".")
        self.assertGreaterEqual(len(parts), 3)
        self.assertTrue(all(p.isdigit() for p in parts))

        wf_path = os.path.join(MAC_DIR, ".github", "workflows", "pyinstaller-macos.yml")
        with open(wf_path, "r", encoding="utf-8") as f:
            wf_src = f.read()
        self.assertNotIn("谢谢网络加速器", wf_src)
        self.assertIn("XiexieVPN.app", wf_src)
        self.assertIn("XieXieVPN-mac.zip", wf_src)
        self.assertIn("SHA256SUMS.txt", wf_src)
        self.assertIn("actions/attest@v4", wf_src)
        self.assertIn("name: xiexievpn-macos", wf_src)
        self.assertIn("--noupx", wf_src)
        self.assertIn("python3 -m unittest discover -s tests -v", wf_src)


if __name__ == "__main__":
    unittest.main()
