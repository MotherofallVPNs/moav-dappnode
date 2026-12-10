# Design: the `moav` control plane on DappNode

**Status: approved 2026-12-09, built in the phases of section 5 (all three done, 0.5.0). Supersedes the open decisions in [../moav/CONTROL_PLANE.md](../moav/CONTROL_PLANE.md).**

The control plane is the part of the `moav` package that creates the server's keys, creates and revokes users, renders the server configs, hands each user a client bundle, and tells the running protocol services about a change. Today none of that exists in the package: the configs on the test node were written by hand. This is the design to build it.

## 1. What DappNode allows, and what that forces

| DappNode fact (source: [RESEARCH-ANSWERS.md](RESEARCH-ANSWERS.md), [brief.md](brief.md)) | Consequence |
|---|---|
| No bind mounts, no Docker socket, no `docker exec` from a package | The control plane runs **inside** a package container and talks to the other services only through shared named volumes. Nothing can "restart sing-box" from outside. |
| Every package can read every other package's environment (`/env/<dnpName>`) | **No secret ever goes through the setup wizard or an env var.** Wizard fields are non-secret toggles only. |
| `POST http://my.dappnode/data-send?key=&data=` lets a package put up to 20 strings of 700 chars on its own page in the admin UI, visible to the node admin only | The way to hand the owner the admin password and the admin URL. Used today by the tailscale, obol, ssv and stakewise packages. |
| Global envs `PUBLIC_IP`, `HOSTNAME`, `UPNP_AVAILABLE` are injected on request (`globalEnvs` in the manifest) | The public endpoint for client bundles comes from DappNode, not from an external lookup. |
| A package cannot learn its own remapped host port | Ports are fixed constants in this release (Reality 4443, Shadowsocks 8388, Snell 8389, XHTTP 2096, AmneziaWG 51821, MTProxy 993, wstunnel 8080). A later release can pair a wizard `portMapping` with an env field the control plane reads. |
| The admin UI is reachable on the node's internal networks (VPN, Wi-Fi, LAN) and by **every other package** | The UI needs real authentication from the first request. A "first visitor sets the password" flow (Nextcloud's pattern on DappNode) is rejected: another package could claim it first. |
| `backup` in the manifest saves named volumes | `state` (keys, users) and `configs` are backed up; a restore must come back as the same server with the same users. |

## 2. Shape

One new piece of software, in the existing `moav-admin` service, and one small addition to each protocol service's entrypoint.

```
                 setup wizard (non-secret toggles)        DappNode admin UI
                          │                                      ▲
                          ▼                                      │ data-send: admin URL + password
 ┌──────────────────────────────────────────────────────────────────────┐
 │ moav-admin  (uid 2000, no caps, port 8443 internal only)             │
 │  • web UI + HTTP API (Python, FastAPI, as MoaV's admin)              │
 │  • bootstrap: keys → state/, render → configs/, users → bundles      │
 │  • MoaV's render + bundle libraries, fetched by SHA, run in-process  │
 │  • status: probes exporters and ports, reads the awg state file      │
 └───────┬───────────────────────┬───────────────────────┬──────────────┘
         │ state (rw, 0700)      │ configs (rw)          │ outputs (rw)
         ▼                       ▼                       ▼
   keys, users/<id>/      sing-box/config.json      bundles/<user>/…
   credentials.env,       xray/config.json          (regenerable; not in backup)
   admin password hash    amneziawg/awg0.conf
                          telemt/config.toml
                          wstunnel/…
                          .generation  ◄── bumped after every render
                                 │ (ro)
         ┌───────────────────────┼─────────────────────────────┐
         ▼                       ▼                             ▼
   moav-singbox            moav-xray / moav-telemt          moav-awg
   watches .generation     watch .generation                watches .generation
   → sing-box reload,      → exit; `restart: unless-stopped` → `awg syncconf`
     else exit-to-restart    brings them back on the new copy  (no tunnel drop)
```

**Why this shape.** It keeps MoaV's unmodified protocol entrypoints and our thin pin-and-run layer exactly as they are; the only new thing in each protocol container is a watcher on one file. The brains live in one container that owns the keys. No service needs Docker, root, or network access to another's control API.

## 3. The pieces

### 3.1 Bootstrap (first start, idempotent)

On every start `moav-admin` runs the same reconcile:

