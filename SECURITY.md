# Security policy

## Supported scope

Security reports are welcome for the macOS installer, uninstaller, catalog migration tools, and repository release process.

Important properties:

- Never copy or publish Claude credentials, Keychain contents, API keys, or user conversations.
- Never distribute Claude.app or other Anthropic binaries.
- Never add identity-bound entitlements to an ad-hoc signature.
- Preserve and verify official signatures on critical nested Claude components.
- Validate a patched temporary copy before replacing the installed application.
- Keep an official signed backup until uninstall restores it.

## Reporting

Do not include real credentials or private Claude data in a report. Open a GitHub security advisory or contact the repository owner privately before publishing an exploit that could put users at risk.

## Trust boundary

This project is not signed or notarized by Anthropic. Users should inspect the scripts and obtain Claude Desktop only from `claude.ai/download`.
