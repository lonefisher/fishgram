"""The beta test channel publishes one pinned test zip as a prerelease."""
from email.message import Message
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from urllib.request import BaseHandler
from urllib.response import addinfourl
import zipfile

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))


def _zip(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


def _scripted_responses(beta, steps, call):
    """Run call() with http_request's opener, and no network.

    steps are (status, header pairs, body) answers for successive HTTPS requests.
    """
    steps = list(steps)
    seen = []
    captured = {}

    class ScriptedHTTPS(BaseHandler):
        handler_order = 50

        def https_open(self, req):
            seen.append(req)
            if not steps:
                raise AssertionError("unexpected extra request")
            code, fields, body = steps.pop(0)
            headers = Message()
            for name, value in fields:
                headers[name] = value
            response = addinfourl(io.BytesIO(body), headers, req.full_url, code)
            response.msg = "scripted"
            return response

    real_build = beta.build_opener

    def build(*args, **kwargs):
        opener = real_build(*args, **kwargs)
        opener.add_handler(ScriptedHTTPS())
        captured["opener"] = opener
        captured["passed"] = args
        return opener

    with mock.patch.object(beta, "build_opener", build):
        result = call()
    return result, seen, captured


class BetaTestPackageTests(unittest.TestCase):
    def module(self):
        import publish_beta_test_package
        return publish_beta_test_package

    def test_committed_pin_locks_the_reviewed_test_package(self):
        beta = self.module()
        pin = beta.load_pin(TOOLS.parent)
        self.assertEqual(pin["artifactSha256"], beta.LOCK["artifactSha256"])
        self.assertEqual(pin["artifactSize"], 394830942)
        self.assertEqual(pin["runId"], 51781421388)
        self.assertEqual(pin["sourceCommit"], "b44ac9326084f51d6812efe58cb9cf8328be1933")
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
        newer["displayedVersion"] = "7.4.7-r14"
        newer["version"] = "7.4.7-r15-beta"
        newer["tag"] = "v7.4.7-r15-beta"
        newer["asset"] = "FishGram-7.4.7-r15-beta-windows-x64.zip"
        with self.assertRaisesRegex(ValueError, "displayed"):
            beta.assert_lock(newer)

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

    def test_windows_authenticode_child_env_drops_psmodulepath_and_keeps_nvidia_gate(self):
        beta = self.module()
        body = json.dumps({
            "status": "Valid",
            "subject": "CN=NVIDIA Corporation, O=NVIDIA Corporation",
            "issuer": "CN=DigiCert Trusted G4 Code Signing RSA4096 SHA384 2021 CA1",
        }).encode()
        completed = mock.Mock(returncode=0, stdout=body, stderr=b"")
        with mock.patch.object(beta.os, "name", "nt"), \
                mock.patch.dict(beta.os.environ, {"PSModulePath": r"C:\Program Files\PowerShell\7\Modules"}), \
                mock.patch.object(beta.subprocess, "run", return_value=completed) as run:
            report = beta.windows_authenticode(Path("nvngx_dlssnr.dll"))
        child = run.call_args.kwargs["env"]
        self.assertFalse(any(key.lower() == "psmodulepath" for key in child))
        self.assertEqual(child["FISHGRAM_SIGN_PATH"], str(Path("nvngx_dlssnr.dll")))
        command = run.call_args.args[0]
        self.assertEqual(command[0], "powershell.exe")
        script = command[-1]
        self.assertIn("$null -eq $sig", script)
        self.assertIn("exit 1", script)
        self.assertEqual(report["status"], "Valid")
        self.assertIn("NVIDIA", report["subject"].upper())
        beta.assert_nvngx_signature(report)
        not_signed = json.dumps({"status": "NotSigned", "subject": "", "issuer": ""}).encode()
        with mock.patch.object(beta.os, "name", "nt"), \
                mock.patch.object(beta.subprocess, "run", return_value=mock.Mock(
                    returncode=0, stdout=not_signed, stderr=b"")):
            report = beta.windows_authenticode(Path("nvngx_dlssnr.dll"))
        self.assertEqual(report["status"], "NotSigned")
        with self.assertRaisesRegex(ValueError, "Not publishing"):
            beta.assert_nvngx_signature(report)

    def test_windows_authenticode_rejects_nonzero_or_empty_output_with_stderr_snippet(self):
        beta = self.module()
        stderr = (
            "Get-AuthenticodeSignature : The module could not be loaded.\n"
            "line-2\nline-3\nline-4\nline-5\n"
            "line-6 should not be included\n"
        ).encode()
        cases = (
            mock.Mock(returncode=1, stdout=b"", stderr=stderr),
            mock.Mock(returncode=0, stdout=b"\n", stderr=stderr),
            mock.Mock(returncode=1, stdout=b"", stderr=(b"module could not be loaded " + b"x" * 800)),
        )
        for index, completed in enumerate(cases):
            with self.subTest(index=index, returncode=completed.returncode):
                with mock.patch.object(beta.os, "name", "nt"), \
                        mock.patch.dict(beta.os.environ, {"PSModulePath": "pwsh-modules"}), \
                        mock.patch.object(beta.subprocess, "run", return_value=completed):
                    with self.assertRaises(ValueError) as raised:
                        beta.windows_authenticode(Path("nvngx_dlssnr.dll"))
                message = str(raised.exception)
                self.assertIn("could not be loaded", message)
                self.assertIn("Not publishing", message)
                self.assertNotIn("line-6", message)
                self.assertNotIn("x" * 600, message)
                self.assertLess(len(message), 800)
                if b"line-5" in completed.stderr:
                    self.assertIn("line-5", message)

    @unittest.skipUnless(os.name == "nt", "Authenticode probe runs in Windows PowerShell 5.1")
    def test_windows_authenticode_runs_when_parent_has_pwsh_module_path(self):
        beta = self.module()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nvngx_dlssnr.dll"
            path.write_bytes(b"MZ" + b"\x00" * 64)
            with mock.patch.dict(os.environ, {"PSModulePath": r"C:\Program Files\PowerShell\7\Modules"}):
                report = beta.windows_authenticode(path)
        self.assertTrue(report["status"])
        with self.assertRaisesRegex(ValueError, "Not publishing"):
            beta.assert_nvngx_signature(report)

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
        supplied = os.environ.get("FISHGRAM_TEST_ARTIFACT")
        path = Path(supplied or "/tmp/fishgram-beta-inspect/fishgram-windows-test.zip")
        if not supplied and not path.is_file():
            self.skipTest("local artifact copy is not on this runner")
        pin = beta.load_pin(TOOLS.parent)
        files = beta.verify_zip(path.read_bytes(), pin)
        beta.assert_displayed_version(files["Telegram.exe"], "7.4.7-r14")
        with self.assertRaises(ValueError):
            beta.assert_displayed_version(files["Telegram.exe"], "7.4.7-r12")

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
            self.assertEqual(api.create_release.call_args.args[0], "v7.4.7-r14-beta")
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
        self.assertEqual(manifest["persist"], "FishGramBetaData")
        self.assertIn("v7.4.7-r12-beta", beta.IMMUTABLE_TAGS)
        self.assertIn('-workdir "%~dp0FishGramBetaData"', "\n".join(manifest["pre_install"]))
        for key in ("bin", "shortcuts"):
            for auto in (False, True):
                broken = json.loads(json.dumps(manifest))
                entry = (broken["autoupdate"] if auto else broken)[key][0]
                self.assertEqual(entry[2], '-workdir "$persist_dir\\FishGramBetaData"')
                entry[2] = '-workdir "$persist_dir\\FishGramData"'
                with self.assertRaises(ValueError):
                    beta.validate_scoop_manifest(broken, pin)
        self.assertIn("v7.4.7-r14-beta", manifest["architecture"]["64bit"]["url"])
        self.assertTrue(manifest["architecture"]["64bit"]["url"].endswith("FishGram-7.4.7-r14-beta-windows-x64.zip"))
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

    def _artifact_url(self):
        return "https://api.github.com/repos/lonefisher/tdesktop/actions/artifacts/1/zip"

    def test_http_request_opener_has_only_the_guard_redirect(self):
        beta = self.module()
        result, _seen, captured = _scripted_responses(
            beta, [(200, [], b"zip-bytes")],
            lambda: beta.http_request("GET", self._artifact_url(), {}, timeout=5))
        self.assertEqual(result, (200, b"zip-bytes", "api.github.com"))
        opener = captured["opener"]
        redirects = [handler for handler in opener.handlers if isinstance(handler, beta.HTTPRedirectHandler)]
        self.assertEqual([type(handler).__name__ for handler in redirects], ["Guard"])
        self.assertEqual(captured["passed"], (redirects[0],))
        self.assertIs(redirects[0].redirect_request, beta._redirect)
        for code in (301, 302, 303, 307, 308):
            chain = opener.handle_error["http"][code]
            self.assertEqual(chain, redirects)

    def test_blob_redirect_strips_authorization(self):
        beta = self.module()
        token = "super-secret-token"
        location = "https://productionresultssa9.blob.core.windows.net/zip?sig=secret-query"
        result, seen, _captured = _scripted_responses(beta, [
            (302, [("Location", location)], b""),
            (200, [], b"zip-bytes"),
        ], lambda: beta.http_request("GET", self._artifact_url(), {
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "User-Agent": "FishGram-beta-test-publisher",
        }, timeout=5))
        self.assertEqual(result[0], 200)
        self.assertEqual(result[1], b"zip-bytes")
        self.assertEqual(result[2], "productionresultssa9.blob.core.windows.net")
        self.assertNotIn("secret-query", result[2])
        self.assertEqual(len(seen), 2)
        self.assertIn(token, seen[0].get_header("Authorization") or "")
        redirected = seen[1]
        self.assertIn("productionresultssa9.blob.core.windows.net", redirected.host)
        self.assertFalse(redirected.has_header("Authorization"))
        self.assertIsNone(redirected.get_header("Authorization"))
        forwarded = " ".join(str(value) for _name, value in redirected.header_items())
        self.assertNotIn(token, forwarded)
        self.assertNotIn("secret-query", forwarded)

    def test_redirect_to_unlisted_host_is_rejected(self):
        beta = self.module()
        token = "super-secret-token"
        location = "https://evil.example/archive.zip?sig=secret-query"
        with self.assertRaises(beta.Reject) as caught:
            _scripted_responses(beta, [(302, [("Location", location)], b"")],
                               lambda: beta.http_request("GET", self._artifact_url(), {
                                   "Authorization": "Bearer " + token,
                               }, timeout=5))
        message = str(caught.exception)
        self.assertEqual(message, "Artifact redirect host was rejected.")
        self.assertNotIn("secret-query", message)
        self.assertNotIn(token, message)
        self.assertNotIn("evil.example", message)

    def test_failed_pinned_download_names_status_and_host(self):
        beta = self.module()
        pin = {"sourceRepository": "lonefisher/tdesktop", "artifactId": 17856823093}
        token = "super-secret-token"
        env = {"TDESKTOP_ACTIONS_TOKEN": token, "PRODUCT_GITHUB_APP_TOKEN": "product-token"}
        api_body = (
            b'{"message":"Resource not accessible by integration",'
            b'"documentation_url":"https://docs.github.com/rest","token":"super-secret-token"}'
        )
        with mock.patch.dict(os.environ, env):
            with self.assertRaises(beta.Reject) as caught:
                _scripted_responses(beta, [(403, [], api_body)], lambda: beta.download_artifact(pin))
        message = str(caught.exception)
        self.assertEqual(message, "Pinned artifact download failed (HTTP 403 from api.github.com).")
        self.assertNotIn(token, message)
        self.assertNotIn("documentation_url", message)
        self.assertNotIn("docs.github.com", message)
        self.assertNotIn("Resource not accessible", message)

        location = "https://productionresultssa9.blob.core.windows.net/zip?sig=secret-query"
        blob_body = b"<Error><Code>AuthenticationFailed</Code><Message>secret-query</Message></Error>"
        with mock.patch.dict(os.environ, env):
            with self.assertRaises(beta.Reject) as caught:
                _scripted_responses(beta, [
                    (302, [("Location", location)], b""),
                    (400, [], blob_body),
                ], lambda: beta.download_artifact(pin))
        message = str(caught.exception)
        self.assertEqual(
            message,
            "Pinned artifact download failed (HTTP 400 from productionresultssa9.blob.core.windows.net).",
        )
        self.assertNotIn("secret-query", message)
        self.assertNotIn(token, message)
        self.assertNotIn("AuthenticationFailed", message)
        self.assertNotIn("?", message)
