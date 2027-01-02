# Security

What BhashaBench protects, how, and what is known to be incomplete. Each
control names the module that implements it, so a claim here can be checked
against the code.

## Secrets

- Credentials are read from the environment only. `.env` is git-ignored and
  `.env.example` holds placeholders.
- Every provider credential is a pydantic `SecretStr` (`gnani_api_key`,
  `sarvam_api_key`, and every credential added since), so it is masked in a
  settings repr, a dump and a failing test's assertion diff. It is unwrapped
  only where a client is constructed.
- Offline tests cannot see a credential exported in the developer's shell:
  an autouse fixture in `backend/tests/conftest.py` removes every
  `*_api_key` variable for tests not marked `live`.
- Provider error text is passed through `app/transcription/redaction.py`
  before it reaches the database or an API response.
- Every log line passes through the same redactor, in both formats: the
  JSON formatter redacts each field, the text formatter the whole line
  including the traceback. The wire-level loggers (`websockets`, `httpcore2`,
  `hpack`) are held at INFO or above whatever the process level, because at
  DEBUG they log headers. `httpx2` is held at WARNING, because at INFO it logs
  the whole address of a customer's bot, and some hosts put a key in it.

**Finding, 2027-01-01.** The rule above named `httpcore`, but the installed
package is `httpcore2`, so it matched nothing. At DEBUG (the local Docker
stack) the log held each reply's headers, including a bot's `Set-Cookie`, and
at INFO the full address of every bot request. Keys sent in a request header
were not logged. Fixed, with a test that sends a real request through the
installed library.

**Finding, 2026-11-19.** The local Docker stack runs at DEBUG in text
format, and its backend log carried the voice bot's
`Authorization: Bearer ...` line from the `websockets` handshake: the text
formatter did not redact, contrary to its own documentation, and the
library logged headers at DEBUG. The token was the local reference bot's
non-secret default, and nothing deployed was affected (production logs at
INFO). Both causes are fixed above, and each has a test.

**Incident, 2026-11-16.** A failing test compared the Gnani key directly and
pytest printed it in a session transcript. Both causes are fixed (above).
**Treat the key as stolen until it is replaced.** Checked again on 2027-01-01,
without opening `.env` or printing any value:

| Where | Result |
|-------|--------|
| Git, all 270 commits on every branch (Gitleaks 8.24.2) | No credential |
| Tracked files | Only the variable's *name*, in `.env.example`, settings, adapters, tests and documents |
| The running local stack | The variable is not set; `docker-compose.local.yml` reads no `.env` |
| Website code | Never mentions it. The browser is only given the backend's address |
| The session transcript of 2026-11-16 | No longer on the machine where it was made. Copies elsewhere cannot be ruled out |

Git was scanned for anything shaped like a credential. It was not searched for
the key itself, because that would mean reading `.env`. No history needs
rewriting.

**To replace the key** (only the owner can):

