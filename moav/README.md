# moav

DappNode package `moav.public.dappnode.eth`: the MoaV core, domainless first. Reality, Shadowsocks-2022 and Snell on sing-box, XHTTP on Xray, Telegram MTProxy, AmneziaWG and AmneziaWG over wstunnel, and DMS monitoring. Phase 2 of [the roadmap](../docs/ROADMAP.md), with the services of Phase 3.

**State: 0.5.1 (0.5.0 control plane phase 3, plus the admin page polish and QR codes), installed on the test node. The control plane is complete: `moav-admin` makes the keys and the first users, renders a config for every protocol that is switched on, sends the owner the admin page's address and password through DAPPMANAGER, and gives the owner users, bundles, a status page, a password change, the choice between IP and host name for bundles, and a reachability check with a UPnP and CGNAT warning ([CONTROL_PLANE.md](CONTROL_PLANE.md), [Checked so far](#checked-so-far)). What is left is publishing.**

## Layout

```
moav/
├── dappnode_package.json              manifest
├── docker-compose.yml                 seven services, eight published ports
├── setup-wizard.json                  protocol toggles, Reality target, Telegram front domain, users to create
├── getting-started.md                 shown to the operator after install
├── disclaimer.md                      must-accept text: the residential exit
├── avatar.png                         MoaV logo, 300 x 300
├── prometheus-targets.json            four scrape targets for DMS
├── singbox-grafana-dashboard.json     generated, do not edit by hand
├── xray-grafana-dashboard.json        generated, do not edit by hand
├── amneziawg-grafana-dashboard.json   generated, do not edit by hand
├── telemt-grafana-dashboard.json      generated, do not edit by hand
├── CONTROL_PLANE.md                   pointer, and what the protocol services expect of the control plane
├── admin/                             the control plane: FastAPI app, reconcile script, bundle rendering
│   ├── Dockerfile                     MoaV's scripts and templates by SHA, the Reality port patch
│   ├── requirements.txt               hashed
│   ├── entrypoint.sh
│   ├── bin/reconcile.sh               identity, users (create, revoke, regenerate, INITIAL_USERS), one config per enabled protocol, .generation
│   ├── bin/wg                         the two `wg` calls MoaV's key helpers make
│   └── app/                           auth, password rotation, DAPPMANAGER data-send, users, last seen, bundles, status, reachability, settings, templates
├── singbox/
│   ├── Dockerfile
│   ├── dappnode-entrypoint.sh         waits for a config, pins egress isolation and the Clash API, starts the exporter
│   └── setpriv-shim.sh                stands in for the privilege drop MoaV does as root
├── xray/
│   ├── Dockerfile
│   └── dappnode-entrypoint.sh         waits for a config, pins egress isolation and the stats API
├── telemt/
│   ├── Dockerfile
│   ├── dappnode-entrypoint.sh         waits for a config, pins the port, the localhost-only API and the privacy switches, starts the exporter
│   └── su-exec-shim.sh                stands in for the privilege drop MoaV does as root
├── wstunnel/
│   ├── Dockerfile
│   ├── dappnode-entrypoint.sh         waits for the path secret, pins the one destination, plain ws:// and the log level
│   └── setpriv-shim.sh                stands in for the privilege drop MoaV does as root
├── awg/
│   ├── Dockerfile
│   └── dappnode-entrypoint.sh         waits for a config, pins egress isolation and the listen port, publishes the peer state
├── exporters/
│   ├── Dockerfile
│   ├── entrypoint.sh                  runs the Xray and AmneziaWG exporters, and keeps the GeoIP database current
│   ├── geoip-update.py                downloads DB-IP's country database (stdlib)
│   └── requirements.txt               maxminddb, pinned by hash
└── scripts/
    ├── validate.py                    offline checks
    └── gen-dms-dashboards.py          derives the dashboards from MoaV's
```

The release files sit in the package root because DappNode only looks there. The install tooling (`dev-install.sh`, `dev-release.py`) is shared by the three packages and lives in the repo's top-level [`scripts/`](../scripts/).

## Services

| Service | Alias | What it runs | Published ports |
|---|---|---|---|
| `moav-admin` (main) | `moav-admin.moav.public.dappnode`, `moav.public.dappnode` | The control plane: reconciles state into `configs`, serves the admin page on `:8443` (HTTP Basic, behind a login rate limit), renders bundles on demand, shows the status of every protocol, changes the admin password, picks the address bundles carry and checks the published ports from outside | none |
| `moav-singbox` | `moav-singbox.moav.public.dappnode` | sing-box under MoaV's entrypoint: Reality, Shadowsocks-2022, Snell. MoaV's sing-box exporter beside it on `:9102` | 4443/tcp, 8388/tcp, 8388/udp, 8389/tcp |
| `moav-xray` | `moav-xray.moav.public.dappnode` | Xray under MoaV's entrypoint: VLESS + XHTTP + Reality | 2096/tcp |
| `moav-telemt` | `moav-telemt.moav.public.dappnode` | Telegram MTProxy (telemt, Fake-TLS) under MoaV's entrypoint. MoaV's telemt exporter beside it on `:9104` | 993/tcp |
| `moav-wstunnel` | `moav-wstunnel.moav.public.dappnode` | wstunnel's server under MoaV's entrypoint: AmneziaWG in a WebSocket, forwarding to `moav-awg` and nothing else | 8080/tcp |
| `moav-awg` | `moav-awg.moav.public.dappnode` | AmneziaWG (userspace `amneziawg-go`) under MoaV's entrypoint | 51821/udp |
| `moav-exporters` | `moav-exporters.moav.public.dappnode` | MoaV's Xray exporter on `:9103` and its AmneziaWG exporter on `:9587`, and the one writer of the GeoIP database | none |

Volumes: `state` (keys and users, `moav-admin` only), `configs` (rendered configs and the wstunnel path secret; `moav-admin` writes, `moav-singbox`, `moav-xray`, `moav-telemt`, `moav-wstunnel` and `moav-awg` read), `logs` (sing-box's scrubbed log and cache, `moav-singbox` only), `metrics` (Xray's stats snapshots and access log; `moav-xray` writes, `moav-exporters` reads), `awgmetrics` (AmneziaWG's peer state, peer names, `ip_forward` and last restart reason; `moav-awg` writes, `moav-exporters` and `moav-admin` read), `status` (why each of `moav-singbox`, `moav-xray`, `moav-telemt` and `moav-wstunnel` last stopped itself; they write, `moav-admin` reads), `geoip` (DB-IP's country database; `moav-exporters` writes, `moav-singbox` and `moav-exporters` read). The manifest's `backup` covers `state` and `configs`.

With no config on the `configs` volume, `moav-singbox`, `moav-xray`, `moav-telemt` and `moav-awg` idle, and `moav-wstunnel` idles with no path secret. That is the state the stub leaves them in. The exporters answer while the protocol containers idle, so the scrape targets are up whenever their containers are.

**AmneziaWG only.** The package ships no WireGuard service, exporter, dashboard or toggle (DECISIONS, section 8), and stays off 51820/udp, which belongs to DappNode's own WireGuard package.

## Metrics

Each exporter sits where its data is.

- **sing-box: inside the `moav-singbox` container.** MoaV's exporter takes user names from the scrubbed log and everything else (traffic and connections by protocol, open connections, the sing-box version) from sing-box's Clash API. That API is a control API: `/connections` lists every client address next to what it is connected to. So it listens on `127.0.0.1:9090` of the `moav-singbox` container and nowhere else, and the exporter runs in the same container to reach it. `dappnode-entrypoint.sh` fixes both ends of that address and overwrites whatever `clash_api` the rendered config carries.
- **The Clash API has a secret, and nothing carries it around.** The entrypoint makes 24 random bytes at every start, writes them into the runtime copy of the config and gives them to the exporter in that one process's environment. The secret is not stored, is not in the container's environment (which DAPPMANAGER shows to every package) and never leaves the container. The egress rules already stop a tunnelled client from dialling loopback; the secret is there so that rule is not the only thing between a user and `/connections`.
- **The exporter runs as the container's user**, uid 2000 with no capabilities, the same as sing-box. A container that starts unprivileged cannot switch to a second user, so this exporter is no longer `nobody` and can read what sing-box can, the `configs` volume included. It starts before the config gate and is restarted in place if it exits, so a metrics failure does not take the proxy down.
- **Xray: the stats API inside `moav-xray`, the exporter in `moav-exporters`.** Xray's counters come from its API, which is a control API as well: with `HandlerService` it adds and removes users and inbounds. MoaV already keeps it off the network: its Xray entrypoint asks `127.0.0.1:10085` for the counters every 15 seconds, inside the `moav-xray` container, and writes them as snapshot files to the `metrics` volume. The exporter, in `moav-exporters` as `nobody`, reads those files and the access log from the same volume, and never talks to Xray. So nothing moves here, and there is no secret.
- **The stats API is not left to the rendered config.** `xray/dappnode-entrypoint.sh` gives MoaV's entrypoint a copy of the config in which the API is `StatsService` alone, the per-user and per-inbound counters are on, the only way in is the `api-in` inbound on `127.0.0.1:10085`, and no other routing rule leads to it. A rendered config needs none of that, and one that asks for more, or for another address, does not get it.

