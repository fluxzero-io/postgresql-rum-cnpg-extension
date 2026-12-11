"""Validate Buildx exports and combine their unchanged manifests into one OCI index."""

import hashlib
import json
import re
import sys
import tarfile
from pathlib import Path

INDEX = "application/vnd.oci.image.index.v1+json"
MANIFEST = "application/vnd.oci.image.manifest.v1+json"
PROVENANCE = "https://slsa.dev/provenance/v1"
SPDX = "https://spdx.dev/Document"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def blob_path(name):
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", name), f"Invalid digest {name}")
    return "blobs/" + name.replace(":", "/")


def checked(read, descriptor):
    name = descriptor["digest"]
    data = read(blob_path(name))
    require(digest(data) == name and len(data) == descriptor["size"], f"Corrupt blob {name}")
    return data


def validate(index, read, architectures):
    """Match exactly one image and one SBOM/provenance manifest per platform."""
    require(index["mediaType"] == INDEX and index["schemaVersion"] == 2, "Expected OCI index")
    images, proofs = {}, {}
    for entry in index["manifests"]:
        require(entry["mediaType"] == MANIFEST, "Unexpected nested index")
        platform = entry["platform"]
        manifest = json.loads(checked(read, entry))
        require(manifest["mediaType"] == MANIFEST and manifest["schemaVersion"] == 2,
                "Expected OCI manifest")
        config = json.loads(checked(read, manifest["config"]))
        if platform["os"] == "linux":
            arch = platform["architecture"]
            require(arch in architectures and arch not in images, f"Unexpected or duplicate {arch}")
            require(config["architecture"] == arch and config["os"] == "linux", "Wrong image platform")
            require(manifest["layers"], "Empty extension image")
            for layer in manifest["layers"]:
                checked(read, layer)
            images[arch] = (entry["digest"], config["config"]["Labels"])
        else:
            require(platform["os"] == platform["architecture"] == "unknown",
                    "Unexpected platform for attestation")
            annotations = entry["annotations"]
            subject = annotations["vnd.docker.reference.digest"]
            require(annotations["vnd.docker.reference.type"] == "attestation-manifest"
                    and subject not in proofs, "Unexpected or duplicate attestation")
            require(manifest.get("subject", {}).get("digest", subject) == subject, "Wrong OCI subject")
            predicates = {}
            for layer in manifest["layers"]:
                statement = json.loads(checked(read, layer))
                subjects = {"sha256:" + s["digest"]["sha256"] for s in statement["subject"]}
                require(subjects == {subject}, "Wrong attestation subject")
                require(statement["predicateType"] not in predicates, "Duplicate attestation type")
                predicates[statement["predicateType"]] = statement["predicate"]
            require(predicates.get(SPDX, {}).get("spdxVersion"), "Missing SPDX SBOM")
            require(predicates.get(PROVENANCE, {}).get("buildDefinition"), "Missing SLSA v1 provenance")
            proofs[subject] = predicates

    require(set(images) == set(architectures), "Incomplete platform set")
    require(set(proofs) == {name for name, _ in images.values()}, "Missing or unrelated attestations")
    return images, proofs


def load(layout, expected, architectures):
    (root,) = json.loads((layout / "index.json").read_bytes())["manifests"]
    require(root["digest"] == expected, "Unexpected index digest")

    def read(path):
        return (layout / path).read_bytes()

    return validate(json.loads(checked(read, root)), read, architectures)


def assemble(work, output, architectures):
    blobs = {}
    index = {"schemaVersion": 2, "mediaType": INDEX, "manifests": []}
    for arch in architectures:
        tested = (work / f"{arch}.digest").read_text().strip()
        with tarfile.open(work / f"{arch}.tar") as archive:
            def read(path):
                blobs[path] = archive.extractfile(path).read()
                return blobs[path]

            (root,) = json.load(archive.extractfile("index.json"))["manifests"]
            export = json.loads(checked(read, root))
            images, _ = validate(export, read, [arch])
            require(images[arch][0] == tested, f"Untested export for linux/{arch}")
            print(f"linux/{arch} {tested}")
            index["manifests"].extend(export["manifests"])
            del blobs[blob_path(root["digest"])]

    data = json.dumps(index, separators=(",", ":")).encode()
    blobs[blob_path(digest(data))] = data
    output.mkdir()
    (output / "blobs/sha256").mkdir(parents=True)
    for path, blob in blobs.items():
        (output / path).write_bytes(blob)
    (output / "oci-layout").write_text('{"imageLayoutVersion":"1.0.0"}')
    root = {"mediaType": INDEX, "digest": digest(data), "size": len(data)}
    (output / "index.json").write_text(json.dumps({"schemaVersion": 2, "manifests": [root]}))
    print(f"OCI index {digest(data)} in {output}")


if __name__ == "__main__":
    assemble(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
