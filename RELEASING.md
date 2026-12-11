# Releasing RUM images

The [Release workflow](.github/workflows/build-and-publish.yml) is manual.
Merging to `main` only runs tests. Start each release operation from the
current `main` commit in the upstream repository. **Staging makes a
candidate public on GHCR.** Promotion requires a separate dispatch.

## Naming and identity

Run `./scripts/image-tags.sh versions/pg18-trixie.env full-tags` to print
the release tag and its two aliases. The release tag also identifies the
Git commit and GitHub Release. The examples below use PGDG package
`1.3.15-2.pgdg13+1`.

| Tag | Contract |
| --- | --- |
| `candidate-pg18-trixie-<full-commit-sha>` | One staging index per commit. A retry reuses it. |
| `1.3.15-2.pgdg13.1-pg18-trixie` | First packaging of this PGDG revision. Never repoint it. |
| `1.3.15-2.pgdg13.1-pg18-trixie-r2` | Example second packaging of the same PGDG revision. |
| `1.3.15-pg18-trixie` | Moves with releases of this upstream RUM version. |
| `pg18-trixie` | Moves with releases for this target. |

The full Debian revision is preserved with `+` normalized to `.`. Keep
`PACKAGING_REVISION=1` for the first release. Increment it only to ship a
changed artifact with the same package, for example to correct included
files. The package watcher resets it when the PGDG version changes.
Documentation or CI changes alone need no release. There is no `latest` tag.

When [immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)
are enabled, GitHub locks the Git tag and attached files at publication.
Titles and notes remain editable.

GHCR tags are separate. The workflow runs one release at a time, checks
each tag before and after copying, and refuses to replace a candidate or
revision with a different digest. Other registry writers can still change
tags. Restrict write access and pin the digest from `release.json`.

## Before dispatch

1. Review the exact commit and the package and operand pins. Wait for
   **Build and smoke test** to pass on that `main` commit. If a bot merge
   did not trigger a push run, dispatch the Pull requests workflow on `main`.
2. With repository administration read access, confirm that
   `gh api repos/fluxzero-io/postgresql-rum-cnpg-extension/immutable-releases --jq .enabled`
   returns `true`. The normal workflow token cannot read this
   [admin setting](https://docs.github.com/en/rest/repos/repos#check-if-immutable-releases-are-enabled-for-a-repository).
   It verifies the immutable flag on the published release before moving aliases.
3. Review any existing Git tag, GitHub Release, candidate and GHCR revision.
   Stop on a conflict. Obtain approval for the specific operation.

Run the commands below from a checkout of the upstream repository.
Watch each run to completion before continuing.

## Record the existing Bullseye image once

The legacy revision `1.3.15-pgdg11.2-pg18-bullseye` retains its original
spelling. [Historical inputs](versions/bullseye-release.env) bind the
original source commit, published index and both tested PostgreSQL images.
The workflow pulls that index anonymously, verifies its provenance and
runs the amd64 mount tests on 18.4 and 18.6. It creates a historical GitHub
Release without marking it as latest. This job has no package write access.
It never rebuilds or retags Bullseye.

For this first release, check whether Actions can tag the historical
commit. If the workflow lacks permission to create a tag on an older
commit, an authorized maintainer can create the lightweight Git tag at
`LEGACY_COMMIT` before dispatch. Verify the target commit. Never substitute
the current head for the historical commit.

```bash
source versions/bullseye-release.env
gh workflow run build-and-publish.yml --ref main \
  -f operation=record-bullseye -f digest="$LEGACY_INDEX"
```

## Stage Trixie

```bash
gh workflow run build-and-publish.yml --ref main -f operation=candidate
```

This builds and tests both architectures, then copies the complete OCI
index, including SBOMs and provenance, under its candidate tag only.
The workflow pulls it back by digest on native amd64 and arm64 runners.
A candidate tag can exist after a failed verification. Require both jobs
to pass and review the index and manifest digests in the run summary.

Give consumers the candidate **index digest** to test. Record compatibility
and upgrade results against that digest. Keep the candidate available until
promotion and recovery are complete.

## Promote the approved index

Use the full digest from the successful candidate run. Dispatch from the
same `main` commit. The following example prompts for the reviewed digest.

```bash
read -r -p 'Approved sha256 index digest: ' digest
gh workflow run build-and-publish.yml --ref main \
  -f operation=promote -f digest="$digest"
```

The workflow checks the candidate tag, source revision, target labels,
package checksums, pinned operand, platform set and attestation subjects.
It repeats both native mount tests. The publishing job pulls the same index
by digest, prepares a draft with `release.json` and checks the asset's
SHA-256. It verifies the Git tag and GHCR revision, publishes the draft,
checks immutability and then updates the two Trixie aliases. Each copy
preserves the full index. Promotion has no build step.

Verify the signed release asset and compare the public tag with the
approved digest. Run this in the same Bash session as the promotion.

```bash
set -euo pipefail
tag="$(./scripts/image-tags.sh versions/pg18-trixie.env immutable-tag)"
gh release view "$tag" --json isImmutable,url | jq -e 'select(.isImmutable) | .url'
dir="$(mktemp -d)"
gh release download "$tag" --pattern release.json --dir "$dir"
gh release verify-asset "$tag" "$dir/release.json"
jq -e --arg digest "$digest" '.index == $digest' "$dir/release.json"
image="$(jq -er .image "$dir/release.json")"
skopeo inspect --raw "docker://${image%@*}" > "$dir/index.json"
test "sha256:$(shasum -a 256 "$dir/index.json" | cut -d' ' -f1)" = "$digest"
```

## Interruption and rollback

- GitHub and GHCR writes are separate operations. After an interruption,
  inspect all remote state. Rerun the same operation at the same commit
  and digest. Matching drafts, assets, tags and complete releases can be
  reused. A conflicting asset, mismatched tag or mutable published release
  requires maintainer investigation. Never force or delete a release tag.
- If `main` advanced before promotion, review and qualify a candidate on
  the new commit. If a release was partially written, reconcile the original
  state first. Do not silently substitute another digest.
- To roll back a consumer, restore its previous compatible operand and
  extension digest pair using that consumer's tested recovery plan. Publish
  corrections under a new revision. Never move a released revision backward.
