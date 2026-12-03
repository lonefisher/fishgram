"""The beta test channel publishes one pinned test zip as a prerelease."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))


def _zip(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


class BetaTestPackageTests(unittest.TestCase):
    def module(self):
        import publish_beta_test_package
        return publish_beta_test_package

    def test_committed_pin_locks_the_reviewed_test_package(self):
        beta = self.module()
        pin = beta.load_pin(TOOLS.parent)
        self.assertEqual(pin["artifactSha256"], beta.LOCK["artifactSha256"])
        self.assertEqual(pin["artifactSize"], 390347055)
        self.assertEqual(pin["runId"], 45976035500)
        self.assertEqual(pin["sourceCommit"], "16fed15a0a08365d9961edb0f399110c777a2ddd")
        self.assertEqual(pin["identity"], "test")
        self.assertFalse(pin["productCandidate"])
        self.assertTrue(pin["tag"].endswith("-beta"))
        self.assertIn("-beta-windows-x64.zip", pin["asset"])
        self.assertEqual(set(beta.LOCK["dlls"]), {
            "vfx/NVVideoEffects.dll", "vfx/NVCVImage.dll", "vfx/nvVFXVideoFrameGeneration.dll",
            "vfx/nvngxruntime.dll", "vfx/cudart64_12.dll", "ngx/nvngx_dlssnr.dll",
        })
        self.assertEqual(beta.LOCK["dlls"]["ngx/nvngx_dlssnr.dll"], beta.LOCK["nvngxSha256"])
        changed = json.loads(json.dumps(pin))
        changed["artifactSha256"] = "0" * 64
        with self.assertRaises(ValueError):
            beta.assert_lock(changed)
        changed = json.loads(json.dumps(pin))
        changed["tag"] = "v7.4.2-r13-beta"
        with self.assertRaises(ValueError):
            beta.assert_lock(changed)
        newer = json.loads(json.dumps(pin))
        newer["displayedVersion"] = "7.4.4-r12"
        newer["version"] = "7.4.4-r14-beta"
        newer["tag"] = "v7.4.4-r14-beta"
        newer["asset"] = "FishGram-7.4.4-r14-beta-windows-x64.zip"
        with self.assertRaisesRegex(ValueError, "displayed"):
            beta.assert_lock(newer)
        exe = Path("/tmp/fishgram-beta-inspect/Telegram.exe")
        if exe.is_file():
            beta.assert_displayed_version(exe.read_bytes(), "7.4.4-r12")
            with self.assertRaises(ValueError):
                beta.assert_displayed_version(exe.read_bytes(), "7.4.4-r14")

    def test_nvngx_signature_gate_accepts_only_valid_nvidia_subject(self):
        beta = self.module()
        beta.assert_nvngx_signature({
            "status": "Valid",
            "subject": "CN=NVIDIA Corporation, O=NVIDIA Corporation",
            "issuer": "CN=DigiCert Trusted G4 Code Signing RSA4096 SHA384 2021 CA1",
        })
        for report in (
            {"status": "NotSigned", "subject": "CN=NVIDIA Corporation"},
            {"status": "Valid", "subject": "CN=Contoso"},
            {"status": "Valid", "subject": "", "issuer": "CN=NVIDIA Corporation"},
        ):
            with self.assertRaisesRegex(ValueError, "Not publishing"):
                beta.assert_nvngx_signature(report)
        calls = []
        def probe(path):
            calls.append(path.name)
            if path.name == "nvngx_dlssnr.dll":
                return {"status": "NotSigned", "subject": "CN=NVIDIA Corporation", "issuer": ""}
            return {"status": "NotSigned", "subject": "", "issuer": ""}
        payload = b"MZ" + b"\x00" * 16
        files = {name: payload for name in ["ngx/nvngx_dlssnr.dll", *beta.LOCK["dlls"]]}
        with self.assertRaisesRegex(ValueError, "Not publishing"):
            beta.collect_signatures(files, probe)
        self.assertEqual(calls, ["nvngx_dlssnr.dll"])

    def test_zip_hash_layout_launcher_and_dll_allowlist(self):
        beta = self.module()
        dll_sha = hashlib.sha256(b"dll").hexdigest()
        entries = {
            "Telegram.exe": b"program",
            "Start-FishGram.cmd": beta.LAUNCHER.encode("ascii"),
            "FishGramData/PORTABLE.txt": b"Portable data for this test.\r\nDo not use %APPDATA%\\FishGram.\r\n",
            "THIRD_PARTY_NVIDIA.txt": f"vfx\\NVVideoEffects.dll\r\nsha256: {dll_sha}\r\n".encode(),
            "vfx/NVVideoEffects.dll": b"dll",
        }
        data = _zip(entries)
        pin = {
            "artifactSize": len(data),
            "artifactSha256": hashlib.sha256(data).hexdigest(),
            "files": [{"path": name, "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
                       "role": "file"} for name, payload in entries.items()],
        }
        self.addCleanup(self._restore_lock, beta)
        beta.LOCK["dlls"] = {"vfx/NVVideoEffects.dll": dll_sha}
        beta.verify_zip(data, pin)
        pin["artifactSha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            beta.verify_zip(data, pin)
        pin["artifactSha256"] = hashlib.sha256(data).hexdigest()
        extra = dict(entries)
        extra["tdata/map0"] = b"account"
        extra_zip = _zip(extra)
        pin["artifactSize"] = len(extra_zip)
        pin["artifactSha256"] = hashlib.sha256(extra_zip).hexdigest()
        pin["files"].append({"path": "tdata/map0", "size": 7, "sha256": hashlib.sha256(b"account").hexdigest(), "role": "file"})
        with self.assertRaisesRegex(ValueError, "account"):
            beta.verify_zip(extra_zip, pin)
        traversal = _zip({"../Telegram.exe": b"bad"})
        bad = {"artifactSize": len(traversal), "artifactSha256": hashlib.sha256(traversal).hexdigest(),
               "files": [{"path": "../Telegram.exe", "size": 3, "sha256": hashlib.sha256(b"bad").hexdigest()}]}
        with self.assertRaises(ValueError):
            beta.verify_zip(traversal, bad)

    def _restore_lock(self, beta):
        beta.LOCK["dlls"] = {
            "vfx/NVVideoEffects.dll": "c6b042fc57bdb6bea88c9c52cb951582377d3f1643acf52a52d197195a1ea8f4",
            "vfx/NVCVImage.dll": "689a64586c804468127647b7ed24acc36a9a9780502ffe95ad11aa4fe3286a39",
            "vfx/nvVFXVideoFrameGeneration.dll": "270cf4fff9329908f9770d306cb51b910ee04323af5520cd02a98a2e22aba795",
            "vfx/nvngxruntime.dll": "d2dbd1993000a2eed2c7ad8cd417ffc738ea180003daacf190e737121869d637",
            "vfx/cudart64_12.dll": "663b5fe65aa6c654b8b085a879f49deb19f2cb033b8f2ff8dffd06cdefe0d1db",
            "ngx/nvngx_dlssnr.dll": "e16bcf15e16e13f527491cdf7845b2fe6521a738d8f7c9c721866a8496e1fc8e",
        }

    def test_real_artifact_when_a_local_copy_is_available(self):
        beta = self.module()
        path = Path("/tmp/fishgram-beta-inspect/fishgram-windows-test.zip")
        if not path.is_file():
            self.skipTest("local artifact copy is not on this runner")
        pin = beta.load_pin(TOOLS.parent)
        beta.verify_zip(path.read_bytes(), pin)

    def test_provenance_rejects_main_product_candidate_and_hash_drift(self):
        beta = self.module()
        pin = beta.load_pin(TOOLS.parent)
        run = {"id": pin["runId"], "path": pin["workflow"], "event": "pull_request", "conclusion": "success",
               "head_branch": pin["headBranch"], "head_sha": pin["sourceCommit"],
               "repository": {"full_name": "lonefisher/tdesktop"}}
        jobs = {"total_count": 1, "jobs": [{"name": "Source test identity compile", "conclusion": "success"}]}
        artifacts = {"total_count": 1, "artifacts": [{
            "name": pin["artifactName"], "id": pin["artifactId"], "expired": False,
            "size_in_bytes": pin["artifactSize"], "digest": "sha256:" + pin["artifactSha256"]}]}
        beta.verify_provenance(run, jobs, artifacts, pin)
        for change in ("workflow", "event", "branch", "sha", "digest", "job"):
            bad_run, bad_jobs, bad_artifacts = json.loads(json.dumps(run)), json.loads(json.dumps(jobs)), json.loads(json.dumps(artifacts))
            if change == "workflow":
                bad_run["path"] = ".github/workflows/product-candidate.yml"
            if change == "event":
                bad_run["event"] = "workflow_dispatch"
                bad_run["head_branch"] = "main"
            if change == "branch":
                bad_run["head_branch"] = "custom/main"
            if change == "sha":
                bad_run["head_sha"] = "b" * 40
            if change == "digest":
                bad_artifacts["artifacts"][0]["digest"] = "sha256:" + "0" * 64
            if change == "job":
                bad_jobs["jobs"][0]["name"] = "candidate"
            with self.subTest(change=change), self.assertRaises(ValueError):
                beta.verify_provenance(bad_run, bad_jobs, bad_artifacts, pin)

    def test_disabled_publication_does_not_prepare_or_write(self):
        beta = self.module()
        with mock.patch.object(beta, "prepare") as prepare:
            with self.assertRaises(ValueError):
                beta.publish(".", None, enabled=False)
            prepare.assert_not_called()

    def test_publish_is_prerelease_and_does_not_touch_source_or_latest(self):
        beta = self.module()
        context = {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/main",
                   "GITHUB_ENVIRONMENT": "release", "FISHGRAM_RELEASE_APPROVED": "1"}
        reviewed = "d" * 40
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "prepared"
            folder.mkdir()
            asset = b"verified test zip"
            plan = {"schema": 1, "kind": "fishgram-beta-test-plan", "published": False,
                    "reviewedCommit": reviewed, "tag": beta.LOCK["tag"], "version": beta.LOCK["version"],
                    "prerelease": True, "makeLatest": False, "sourceCommit": beta.LOCK["sourceCommit"],
                    "provenance": {"runId": beta.LOCK["runId"]},
                    "assets": [{"name": beta.LOCK["asset"], "size": len(asset),
                                "sha256": hashlib.sha256(asset).hexdigest()}]}
            (folder / beta.LOCK["asset"]).write_bytes(asset)
            (folder / "release-plan.json").write_bytes(beta.json_bytes(plan))
            def prepare(root, reviewed_commit, output, **kwargs):
                output.mkdir()
                for name in (beta.LOCK["asset"], "release-plan.json"):
                    (output / name).write_bytes((folder / name).read_bytes())
                return json.loads((output / "release-plan.json").read_text())
            api = mock.Mock()
            api.any_release_exists.return_value = False
            api.tag_exists.return_value = False
            api.release_exists.return_value = True
            api.release_prerelease.return_value = True
            api.non_prerelease_latest_tag.return_value = None
            api.tag_commit.return_value = reviewed
            api.download_asset.return_value = asset
            with mock.patch.dict("os.environ", context), mock.patch.object(beta, "prepare", side_effect=prepare):
                result = beta.publish(".", folder, enabled=True, api=api)
            self.assertEqual(result["sha256"], plan["assets"][0]["sha256"])
            self.assertTrue(result["prerelease"])
            self.assertFalse(result["makeLatest"])
            self.assertEqual(api.create_release.call_args.kwargs, {"prerelease": True, "make_latest": False})
            self.assertEqual(api.create_release.call_args.args[0], "v7.4.4-r12-beta")
            self.assertEqual(api.create_release.call_args.args[1], reviewed)
            calls = [call[0] for call in api.mock_calls]
            self.assertNotIn("verify_source_merged", calls)
            self.assertNotIn("create_source_tag", calls)
            self.assertLess(calls.index("create_release"), calls.index("upload_asset"))
            self.assertLess(calls.index("publish_release"), calls.index("download_asset"))

    def test_existing_release_historical_tag_and_latest_flag_fail_closed(self):
        beta = self.module()
        context = {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/main",
                   "GITHUB_ENVIRONMENT": "release", "FISHGRAM_RELEASE_APPROVED": "1"}
        for scenario in ("existing", "historical", "not-prerelease", "became-latest"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp) / "prepared"
                folder.mkdir()
                tag = "v7.4.2-r13-beta" if scenario == "historical" else beta.LOCK["tag"]
                plan = {"schema": 1, "kind": "fishgram-beta-test-plan", "reviewedCommit": "d" * 40,
                        "tag": tag, "version": beta.LOCK["version"], "prerelease": True, "makeLatest": False,
                        "sourceCommit": beta.LOCK["sourceCommit"], "provenance": {},
                        "assets": [{"name": beta.LOCK["asset"], "size": 1, "sha256": "a" * 64}]}
                (folder / "release-plan.json").write_bytes(beta.json_bytes(plan))
                (folder / beta.LOCK["asset"]).write_bytes(b"x")
                api = mock.Mock()
                api.any_release_exists.return_value = scenario == "existing"
                api.tag_exists.return_value = False
                api.release_exists.return_value = True
                api.release_prerelease.return_value = scenario != "not-prerelease"
                api.non_prerelease_latest_tag.return_value = beta.LOCK["tag"] if scenario == "became-latest" else None
                api.tag_commit.return_value = "d" * 40
                api.download_asset.return_value = b"x"
                def prepare(root, reviewed_commit, output, **kwargs):
                    output.mkdir()
                    for path in folder.iterdir():
                        (output / path.name).write_bytes(path.read_bytes())
                    return json.loads((output / "release-plan.json").read_text())
                with mock.patch.dict("os.environ", context), mock.patch.object(beta, "prepare", side_effect=prepare):
                    with self.assertRaises(ValueError):
                        beta.publish(".", folder, enabled=True, api=api)
                self.assertFalse((folder / "public-result.json").exists())
                if scenario in ("existing", "historical"):
                    api.create_release.assert_not_called()

    def test_scoop_manifest_is_isolated_from_fishgram(self):
        beta = self.module()
        pin = beta.load_pin(TOOLS.parent)
        manifest = beta.scoop_manifest(pin)
        beta.validate_scoop_manifest(manifest, pin)
        self.assertEqual(manifest["bin"][0][1], "fishgram-beta")
        self.assertNotEqual(manifest["shortcuts"][0][1], "Fishgram")
        self.assertEqual(manifest["persist"], "FishGramData")
        self.assertIn("v7.4.4-r12-beta", manifest["architecture"]["64bit"]["url"])
        self.assertTrue(manifest["architecture"]["64bit"]["url"].endswith("FishGram-7.4.4-r12-beta-windows-x64.zip"))
        self.assertNotIn("Remove-Item", json.dumps(manifest))
        broken = json.loads(json.dumps(manifest))
        broken["bin"][0][1] = "fishgram"
        with self.assertRaises(ValueError):
            beta.validate_scoop_manifest(broken, pin)
        broken = json.loads(json.dumps(manifest))
        broken["pre_install"].append("Remove-Item -Recurse FishGramData")
        with self.assertRaisesRegex(ValueError, "delete"):
            beta.validate_scoop_manifest(broken, pin)

    def test_workflow_stays_manual_and_read_only_until_approval(self):
        beta = self.module()
        workflow = (TOOLS.parent / ".github/workflows/publish-beta-test-package.yml").read_text()
        for text in ("workflow_dispatch:", "github.ref == 'refs/heads/main'", "environment: release",
                     "runs-on: windows-2022", "group: fishgram-publication", "contents: read",
                     "permission-actions: read", "default: false"):
            self.assertIn(text, workflow)
        self.assertNotIn("\n  pull_request:", workflow)
        self.assertNotIn("\n  push:", workflow)
        self.assertNotIn("ISSUER_PRIVATE_KEY", workflow)
        self.assertNotIn("permission-pages", workflow)
        self.assertNotIn("self-hosted", workflow)
        self.assertLess(workflow.index("permission-actions: read"), workflow.index("permission-contents: write"))
        self.assertLess(workflow.index("NVIDIA Authenticode without publishing"), workflow.index("permission-contents: write"))
        official = (TOOLS.parent / ".github/workflows/publish-beta-attachments.yml").read_text()
        self.assertIn("prerelease=False", (TOOLS.parent / "tools/publish_beta_attachments.py").read_text())
        self.assertIn("make_latest=True", (TOOLS.parent / "tools/publish_beta_attachments.py").read_text())
        self.assertIn("environment: release", official)
        beta.load_pin(TOOLS.parent)

    def test_latest_endpoint_does_not_treat_a_prerelease_as_latest(self):
        beta = self.module()
        from github_release_transport import GitHubReleaseTransport, TransportError
        def missing(method, url, headers, body, timeout):
            self.assertIn("/releases/latest", url)
            return 404, {}, b"{}"
        api = GitHubReleaseTransport(product_token="product", source_token="source", request=missing)
        self.assertIsNone(api.non_prerelease_latest_tag())
        def present(method, url, headers, body, timeout):
            return 200, {}, json.dumps({"tag_name": "v7.4.2-r13", "prerelease": False, "draft": False}).encode()
        api = GitHubReleaseTransport(product_token="product", source_token="source", request=present)
        self.assertEqual(api.non_prerelease_latest_tag(), "v7.4.2-r13")
        def bad(method, url, headers, body, timeout):
            return 200, {}, json.dumps({"tag_name": beta.LOCK["tag"], "prerelease": True, "draft": False}).encode()
        api = GitHubReleaseTransport(product_token="product", source_token="source", request=bad)
        with self.assertRaises(TransportError):
            api.non_prerelease_latest_tag()

    def test_redirect_guard_rejects_token_forwarding_hosts(self):
        beta = self.module()
        class Request:
            full_url = "https://api.github.com/repos/lonefisher/tdesktop/actions/artifacts/1/zip"
            def has_header(self, name):
                return False
            def remove_header(self, name):
                pass
        with self.assertRaises(ValueError):
            beta._redirect(Request(), None, 302, "found", {}, "https://evil.example/archive.zip")
