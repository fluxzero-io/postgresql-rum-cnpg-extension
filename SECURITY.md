# Security Policy

## Scope and supported versions

Security fixes target the default branch and the latest published Trixie
release. Older revisions receive no backports. Bullseye remains available
for compatibility and no longer receives PGDG security updates.

Pin the extension by digest and compare it with the GitHub Release's
`release.json`. Report mismatches privately.
For vulnerabilities in PostgreSQL or RUM itself, follow the upstream
project's security policy.

## Reporting a vulnerability

Use the affected repository's **Security > Report a vulnerability** action when
available. Otherwise report privately through the
[Fluxzero security reporting channel](https://github.com/fluxzero-io/.github/security/advisories/new).
Do not disclose an unpatched vulnerability in a public issue or pull request.

Include the affected commit or release, platform, PostgreSQL image, extension
digest, impact and a minimal reproduction. Omit secrets and customer data.
Maintainers use the private advisory to coordinate triage, remediation, and
responsible disclosure. This policy does not promise a response deadline or
bug bounty.
