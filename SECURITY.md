# Security Policy

## Scope and design posture

PaperArsenal is designed for local-first academic manuscript auditing:

- **No silent network transmission**: `arsenal check` and the single-file browser checker (`docs/index.html`, enforced via `connect-src 'none'` Content-Security-Policy) perform zero external network requests by default.
- **Project-root path containment**: Trace manifests (`trace.json`), LaTeX `\input`/`\include` resolution, and trial worktree patches reject absolute paths, `..` traversal, and symlinks escaping the project root.
- **Loopback-only web dashboard**: `arsenal serve` binds to `127.0.0.1` by default and requires a 192-bit session token (`HttpOnly; SameSite=Strict`). Never expose `arsenal serve` directly on a public network interface without an authenticated SSH tunnel.
- **Untrusted manuscript and scout inputs**: External public scout entries (`.foundry/rd/quarantine_inbox.jsonl`) and manuscript text passed to optional LLM reviewers are wrapped inside untrusted-data boundaries and cannot promote executable rules without deterministic fixture evaluation and explicit human approval.

## Reporting a vulnerability

Please report security issues (such as path-containment bypasses, loopback auth bypasses in `arsenal serve`, AST sandbox escapes, or anonymization leak misses) privately via [GitHub Security Advisories](https://github.com/ChaoanLi/PaperArsenal/security/advisories/new) rather than opening a public issue. Include a minimal reproduction fixture and the affected `PaperArsenal` version or commit hash.
