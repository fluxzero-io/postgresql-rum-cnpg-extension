# Security Policy

## Scope and supported versions

Report issues in the packaging, build or release process on the default
branch and in the latest Trixie release. Older revisions do not receive
backports. The archived Bullseye package is retained for compatibility
and no longer receives PGDG security updates.

Pin the extension by digest and compare it with the GitHub Release's
`release.json`. Report mismatches privately. Include the extension index
digest, platform, PostgreSQL operand and package version when available.
For vulnerabilities in PostgreSQL or RUM itself, follow the upstream
project's security policy.

## Reporting a vulnerability

Use the affected repository's **Security > Report a vulnerability** action when
available. Otherwise report privately through the
[Fluxzero security reporting channel](https://github.com/fluxzero-io/.github/security/advisories/new).
Do not disclose an unpatched vulnerability in a public issue or pull request.

Include the repository, affected version or commit, platform, expected impact,
and a minimal reproduction. Do not include production secrets or customer data.
Maintainers use the private advisory to coordinate triage, remediation, and
responsible disclosure. This policy does not promise a response deadline or
bug bounty.