- **AmneziaWG: read inside `moav-awg`, the exporter in `moav-exporters`.** The counters come from `awg show`, which only works in the `moav-awg` container's network namespace. As with Xray, the container that owns the data publishes it on a volume, here `awgmetrics`, and MoaV's exporter, in `moav-exporters` as `nobody`, reads the file and never touches the interface. The exporter is not inside `moav-awg` because that container is root with `NET_ADMIN` and cannot start anything with less; and because a tunnelled client reaches the `moav-awg` container's own addresses without passing the forwarding rules, where today nothing listens but AmneziaWG itself.
- **What is published is filtered.** MoaV's entrypoint writes the whole of `awg show` for its exporter. That carries the obfuscation parameters, every client's address and, when header protection is on, the header protection key in clear. Here MoaV's own publishing is pointed at nothing, and `awg/dappnode-entrypoint.sh` writes a copy every 5 seconds with the lines the exporter uses and no others: the interface name and public key, the listen port, and per peer the public key, the allowed addresses, the last handshake and the transfer counters. `awg show ... dump` and `showconf`, which print the private key, are not used. Without the client address the exporter reports every country as `XX`, which it does anyway with no GeoIP database.
- **Peer names without the config.** MoaV's exporter takes the names from the `# <name>` line above each peer's `PublicKey` in `awg0.conf`. That file holds the server's private key and does not leave `moav-awg`. The entrypoint publishes a second file with those two lines per peer and nothing else, under the path the exporter reads, which in `moav-exporters` is the `awgmetrics` volume. The exporter reads names once, at start, so `exporters/entrypoint.sh` starts it again when that file changes.
- **When the interface is down, the series end.** MoaV's exporter keeps its last reading when the state file is missing or empty. So the file then holds one line the exporter's parser skips, and `amneziawg_peers_total` goes to 0 within 20 seconds, on a stop as well.
- **Telegram MTProxy: inside `moav-telemt`.** telemt's API (`/v1/*`) is a control API: it lists users and, unless it is read-only, can change the config. So it listens on `127.0.0.1:9091` of the container with `read_only = true`, and MoaV's telemt exporter runs in the same container and serves `:9104`. The entrypoint fixes both in the private copy of the config, whatever is rendered; so are telemt's raw metrics, which go to `127.0.0.1:9090` (MoaV's template opens them to `0.0.0.0/0`). The exporter is MoaV's own and reports one total for all users with no user name. In MoaV's default direct mode (`use_middle_proxy = false`) the middle-proxy panels read 0.
- **AmneziaWG over wstunnel has no exporter of its own.** The tunnel carries AmneziaWG, and AmneziaWG's counters on `moav-awg` (traffic and last handshake per peer) cover a user whether or not they come through wstunnel. wstunnel's server keeps no metrics worth scraping, and logs only warnings.
- **GeoIP: one writer, the `moav-exporters` container.** The three exporters label connections by the client's country, which MoaV's `geoip.py` looks up in a DB-IP Lite country database at `/geoip/dbip-country-lite.mmdb`; with no file it answers `XX`. MoaV downloads that file with a separate `geoip-updater` container, monthly, and stamps the month. Here `moav-exporters` does it (`geoip-update.py`, from `entrypoint.sh`), on the `geoip` volume, which `moav-singbox` mounts read-only. At every start it checks the stamp and downloads only when the month changed or there is no file, so a reinstall in the same month costs nothing. With no file at all it downloads before the exporters start, for at most 45 seconds; otherwise they start at once and the check runs from the loop that already watches the exporters, once an hour, so a month's rollover is picked up within the hour. The download goes to a temporary file, has to open as a country database, and is renamed over the old one, so a failed, partial or wrong download leaves the old file alone. It fails soft: without a file every country is `XX`. If DB-IP has not published the new month yet, the old file keeps serving, and with no file the month before is fetched. MoaV's exporters open the file once, so a new file means starting them again: `moav-exporters` restarts its two, and `moav-singbox`'s loop restarts the sing-box exporter when the file's inode changes. `geoip` holds nothing about users. AmneziaWG's countries stay `XX` whatever the database says, because its published state has no client address.

The traffic series are labelled by inbound. sing-box: `protocol="<type>/<tag>"`, `vless/vless-reality-in` for Reality and `shadowsocks/shadowsocks-in` for Shadowsocks-2022. Xray: `inbound="<tag>"`, `vless-xhttp-reality` for XHTTP, on `xray_inbound_upload_bytes` and `xray_inbound_download_bytes`. AmneziaWG has no inbounds: its series are per peer, `name="<user>"`, on `amneziawg_peer_transfer_rx_bytes` (from the user) and `amneziawg_peer_transfer_tx_bytes` (to the user). Both count from the moment the interface was created, so they start again at 0 when `moav-awg` restarts, and they move in steps: MoaV's exporter reads them from `awg show`, which prints three significant digits (`112.73 MiB`).

## Capabilities

**None, except `NET_ADMIN` on `moav-awg`.** Every service has `cap_drop: ALL` and `no-new-privileges`. `moav-admin`, `moav-singbox`, `moav-xray`, `moav-telemt`, `moav-wstunnel` and `moav-exporters` have no `cap_add` and no devices, and run as a non-root user from their first process: uid 2000 for `moav-admin`, `moav-singbox` (sing-box and its exporter), `moav-xray`, `moav-telemt` (telemt and its exporter) and `moav-wstunnel`, `nobody` (65534) for `moav-exporters`.

`moav-awg` is the exception the roadmap planned for Phase 3: `cap_add: NET_ADMIN` and the device `/dev/net/tun`, for the tun interface, its address and the forwarding and egress rules. DAPPMANAGER lists the capability to the owner at install.

- **It runs as root, with gid 2000.** Docker gives an added capability to root only (see below), so the process that needs `NET_ADMIN` cannot be uid 2000. Root without `DAC_OVERRIDE` is an ordinary user to the file system: it reads `configs` through the group, so the AmneziaWG config has to be group-readable (mode 640, which is what the other configs have).
- **`NET_ADMIN` alone.** MoaV's compose also adds `NET_RAW` and `SYS_MODULE`, mounts `/lib/modules` and sets two `sysctls`. None is used here: `iptables` in Alpine 3.24 is the `nf_tables` build and needs no raw socket, `amneziawg-go` is the userspace implementation and loads no module, DappNode rejects `sysctls`, `ip_forward` is taken from the host (the entrypoint checks it and warns), and `src_valid_mark` is a client-side need. Checked on the test node: every rule MoaV's entrypoint installs goes in, and traffic is forwarded.
- **Nothing else runs in that container.** No exporter, no listener but 51821/udp.

The roadmap allows `NET_BIND_SERVICE` in Phase 2. It is not needed, for two reasons that were checked on Docker 29:

- Docker sets `net.ipv4.ip_unprivileged_port_start=0` inside a container's network namespace, so uid 2000 binds 4443 and 80 (and 443, were it published) with no capability.
- For a non-root user Docker puts an added capability in the bounding set only. With `no-new-privileges` the process can never raise it, so `cap_add: NET_BIND_SERVICE` would have no effect.

If a DappNode host turns out not to set that sysctl, the fallback is `cap_add: NET_BIND_SERVICE` plus a file capability on the two binaries, at the cost of `no-new-privileges` on those services.