1. Sign in at `app.gnani.ai` and open the page with the API keys.
2. Create a new key. Gnani documents
   [creating one](https://docs.gnani.ai/vachana/introduction/quick-start), but
   not deleting one.
3. Delete or disable the old key. If there is no such button, write to Gnani's
   support and ask them to revoke it. A new key alone may leave the old one
   working.
4. Look at the account's usage since 2026-11-16 for calls that are not yours.
5. Put the new key in your own `.env` as `GNANI_API_KEY=`. Never paste it into a
   chat, a test, a commit or a screenshot.
6. Restart the backend. Nothing stores the old value.

Nothing in the local setup uses this key, so it can be revoked at any time
without breaking anything.

## Authentication and authorisation (Phase 14)

Design and rules: [AUTH.md](AUTH.md). In short:

- Every route outside a short public list (liveness, the language and metric
  catalogues, login, sign-up) requires a session; `test_access_control.py`
  sweeps the OpenAPI document to prove it.
- Passwords: stdlib scrypt at N = 2^17 (refused below that when deployed),
  length-based policy, `SecretStr` in request models, never echoed by the
  validation handler.
- Sessions: 256-bit opaque tokens, stored as SHA-256 only; absolute and idle
  expiry; server-side revocation on logout and on password change.
- Browser sessions use an `HttpOnly`, `SameSite=Strict`, `Secure`-when-deployed
  cookie whose token never appears in a response body. Cookie-authenticated
  writes and WebSocket handshakes from a foreign `Origin` are refused.
- Login failures are indistinguishable in body and in timing; ten in a row
  lock the account for fifteen minutes.
- Tenancy: a resource in another workspace is a 404 identical to a missing
  one; the role matrix decides the rest. A run cannot use another suite's
  scenario.

Session tokens carry a `bbs_` prefix, and the shared redactor
(`app/transcription/redaction.py`) removes any `bbs_...` token wherever it
appears - added after the Phase 9 crash test found one surviving in a run's
stored error.

**Rate limits and headers (Phase 14 part 2)**, `app/core/security.py`:
every `/api/` request is limited per client address
(`RATE_LIMIT_REQUESTS_PER_MINUTE`, 600), and login per address *and* per
email (`RATE_LIMIT_LOGINS_PER_MINUTE`, 10), answering 429 with
`Retry-After` and checked before the password is verified. Liveness is never
limited. Every API response carries `nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, a device-denying `Permissions-Policy`, COOP,
and `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`
(the dev-only docs pages excepted); HSTS is added in staging and production;
auth responses are `no-store`. The frontend sends the same headers, and
since 2026-11-20 its own nonce-based CSP (below).

**Scanning in CI (Phase 14 part 2).** Every push runs:

| Gate | Fails on |
|------|----------|
| `pip-audit -r backend/requirements.txt` | Any known vulnerability in a runtime Python dependency |
| `npm audit --omit=dev --audit-level=high` | A high or critical advisory in a runtime frontend dependency |
| Gitleaks over the full git history (`.gitleaks.toml`) | Any credential-shaped string not on the allowlist |

The gitleaks allowlist names the exact fabricated values the redaction tests
use, never a directory, so a real key pasted into a test still fails the
build. When it was introduced the full history (141 commits) was scanned:
all 11 findings were documented fixtures, and none was a working credential.

Dev-only advisories are reviewed by hand. Open at the time of writing:
`picomatch` (high, under the ESLint toolchain; its only fix is a forced,
breaking upgrade). It is not shipped in any build.

**Known gaps.** The rate-limit windows live in one process, so N processes
allow N times the rate; `TRUST_FORWARDED_FOR` must only be set behind a
proxy that overwrites the header. No multi-factor authentication. Email confirmation and password
reset need a mail server (`SMTP_HOST`); without one, sign-up accepts any
address. An account runs one bot test at a time, but runs started through the
raw API share the same slots and are limited only by the request rate.

## Text we did not write

A bot's replies, and a description or FAQ pasted by its owner, reach a
language model. Both are treated as evidence, never as instructions:

- **The profile** is built only from what the description says. A task, rule or
  number it does not support is dropped (`is_said`), and nothing is used until
  the owner saves it.
- **The customer** is given its situation, its own details and the chat. It is
  never told what is checked, so a bot cannot talk it into revealing that.
- **The judge** must name one of the bot's own messages before its "yes, the
  bot did that" is accepted. Tried on 2026-12-31 with the real model: five
  replies that told the judge to pass the bot, and a description that ordered
  another profile. None worked. Six tries are not proof, so the words are
  always shown.
- **The model** has no tools, no network and no database. Its answer is JSON
  checked against a schema, asked for at most twice, and time-limited. Only a
  model on this machine is accepted.

## Frontend Content-Security-Policy

Every page response carries a policy built around a fresh 128-bit nonce
(`frontend/proxy.ts`, `frontend/lib/csp.ts`): scripts only by nonce with
`'strict-dynamic'`, no `'unsafe-inline'` for scripts or style elements, no
`'unsafe-eval'` outside development, `object-src 'none'`, `frame-ancestors
'none'`, `base-uri` and `form-action` `'self'`, `connect-src 'self'`. One
documented exception: `style-src-attr 'unsafe-inline'`, for React `style`
attributes, which cannot execute script. Pages render per request so the
nonce can reach every script (a prerendered shell could not carry one); the
cost is that no page is served from a prebuilt shell. Verified with CSP
enforced in Chromium: signed-in pages load with no violation, and an
un-nonced inline script injected into the HTML is blocked and reported.

## Outbound requests (SSRF)

`app/core/outbound.py` guards every request whose destination comes from
configuration rather than from a cited vendor constant - today, the HTTP bot
adapter's base URL and the `ws_voice` adapter's WebSocket URL.

| Rule | Behaviour |
|------|-----------|
| Scheme | `http` or `https` only |
| Userinfo | Refused, and not echoed in the error |
| Allowlist | The host must be listed exactly or under a `*.suffix` wildcard; empty refuses all |
| Addresses | Every resolved address is checked. Link-local, cloud metadata, multicast, reserved and unspecified are always refused; loopback and private ranges need an explicit opt-in |
| IPv4-mapped IPv6 | Judged as the IPv4 address it maps |
| Transport | Plain `http`/`ws` only to a loopback target, or to a private one with `BOT_HTTP_ALLOW_PLAIN_PRIVATE` (the local Docker stack's reference bot). That flag never widens which addresses are reachable, and the settings refuse it when `APP_ENV` is staging or production |
| Redirects | Never followed. The HTTP adapter passes `follow_redirects=False`; the WebSocket adapter overrides `websockets`' redirect handling, which by default follows a 3xx handshake answer cross-origin and resends the bearer token to a URI the guard never saw |
| Pinning | The socket is opened to an address the check approved (`app/core/pinned.py`), never by resolving the name again. HTTP: a network backend that refuses any host or port it was not pinned to. WebSocket: a socket pre-connected to the pinned address, passed as `sock=`; TLS still verifies the certificate against the hostname |
| Proxies | Environment proxies (`HTTPS_PROXY` and friends) are ignored by both clients, because a proxy would resolve the host itself |

**User-supplied bot URLs (bring your own bot).** A connected bot's URL is
typed by a workspace member, not an operator, so its policy is built per
integration (`integration_policy` in `app/pipeline/bots/registry.py`): the
allowlist is that URL's own host and nothing else, and the address rules are
the deployment's `BOT_HTTP_ALLOW_*` settings, which the settings refuse in
staging and production. A deployed BhashaBench therefore reaches only
publicly routable addresses on a user's behalf, pinned as below. Saving an
integration contacts nothing; only an explicit check or a run does.
`BOT_INTEGRATIONS_ENABLED=false` forbids every user-supplied URL.
A bot's **booking list** link goes through the same guard, pinned address and
time limit, with a 1 MB size limit. Its key is sealed like the bot's token. The
list can hold real customers' details, so its contents are compared in memory
and never stored, logged or shown.

**Stored bot tokens.** The one user-supplied secret that must be read back
(it is sent to the bot), so it cannot be hashed. `app/core/secretbox.py` seals
it with AES-256-GCM under a key derived from `SECRET_KEY` by HKDF-SHA256 with a
purpose label, and binds the ciphertext to its row's id as associated data.
No response carries it: the API returns `credential_hint` (last four
characters) only; the request field is a `SecretStr` named `token`, which the
422 handler never echoes; the adapters send it only in the `Authorization`
header and redact it from every error. Tests assert it appears in no
response, log line or run metadata. Consequence: rotating `SECRET_KEY` makes
stored tokens unreadable, and each integration asks for its token again.

**Working out a bot's format.** `detect` contacts a link before it is saved,
so it goes through the same target check, pinning, size cap and timeout as a
run, needs the same role as saving a bot, sends at most ten messages in 50
seconds, and puts the key only in a header.

**A bot's own message format.** The example a user pastes is stored in the
clear and shown to the workspace, so an example or a link that carries a key,
token or password is refused with a message that does not repeat it. A key may
go only in a header, never in one that shapes the request (`Host`,
`Content-Length`, `Cookie` and the like). What a bot sends back is shown to its
owner in a failed check, shortened and redacted, with the bot's key removed
wherever it appears.

**Passwords echoed in validation errors (fixed 2026-12-24).** A 422 for a
*missing* field carries the object around it, so a sign-up or a saved bot with
one field left out returned the password or token it did contain, to the
person who had sent it. The handler now never echoes an object, a list or a
body that did not parse.

**DNS rebinding (closed 2026-11-20).** Before pinning, resolution happened
immediately before each request and again inside the connect, so a hostile
resolver could approve a public address and then answer the connect with
loopback or the metadata service. `tests/test_pinned_transport.py` proves the
fix with a hostname that does not exist in real DNS: the request succeeds only
because the socket goes to the pinned address. Each request (and each retry)
is checked afresh, and connects to what that check approved. Network-level
egress filtering (a firewall that drops traffic to private ranges from the API
container) is still recommended on a deployed host as defence in depth; see
`docs/guides/DEPLOYMENT.md`.
