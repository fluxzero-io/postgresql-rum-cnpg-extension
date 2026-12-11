"""Construct small OCI indexes with real descriptors and attestation subjects."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import oci
import release


class Index(unittest.TestCase):
    def setUp(self):
        self.blobs = {}
        self.index = {"schemaVersion": 2, "mediaType": oci.INDEX, "manifests": []}

    def blob(self, content):
        data = json.dumps(content).encode()
        digest = oci.digest(data)
        self.blobs[oci.blob_path(digest)] = data
        return dict(digest=digest, size=len(data))

    def platform(self, arch, *, wrong_subject=False, sbom=True, provenance=True):
        config = self.blob(dict(architecture=arch, os="linux", config={"Labels": {}}))
        manifest = self.blob(dict(schemaVersion=2, mediaType=oci.MANIFEST, config=config,
                                  layers=[self.blob("extension")]))
        manifest.update(mediaType=oci.MANIFEST, platform={"os": "linux", "architecture": arch})
        self.index["manifests"].append(manifest)
        subject = config if wrong_subject else manifest
        predicates = {}
        if sbom:
            predicates[oci.SPDX] = {"spdxVersion": "SPDX-2.3"}
        if provenance:
            predicates[oci.PROVENANCE] = {"buildDefinition": {"resolvedDependencies": []}}
        layers = [self.blob(dict(predicateType=k, predicate=v, subject=[
            {"digest": {"sha256": subject["digest"][7:]}}])) for k, v in predicates.items()]
        proof = self.blob(dict(schemaVersion=2, mediaType=oci.MANIFEST, config=self.blob({}), layers=layers))
        proof.update(mediaType=oci.MANIFEST, platform={"os": "unknown", "architecture": "unknown"},
                     annotations={"vnd.docker.reference.digest": manifest["digest"],
                                  "vnd.docker.reference.type": "attestation-manifest"})
        self.index["manifests"].append(proof)

    def verify(self, *arches):
        return oci.validate(self.index, self.blobs.__getitem__, arches)

    def test_exact_platform_set(self):
        self.platform("amd64")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.verify("amd64", "arm64")
        self.platform("arm64")
        images, proofs = self.verify("amd64", "arm64")
        self.assertEqual(len(images), 2)
        self.assertEqual(len(proofs), 2)
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            self.verify("amd64")
        self.index["manifests"].append(self.index["manifests"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.verify("amd64", "arm64")

    def test_corrupt_layer(self):
        self.platform("arm64")
        self.blobs[oci.blob_path(oci.digest(b'"extension"'))] = b'"tampered!"'
        with self.assertRaisesRegex(ValueError, "Corrupt"):
            self.verify("arm64")

    def test_wrong_attestation_subject(self):
        self.platform("amd64", wrong_subject=True)
        with self.assertRaisesRegex(ValueError, "subject"):
            self.verify("amd64")

    def test_missing_provenance(self):
        self.platform("amd64", provenance=False)
        with self.assertRaisesRegex(ValueError, "SLSA"):
            self.verify("amd64")

    def test_missing_sbom(self):
        self.platform("amd64", sbom=False)
        with self.assertRaisesRegex(ValueError, "SPDX"):
            self.verify("amd64")

    def test_source_mismatch(self):
        self.platform("amd64")
        self.platform("arm64")
        images, proofs = self.verify("amd64", "arm64")
        for _, labels in images.values():
            labels["org.opencontainers.image.source"] = "https://github.com/" + release.REPO
            labels["org.opencontainers.image.revision"] = "another commit"
        with patch.object(oci, "load", return_value=(images, proofs)):
            with self.assertRaisesRegex(ValueError, "revision"):
                release.release_info(None, release.TRIXIE, "index", "expected commit")