`moav-telemt` asked for it until 0.4.0, as the roadmap allows. It was dropped in 0.5.0: for uid 2000 it had no effect, for the reason above, and telemt binds 993 without it (checked on the test node: the capability sets of the process are empty, 993 listens, and a Fake-TLS client gets Telegram's answer). The validator now requires that `moav-telemt` has no `cap_add`. MoaV's own telemt compose adds `CHOWN`, `SETUID` and `SETGID` as well, for the privilege drop; the `su-exec` shim makes them unnecessary here. `moav-wstunnel` listens on 8080 and has no capability at all (effective, permitted and bounding sets are empty).

**Telemt and wstunnel have no `EGRESS_ISOLATION` switch, and the rules are not installed there.** MoaV's telemt and wstunnel entrypoints have none. A telemt client cannot name a destination: an MTProto connection carries a Telegram data-centre number, and telemt dials Telegram's own addresses for it (and the owner's front site for connections that are not MTProxy). wstunnel is the opposite case, a forwarder, and its isolation is `--restrict-to`: the entrypoint pins the one destination a client may ask for to `moav-awg.moav.public.dappnode:51821`, and AmneziaWG's own forwarding rules then filter what the tunnelled client reaches.

MoaV itself runs sing-box differently: the container starts as root with `NET_ADMIN`, `SETUID`, `SETGID`, `CHOWN`, `DAC_OVERRIDE` and `FOWNER`, and drops to `moav` at the end of the entrypoint. Here the container starts as `moav`, and `setpriv-shim.sh` replaces that last step.

## What is reused from MoaV, and what is added

Nothing from MoaV is copied into this repo. The Dockerfiles fetch these files from MoaV at the release in `dappnode_package.json`, each checked against a SHA-256:

- `scripts/sing-box-entrypoint.sh`: config check, egress isolation, log scrubbing
- `scripts/xray-entrypoint.sh`: egress isolation, stats snapshots, access-log cap
- `scripts/telemt-entrypoint.sh`: the start of telemt on its config, as `moav`
- `scripts/wstunnel-entrypoint.sh`: the server command line, the `--restrict-to` and the path-prefix restriction
- `scripts/amneziawg-entrypoint.sh`: the interface and its peers, egress isolation, forwarding and NAT, the monitor loop
- `scripts/lib/egress-isolation.sh`: the block list, the config rewrites and the firewall rules (Phase 0)
- `exporters/singbox/main.py`, `exporters/xray/main.py`, `exporters/amneziawg/main.py`, `exporters/telemt/main.py`, `exporters/lib/geoip.py`

The dashboards are derived from MoaV's `singbox.json`, `xray.json`, `amneziawg.json` and `telemt.json` by `scripts/gen-dms-dashboards.py`. Only the datasource uid and the dashboard uid change.

Added for DappNode:

- **Start-up gate.** MoaV's entrypoints exit when there is no config. Here that would be a restart loop on the first start, before `moav-admin` has rendered anything, so `dappnode-entrypoint.sh` idles until a config and `.generation` appear. It then polls `.generation` every 5 seconds: `moav-awg` applies a change to its peers with `awg syncconf` and keeps the tunnels up, the other services exit and Docker starts them on the new config.
- **Egress isolation pinned on.** MoaV has an `EGRESS_ISOLATION` switch. The entrypoints set it to `on` after reading the environment, and the compose does not carry it, so it is not a setting (DECISIONS, section 4).
- **Non-root from the start**, and the `setpriv` shim that follows from it.
- **`/tmp` emptied at every start** of `moav-singbox`. MoaV runs the container read-only with a tmpfs on `/tmp`; DappNode accepts neither compose key, and a restarted container keeps its filesystem. MoaV's entrypoint skips log scrubbing when its FIFO in `/tmp` already exists, so without this a restart wrote user names next to destinations to the `logs` volume. The Dockerfile fails the build if the FIFO moves.
- **The Xray stats API pinned to localhost, read-only.** MoaV's template already renders it that way; here it does not depend on what is rendered ([Metrics](#metrics)). MoaV's entrypoint reads a fixed path, `/etc/xray/config.json`, and `configs` is read-only, so `/etc/xray` is the container's own directory and holds the pinned copy, mode 600, rewritten at every start. The Dockerfile fails the build if MoaV's entrypoint stops reading that path or stops querying `127.0.0.1:10085`.
- **The sing-box exporter inside `moav-singbox`, the Clash API on localhost.** MoaV runs the exporter in its own container and opens the Clash API to its Docker network with a stored secret. DappNode has one flat network shared by every package, so here the API stays on `127.0.0.1` and the exporter moves in beside it ([Metrics](#metrics)). The Xray exporter keeps its own container, as `nobody`.
- **telemt: the config copied and pinned.** MoaV's entrypoint reads `/etc/telemt/config.toml`, and `configs` is read-only, so that path is the container's own directory (mode 700) and holds a copy, written at every start with `umask 077`: the config holds every user's secret. In it the entrypoint fixes `[server] port` (993), the raw metrics and `[server.api]` (localhost, read-only, whitelisted to `127.0.0.1/32`), and two privacy switches: `[general.links] show = []`, because telemt prints every user's `tg://proxy` link, secret included, to its log at start, and `[general] beobachten = false`, because telemt keeps per-address observation buckets with TLS fingerprints and a snapshot file. The Dockerfile fails the build if MoaV's entrypoint stops reading that path or ends in anything but the one `su-exec` call that the shim replaces.
- **wstunnel: the destination, the scheme and the secret pinned.** MoaV's entrypoint takes the destination (`--restrict-to`), the listen address and the domain from the environment, and the path secret from `/state/keys`. `moav-wstunnel/dappnode-entrypoint.sh` sets the first three itself after any environment: AmneziaWG's alias and port, `ws://0.0.0.0:8080`, no domain (so no certificate is looked for). The path secret comes from `configs/wstunnel/path.secret`, is checked for shape (16 to 128 characters of `A-Z a-z 0-9 _ -`, because without a secret MoaV's entrypoint starts with an open path, so a bad one stops the container instead), and is copied with `umask 077` to the fixed path MoaV reads, in a directory that is the container's own. `RUST_LOG=warn`: wstunnel's default level logs every accepted tunnel with the client's address and port; at `warn` it logs rejections only. The secret is on wstunnel's command line, as MoaV's entrypoint puts it: visible to processes of that container and to root on the host, not to other packages.
- **AmneziaWG built from source archives.** AmneziaWG publishes no `amneziawg-go` binaries, and its `amneziawg-tools` binaries are amd64 only, so `awg/Dockerfile` compiles both, as MoaV's image does. MoaV clones each repository at a tag; here each release's source archive is fetched and checked against a SHA-256, and the Go modules against the `go.sum` in the archive. It is the only image in the package that compiles anything.
- **The AmneziaWG listen port pinned.** `awg/dappnode-entrypoint.sh` gives MoaV's entrypoint a copy of the config with `ListenPort = 51821`, whatever the rendered config says: without the line the daemon picks a port at random, and with another one nothing is published where it listens. MoaV's entrypoint reads a fixed path, `/etc/amneziawg/awg0.conf`, so `/etc/amneziawg` is the container's own directory and holds the copy, mode 600, rewritten at every start. `PostUp` and `PostDown` lines in a rendered config are never run: MoaV's entrypoint installs its own rules and ignores them.
- **`/tmp` emptied at every start of `moav-awg`**, for the same reason as in `moav-singbox`: no tmpfs. MoaV's entrypoint leaves a second copy of the config, private key included, in a new temporary file at every start, and removes it only on a clean stop.
- **A stop that reaches MoaV's AmneziaWG entrypoint.** It ends in a loop that sleeps in the foreground, and a shell handles a signal only when the command it waits for returns. As PID 1 it sat out `docker stop` until it was killed. Here it runs as a child of `dappnode-entrypoint.sh`, which passes the signal on and ends that sleep: the container stops in under a second, and MoaV's own clean-up runs.
- **The AmneziaWG state filtered, the names published separately, and the exporter in `moav-exporters`** ([Metrics](#metrics)).
- **GeoIP without a new service** ([Metrics](#metrics)). MoaV runs a `geoip-updater` container that fetches DB-IP's country database once a month. Here the `moav-exporters` container does it: `geoip-update.py` runs from its entrypoint, and `maxminddb` is installed from `requirements.txt`, pinned by hash. `exporters/lib/sitestats.py`, MoaV's opt-in site analytics, is left out.
- **No source-compile fallback for Xray.** MoaV compiles Xray when the release download fails. Here the build fails instead.

## Pins

| What | Version | Pinned by | Where |
|---|---|---|---|
| MoaV files | v2.5.2 | release tag + SHA-256 per file | manifest `upstream`, compose build args, Dockerfiles |
| sing-box | v1.14.6 | release tag + SHA-256 per architecture | manifest `upstream`, compose build arg, `singbox/Dockerfile` |
| Xray-core | v26.11.9 | release tag + SHA-256 per architecture | manifest `upstream`, compose build arg, `xray/Dockerfile` |
| telemt | 3.5.17 | release tag + SHA-256 per architecture (musl static binaries) | manifest `upstream`, compose build arg, `telemt/Dockerfile` |
| wstunnel | v11.1.0 | release tag + SHA-256 per architecture (static binaries) | manifest `upstream`, compose build arg, `wstunnel/Dockerfile` |
| amneziawg-go | v3.1.20261116 | release tag + SHA-256 of the source archive; Go modules by its `go.sum` | manifest `upstream`, compose build arg, `awg/Dockerfile` |
| amneziawg-tools | v3.1.20260812 | release tag + SHA-256 of the source archive | manifest `upstream`, compose build arg, `awg/Dockerfile` |
| `debian:bookworm-slim` | | digest `sha256:e67eeead…ce0e` | `singbox/Dockerfile` |
| `alpine:3.24` | | digest `sha256:f59abe65…c71bf` | `xray/Dockerfile`, `telemt/Dockerfile`, `wstunnel/Dockerfile`, `awg/Dockerfile` |
| `golang:1.27-alpine` | | digest `sha256:cf2fc05a…ed4d` | `awg/Dockerfile`, build stage only |
| `python:3.11-alpine` | | digest `sha256:a10f809a…665c` | `admin/Dockerfile`, `exporters/Dockerfile` |
| MoaV dashboards | v2.5.2 | SHA-256 per file | `scripts/gen-dms-dashboards.py` |
| `maxminddb` | 3.3.0 | SHA-256 of the musllinux cp311 wheel per architecture, `pip --require-hashes` | `exporters/requirements.txt` |
| DB-IP country database | monthly | **not pinned**: a public file that changes every month; opened as a country database before it is used | `exporters/geoip-update.py` |

The release checksums were computed from the downloaded assets and match the digests GitHub reports for them (telemt's and wstunnel's included), and Xray's published `.dgst` files. telemt 3.5.17 is MoaV v2.5.2's own default and the latest release; wstunnel v11.1.0 is MoaV's default and the latest. The source archive checksums were computed from the downloaded archives; GitHub generates those on request and publishes no digest for them. The versions are the ones MoaV v2.5.2 itself pins. `amneziawg-go --version` prints `0.0.20250522` for this tag: upstream does not update the constant. The base images for sing-box, Xray, AmneziaWG and the exporters are the ones MoaV's own images use, and the `alpine` and `python` digests are the same as in `moav-snowflake`.

Packages installed with `apt-get` and `apk` are not version-pinned, as in `moav-snowflake`: that includes `python3-maxminddb` in the `singbox` image.

### Bumping

1. MoaV: change the MoaV entry in the manifest's `upstream`, and `MOAV_VERSION` in the compose and in the four Dockerfiles that use it. Update every `--checksum` for a MoaV file (the sing-box exporter and `geoip.py` are fetched in `singbox/Dockerfile`, `geoip.py` again in `exporters/Dockerfile`, next to the Xray and AmneziaWG exporters). `maxminddb` in `exporters/requirements.txt` is bumped separately: `curl -s https://pypi.org/pypi/maxminddb/json` lists the SHA-256 of each wheel and the three SHA-256 values in `scripts/gen-dms-dashboards.py`, then run that script.
2. sing-box, Xray, telemt or wstunnel: change the version in the manifest, the compose and the Dockerfile, and both architecture checksums. `gh api repos/<owner>/<repo>/releases/tags/<tag> --jq '.assets[] | "\(.name) \(.digest)"'` lists them.
3. amneziawg-go or amneziawg-tools: change the version in the manifest, the compose and `awg/Dockerfile`, and the checksum of the source archive (`curl -fsSL https://github.com/amnezia-vpn/<repo>/archive/refs/tags/<tag>.tar.gz | sha256sum`). One archive serves both architectures.
4. A MoaV bump can break the assumptions the Dockerfiles check at build time: that the sing-box entrypoint ends in one `setpriv` call and keeps its log FIFO in `/tmp`; that the Xray entrypoint reads `/etc/xray/config.json` and queries the stats API on `127.0.0.1:10085`; that the AmneziaWG entrypoint reads `/etc/amneziawg/awg0.conf`, names the interface `awg0`, stops when the egress rules fail, publishes its state only into an existing directory and sleeps in the foreground; and that the AmneziaWG exporter takes the state file from `AWG_STATE_FILE` and the names from `/etc/amneziawg/awg0.conf`; that the telemt entrypoint reads `/etc/telemt/config.toml` and ends in the one `su-exec moav telemt` call; that the wstunnel entrypoint reads the path secret from `/state/keys/wstunnel-path.secret`, passes `--restrict-to "$WSTUNNEL_RESTRICT"` and ends in the one `setpriv` call.
5. Run `scripts/validate.py`. It fails if the versions disagree.

## Develop

```bash
scripts/validate.py                     # needs PyYAML
scripts/gen-dms-dashboards.py --check   # the committed dashboards match MoaV

docker compose build                    # Docker 26+ (BuildKit 0.13)
docker compose up -d
docker compose logs -f
```

`docker compose up` publishes 4443, 8388, 8389, 2096, 993, 8080 and 51821/udp on the machine it runs on, and `moav-admin` reconciles on its first start, so they listen. On a workstation there is no DAPPMANAGER to take the password, and the password is shown nowhere else, so the admin page cannot be opened there; the protocol services still start on the rendered configs. `moav-admin` logs that `data-send` failed and makes a new password at its next start. `moav-awg` needs `/dev/net/tun` on the host.

The checks under "Checked so far" before the control plane were made with server configs written to the `configs` volume by hand, under the names in [CONTROL_PLANE.md](CONTROL_PLANE.md).

## Install on a node

Without IPFS and without publishing anything, through DAPPMANAGER's development install (`packageInstallDev`, present in 0.2.128). Copy the repo to the node and run the shared script there as root, naming this package:

```bash
rsync -a --delete moav-dappnode/ root@<node>:/root/moav-dappnode/
ssh root@<node> /root/moav-dappnode/scripts/dev-install.sh moav
```

What it does, and what was learned getting there:

1. `docker compose build` on the node, so the images are native. The seven tags are `moav-<service>.moav.public.dappnode.eth:<version>`.
2. `docker save` of all seven into one tarball. DAPPMANAGER refuses a tarball with a tag missing or a tag it does not expect.
3. `POST /upload` (multipart, field `file`) to DAPPMANAGER on `dncore_network`. The answer is a file id, valid for 30 minutes.
4. The install call, `packageInstallDev` with `{manifest, compose, setupWizard, imageFileId}`. `compose` and `setupWizard` are the file contents as strings. It goes to `POST /rpc` when the request fits there, and to `POST /mcp` when it does not (see below).
5. Every call needs an admin browser session. The script mints one from the sessions secret in `DNCORE`, which root on the node can read. It is kept in memory and expires after 15 minutes. The MCP API key does not work for `/upload`.

Two things are easy to get wrong:

- **The manifest must already carry the release files.** For a release from IPFS, DAPPMANAGER folds `disclaimer.md`, `getting-started.md`, `prometheus-targets.json` and the dashboards into the manifest, and the DMS manager reads the last two back from `/package-manifest/<dnpName>`. The development install folds nothing. With the bare `dappnode_package.json` the package installs and DMS never hears of it. `dev-release.py` does the folding.
- **`/rpc` takes 100 kB at most, so the install now goes through `/mcp`.** The request with two dashboards was about 90 kB; with the AmneziaWG dashboard it was 106 kB, and with the telemt dashboard it is about 138 kB. `/mcp` takes about 1.6 MB, and DAPPMANAGER's MCP tool `dappnode_install_dev_package` is the same `packageInstallDev` call. `dev-release.py --transport` says which way a request has to go, and `--mcp` writes it as one stateless `tools/call`; the admin session is accepted there as well. DAPPMANAGER lists that tool only while "mutating MCP tools" are allowed on the node, a switch that is off by default. When it is off, `dev-install.sh` turns it on for the one call and off again, also when the call fails. On the test node no MCP API key exists, so nothing else could use the tools meanwhile; on a node that has one, turn the switch on yourself, or expect that window.

- **DMS reads a package's targets and dashboards again only when its version changes.** The DMS manager keeps one record per package with the version it last imported. A reinstall at the same version leaves Prometheus scraping the old targets: moving the sing-box target from `moav-exporters` to `moav-singbox` showed as a target that was down until the manifest and the image tags went from 0.1.0 to 0.1.1. A real release always has a new version; in the dev loop, bump it whenever `prometheus-targets.json` or a dashboard changes. A bump with the same targets (0.1.1 to 0.1.2) leaves both targets up and both dashboards in place. The bump to 0.1.3 added the AmneziaWG target and dashboard, and DMS picked both up.

The package is listed under "My custom packages" (`dappnode.dnp.isDev`). Running the script again replaces the containers and keeps the volumes. The development path does not show the disclaimer and does not check a signature, so neither is tested by it.

`dappnodesdk build` is still the release path, and still not part of the dev loop: it uploads to IPFS, and a node can only install the result once it can fetch that hash. `dappnodesdk` 0.3.56 was run in its test mode, on a copy of the package: `build --skip_save --skip_upload` passes its validation, builds the four images and assembles a release directory with every release file. That was before `moav-awg`, `moav-telemt` and `moav-wstunnel` were added and has not been repeated with seven. The upload, and an install from the hash it gives, have not been run.

## Checked so far

### Locally

On Docker 29 (arm64).

- `scripts/validate.py` passes, and so do DappNode's own published validators (`@dappnode/schemas` 0.1.21: manifest schema, setup-wizard schema, compose rules). All JSON files parse, and the shell scripts pass `bash -n`, `sh -n` and `shellcheck`.
- The four images build from the pinned inputs for arm64, and cross-build for amd64. Both binaries report the pinned version on both architectures.
- With empty volumes the four services start and stay up. `moav-admin` answers on `:80` with the placeholder, `moav-singbox` and `moav-xray` idle, and both exporters answer on `/metrics`, the sing-box one from inside the idling `moav-singbox` container.
- `docker inspect` shows the intended user, `CapDrop: [ALL]`, no `CapAdd`, `no-new-privileges`, and the `deploy` limits as memory and CPU limits.
- The shared volumes come out owned by uid 2000 whichever container is created first.
- With hand-written configs on the `configs` volume:
  - `moav-singbox` and `moav-xray` leave the gate within 10 seconds and start as uid 2000 with no effective capabilities. 4443 (443 when this was first checked), 8388, 8389 and 2096 accept connections. Xray's stats API stays on localhost.
  - The egress rules are in both runtime configs.
  - Through a Shadowsocks-2022 client: a public site loads; the `moav-admin` service by IP, the same service by name, `127.0.0.1` and `169.254.169.254` are all refused.
  - The sing-box log on the `logs` volume carries user names and no destinations, and the exporter counts the connections per user from it.
  - With a rendered config that asks for the Clash API on `0.0.0.0:9090` with its own secret, the runtime config has it on `127.0.0.1:9090` with this run's secret. Another container on the network is refused on 9090, a request on loopback without the secret gets 401, and the exporter's polls succeed. sing-box and the exporter both run as uid 2000 with no effective capabilities.
  - With one Reality and one Shadowsocks-2022 connection held open across a poll, the exporter reports `singbox_protocol_connections` and `singbox_protocol_bytes_up` and `_down` for `vless/vless-reality-in` and for `shadowsocks/shadowsocks-in`.
  - With a rendered Xray config that opens the API on `0.0.0.0:10085` under another tag, with `HandlerService`, and routes a second inbound to it: the runtime config has the API on `127.0.0.1:10085` with `StatsService` alone. Another container on the network is refused on 10085, the second inbound leads nowhere (its rule is gone, and the egress rules drop what dials loopback), and a `HandlerService` call on loopback answers `Unimplemented`.
  - With a rendered Xray config that has no `api`, `stats` or `policy` at all, the snapshots on the `metrics` volume still carry the inbound's counters.
  - With a config that is not JSON, the `moav-xray` container says so and exits; Xray is not started on the previous run's copy.
- Every service stops in about a second, idle or running.

### On the test node

DappNode core with DAPPMANAGER 0.2.128 and DMS 2.0.3, Docker 29, amd64, a public IP and no UPnP. Installed with `scripts/dev-install.sh`.

- The four images build natively for amd64. DAPPMANAGER's validation accepts the manifest, the compose and the wizard, and all four containers start and stay up.
- `docker inspect` on the node shows uid 2000 (`nobody` for `moav-exporters`), `CapDrop: [ALL]`, no `CapAdd`, `no-new-privileges`, and the `deploy` limits as memory and CPU limits. The four volumes come up owned by uid 2000 and survive a reinstall.
- `moav-singbox` binds 4443 (443 when this was first checked) and `moav-admin` binds 80 as uid 2000 with no capability. `http://moav.public.dappnode` answers from another package's container; `moav-admin` publishes no port.
- **Reality passes traffic.** The control plane is a stub, so the server config was written by hand: MoaV's template cut down to the `vless-reality-in` inbound, with a key pair, a short id and one user generated by `sing-box generate` on the node. The client side is what MoaV's `generate-user.sh` writes for a user.
  - A sing-box 1.14.6 client on another network, with a local SOCKS and HTTP port: `curl` through it reports the node's IP as the exit, and a direct `curl` reports the client's own.
  - moav-client 1.5.0 (`proxy-core` and its sing-box) with the same share link: the endpoint probes healthy and its SOCKS5 and HTTP ports exit from the node's IP. The dashboard itself was not looked at.
- **Egress isolation through Reality, TCP.** `my.dappnode`, DAPPMANAGER by address on both DappNode networks, this package's `moav-admin` by name and by address, DMS's Prometheus by name, `127.0.0.1` and `169.254.169.254` are all refused, while a public site loads.
- **DMS.** The manager wrote both targets to Prometheus' `file_sd` directory and imported both dashboards, as `moav-public-singbox` and `moav-public-xray`, into a `moav.public dashboards` folder. Both targets are `up`. After Reality traffic, `singbox_user_connections{package="moav.public.dappnode.eth",user="…"}` returns the user's count from Prometheus and through Grafana's datasource, and `increase(…[5m])` follows it.
- A `docker restart` of `moav-singbox` used to leave the log unscrubbed (see "Added for DappNode"). With `/tmp` emptied at start, scrubbing is on after every restart and the file on the `logs` volume holds no destination.

Since the sing-box exporter moved into `moav-singbox` (installed as 0.1.1, over 0.1.0, volumes kept):

- `moav-singbox` runs sing-box and the exporter as uid 2000 with no effective capabilities; `moav-exporters` mounts the `metrics` volume only. No `CLASH_*` value is in any container's environment. The runtime config has the Clash API on `127.0.0.1:9090`; from inside the container it answers 401 without the secret, and the host shows no listener on 9090 or 9102.
- **Shadowsocks-2022 passes traffic.** The server config is the Reality one plus MoaV's template `shadowsocks-in` inbound (`2022-blake3-aes-128-gcm`, 8388, a server key and one user key from `sing-box generate rand` on the node). The client side is what MoaV's `generate-user.sh` writes for a user.
  - A sing-box 1.14.6 client on another network, with a local mixed port: `curl` through it reports the node's IP as the exit, and a direct `curl` reports the client's own. The Reality client still does the same.
  - moav-client 1.5.0 (`proxy-core` and sing-box 1.14.6) with the `ss://` share link: the endpoint probes healthy and its SOCKS5 and HTTP ports exit from the node's IP. The dashboard itself was not looked at.
- **Egress isolation through Shadowsocks-2022, TCP.** Each of these answers from inside the `moav-singbox` container and is refused through the tunnel, while a public site loads: `my.dappnode`, DAPPMANAGER by address on both DappNode networks, this package's `moav-admin` by name and by address, DMS's Prometheus and Grafana by name, this package's exporter by name and on loopback, `169.254.169.254`, and the Clash API as `127.0.0.1`, `localhost`, `0.0.0.0` and a public name that resolves to `127.0.0.1`.
- **DMS, per protocol.** Both targets are `up`, the sing-box one now at `moav-singbox.moav.public.dappnode:9102`, and both dashboards are still in the `moav.public dashboards` folder. With a download held open on each protocol, `singbox_protocol_connections{package="moav.public.dappnode.eth"}` and `singbox_protocol_bytes_down` return one series for `protocol="shadowsocks/shadowsocks-in"` and one for `protocol="vless/vless-reality-in"`, from Prometheus and through Grafana's datasource.

Since the Xray stats API pin (installed as 0.1.2, over 0.1.1, volumes kept):

- `moav-xray` runs Xray as uid 2000 with no effective capabilities. The runtime config has `StatsService` alone, behind `api-in` on `127.0.0.1:10085`. From the `moav-admin` container, `moav-xray.moav.public.dappnode:10085` is refused and `:2096` accepts; the host shows no listener on 10085 or 9103. After `docker restart` the pinned copy is written again, 2096 is back within seconds and the snapshots resume.
- **XHTTP passes traffic.** The server config is MoaV's `configs/xray/config.json.template` filled in by hand the way MoaV's bootstrap does it: port 2096, target `dl.google.com:443`, and the Reality key pair, short id and user of the Reality check, which MoaV reuses for XHTTP. The client side is the `vless://` share link MoaV's `xray_xhttp_link` writes for a user.
  - An Xray 26.11.9 client on another network, with a local SOCKS and HTTP port: `curl` through it reports the node's IP as the exit, and a direct `curl` reports the client's own. The Reality and Shadowsocks-2022 clients still do the same.
  - moav-client 1.5.0 (`proxy-core` and its Xray sidecar, 26.11.9) with the share link: the endpoint probes healthy and its SOCKS5 and HTTP ports exit from the node's IP. The dashboard itself was not looked at.
- **Egress isolation through XHTTP, TCP.** Each of these is refused through the tunnel while a public site loads: `my.dappnode`, DAPPMANAGER by address on both DappNode networks, this package's `moav-admin` by name and by address, DMS's Prometheus and Grafana by name, both exporters by name, `169.254.169.254`, the node's private address, and the stats API as `127.0.0.1`, `localhost`, `0.0.0.0`, `::1` and a public name that resolves to `127.0.0.1`. From inside the `moav-xray` container each of them answers, except the node's private address, where nothing listens on port 80, and `localhost` and `::1`, because the stats API listens on IPv4 only. An address is stopped by the routing rule and the connection closes at once. A name passes routing, is resolved by the `freedom` outbound and is stopped by its final rule, which holds the connection open (37 and 38 seconds in two tries) and then closes it without a byte; Xray's log names the address it resolved to.
- **DMS, XHTTP.** Both targets are `up` and both dashboards are still in the `moav.public dashboards` folder. With a download held open on each protocol, `xray_inbound_download_bytes{package="moav.public.dappnode.eth",inbound="vless-xhttp-reality"}` and `xray_inbound_upload_bytes` return the XHTTP inbound's counters, `xray_user_connections` and `xray_user_download_bytes` return the user's, and `singbox_protocol_connections` and `singbox_protocol_bytes_down` still return one series for `shadowsocks/shadowsocks-in` and one for `vless/vless-reality-in`. From Prometheus and through Grafana's datasource.

Since AmneziaWG (installed as 0.1.3, over 0.1.2, volumes kept; the install went through `/mcp`):

- The five images build natively for amd64, and DAPPMANAGER's validation accepts the manifest, the compose and the wizard with `cap_add: NET_ADMIN` and the `/dev/net/tun` device. All five containers start and stay up, with no restarts.
- `docker inspect` shows `moav-awg` as `0:2000` with `CapAdd: [NET_ADMIN]`, `CapDrop: [ALL]`, `no-new-privileges` and the one device; the other four are as before. Every mount in the package is a named volume: no bind mounts.
- **It is AmneziaWG, in userspace.** `awg --version` reports `amneziawg-tools v3.1.20260812`, `awg0` is a tun device (`tun type tun`), and an `amneziawg-go awg0` process holds it. The host has no AmneziaWG module. It does have `wireguard` loaded, for DappNode's own WireGuard package on 51820/udp; this package listens on 51821/udp and nothing else on the host.
- The rendered config on `configs` is mode 640, uid and gid 2000, and root in `moav-awg` reads it through the group. The pinned copy in `/etc/amneziawg` is mode 600 and the listen port is 51821. `ip_forward` is 1 in the container.
- **AmneziaWG passes traffic.** The control plane is a stub, so the server config was written by hand, in the shape MoaV's `scripts/lib/amneziawg.sh` renders: a key pair, the AmneziaWG parameters (`Jc`, `Jmin`, `Jmax`, `S1` to `S4`, `H1` to `H4`) and one peer. The client side is a `.conf` in the shape MoaV writes for a user.
  - A headless client on another network: `amneziawg-go` and `moav-awg` from this package's `moav-awg` image, built for arm64, in a container of its own, with the tunnel as that container's route to everything but the node. The client machine's own routes were not touched. A fetch through it reports the node's IP as the exit, over HTTP and over HTTPS, and a direct fetch from the same machine reports that machine's own. A 20 MB download through it arrives whole.
  - moav-client 1.5.0 (`proxy-core` and its AmneziaWG sidecar) with the same `.conf`: the endpoint probes healthy and its SOCKS5 and HTTP ports exit from the node's IP. One request, 25 seconds after a cold start of the client, did not; the next one, ten seconds later, did, and so did the first one after a restart of `proxy-core`. moav-client ships with `block_direct` off. The dashboard itself was not looked at.
  - After a stop and a start of `moav-awg`, and after the reinstall that replaced the container, the client is back through the tunnel within seconds, with nothing done on its side.
- **Egress isolation through AmneziaWG, TCP and UDP.** Each of these answers from inside the `moav-awg` container and gets no answer through the tunnel, while a public site loads: DAPPMANAGER by address on both DappNode networks and under a public name that resolves to it, this package's `moav-admin`, DMS's Prometheus on both networks and Grafana, the three exporters, `169.254.169.254`, and the node's SSH on its two private addresses and on the `dncore_network` gateway address. Fourteen of fourteen. Over UDP, a DNS query to a public resolver is answered and one to DappNode's resolver (`bind`) is not, while the same query from inside `moav-awg` is. The rules drop, so a blocked destination times out; it is not refused.
- **The `moav-awg` container's own addresses are not behind those rules.** A connection from a tunnelled client to the container's address on either DappNode network, or to its tunnel address, is refused because nothing listens there, not dropped: it is input to the container, and the rules sit on forwarding. That is why the exporter is not in `moav-awg` ([Metrics](#metrics)), and why nothing may be added there that listens.
- **DMS, AmneziaWG.** The manager wrote the third target and imported the third dashboard, `moav-public-amneziawg`, into the `moav.public dashboards` folder, and a reinstall at the same version left them there. All three targets are `up`. After the download, `amneziawg_peer_transfer_tx_bytes{package="moav.public.dappnode.eth",name="…"}` returns the peer's counter (22.7 MB after the 20 MB download) and `amneziawg_peer_transfer_rx_bytes` the other direction, from Prometheus and through Grafana's datasource; `increase(…[5m])` follows. Every series the dashboard asks for exists: those two, `amneziawg_peer_active`, `amneziawg_peer_latest_handshake_seconds` and `amneziawg_peers_total`.
- What `moav-exporters` can read on `awgmetrics` is the filtered state (interface, public keys, listen port, allowed addresses, last handshake, transfer) and the peer names with their public keys. No private key, no obfuscation parameter and no client endpoint is in either file. The host shows no listener on 9587.
- `docker stop` of `moav-awg` takes 0.6 seconds and exits 0. `amneziawg_peers_total` is 0 and the peer series are gone from the exporter within 10 seconds; after a start they are back.

Since the services were renamed (0.1.5, over 0.1.4, volumes kept):

- **The rename.** All five containers came up under the new names and the old ones were gone. The hand-written configs on `configs` loaded as before. DMS moved the three targets to `moav-singbox.moav.public.dappnode:9102` and `moav-exporters.moav.public.dappnode:9103` and `:9587`, all `up`. From another package's container `moav-admin`, `moav-admin.moav.public.dappnode`, `moav.public.dappnode` and `moav-singbox.moav.public.dappnode` resolve, and `admin.`, `singbox.` and `exporters.moav.public.dappnode` no longer do. Reality, XHTTP and AmneziaWG each passed traffic from the client machine, with egress at the node's address. The dashboards have no service name in a query, so they were not regenerated.

Since Reality moved to 4443 (0.1.6):

- **Reality on 4443.** The server config on `configs` still says 443, and the runtime copy says 4443: the pin works. The client config was changed to 4443 and failed against 0.1.5, then passed against 0.1.6, with egress at the node's address. `moav-singbox` listens on 4443, 8388, 8389 and the exporter's 9102, and the host listens on 4443 and nothing on 443; a connection to 443 from outside is refused.

Since the GeoIP database was shipped (0.1.7):

- **GeoIP, from an empty volume.** With the `geoip` volume emptied, the install ended with `moav-exporters` fetching the December file (about 8 MB) before starting its exporters; the `moav-singbox` exporter had started without it, saw the file appear and started again within 10 seconds. With the Reality and XHTTP test clients connected, `singbox_connections_by_country` and `xray_connections_by_country` carry `country="PT"` in DMS's Prometheus, where the client machine is; `amneziawg_active_peers_by_country` stays `XX`, as designed.
- **Update and refresh.** A restart of `moav-exporters` in the same month downloads nothing ("the database is current"). With the stamp set back a month, a restart downloaded the file, the exporters restarted to load it, and the sing-box exporter restarted by itself within 12 seconds. The file's inode changed (rename).
- **Fail soft.** In a container with no network: a stale stamp keeps the old file (same checksum) and exits 1; an empty volume ends with no file and `XX`; nothing crashes. 0 container restarts.

Since Telegram MTProxy was added (0.1.8, `moav-telemt` on 993/tcp):

- **A Fake-TLS client reaches Telegram through it.** A hand-made client (Fake-TLS hello with the front domain, then the obfuscated2 transport to data centre 2, then one unencrypted `req_pq_multi`) got a `resPQ` with the same nonce back, from another network. The Telegram app itself was not tried.
- **Where it exits.** During a session the container's connections were two: the client, and `149.154.167.51:443` (data centre 2). The data centre's view of the source address cannot be observed from here, so "exits from the node's address" is shown by the connection table and not by an echo service. A plain TLS client asking for the SNI `169.254.169.254` was answered with the front site's real certificate: the name a client sends does not choose where telemt connects.
- **Pins.** The runtime copy has port 993, the API on `127.0.0.1:9091` read-only, raw metrics on `127.0.0.1:9090`, `show = []` and `beobachten = false`, whatever the rendered config says. The log holds no `tg://proxy` link and no client address after sessions.
- **DMS.** The `telemt-api` target is up and the dashboard `moav-public-telemt` is imported. `telemt_api_up`, `telemt_api_octets_total` and `telemt_api_connections_current` are queryable. The data-centre round-trip and middle-proxy panels stay empty in direct mode.
- **Capabilities.** `CapAdd: [NET_BIND_SERVICE]`, `CapDrop: [ALL]`, uid 2000, `no-new-privileges`. As described under [Capabilities](#capabilities), the capability does nothing for that uid; 993 binds without it.

Since AmneziaWG over wstunnel was added (0.1.12, `moav-wstunnel` on 8080/tcp):

- **The tunnel passes traffic.** The AmneziaWG client, with its endpoint on a local UDP port and `wstunnel client -L udp://127.0.0.1:<port>:moav-awg.moav.public.dappnode:51821 --http-upgrade-path-prefix <secret> ws://<node>:8080`, from another network: the handshake completes, and `curl` through the tunnel reports the node's address.
- **Only one destination.** With the right secret, a request for DAPPMANAGER (`172.33.1.7:80`), `moav-admin:80` or `1.1.1.1:443` is refused, and so is the right destination with a wrong secret or none. The client logs an error and no connection is made in each case.
- **Isolation holds through the tunnel.** From inside the tunnel, DappNode's resolver (a UDP query to its `dncore` address) and the node's private address get no answer, and a public resolver answers. The same probes run from inside the `moav-awg` container itself, with no filter in between, do reach DappNode's resolver: so the silence is the egress rules and not an unreachable target. Over TCP, the node's private and gateway addresses and the container's own addresses are refused or silent, as for a direct AmneziaWG client.
- **Privacy and rights.** The container logs at `warn` and holds no client address after sessions. It has no capability (empty effective, permitted and bounding sets), uid 2000, and mounts `configs` read-only.
- DMS has no wstunnel target, by design; the tunnelled user's traffic shows in the `amneziawg` series.

Final regression (0.2.0, installed over 0.1.12, volumes kept):

- Seven containers up under the new names, **0 restarts**, `CapAdd` only on `moav-awg` (`NET_ADMIN`) and `moav-telemt` (`NET_BIND_SERVICE`), `CapDrop: [ALL]` on all.
- Reality (4443), XHTTP (2096), AmneziaWG (51821/udp), AmneziaWG over wstunnel (8080) each exit at the node's address (the clients' own address is different). The Telegram client got its `resPQ` from DC2 through 993 in 0.06 s. Nothing listens on 443 (connection refused from outside), and the host listens on 4443, 8388, 8389, 2096, 993 and 8080.
- GeoIP: the `geoip` volume holds the month's file, writable from `moav-exporters` and read-only in `moav-singbox` (a write there fails). With a client connection held open across a poll, `singbox_connections_by_country{country="PT"}` and `xray_connections_by_country{country="PT"}` are queryable in DMS (the country of the test client's address).
- DMS: all four targets (`singbox-users`, `xray-users`, `amneziawg`, `telemt-api`) are up under the new names; the four dashboards are imported.

Not exercised: Snell on the node; UDP on sing-box and Xray, including 8388/udp (the Shadowsocks client multiplexes over TCP); IPv6 inside the AmneziaWG tunnel (the config is IPv4 only); more than one AmneziaWG peer, and a peer added while `moav-awg` runs; `moav-awg` on an arm64 node; an upload with `dappnodesdk` and an install from its hash; the moav-client dashboard.

Observations about MoaV, not this package:

- **The scrubbed log lags; the fix is [MoaV#403](https://github.com/MotherofallVPNs/MoaV/pull/403), open against `dev`.** The scrubber is `awk` reading a FIFO, `awk` is `mawk` in `debian:bookworm-slim`, and `mawk` fills a 4 kB block before it handles a line unless it is started with `-W interactive`. On the node, with the entrypoint this package pins (v2.5.2), five connections in a row left the log at 0 bytes and the per-user series empty. With the entrypoint from that pull request copied into the same container, every new connection moved `singbox_user_connections` within two seconds. The pinned file was put back: the fix reaches this package with the MoaV release that carries it, through the bump described under [Pins](#pins).
- **Xray's access log keeps destinations; sing-box's log does not.** MoaV scrubs the sing-box log before it reaches the disk, so that no file pairs a user with what they connected to. Xray has no such step. MoaV's template sends the access log to the `metrics` volume for the exporter, and every line there carries the client's address, the destination host and port, and the user: seen on the node after the XHTTP check. The exporter uses the user and the client address from it and nothing else. The file is capped at 32 MiB, is readable by every user in the two containers that mount the volume, and is not in the backup. This is MoaV as released (v2.5.2, and `dev` today), so it is listed under [Open points](#open-points) and not changed here.
- **MoaV's AmneziaWG entrypoint says "kernel mode" when it is not.** It starts `amneziawg-go awg0` in the background and keeps that PID. `amneziawg-go` without `-f` puts itself in the background, so that PID is gone at once, and a minute later the monitor loop logs `amneziawg-go exited but awg0 is still up (kernel module active)`. On the node the interface is a tun device, the daemon is running under another PID, and no AmneziaWG module is loaded. The message is wrong and nothing else follows from it here, except that MoaV's clean-up signals the PID that is gone; the daemon ends with the container.
- MoaV's Xray template still sets `freedom`'s `domainStrategy`, which Xray 26.11.9 reports as deprecated and moves to `sockopt.domainStrategy` by itself at start. It works today.
- The exporter learns traffic by polling the Clash API's open connections every 15 seconds, so a connection that opens and closes between two polls is not counted in the per-protocol series.
- The exporter asks the Clash API for sing-box's version on its first poll and then every three hours. Here it starts before sing-box, so the first poll finds nothing listening and `singbox_version_info` is missing for the first three hours after a start. Nothing in MoaV's compose orders its exporter after sing-box either. A retry until the version is known would be a small change in MoaV's exporter; it is not made here.
- A multiplexed client (MoaV's Shadowsocks-2022 bundle enables `h2mux`) opens one connection and carries its requests as streams. sing-box logs a stream without the user name, so `singbox_user_connections` counts multiplex sessions for such a client, not requests.

### Control plane, phase 1 (0.3.0, on the test node)

- **A fresh install relays with no hand-written config.** The `state` and `configs` volumes were removed, then the package was installed. `moav-admin` made the identity and the first user, rendered a config for each of the seven protocols, wrote `.generation`, and sent `admin-password` and `admin-url` to DAPPMANAGER (both keys read back through `packageGet`; the password was never printed). Every protocol container left its idle gate and listened, and DMS's targets for the package were `up`.
- **The bundle, from this machine.** The admin page was opened through an SSH tunnel with that password (a wrong or no password gets 401). The overview showed seven of seven protocols listening. User 1's bundle was fetched from it, and each client below was built from the bundle's files:
  - Reality, Shadowsocks-2022, XHTTP, AmneziaWG and AmneziaWG over wstunnel each passed traffic with the egress address equal to the node's. Reality's `server_port` in the bundle is 4443.
  - Telegram MTProxy: a hand-made Fake-TLS client with the bundle's secret got Telegram's `resPQ` from data centres 2 and 4; a wrong secret got nothing.
  - Egress isolation, TCP, through Reality, Shadowsocks-2022 and XHTTP: DAPPMANAGER, `moav-admin`, `my.dappnode`, `169.254.169.254` and the node's private and gateway addresses get no answer while a public site loads.
  - Egress isolation through AmneziaWG, direct and inside wstunnel, TCP: fourteen internal targets (DAPPMANAGER on both networks and under a public name that resolves to it, DMS's Prometheus on both networks and Grafana, the three exporters, `moav-wstunnel`, the metadata address, the node's SSH on its two addresses) answer from inside `moav-awg` and get no answer through either tunnel, while a public address answers through both. A DNS query to DappNode's resolver is answered inside `moav-awg` and not through the tunnel.
- **A toggle reaches the service without a hand restart.** `ENABLE_SNELL=false` was set with DAPPMANAGER's `packageSetEnvironment`. `moav-admin` restarted, changed `.generation`, and `moav-singbox` logged "the config changed; stopping", restarted by itself, listed no `snell-in` and no longer listened on 8389. Reality, Shadowsocks-2022 and XHTTP still passed traffic. Setting it back to `true` brought `snell-in` and 8389 back.
- **AmneziaWG takes a new peer without a restart.** A second user was added to `state` and `moav-reconcile` run again. `moav-awg` kept its start time and restart count (0), logged "the peers were updated on the running interface", and `awg show` listed two peers; the client tunnels that were already up kept their transfer counters and went on passing traffic, with the egress address still the node's. `moav-singbox`, `moav-xray` and `moav-telemt` restarted, as designed. Removing the user and reconciling again took the peer out the same way, and `.generation` returned to its first value: it is a digest of the installed configs.
- **No secret in a log, an env or a metric.** The Reality, Shadowsocks, Snell, wstunnel and AmneziaWG server secrets, user 1's credentials and the admin password were each searched for in every container's log, environment and command line, and in the four metrics endpoints: no hit. (One user's AmneziaWG *public* key is a metric label; MoaV's exporter does that, and it is not a secret.)
- `docker inspect`: `moav-admin` runs as 2000:2000 with `cap_drop: ALL`, 192 MB and half a CPU; no new capabilities anywhere.

Not covered: the Telegram app itself, a client on a phone, UDP for Shadowsocks-2022, and a second fresh install on a node with UPnP.

### Control plane, phase 2 (0.4.0, on the test node)

Checked on top of phase 1's install (`user01` came through the upgrade with its state), with the clients run from this machine in Docker, so that the exit address could be compared with the node's. Every client was built from the files of a bundle the admin page produced.

- **Create.** `POST /api/users` with `alice` made her in about two seconds: one reconcile, one new generation. Reality, Shadowsocks-2022, XHTTP, AmneziaWG, AmneziaWG over wstunnel and the Telegram proxy (a hand-made Fake-TLS client with her secret; resPQ from data centres 2 and 4, and the server's reply carried her secret's HMAC) all passed, with the egress address equal to the node's. `user01` passed the same six before and after. Egress isolation held for `alice`: through Reality, Shadowsocks-2022 and XHTTP, nine internal targets (DAPPMANAGER on both networks, `moav-admin`, `my.dappnode`, the metadata address, the node's private addresses) got no answer while a public site loaded; through AmneziaWG, direct and inside wstunnel, seven internal addresses got none while a public one answered. A duplicate name (also with another case) is 409, a bad name or count 400, no password 401, and a change without `X-Moav-Admin: 1` 403.
- **Revoke.** Before: `awg show` listed two peers and `moav-awg` had started at one time with zero restarts. After `DELETE /api/users/alice`: one peer, the same start time, zero restarts, and the log line "the peers were updated on the running interface". `moav-singbox`, `moav-xray` and `moav-telemt` each logged "the config changed; stopping" once and came back. With her old bundle, Reality, Shadowsocks-2022, XHTTP, AmneziaWG, AmneziaWG over wstunnel and the Telegram proxy all failed, in the same run in which `user01` passed all six. Her state was in `state/revoked/alice-<timestamp>` (mode 700), not in `state/users/`, and her bundle page was 404.
- **Regenerate.** `POST /api/users/user01/regenerate`: the new bundle passed all six; the old bundle failed on all six. `user01` kept its AmneziaWG address, and `moav-awg` was not restarted.
- **Batch.** `{"name":"team","count":3}` made `team-1` to `team-3` with one reconcile ("created 3 user(s)", one new generation); doing it again with 2 made `team-4` and `team-5`. All five were revoked afterwards, one call each. A new user is given the next free AmneziaWG address after the ones already held, never one still to be added for someone else.
- **`INITIAL_USERS`.** Raised from 1 to 3 with `packageSetEnvironment` (which restarts `moav-admin`): the log said "created 2 user(s) up to INITIAL_USERS=3", and exactly `user02` and `user03` appeared, `user01` untouched. Lowered to 2: nothing created, nothing removed. After `user03` was revoked and the value set back to 3, a restart did not make it again.
- **Last seen.** After traffic as `user02` the list showed "just now" with the active dot, while a user with no traffic since the restart showed "never". AmneziaWG's time is the exporter's latest handshake; sing-box and Xray have no time in their metrics, only a count and an active flag, so `moav-admin` notes when a count goes up; telemt's exporter has no per-user series. Held in memory only.
- **No secret anywhere.** 52 values (every user's UUID, password and per-protocol secrets, including a revoked user's, the server's Reality, Shadowsocks, Snell, wstunnel and AmneziaWG keys, and the admin password) were searched for in the logs and the `docker inspect` output of all seven containers, DAPPMANAGER and DMS's Prometheus, in the four metrics endpoints, in the overview, users and revoke pages and the API, and in the command lines of `moav-admin`'s processes: no hit.

Not covered: a phone client, the Telegram app itself, a session in a real browser (the pages were fetched, the page script was run against a stub of the DOM to check the requests it makes, and the same requests were made with `curl`), and two administrators changing users at once (changes are serialized by a lock in the app).

### Control plane, phase 3 (0.5.0, on the test node)

Checked on top of phase 2's install (the `state` volume, its users and the owner's password came through the upgrade), with the clients run from this machine in Docker, so that the exit address could be compared with the node's. Every number below is from the node. The Snell toggle, the rotation, the host switch, the AmneziaWG re-pin and the last-seen restart were run on the first 0.5.0 install; the image was then rebuilt with the UDP and CGNAT rule in the reachability check, its summary wording and a 400 for an unknown address choice, and the telemt toggle, reachability (including the blocked port), traffic through every protocol, the rotated password's survival of a reinstall and the secret search were run on that one.

- **Status page.** All seven protocols show enabled, configured, listening and serving (wstunnel: "no exporter"), "7 of 7 listening". `ENABLE_SNELL=false` through `packageSetEnvironment`: after `moav-admin` restarted, the page showed Snell `off`, the other two sing-box protocols `starting` and then `listening`, and "the config changed" as the last restart of the three sing-box protocols; set back to `true` it was `listening` again. The same with `ENABLE_TELEMT`: `off`, "6 of 6", then back to 7 of 7. A fresh `user01` handshake showed in the AmneziaWG table ("6 seconds ago", 2.96 KiB received, 5.98 KiB sent) and `ip_forward is 1`; a peer that never connected says "never". Telemt's live numbers (connections, accepting, traffic) come from its exporter.
- **Password rotation.** A wrong current password is refused (403, and it counts toward the rate limit); the right one returned a new 24-character password once. Then the old password got 401 and the new one 200, the `admin-password` on the package page (read back through `packageGet`, compared by SHA-256, never printed) was the new one, and after a restart of `moav-admin` and a reinstall the new password still worked and no other was made. Without a password the endpoint is refused (401), and the settings endpoint without the `X-Moav-Admin` header (403).
- **IP or host name.** `POST /api/settings {"bundle_host":"hostname"}`: a bundle fetched afterwards carried `d532e7dbec8132ca.dyndns.dappnode.io` in Reality, XHTTP, AmneziaWG and the wstunnel command (host strings only were read); switched back to `ip`, they carried `68.183.1.154`. An unknown value is a 400. All six protocols passed traffic from the hostname bundle and from the IP bundle (below).
- **Reachability.** On the test node (public IP, no UPnP) all eight published ports report reachable (six TCP; the two UDP ports "not refused"), the Status page says UPnP is not available, and `reachability` was on the package page: "All 8 published ports are reachable from outside (2 UDP: nothing refused them, which is all a UDP probe can show). UPnP is not available." The failure path was exercised by dropping the admin container's connections to `68.183.1.154:2096` for a minute: the check reported 2096/tcp "not reachable: forward it on your router", the overview showed the banner, the package page's summary said "7 of 8 ... Not reachable: 2096/tcp. Forward them on your router", and after the rule was removed the next check and the package page were back to all reachable. The CGNAT note and the `NO_NAT_LOOPBACK` path were run offline, against an address in `100.64.0.0/10`, an address nothing answers on and the variable set.
- **Traffic from a UI bundle.** With the bundle on the IP and again on the host name, Reality, Shadowsocks-2022, XHTTP, AmneziaWG and AmneziaWG over wstunnel each gave the node's address as the exit address (the direct address of this machine was different), and a hand-made Fake-TLS client with the bundle's Telegram secret got telemt's ServerHello with a server digest that is valid for that secret, where a wrong secret got one that is not. Snell has no client here and was not exercised. Egress isolation was not run again; nothing in this change touches those rules.
- **Telemt without `NET_BIND_SERVICE`.** `docker inspect`: `CapAdd=[]`, `CapDrop=[ALL]`, uid 2000; `/proc/1/status`: all five capability sets are `0`, `NoNewPrivs: 1`; 993 listens on `0.0.0.0` and the Fake-TLS handshake above is answered. The capability is dropped.
- **`amneziawg-go` restarted under MoaV's monitor.** A third user was made (`syncconf`, no restart: three peers on the interface), then `pkill amneziawg-go` in `moav-awg`. MoaV's monitor recreated `awg0` after about 40 seconds with the peer list it read at its start (two peers); within the 5 second poll the watcher logged "the peers on the running interface were not the config's (the interface was recreated); applied the config" and `awg show` listed three again. No container restart.
- **Last seen survives a restart of `moav-admin`.** After traffic as a user on Reality only, `state/admin/lastseen.json` held that user's name and the exporter's active time; after `docker restart` the list showed "in the last 5 min" for them and "6 min ago" for `user01`, where phase 2 showed "earlier" for both. The file holds no address (searched for a dotted quad: none).
- **No secret anywhere.** 31 values (every user's credentials including a revoked user's, the server's Reality, Shadowsocks, Snell, wstunnel and AmneziaWG keys, and the admin password) were searched in the log, `docker inspect` output and process command lines of all seven containers, the four exporters' metrics, the pages and the API, the package's record in DAPPMANAGER (without its `admin-password` key) and Prometheus' series for the package: no hit. A bundle page shows its own user's credentials and the server values every bundle carries, by design.
- `python3 -I moav/scripts/validate.py` passes; compose is 4.5 KB; shellcheck is clean at warning level.

Not covered: UPnP on a real router, a node behind CGNAT (the warning was run against made-up addresses and a blocked port), a session in a real browser (the pages were fetched, and the page script was run against a stub of the DOM to check the requests it makes), a phone client, Snell, the Telegram app itself.

### Admin page polish and QR codes (0.5.1, on the test node)

Installed over 0.5.0 with `scripts/dev-install.sh moav`, volumes kept. The pages were fetched with the password check switched off in a throwaway second process of the same code (the real password is shown once and was not at hand); the same container, port 8443, without a password answers 401 on `/`, the logo, a bundle and a POST.

- **Header.** The MoaV logo (`app/static/moav-logo.png`, 112 px, served from `/static/`) and "MoaV on DappNode" beside it; rendered in headless Chrome on the dark theme.
- **Status page.** With all eight ports reachable it shows one line ("All 8 published ports are reachable from outside. Checked just now.") and the port table, with no UPnP paragraph. With the admin container's connections to 2096/tcp dropped (`iptables` on the node, removed afterwards) the UPnP sentence and the forwarding instructions came back and 2096/tcp read "not reachable: forward it on your router". The `reachability` summary drops its UPnP clause when everything is reachable.
- **User page.** Sections in order: Subscription (text and a copy button, no QR: it is a base64 blob that subscription apps import by paste), `moav://` (its subtitle links moav-client), then Reality, XHTTP, Shadowsocks-2022, AmneziaWG, AmneziaWG over wstunnel and the Telegram proxy, each with an inline SVG QR drawn by segno. A payload too long for a QR is shown without one. The page opens in about 2.3 s on this half-core container (about 1.2 s before), nearly all of it MoaV's generator, which was already there.
- **QR PNGs in the zip.** `qrencode` is not in the image, so MoaV wrote none and README.html embedded none (`bundle_readme.py` reads `*-qr.png` while it is made). `bin/qrencode` now stands in: it only writes down what was asked, and one `qrencode --flush`, which the Dockerfile adds to `generate-user.sh` before the README step (a count-checked `sed`, like the Reality port patch), draws them all in one process (`bin/qrencode-flush`, segno; a Python process per QR cost 3.5 s here). `bundles.render()` adds `moav-qr.png` and `amneziawg-wstunnel-qr.png`. The zip lists `reality-qr.png`, `xhttp-qr.png`, `shadowsocks-qr.png`, `snell-qr.png`, `amneziawg-qr.png`, `amneziawg-wstunnel-qr.png`, `telegram-proxy-qr.png` and `moav-qr.png`; the README embeds 22 PNG data URIs and has no empty `src`. All seven QRs of the link and config files, decoded with OpenCV from the downloaded zip, gave back the text of their files. The Telegram QR is `telegram-proxy-qr.png`, the name MoaV's README reads, not `telegram-qr.png`.
- **One mask.** segno scores eight masks per code in Python; fixing one (any is valid) cut the page's QR time by about three quarters.
- **Traffic from a UI bundle.** Reality (sing-box client, exit address `68.183.1.154`, direct address different) and AmneziaWG (`amneziawg-go`, handshake, exit address `68.183.1.154`).
- All services 0 restarts; DMS targets up.

## To check on the test node

- [x] DAPPMANAGER's own validation accepts the manifest, compose and wizard.
- [ ] The disclaimer is shown as must-accept. The development install does not show it.
- [x] 4443 and 80 bind as uid 2000 with no capability (443 was checked the same way).
- [ ] What the owner sees when another package already holds a port this one publishes. Reality is on 4443 so as not to meet the HTTPS package on 443; the failure itself was not exercised.
- [ ] UPnP forwards 4443/tcp, 8388/tcp+udp, 8389/tcp, 2096/tcp, 993/tcp, 8080/tcp and 51821/udp. The test node has a public IP and no UPnP; the Status page reports all eight ports reachable from outside (the two UDP ones as "not refused"). A real router, with and without UPnP, and a CGNAT line, are not covered.
- [x] Egress isolation over TCP against `my.dappnode`, other packages and both DappNode networks.
- [ ] Egress isolation over UDP on sing-box, and against a LAN and a router. The test node has neither. Over UDP through AmneziaWG it holds against DappNode's resolver.
- [x] The named volumes come up owned by uid 2000 under DAPPMANAGER's container creation order, and survive a reinstall.
- [ ] Backup and restore of `state` and `configs` as uid 2000.
- [x] DMS imports the four dashboards as `moav-public-singbox`, `moav-public-xray`, `moav-public-amneziawg` and `moav-public-telemt`, and the four targets are up.
- [ ] Telegram MTProxy with the Telegram app itself (a hand-made client was used).
- [x] DAPPMANAGER accepts `cap_add: NET_ADMIN` and the `/dev/net/tun` device on `moav-awg`, and the tunnel forwards with that capability alone.
- [x] `deploy.resources.limits` shows up in `docker inspect`.
- [x] `http://moav.public.dappnode` reaches the main service from inside DappNode's network, and `moav-admin` publishes no port. Not tried over the owner's VPN.
- [x] A native amd64 build.
- [x] A build with `dappnodesdk`, in its test mode (no save, no upload).
- [ ] An upload with `dappnodesdk`, and an install from the IPFS hash it gives.

## Open points

Marked `TODO(Shayan)` because they need a decision, not more code.

- **Control plane: built, all three phases** (0.5.0; [CONTROL_PLANE.md](CONTROL_PLANE.md), [docs/DESIGN-control-plane.md](../docs/DESIGN-control-plane.md)). What is left for the package is publishing (DECISIONS, "Still open").
- **TODO(Shayan): UDP egress isolation against the capability ceiling.** sing-box routes a UDP session on its first packet; later packets can name any destination. MoaV closes that with an `iptables` filter in the container, which needs `NET_ADMIN`. The roadmap allows nothing beyond `NET_BIND_SERVICE` in this phase, so the filter is not installed, and MoaV's entrypoint logs a warning and carries on. DECISIONS, section 4, says the package does not ship without egress isolation. The choices are `NET_ADMIN` on `moav-singbox`, no UDP in Phase 2 (drop 8388/udp), or accepting the gap. Xray checks every packet and is not affected.
- **The Xray access log: decided, waiting on a MoaV release.** At MoaV v2.5.2, the release this package pins, the log holds user, client address and destination for every XHTTP connection, on the `metrics` volume (see the observations above). The decision was a scrubber in MoaV's Xray entrypoint, as for sing-box, and it is done: [MotherofallVPNs/MoaV#404](https://github.com/MotherofallVPNs/MoaV/pull/404) counts each line per user, country and site inside the Xray container and scrubs it before it is written. This package takes it when `MOAV_VERSION` moves to a release that contains it; that bump also adds Python and the GeoIP mount to the `moav-xray` image and drops the exporter's read of the log. Until then [docs/PRIVACY.md](../docs/PRIVACY.md) describes the gap.
- **Reality on 4443: resolved.** Decided by Shayan (DECISIONS, section 13). DappNode's HTTPS package holds 443, so Reality's published port is 4443, and `moav-singbox` pins the Reality inbound's `listen_port` to it in the runtime copy. The control plane now carries it into the client configs (`PORT_REALITY`, patched into MoaV's scripts at image build with assertions), so the port can change in a later release.
- **Lifetime totals: decided, waiting on a MoaV release.** DECISIONS, section 6, says the exporters carry lifetime counters on a named volume. The sing-box and Xray exporters now do, upstream ([MotherofallVPNs/MoaV#405](https://github.com/MotherofallVPNs/MoaV/pull/405): one state file per exporter on MoaV's `exporter_state` volume, reset-aware). This package takes it when `MOAV_VERSION` moves to a release that contains it; until then those two exporters start from zero after a restart, and the dashboards use range queries.
- **GeoIP: resolved.** The `moav-exporters` container downloads DB-IP's country database into the `geoip` volume at every start and once a month, so country labels are real instead of `XX`. See [Metrics](#metrics). What is left open: the database is a monthly download from db-ip.com, unpinned by nature, with no checksum to compare against.
- **Service keys: resolved.** Every core service key starts with `moav-` (`moav-admin`, `moav-singbox`, `moav-xray`, `moav-telemt`, `moav-wstunnel`, `moav-awg`, `moav-exporters`), as in `moav-snowflake`: a service also gets a bare DNS name on DappNode's shared network, and a generic one could collide with another package's. The build directories keep their short names. `moav-exporters` still holds the Xray and AmneziaWG exporters; nothing forces the Xray one into `moav-xray`, because its stats API is already read there. The AmneziaWG one stays out of `moav-awg`, which is root with `NET_ADMIN`.
- **TODO(Shayan): wizard defaults.** One user at first start (MoaV's default) and a wizard maximum of 10, this package's number. Depends on the target operator (DECISIONS, still open, Q2).
- **The `setpriv` shim: decided, waiting on a MoaV release.** MoaV's sing-box entrypoint now skips the privilege drop when it is already non-root ([MotherofallVPNs/MoaV#406](https://github.com/MotherofallVPNs/MoaV/pull/406)). When `MOAV_VERSION` moves to a release that contains it, `singbox/setpriv-shim.sh` and the matching Dockerfile guard come out.
- **TODO(Shayan): minimum DappNode version.** `0.3.28` is the version the research was done against; it has not been tested as a lower bound. Author contact (`info@moav.sh`) and the licence (MIT, LICENSE at the repo root) are settled.
- **Disclaimer wording.** `disclaimer.md` is our text. DappNode will be asked whether they require particular wording (DECISIONS, "Still open").
- **Registry.** `public.dappnode.eth` is proposed; DappNode has yet to be asked. A change to `dnp.dappnode.eth` shortens every alias and the dashboard uids.