1. **Server identity.** If `state/server/` is empty, generate: Reality X25519 keypair and short ids, Shadowsocks-2022 server PSK, Snell PSK, AmneziaWG server keypair plus obfuscation parameters (`Jc Jmin Jmax S1 S2 H1..H4`), MTProxy base secret, wstunnel path secret, and the admin password. All from `openssl` and `/dev/urandom`, the way MoaV's `scripts/lib/keys.sh` already does without a container (X25519 keys are byte-identical to `wg genkey`/`sing-box generate reality-keypair`). Existing state always wins, so a restored backup is the same server.
2. **Users.** If no user exists, create `INITIAL_USERS` of them (wizard value, 1 to 10).
3. **Render.** From state and the wizard toggles, render every enabled protocol's server config into `configs/`, write to a temp name, rename. A protocol that is switched off gets its config removed; its container goes back to idling on the existing gate.
4. **Bundles.** Render each user's client bundle into `outputs/bundles/<user>/` with MoaV's `generate-user.sh` and `lib/moav-bundle.sh` (both already Docker-free): the `moav://` URL, the per-protocol files (`vless://`, `ss://`, AmneziaWG `.conf` plain and over wstunnel, the Telegram proxy link) and the README. Host is `PUBLIC_IP` by default, `HOSTNAME` (DappNode's dyndns name) if the owner picks it in the UI.
5. **Generation.** Write `configs/.generation` with a new value.
6. **Hand-off.** `data-send` two keys to DAPPMANAGER: `admin-url` (`http://moav.public.dappnode:8443`) and, only on the start that created it, `admin-password`. The password is stored hashed in `state`; it can be rotated from the UI, and recovered by deleting `state/admin/password.hash` from the package's File Manager tab, which makes the next start mint and send a new one.

### 3.2 Users

The UI and the API offer: create one or several users, revoke a user (removed from every config, bundle deleted, generation bumped), list users with last-seen from the exporters' metrics, download or show a bundle (QR for the `moav://` URL and the Telegram link), regenerate all bundles (after a host change). Every mutation is a reconcile run of 3.1 steps 3 to 5, so there is one code path and it is idempotent, the lesson MoaV learned the hard way (`singbox_add_user` and friends are written as independent idempotent inserts for exactly this reason).

What is reused from MoaV, by SHA, unchanged: `scripts/lib/keys.sh`, `sing-box.sh`, `xray.sh`, `amneziawg.sh`, `telemt.sh`, `moav-bundle.sh`, `bundle-readme.sh`, `scripts/generate-user.sh`, and the config templates. What is **not** reused: `bootstrap.sh` (1,175 lines, host paths, `docker compose` throughout) and `user-add.sh` / `user-revoke.sh` (same); their logic is small once the Docker and host parts are gone, and is rewritten as the reconcile above.

### 3.3 Reload without Docker

Each protocol entrypoint gains a background watcher on `/configs/.generation` (poll every 5 s; inotify is not needed). On change:

- `moav-singbox`: try `sing-box reload`; if the running sing-box does not support it, exit cleanly. Docker's `restart: unless-stopped` restarts the container, and the existing entrypoint pins and runs the new config.
- `moav-xray`, `moav-telemt`: exit cleanly, same restart path. Open connections drop for a few seconds; user operations are batched so one change is one restart.
- `moav-awg`: `awg syncconf awg0 <(awg-quick strip …)` on the pinned copy: peers are added and removed with no tunnel drop. That is MoaV's own hot path.
- `moav-wstunnel`: exit-to-restart only when the path secret changes (rare).

The gate that already exists ("idle until a config appears") stays; the watcher only adds "and act when it changes".

### 3.4 Status without Docker

`moav-admin` shows per protocol: enabled (the wizard toggle), configured (config present), listening (TCP connect to the service's port from inside the package network), serving (the exporter's series: `moav-singbox:9102`, `moav-exporters:9103` and `:9587`, telemt's), why the service last stopped itself, and for AmneziaWG the peer list with last handshake from the filtered state file on `awgmetrics` (mounted read-only). No Docker, no guessing. Section 8 says what was built.

### 3.5 Authentication and exposure

- UI on port **8443** of `moav-admin` (the same container port MoaV's own admin uses; chosen over 80 so the package never competes with anything that assumes 80), never host-mapped, never in `exposable`. The manifest's `links.ui` carries the port. Reachable from the owner's VPN/Wi-Fi/LAN only, like every DappNode package UI.
- HTTP Basic or a session cookie over that password; login rate-limited; bundles and the API need auth for every request. Other packages on the network can reach the port, which is why auth is mandatory from the first request.
- Secrets never in env, logs or metrics. `state` is `0700`, uid 2000. The Reality private key leaves `state` only into the pinned config copies, as today.

### 3.6 Wizard fields (all non-secret, all on `moav-admin`)

`ENABLE_REALITY`, `ENABLE_SS`, `ENABLE_SNELL`, `ENABLE_XHTTP`, `ENABLE_AMNEZIAWG`, `ENABLE_TELEMT`, `ENABLE_WSTUNNEL`, `REALITY_TARGET`, `TELEMT_TLS_DOMAIN`, `INITIAL_USERS`. A change to a toggle after install is applied on the next start of `moav-admin` (DappNode restarts the service when its env changes).

### 3.7 Backup and restore

`state` and `configs` (already in the manifest). `outputs` is not: bundles are regenerated from state. A restored package comes up with the same keys, users and configs; the first start after a restore re-sends `admin-url` only.

## 4. Precedents on DappNode

- **Nextcloud**: first-visit setup wizard for the admin account. Simple, but on the shared package network another package could claim it first; not adopted.
- **tailscale, obol, ssv, stakewise, anchor, ethical-metrics**: use `data-send` to surface node-specific information on the package page. Adopted for the admin URL and password.
- **web3signer**: a "brain" service with its own data volume and UI manages keystores inside the package. Same shape as `moav-admin` here.
- **DappNode's WireGuard package**: peers come from an env list and the API serves client configs to the network without auth. The env part does not fit (users are created at runtime, not at install) and the open API is the opposite of what we want; see the note sent to DappNode.

## 5. Phases and effort

| Phase | Delivers | Estimate |
|---|---|---|
| 1 | Bootstrap + reconcile + generation watchers in all protocol entrypoints + `data-send` hand-off. A fresh store install comes up relaying, with `INITIAL_USERS` bundles visible in the UI behind the password. | 2 worker days |
| 2 | Users: create, revoke, list, QR, regenerate; batch operations; last-seen from metrics. | 1 to 2 worker days. **Done** (0.4.0), see section 7 |
| 3 | Status page; password rotation; IP vs hostname choice; UPnP/CGNAT warning from `UPNP_AVAILABLE`. | 1 worker day. **Done** (0.5.0), see section 8 |

Each phase is verified on the test node the same way the protocols were: fresh install, no hand-written config, traffic through each protocol from a bundle the UI produced, egress isolation re-checked.

## 6. Points settled before phase 1

1. **Reload.** Exit-to-restart is the primary path for sing-box, Xray and telemt. MoaV's own flow calls `sing-box reload` and falls back to a restart; the pinned sing-box has no reload subcommand of its own, so the end state is the same. The watcher tries `reload` only if the binary advertises it.
2. **Bundles on demand.** No `outputs` volume. Bundles are rendered from `state` into memory when the owner opens or downloads them, so nothing beyond `state` and `configs` sits on disk or needs backing up.
3. **UI.** Reuse MoaV's admin look (`admin/templates/dashboard.html` styling and layout, fetched by SHA) for new pages: overview and status, users, bundle view with QR, settings. The Docker-proxy status code and the MahsaNet parts are not carried over.

## 7. Phase 2 as built (0.4.0)

Everything in 3.2 is built, with these points settled in the build:

1. **One code path.** Create, revoke and regenerate are actions of the same `moav-reconcile` that runs at start (`moav-reconcile create <name>...`, `revoke <name>`, `regenerate <name>`): the action edits `state/users/` and the same run renders, so a batch is one reconcile and there is no second way to write a config. The API (`POST /api/users`, `DELETE /api/users/<name>`, `POST /api/users/<name>/regenerate`) and the UI both go through it, one change at a time.
2. **Revoke keeps the record.** The user's directory moves to `state/revoked/<name>-<UTC timestamp>`, which the render does not read, so the credentials are kept for audit (they are in the `state` backup) and used by nothing. Section 3.2 said the bundle is deleted: bundles are not stored (section 6, point 2), so there is none to delete.
3. **Regenerate** replaces the user's UUID and password, Shadowsocks key, telemt secret and AmneziaWG key pair, and keeps the user's AmneziaWG address. The old bundle stops working everywhere.
4. **A user's AmneziaWG address** is the next free one after those already in the config being built, so the reconcile adds the users that already have an address first. A new user can never be handed one that is still to be added for someone else.
5. **`INITIAL_USERS`** is a first-start value that can be raised. `state/admin/initial-users` holds the highest value applied; a start with a higher value creates the missing `user01`, `user02`... up to it, and never deletes on a lower one. A user the owner revoked is not made again. A state from before the file existed counts as having applied the highest `userNN` it holds.
6. **Changes need a header.** The browser keeps the Basic credentials for the address and sends them on a request a page on another website makes, so a change (anything but GET) must carry `X-Moav-Admin: 1` and is refused if the browser says it came from another site. A cross-site page cannot add the header without a CORS preflight, which the service never answers.
7. **Last seen** comes from the exporters the package already scrapes, and is held in memory only. The exporters do not report a time: AmneziaWG gives each peer's latest handshake (exact); sing-box and Xray give a connection count and an "active in the last five minutes" flag, so moav-admin looks every half minute and notes when a count goes up; telemt's exporter reports totals and nothing per user. In phase 2 this was held in memory only, so after a restart of `moav-admin` a user who had connected shows "earlier" until they connect again; phase 3 keeps the times across a restart (section 8, point 7).

## 8. Phase 3 as built (0.5.0)

Everything in 3.4, 3.5 and the last sentence of 3.1 is built, with these points settled in the build:

1. **Status.** Per protocol the page shows *enabled* (wizard), *configured* (config present), *listening* (TCP connect from `moav-admin` to the service, or for AmneziaWG its published interface being up), *serving* (the exporter answers `/metrics` **and** has the series that exists only while the protocol runs: `singbox_active_connections`, `xray_total_users`, `amneziawg_interface_info`, `telemt_api_up` = 1; wstunnel has no exporter and says so) and the last restart reason. The answer is cached for 10 seconds. No Docker is involved.
2. **Why a service restarted.** There is no Docker to ask, so each watcher writes one line, `<epoch> <reason>` (fixed text, no key, no name), before it stops its container: to a new `status` volume (`/var/lib/moav-status/<service>.restart`, writable in the four services that exit-to-restart, read-only in `moav-admin`), and for `moav-awg` to `restart-reason` on `awgmetrics`, which it already writes. A container that crashed on its own leaves no reason and is not listed.
3. **AmneziaWG on the page.** The peer list is the filtered state file joined with the names file `moav-awg` already publishes: name, last handshake, transfer; the file has no endpoint. `ip_forward` is a property of `moav-awg`'s own network namespace, so `moav-awg` publishes it (`ip-forward` on `awgmetrics`) and the page shows that, not `moav-admin`'s own.
4. **Password rotation.** `POST /api/admin/password` with `{"current": ...}` (checked against the hash, counted by the same rate limit), then the server makes the new password, stores its hash by temp file and rename, marks it delivered, sends `admin-password` again and returns it once in the reply. Three attempts at DAPPMANAGER inline; if all fail the reply says so and a background thread keeps trying, and a later rotation supersedes it. The password is not logged. The file-delete recovery is unchanged.
5. **Address in bundles.** `state/admin/settings.json`, `{"bundle_host": "ip" | "hostname"}`, default `ip`. The reconcile never uses the host (a constant goes into the telemt config), so a change re-renders nothing: bundles are made when opened. The wizard has no field for it, so there is one place to set it, the Users page. A value DappNode did not provide cannot be chosen.
6. **Reachability.** `reach.py` connects from `moav-admin` to each published port of the protocols that are on, on the node's `PUBLIC_IP`, with a 3 second timeout, every 10 minutes and on demand ("Check again"). It states two limits. When DappNode reports `NO_NAT_LOOPBACK` the check is not run (it would fail for every port, forwarded or not) and the page says to test from another network. UDP does not answer a probe: a UDP port counts as reachable when no ICMP port-unreachable comes back, and when no TCP port gets through either, the UDP ports say "cannot be confirmed" instead. The CGNAT note appears when `PUBLIC_IP` is in `100.64.0.0/10` or every TCP port times out. A one-line summary is sent as `reachability` when it changes.
7. **Last seen** keeps its times across a restart of `moav-admin` in `state/admin/lastseen.json` (user names and times, nothing else; revoked and regenerated users are dropped from it).

## 9. MahsaNet donation as built (0.5.3)

Not part of the three phases: an opt-in feature on top of them, decided by the owner of the project: Reality and XHTTP only (no Telegram, no other protocol). It follows MoaV's own flow (`admin/main.py`, "MahsaNet Config Donation API", and `lib/donate.sh`); nothing of MoaV's is copied, the client is `app/mahsanet.py`.

1. **What is donated.** One `vless://` link per donated user and protocol, taken from the bundle the way the user page renders it (in memory), checked as MoaV checks it (at least 50 characters, an `@`, a `#`, `vless://`) and posted: `POST {url, ads_url, pool: "mahsa", use_mux: false, use_fragment: false}` to `https://www.mahsaserver.com/backend/api/v1/config/` with `Authorization: Token <key>`. One call a second; a 429 is waited out (the server's own figure, else 30 s, longer on each of two retries) and the pace drops to 3 s. A quota answer ("you can submit up to...") stops the run, as in MoaV. The link shown with the config defaults to `t.me/motherofallvpns`; a scheme is stripped and an `@` is refused.
2. **Donated users.** `moav-reconcile create-donated <protocols> <names>...` makes `mahsa-01`, `mahsa-02`... (the next numbers past every user and revoked user) with `state/users/<name>/donated` holding `DONATED_PROTOCOLS=reality,xhttp`. The marker is a sidecar and not a field of `credentials.env` so that a regenerate, which rewrites that file, cannot lose it. The render reads it: a donated user goes into sing-box's Reality users if `reality` is in the marker and Xray's users if `xhttp` is, and into nothing else: no Shadowsocks key, no Telegram secret, no AmneziaWG peer, and wstunnel carries only AmneziaWG. Snell has one server key and no per-user entry; the donated user's link does not carry it. Its bundle is generated with the other protocols off. A batch is one reconcile.
3. **The API key** is a secret the owner types into the page: `POST /api/mahsanet/key` checks it with `GET ?limit=1` (401 or 403 is "refused", no answer is "could not be reached"; either way nothing is stored) and keeps it in `state/admin/mahsanet.key`, 0600, through a temporary name and a rename. It is not an environment variable, not in the wizard, not in a log (the client's errors carry a status and fixed text, and what a server says only after any `scheme://` is cut out of it), a metric or a page beyond its last four characters. The client does not follow redirects, so the key cannot be forwarded to another host.
4. **The ledger** `state/admin/mahsanet.json`, 0600: `{"ads_url", "name_prefix", "configs": [{"user", "protocol", "config_id", "donated_at", "host"}]}`, and for a config that is to be deleted at MahsaNet `"to_delete": true`. A row is written the moment MahsaNet answers 201 and before the next call; if it cannot be written the config is deleted again at once. A ledger that cannot be read stops every donation and is not overwritten. A user none of whose links reached MahsaNet is revoked again in the same job, one reconcile.
5. **Jobs.** Donate, withdraw and retry run in a background thread, one at a time, and the page polls `/api/mahsanet/job`: at one call a second, and a minute or two after a 429, a request would wait too long. Every route is behind the password and, for a change, the `X-Moav-Admin` header, as the others.
6. **Withdraw** deletes the user's configs at MahsaNet (`DELETE <id>/`, the hash if the id is not found; 404 counts as gone) and then revokes the user through the phase 2 path, one reconcile. If MahsaNet cannot be reached, or there is no key, the user is revoked all the same and the configs stay on the ledger marked `to_delete`: they are tried again whenever the Donate page is opened and on **Retry**. **Regenerate** deletes at MahsaNet first and stops, changing nothing, if it cannot be asked; then it is the phase 2 regenerate and the donate step again. Revoking or regenerating a donated user from the Users page does the same thing as the Donate page's buttons.
7. **The address** in the links is the owner's IP or host name choice at the time. A change of it does not re-donate: withdraw and donate again. A donated user is not regenerated (the Users route answers 409), because MahsaNet would keep links that no longer work. An optional **name prefix** (letters, digits, `.`, `_`, `-`, up to 40) is put in front of the link's `#` label, the name the apps show for the config; it is kept in the ledger as the form's default.
8. **The test knob.** `MAHSANET_API_URL` in `moav-admin`'s environment replaces the API address, for tests against a stand-in (`admin/tests/mahsanet_stub.py`). It is not in the compose file or the wizard; the Donate page says so while it is set, because a key typed there goes to that address.
