"""Release one verified OCI index. Only the two explicit write commands can publish."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import oci
from oci import require

ROOT = Path(__file__).resolve().parents[1]
REPO = "fluxzero-io/postgresql-rum-cnpg-extension"
IMAGE = "ghcr.io/" + REPO
TRIXIE = "pg18-trixie"
BULLSEYE = "pg18-bullseye"
HISTORY = dict(line.split("=", 1) for line in (ROOT / "versions/bullseye-release.env")
               .read_text().splitlines() if line and not line.startswith("#"))


def run(*args, **kwargs):
    return subprocess.check_output(args, cwd=ROOT, **kwargs).decode().strip()


def tags(target, mode, arch="amd64"):
    return run("./scripts/image-tags.sh", f"versions/{target}.env", mode,
               env={**os.environ, "PLATFORM": f"linux/{arch}"})


def release_info(layout, target, expected, commit):
    """Derive the release record from the reviewed inputs and the actual image."""
    legacy = target == BULLSEYE
    if legacy:
        require(expected == HISTORY["LEGACY_INDEX"], "Wrong historical digest")
        commit = HISTORY["LEGACY_COMMIT"]
    arches = ["amd64"] if legacy else ["amd64", "arm64"]
    images, proofs = oci.load(layout, expected, arches)
    platforms = {}
    for arch in arches:
        env = dict(line.split("=", 1) for line in tags(target, "env", arch).splitlines())
        name, labels = images[arch]
        base = HISTORY["LEGACY_BASE"] if legacy else env["BASE_IMAGE"]
        require(env["IMAGE_REPOSITORY"] == IMAGE, "Wrong image repository")
        expected_labels = {
            "org.opencontainers.image.source": f"https://github.com/{REPO}",
            "org.opencontainers.image.revision": commit,
            "org.opencontainers.image.version": env["IMMUTABLE_TAG"],
            "io.cloudnativepg.image.base.pgmajor": env["PG_MAJOR"],
            "io.cloudnativepg.image.base.version": env["PG_VERSION"],
            "io.cloudnativepg.image.base.os": env["PG_DISTRO"],
            "io.cloudnativepg.image.sql.version": env["RUM_PACKAGE_VERSION"],
            "io.cloudnativepg.image.sql.package_sha256": env["RUM_PACKAGE_SHA256"],
        }
        if not legacy:
            expected_labels["io.fluxzero.rum.upstream-version"] = env["RUM_UPSTREAM_VERSION"]
            expected_labels["io.fluxzero.rum.extension-version"] = env["RUM_SQL_VERSION"]
        for key, value in expected_labels.items():
            require(labels.get(key) == value, f"Unexpected {key} for linux/{arch}")
        provenance = proofs[name][oci.PROVENANCE]
        deps = provenance["buildDefinition"]["resolvedDependencies"]
        require(any(dep["uri"].startswith("pkg:docker/ghcr.io/cloudnative-pg/postgresql@")
                    and dep["digest"].get("sha256") == base.split("@sha256:")[1] for dep in deps),
                f"Wrong PostgreSQL base for linux/{arch}")
        platforms[f"linux/{arch}"] = {"manifest": name, "package_sha256": env["RUM_PACKAGE_SHA256"]}

    return {
        "tag": env["IMMUTABLE_TAG"], "source": commit, "target": target,
        "image": f"{IMAGE}:{env['IMMUTABLE_TAG']}@{expected}", "index": expected,
        "package": env["RUM_PACKAGE"] + "=" + env["RUM_PACKAGE_VERSION"],
        "rum": env["RUM_UPSTREAM_VERSION"], "sql": env["RUM_SQL_VERSION"],
        "operands": [HISTORY["LEGACY_CONSUMER"], base] if legacy else [base],
        "platforms": platforms,
    }


def notes(info):
    legacy = info["target"] == BULLSEYE
    title = f"RUM {info['rum']} · {info['tag']}" + (" (legacy)" if legacy else "")
    if legacy:
        summary = ("Historical amd64 image from the PGDG archive. Bullseye no longer receives "
                   "PGDG updates. Existing image tags are unchanged.")
    else:
        summary = "One multi-platform extension image for amd64 and arm64. Use the tested operand below."
        if info["package"] == "postgresql-18-rum=1.3.15-2.pgdg13+1":
            summary += " PostgreSQL 18.6 cannot load this build."
    lines = [summary, "", "### CloudNativePG image reference", "", f"`{info['image']}`", "",
             f"Package `{info['package']}` · SQL extension `{info['sql']}` · "
             f"[Source](https://github.com/{REPO}/commit/{info['source']})", "",
             "### Tested PostgreSQL images", ""]
    lines.extend(f"- `{ref}`" for ref in info["operands"])
    lines += ["", "### Extension manifests", "", "| Platform | Manifest | PGDG package SHA-256 |",
              "| --- | --- | --- |"]
    for platform, item in info["platforms"].items():
        lines.append(f"| {platform} | `{item['manifest']}` | `{item['package_sha256']}` |")
    lines += ["", "The index includes an SPDX SBOM and SLSA provenance for each platform.",
              "The qualification covers a read-only image mount, extension creation, index use, "
              "writes and a PostgreSQL restart. Test upgrades with your existing data separately."]
    return title, "\n".join(lines)


def record(info):
    return (json.dumps(info, indent=2, sort_keys=True) + "\n").encode()


def registry_digest(tag):
    """Absence requires both a valid tag list and GHCR's explicit manifest-unknown response."""
    result = subprocess.run(["skopeo", "inspect", "--no-creds", "--raw", f"docker://{IMAGE}:{tag}"],
                            capture_output=True, check=False)
    if result.returncode == 0:
        return oci.digest(result.stdout)
    # Skopeo's log formatter may wrap the fatal message in double quotes.
    if result.stderr.rstrip().endswith((b": manifest unknown", b': manifest unknown"')):
        available = json.loads(run("skopeo", "list-tags", "--no-creds", "docker://" + IMAGE))
        if available["Repository"] == IMAGE and tag not in available["Tags"]:
            return None
    raise RuntimeError(f"Cannot determine state of {tag}: {result.stderr.decode()}")


