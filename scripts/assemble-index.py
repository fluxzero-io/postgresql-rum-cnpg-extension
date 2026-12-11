"""Combine the tested Buildx exports without rewriting their manifests or attestations."""

import hashlib
import json
import sys
import tarfile
from pathlib import Path

INDEX = "application/vnd.oci.image.index.v1+json"


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def read_export(work, arch, blobs):
    tested = (work / f"{arch}.digest").read_text().strip()
    with tarfile.open(work / f"{arch}.tar") as archive:
        def read(descriptor):
            name = descriptor["digest"]
            data = archive.extractfile("blobs/" + name.replace(":", "/")).read()
            if digest(data) != name or len(data) != descriptor["size"]:
                sys.exit(f"Corrupt OCI blob {name}")
            blobs[name] = data
            return data

        (root,) = json.load(archive.extractfile("index.json"))["manifests"]
        manifests = json.loads(read(root))["manifests"]
        del blobs[root["digest"]]  # Replace the per-platform index with one combined index.
        if len(manifests) != 2 or tested not in {m["digest"] for m in manifests}:
            sys.exit(f"Expected tested manifest {tested} and its attestation for linux/{arch}")
        image, attestation = sorted(manifests, key=lambda m: m["digest"] != tested)
        if image["platform"]["os"] != "linux" or image["platform"]["architecture"] != arch:
            sys.exit(f"Expected linux/{arch} for tested manifest {tested}")
        if attestation["annotations"]["vnd.docker.reference.digest"] != tested:
            sys.exit(f"Unmatched attestation for {tested}")
        predicates = set()
        for descriptor in manifests:
            manifest = json.loads(read(descriptor))
            read(manifest["config"])
            for layer in manifest["layers"]:
                data = read(layer)
                if descriptor == attestation:
                    statement = json.loads(data)
                    subjects = {"sha256:" + s["digest"]["sha256"] for s in statement["subject"]}
                    if tested not in subjects:
                        sys.exit(f"Wrong attestation subject for {tested}")
                    predicates.add(statement["predicateType"])
        if "https://spdx.dev/Document" not in predicates or not any(
            p.startswith("https://slsa.dev/provenance/") for p in predicates
        ):
            sys.exit(f"Missing SBOM or provenance for {tested}")
        print(f"linux/{arch} {tested}")
        return manifests


def main(work, output, architectures):
    blobs = {}
    manifests = []
    for arch in architectures:
        manifests.extend(read_export(work, arch, blobs))
    index = {"schemaVersion": 2, "mediaType": INDEX, "manifests": manifests}
    data = json.dumps(index, separators=(",", ":")).encode()
    blobs[digest(data)] = data

    output.mkdir()
    (output / "blobs/sha256").mkdir(parents=True)
    for name, blob in blobs.items():
        (output / "blobs" / name.replace(":", "/")).write_bytes(blob)
    (output / "oci-layout").write_text('{"imageLayoutVersion":"1.0.0"}')
    root = {"mediaType": INDEX, "digest": digest(data), "size": len(data)}
    (output / "index.json").write_text(json.dumps({"schemaVersion": 2, "manifests": [root]}))
    print(f"OCI index {digest(data)} in {output}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
