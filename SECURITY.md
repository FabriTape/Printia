# Security Policy

## Supported Versions

Security fixes are provided for the latest release on the `main` branch:

| Version | Supported |
| ------- | --------- |
| `0.2.x` | Yes       |
| `< 0.2` | No        |

## Security Architecture Notes

Printia is designed as an offline, local-only desktop utility:

- Zero telemetry, zero analytics, and zero outbound network requests.
- Configuration and profiles are stored locally in `~/.config/printia/` using atomic file writes.
- Temporary scan and preview files are isolated in per-session temporary directories and removed on exit.

Potential security surfaces are primarily local file handling (PDF/image/Office conversion via Pillow, `img2pdf`, `pdftoppm`, `gs`, or LibreOffice) and local subprocess invocation (`lp`, `lpstat`, `cancel`, `cupsenable`, `cupsaccept`, `xdg-open`).

## Reporting a Vulnerability

If you discover a security vulnerability in Printia, **please do not open a public issue**.

Instead, report it privately using GitHub's built-in **Private Vulnerability Reporting** feature:

1. Go to the **Security** tab of [FabriTape/Printia](https://github.com/FabriTape/Printia/security).
2. Click **Report a vulnerability** (GitHub Security Advisories).
3. Include a clear description of the issue, steps to reproduce, and any affected system tools or library versions.

We will acknowledge your report as soon as possible, investigate the root cause, and coordinate a fix and disclosure once a patch is ready.