def copy_tag(layout, tag, expected, *, alias=False):
    current = registry_digest(tag)
    if current == expected:
        return
    require(alias or current is None, f"Refusing to overwrite {tag} at {current}")
    subprocess.run(["skopeo", "copy", "--all", "--preserve-digests",
                    f"oci:{layout}", f"docker://{IMAGE}:{tag}"], check=True)
    require(registry_digest(tag) == expected, f"Registry digest mismatch for {tag}")


def fetch(layout, target, expected, commit):
    oci.blob_path(expected)
    if target == BULLSEYE:
        require(expected == HISTORY["LEGACY_INDEX"], "Wrong historical digest")
    tag = tags(target, "immutable-tag" if target == BULLSEYE else "candidate-tag")
    require(registry_digest(tag) == expected, f"{tag} does not match the requested digest")
    subprocess.run(["skopeo", "copy", "--src-no-creds", "--all", "--preserve-digests",
                    f"docker://{IMAGE}@{expected}", f"oci:{layout}"], check=True)
    return release_info(layout, target, expected, commit)


def candidate(layout, commit):
    tag = tags(TRIXIE, "candidate-tag")
    existing = registry_digest(tag)
    if existing:
        return fetch(layout, TRIXIE, existing, commit)
    revision = tags(TRIXIE, "immutable-tag")
    require(registry_digest(revision) is None and git_target(revision) is None
            and find_release(revision) is None,
            "Release already exists. Review whether a packaging revision is warranted.")
    subprocess.run(["./scripts/qualify.sh", f"versions/{TRIXIE}.env", layout], cwd=ROOT, check=True)
    expected = json.loads((layout / "index.json").read_bytes())["manifests"][0]["digest"]
    info = release_info(layout, TRIXIE, expected, commit)
    check_main(commit)
    copy_tag(layout, tag, expected)
    return info


def api(path, payload=None):
    command = ["gh", "api", f"repos/{REPO}/{path}"]
    if payload is None:
        return json.loads(run(*command))
    method = "PATCH" if path.startswith("releases/") else "POST"
    return json.loads(run(*command, "--method", method, "--input", "-", input=json.dumps(payload).encode()))


def check_main(commit):
    require(os.getenv("GITHUB_REPOSITORY") == REPO and os.getenv("GITHUB_REF") == "refs/heads/main"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and os.getenv("GITHUB_SHA") == commit, "Expected a manual dispatch from main")
    require(api("git/ref/heads/main")["object"]["sha"] == commit, "main has advanced")
    runs = api(f"actions/workflows/pull-requests.yml/runs?branch=main&head_sha={commit}&per_page=100")
    trusted = [r for r in runs["workflow_runs"] if r["event"] in ("push", "workflow_dispatch")
               and r["head_sha"] == commit and r["head_branch"] == "main"]
    require(trusted and trusted[0]["conclusion"] == "success", "The main qualification must pass first")


def git_target(tag):
    refs = api(f"git/matching-refs/tags/{tag}")
    for ref in refs:
        if ref["ref"] == "refs/tags/" + tag:
            require(ref["object"]["type"] == "commit", "Expected a lightweight release tag")
            return ref["object"]["sha"]
    return None


def find_release(tag):
    pages = json.loads(run("gh", "api", "--paginate", "--slurp",
                           f"repos/{REPO}/releases?per_page=100"))
    matches = [r for page in pages for r in page if r["tag_name"] == tag]
    require(len(matches) <= 1, "Multiple releases for this tag")
    return matches[0] if matches else None


def check_asset(release, info):
    assets = release["assets"]
    require(len(assets) == 1 and assets[0]["name"] == "release.json"
            and assets[0]["state"] == "uploaded" and assets[0]["digest"] == oci.digest(record(info)),
            "Conflicting or incomplete release assets")


