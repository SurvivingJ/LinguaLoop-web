---
title: "ADR-084: Enforce a nonce-based CSP; keep the access token in Web Storage for now"
status: accepted
date: 2026-12-12
---

# ADR-084: Enforce a nonce-based CSP; keep the access token in Web Storage for now

Status: **accepted** (owner request, code review 2026-12-11 item 11; TASK-1215). Built 2026-12-12; takes effect when the pull request is deployed.

## Context
The Content-Security-Policy was report-only and allowed `'unsafe-inline'` scripts, so it stopped no injected script. The browser keeps the Supabase **access token** (a JWT, about an hour) in `localStorage` (remembered device) or `sessionStorage` (`static/js/pages/base-head.js`, `base.js`, `login.js`). The **refresh token** is already an HttpOnly cookie that JavaScript cannot read.

## Decision
1. `web/security.py` sends an **enforcing** policy on HTML responses: `script-src 'self' 'nonce-<per request>'`, `script-src-attr 'none'`, `object-src 'none'`; no `'unsafe-inline'` or `'unsafe-eval'` for scripts. Styles keep `'unsafe-inline'` (style attributes are widespread; a later step).
2. Inline import maps (they cannot be files) carry `nonce="{{ csp_nonce() }}"`. Every other inline script and inline event handler moved to static files and `addEventListener`.
3. ~~`CSP_MODE` = `enforce` | `report` | `off`~~ **Removed 2026-12-19** (owner: no environment switch between new and old code). The policy is always enforced; the rollback is a code revert.
4. The access token stays in Web Storage until the httpOnly-cookie session lands (owner: "can come later").
5. **Added 2026-12-22:** `media-src 'self' <origin of Config.R2_PUBLIC_URL>`. The enforced policy had no `media-src`, so `default-src 'self'` made browsers refuse every audio file on `audio.linguadojo.com` (tests, exercises, shadowing clips). The zero-violation browser check did not exercise audio playback.
6. **Amended 2026-12-25:** `media-src` names two origins: `Config.STORED_AUDIO_URL` (`https://audio.linguadojo.com`, the host in every stored audio URL) and `Config.R2_PUBLIC_URL`. The live server sets `R2_PUBLIC_URL` to the bucket's `r2.dev` address, so point 5 alone allowed only that host and every stored recording stayed blocked.

## Threat model
- **XSS** is what reads Web Storage. With no inline script allowed and scripts only from this origin, an HTML-injection bug can no longer run script; a script would have to be served from our own origin. The remaining exposure is a script-gadget or a compromised first-party file.
- A stolen access token is valid until it expires (about an hour) and cannot be renewed without the HttpOnly refresh cookie.
- **CSRF** is not opened: API calls authenticate with the `Authorization` header, not an ambient cookie.

## Consequences
- New templates must not use inline `<script>` or `on*=` attributes; `tests/test_platform_app.py` fails on either, and on a page whose inline script lacks the response nonce.
- A new third-party script, or audio/video from a new host, needs a policy change.

## Alternatives Considered
- **Hashes instead of nonces** — import maps are generated per deploy; hashes would need recomputing for every asset change.
- **Report-only for a period first** (TASK-1215's staged plan) — the owner asked to enforce. There is no report endpoint to watch, and every page was loaded in a real browser with zero violations. `CSP_MODE=report` stays available.
- **httpOnly cookie for the access token now** — needs CSRF protection and changes every fetch; deferred.
