import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

import release as r


class Verification(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.meta = r.identity("a" * 40, None)
        self.exe, self.apk = [self.root / name for name in r.names(self.meta["version"])]
        self.exe.write_bytes(b"installer")
        with zipfile.ZipFile(self.apk, "w") as z:
            z.writestr("AndroidManifest.xml", "manifest")
            z.writestr("classes.dex", "code")
        self.record = dict(self.meta, run_id="17", run_attempt="1", windows_sha256=r.digest(self.exe),
                           windows_signed=False, apk_payload_sha256=r.apk_payload(self.apk),
                           model_inputs=r.PINS)
        self.run_info = dict(id=17, run_attempt=1, repository={"full_name": r.REPO},
                             head_repository={"full_name": r.REPO}, head_sha=self.meta["source_commit"],
                             path=".github/workflows/build.yml", event="push", head_branch="main",
                             conclusion="success")

    def test_tag_must_match_both_apps(self):
        with self.assertRaises(ValueError):
            r.versions("v0.0.0-invalid")

    def test_wrong_commit_or_model(self):
        for bad in [dict(source_commit="b" * 40), dict(model_inputs={}), dict(windows_signed=True)]:
            with self.assertRaises(ValueError):
                r.metadata(self.root, self.meta, self.record | bad)

    def test_installer_substitution(self):
        self.exe.write_bytes(b"replaced")
        with self.assertRaisesRegex(ValueError, "differs from CI"):
            r.metadata(self.root, self.meta, self.record)

    def test_apk_signing_and_resource_substitution(self):
        original = r.apk_payload(self.apk)
        with zipfile.ZipFile(self.apk, "a") as z:
            z.writestr("META-INF/CERT.RSA", "fixture")
        self.assertEqual(original, r.apk_payload(self.apk))
        with zipfile.ZipFile(self.apk, "a") as z:
            z.writestr("assets/added", "added data")
        self.assertNotEqual(original, r.apk_payload(self.apk))
        with patch.object(r, "windows"), patch.object(r, "android", return_value=r.apk_payload(self.apk)):
            with self.assertRaisesRegex(ValueError, "Signed APK contents"):
                r.verify(self.root, self.meta, self.record, create=True)
        self.assertFalse((self.root / "release.json").exists())

    def test_fork_failed_pr_wrong_workflow_or_commit(self):
        r.validate_run(self.run_info, self.meta, "17", "1")
        for bad in [dict(head_repository={"full_name": "someone/fork"}), dict(conclusion="failure"),
                    dict(event="pull_request"), dict(path=".github/workflows/unrelated.yml"),
                    dict(head_sha="c" * 40), dict(head_branch="unreviewed"), dict(id=18), dict(run_attempt=2)]:
            with self.assertRaises(ValueError):
                r.validate_run(self.run_info | bad, self.meta, "17", "1")

    def test_only_pinned_bootstrap_is_allowed_without_record(self):
        with self.assertRaisesRegex(ValueError, "verified CI"):
            r.verify(self.root, self.meta)

    def test_release_files_and_checksum_changes(self):
        with patch.object(r, "windows"), patch.object(r, "android", return_value=r.apk_payload(self.apk)):
            r.verify(self.root, self.meta, self.record, create=True)
            r.verify(self.root, self.meta, self.record)
            sums = self.root / "SHA256SUMS.txt"
            self.assertIn(hashlib.sha256(b"installer").hexdigest(), sums.read_text())
            sums.write_text("bad")
            with self.assertRaisesRegex(ValueError, "Checksum"):
                r.verify(self.root, self.meta, self.record)
            self.apk.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "metadata"):
                r.verify(self.root, self.meta, self.record)

    def test_wrong_certificate_rejected(self):
        info = f"package: name='{r.PACKAGE}' versionCode='15' versionName='0.4.5' sdkVersion:'26' targetSdkVersion:'35'"
        with patch.dict(r.os.environ, JAVA_HOME="jdk", ANDROID_HOME="sdk"), \
             patch.object(r.subprocess, "check_output", return_value=info), \
             patch.object(r.subprocess, "run") as verify:
            verify.return_value.returncode = 0
            verify.return_value.stdout = "Signer #1 certificate SHA-256 digest: " + "a" * 64
            with self.assertRaisesRegex(ValueError, "signature"):
                r.android(self.apk, "0.4.5", 15, True)