def check_metadata(release, info):
    title, body = notes(info)
    require(release["tag_name"] == info["tag"] and release["name"] == title
            and release["body"].replace("\r\n", "\n") == body and not release["prerelease"],
            "Conflicting release metadata")
    if release["draft"]:
        require(release["target_commitish"] == info["source"], "Conflicting draft source")


def publish(layout, info):
    """Retry only matching state. Never replace a Git tag, release asset or package revision."""
    tag, expected, commit = info["tag"], info["index"], info["source"]
    legacy = info["target"] == BULLSEYE
    current = registry_digest(tag)
    require(current == expected or (not legacy and current is None), "Conflicting GHCR release tag")
    ref = git_target(tag)
    require(ref is None or ref == commit, "Conflicting Git tag")
    release = find_release(tag)
    if release:
        check_metadata(release, info)
        if not release["draft"]:
            require(ref == commit and current == expected and release["immutable"],
                    "Published release is not intact")
        if release["assets"] or not release["draft"]:
            check_asset(release, info)
    else:
        title, body = notes(info)
        release = api("releases", {"tag_name": tag, "target_commitish": commit, "name": title,
                                   "body": body, "draft": True, "prerelease": False})
        require(release["draft"], "Expected a draft")
        check_metadata(release, info)
    path = f"releases/{release['id']}"
    if release["draft"]:
        if not release["assets"]:
            url = f"https://uploads.github.com/repos/{REPO}/{path}/assets?name=release.json"
            asset = layout.parent / "release.json"
            asset.write_bytes(record(info))
            run("gh", "api", url, "--method", "POST", "-H", "Content-Type: application/json",
                "--input", asset)
        draft = api(path)
        require(draft["draft"], "Draft was published concurrently")
        check_metadata(draft, info)
        check_asset(draft, info)
        if ref is None:
            api("git/refs", {"ref": f"refs/tags/{tag}", "sha": commit})
        require(git_target(tag) == commit, "Git tag verification failed")
        if not legacy:
            copy_tag(layout, tag, expected)
        require(registry_digest(tag) == expected, "GHCR release tag verification failed")
        draft = api(path)
        require(draft["draft"] and git_target(tag) == commit, "Draft or Git tag changed")
        check_metadata(draft, info)
        check_asset(draft, info)
        api(path, {"draft": False, "make_latest": "false" if legacy else "true"})

    final = api(path)
    check_metadata(final, info)
    require(final["immutable"] and not final["draft"] and final["tag_name"] == tag
            and git_target(tag) == commit, "GitHub release is not immutable or points to another commit")
    check_asset(final, info)
    require(registry_digest(tag) == expected, "GHCR release has changed")
    if not legacy:
        env = dict(line.split("=", 1) for line in tags(TRIXIE, "env").splitlines())
        require(env["UPSTREAM_TAG"] == f"{env['RUM_UPSTREAM_VERSION']}-{TRIXIE}"
                and env["ROLLING_TAG"] == TRIXIE, "Unexpected alias names")
        for key in ("UPSTREAM_TAG", "ROLLING_TAG"):
            copy_tag(layout, env[key], expected, alias=True)
    return final["html_url"]


def smoke(layout, info, arch):
    require(f"linux/{arch}" in info["platforms"], "Unsupported release platform")
    for base in info["operands"]:
        subprocess.run(["./scripts/image-volume-smoke-test.sh", f"oci:{layout}",
                        f"versions/{info['target']}.env"], cwd=ROOT, check=True,
                       env={**os.environ, "PLATFORM": f"linux/{arch}", "SMOKE_BASE_IMAGE": base})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["candidate", "verify", "publish", "preview"])
    parser.add_argument("target", choices=[TRIXIE, BULLSEYE])
    parser.add_argument("--digest", default="")
    parser.add_argument("--arch", choices=["amd64", "arm64"])
    parser.add_argument("--layout", type=Path)
    args = parser.parse_args()
    commit = run("git", "rev-parse", "HEAD")
    with tempfile.TemporaryDirectory() as tmp:
        layout = Path(tmp) / "image"
        if args.command == "preview":
            require(args.layout, "Provide the OCI layout")
            info = release_info(args.layout, args.target, args.digest, commit)
            print(record(info).decode(), *notes(info), sep="\n")
            return
        if args.command == "candidate":
            require(args.target == TRIXIE and not args.digest, "Candidates are Trixie builds only")
            check_main(commit)
            info = candidate(layout, commit)
            with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                print(f"digest={info['index']}", file=out)
        else:
            info = fetch(layout, args.target, args.digest, commit)
            if args.command == "verify":
                smoke(layout, info, args.arch)
            else:
                check_main(commit)
                print(publish(layout, info))
        print(record(info).decode())
        if "GITHUB_STEP_SUMMARY" in os.environ:
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
                print(f"**{args.command}** · `{info['index']}`", file=summary)
                for arch, data in info["platforms"].items():
                    print(f"- {arch} · `{data['manifest']}`", file=summary)


if __name__ == "__main__":
    main()
