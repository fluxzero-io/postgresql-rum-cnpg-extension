"""Exercise release transitions without credentials, network access or Docker."""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import oci
import release as r


SHA = "a" * 40
DIGEST = "sha256:" + "1" * 64
OTHER = "sha256:" + "2" * 64


class Publication(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.layout = Path(tmp.name) / "image"
        self.env = dict(line.split("=", 1) for line in r.tags(r.TRIXIE, "env").splitlines())
        self.tag = self.env["IMMUTABLE_TAG"]
        self.info = dict(index=DIGEST, tag=self.tag, source=SHA, target=r.TRIXIE,
                         operands=[], platforms={}, image="example", package="rum=1", sql="1.3", rum="1.3.15")
        self.registry = {}
        self.ref = self.release = self.fail_at = None
        self.immutable = True
        self.writes = []
        replacements = [
            patch.object(r, "registry_digest", self.registry.get),
            patch.object(r, "api", self.github),
            patch.object(r, "find_release", lambda tag: copy.deepcopy(self.release)),
            patch.object(r, "run", self.upload),
            patch.object(r, "tags", lambda target, mode: "\n".join(f"{k}={v}" for k, v in self.env.items())),
            patch.object(r.subprocess, "run", self.skopeo),
        ]
        for replacement in replacements:
            replacement.start()
            self.addCleanup(replacement.stop)

    def github(self, path, payload=None):
        if path.startswith("git/matching-refs/tags/"):
            return [] if not self.ref else [{"ref": "refs/tags/" + self.tag,
                                              "object": {"type": "commit", "sha": self.ref}}]
        if payload is not None:
            self.writes.append(path)
            if path == self.fail_at:
                raise RuntimeError("interrupted")
        if path == "releases":
            self.assertTrue(payload["draft"])
            self.release = dict(payload, id=1, assets=[], html_url="example")
        elif path == "git/refs":
            self.assertIsNone(self.ref)
            self.ref = payload["sha"]
        else:
            self.assertEqual(path, "releases/1")
            if payload:
                self.assertEqual(self.registry[self.tag], self.info["index"])
                self.release.update(payload, immutable=self.immutable)
        return copy.deepcopy(self.release)

    def upload(self, *args):
        self.assertEqual(args[:2], ("gh", "api"))
        self.assertIn("/releases/1/assets?name=release.json", args[2])
        self.assertTrue(self.release["draft"])
        self.assertFalse(self.release["assets"])
        self.writes.append("asset")
        data = args[-1].read_bytes()
        self.assertEqual(json.loads(data), self.info)
        self.release["assets"].append(dict(name="release.json", state="uploaded", digest=oci.digest(data)))

    def skopeo(self, args, check):
        self.assertTrue(check)
        self.assertEqual(args[:5], ["skopeo", "copy", "--all", "--preserve-digests", f"oci:{self.layout}"])
        tag = args[5].split(":")[-1]
        if self.fail_at == tag:
            raise RuntimeError("interrupted")
        if tag != self.tag:
            self.assertTrue(self.release["immutable"] and not self.release["draft"])
        self.writes.append(tag)
        self.registry[tag] = DIGEST

    def publish(self):
        r.publish(self.layout, self.info)

    def test_promote_then_retry_is_idempotent(self):
        self.registry[self.env["ROLLING_TAG"]] = OTHER
        self.publish()
        self.assertEqual(self.writes, ["releases", "asset", "git/refs", self.tag, "releases/1",
                                       self.env["UPSTREAM_TAG"], self.env["ROLLING_TAG"]])
        self.assertEqual(set(self.registry.values()), {DIGEST})
        self.writes.clear()
        self.publish()
        self.assertEqual(self.writes, [])

    def test_legacy_record_never_writes_to_registry(self):
        self.tag = "1.3.15-pgdg11.2-pg18-bullseye"
        self.info.update(target=r.BULLSEYE, tag=self.tag, source=r.HISTORY["LEGACY_COMMIT"],
                         index=r.HISTORY["LEGACY_INDEX"])
        self.registry[self.tag] = self.info["index"]
        self.publish()
        self.assertEqual(self.ref, r.HISTORY["LEGACY_COMMIT"])
        self.assertEqual(self.release["make_latest"], "false")
        self.assertEqual(self.writes, ["releases", "asset", "git/refs", "releases/1"])

    def test_conflicts_before_any_writes(self):
        self.registry[self.tag] = OTHER
        with self.assertRaisesRegex(ValueError, "GHCR"):
            self.publish()
        self.registry.clear()
        self.ref = "b" * 40
        with self.assertRaisesRegex(ValueError, "Git tag"):
            self.publish()
        self.assertFalse(self.writes)

    def test_resume_after_tag_before_release(self):
        self.fail_at = "releases/1"
        with self.assertRaises(RuntimeError):
            self.publish()
        self.assertEqual(self.registry, {self.tag: DIGEST})
        self.writes.clear()
        self.fail_at = None
        self.publish()
        self.assertEqual(self.writes, ["releases/1", self.env["UPSTREAM_TAG"], self.env["ROLLING_TAG"]])

    def test_resume_after_release_before_last_alias(self):
        self.fail_at = self.env["ROLLING_TAG"]
        with self.assertRaises(RuntimeError):
            self.publish()
        self.fail_at = None
        self.writes.clear()
        self.publish()
        self.assertEqual(self.writes, [self.env["ROLLING_TAG"]])

    def test_digest_drift_after_copy_never_publishes_draft(self):
        def copy_wrong_image(args, check):
            self.registry[self.tag] = OTHER

        with patch.object(r.subprocess, "run", copy_wrong_image):
            with self.assertRaisesRegex(ValueError, "Registry digest mismatch"):
                self.publish()
        self.assertTrue(self.release["draft"])
        self.assertEqual(self.registry, {self.tag: OTHER})

    def test_damaged_published_release_never_repairs_itself(self):
        self.publish()
        self.writes.clear()
        del self.registry[self.tag]
        with self.assertRaisesRegex(ValueError, "not intact"):
            self.publish()
        self.assertFalse(self.writes)

    def test_tampered_draft_is_rejected(self):
        self.fail_at = "git/refs"
        with self.assertRaises(RuntimeError):
            self.publish()
        self.writes.clear()
        self.release["assets"][0]["digest"] = OTHER
        with self.assertRaisesRegex(ValueError, "release assets"):
            self.publish()
        self.release["body"] = "changed"
        with self.assertRaisesRegex(ValueError, "metadata"):
            self.publish()
        self.assertFalse(self.writes)

    def test_mutable_release_never_moves_aliases(self):
        self.immutable = False
        with self.assertRaisesRegex(ValueError, "immutable"):
            self.publish()
        self.assertEqual(self.registry, {self.tag: DIGEST})


class Guards(unittest.TestCase):
    @patch.dict(os.environ, GITHUB_REPOSITORY=r.REPO, GITHUB_REF="refs/heads/main",
                GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_SHA=SHA)
    @patch.object(r, "api")
    def test_only_qualified_main(self, api):
        head = {"object": {"sha": SHA}}
        run = dict(event="push", head_sha=SHA, head_branch="main", conclusion="success")
        api.side_effect = [head, {"workflow_runs": [run]}]
        r.check_main(SHA)
        for changes in (dict(event="pull_request"), dict(head_branch="other"),
                        dict(conclusion=None), dict(conclusion="failure"), dict(head_sha="other")):
            api.side_effect = [head, {"workflow_runs": [dict(run, **changes)]}]
            with self.assertRaises(ValueError):
                r.check_main(SHA)
        api.side_effect = [{"object": {"sha": "advanced"}}]
        with self.assertRaisesRegex(ValueError, "advanced"):
            r.check_main(SHA)
        with patch.dict(os.environ, GITHUB_EVENT_NAME="push"), self.assertRaises(ValueError):
            r.check_main(SHA)

    @patch.object(r, "run")
    @patch.object(r.subprocess, "run")
    def test_registry_failure_does_not_count_as_absence(self, inspect, run):
        for error in (b"denied", b"timeout", b"429", b"unrecognized response"):
            inspect.return_value = subprocess.CompletedProcess([], 1, stderr=error)
            with self.assertRaises(RuntimeError):
                r.registry_digest("tag")
        inspect.return_value = subprocess.CompletedProcess([], 1, stderr=b"error: manifest unknown\n")
        run.return_value = json.dumps(dict(Repository=r.IMAGE, Tags=["tag"]))
        with self.assertRaises(RuntimeError):
            r.registry_digest("tag")
        run.return_value = json.dumps(dict(Repository=r.IMAGE, Tags=[]))
        self.assertIsNone(r.registry_digest("tag"))
        inspect.return_value.stderr = b'level=fatal msg="reading manifest tag: manifest unknown"\n'
        self.assertIsNone(r.registry_digest("tag"))

    @patch.object(r, "registry_digest", return_value=OTHER)
    @patch.object(r, "tags", return_value="candidate-tag")
    @patch.object(r.subprocess, "run")
    def test_wrong_input_never_pulls(self, execute, tags, lookup):
        for digest in ("", "sha256:abc", "../file", DIGEST):
            with self.assertRaises(ValueError):
                r.fetch(Path("image"), r.TRIXIE, digest, SHA)
        with self.assertRaises(ValueError):
            r.fetch(Path("image"), r.BULLSEYE, DIGEST, SHA)
        execute.assert_not_called()

    @patch.object(r, "registry_digest", return_value=DIGEST)
    @patch.object(r, "tags", return_value="candidate-tag")
    @patch.object(r, "fetch")
    def test_candidate_retry_uses_the_same_digest(self, fetch, tags, lookup):
        r.candidate(Path("image"), SHA)
        fetch.assert_called_once_with(Path("image"), r.TRIXIE, DIGEST, SHA)

    @patch.object(r, "registry_digest", return_value=OTHER)
    def test_never_replace_a_candidate(self, lookup):
        with self.assertRaisesRegex(ValueError, "overwrite"):
            r.copy_tag(Path("image"), "candidate", DIGEST)

    @patch.object(r, "registry_digest", return_value=None)
    @patch.object(r, "git_target", return_value=SHA)
    @patch.object(r, "tags", side_effect=["candidate", "revision"])
    @patch.object(r.subprocess, "run")
    def test_preexisting_git_revision_blocks_candidate_build(self, execute, tags, ref, lookup):
        with self.assertRaisesRegex(ValueError, "already exists"):
            r.candidate(Path("image"), SHA)
        execute.assert_not_called()

    @patch.object(r, "registry_digest", return_value=None)
    @patch.object(r, "git_target", return_value=None)
    @patch.object(r, "find_release", return_value=None)
    @patch.object(r, "tags", side_effect=["candidate", "revision"])
    @patch.object(r, "release_info", return_value={"index": DIGEST})
    @patch.object(r, "check_main")
    @patch.object(r, "copy_tag")
    def test_fresh_candidate_only_stages_the_tested_index(self, copy_tag, check, info, tags,
                                                         find, ref, lookup):
        with tempfile.TemporaryDirectory() as work:
            layout = Path(work) / "image"

            def qualify(args, **kwargs):
                self.assertEqual(args, ["./scripts/qualify.sh", "versions/pg18-trixie.env", layout])
                layout.mkdir()
                (layout / "index.json").write_text(json.dumps({"manifests": [{"digest": DIGEST}]}))

            with patch.object(r.subprocess, "run", qualify):
                self.assertEqual(r.candidate(layout, SHA), {"index": DIGEST})
            info.assert_called_once_with(layout, r.TRIXIE, DIGEST, SHA)
            check.assert_called_once_with(SHA)
            copy_tag.assert_called_once_with(layout, "candidate", DIGEST)
