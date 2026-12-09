# moav

DappNode package `moav.public.dappnode.eth`: the MoaV core, domainless first. Reality, Shadowsocks-2022 and Snell on sing-box, XHTTP on Xray, and DMS monitoring. Phase 2 of [the roadmap](../docs/ROADMAP.md).

**State: scaffold, installed on the test node. The package installs through DAPPMANAGER and runs, and DMS scrapes it. As shipped it still relays nothing: the package-side control plane is a stub ([CONTROL_PLANE.md](CONTROL_PLANE.md)). Reality, Shadowsocks-2022 and XHTTP were checked end to end with server configs written to the `configs` volume by hand ([Checked so far](#checked-so-far)).**

## Layout

```
moav/
├── dappnode_package.json              manifest
├── docker-compose.yml                 four services, five published ports
├── setup-wizard.json                  protocol toggles, Reality target, users to create
├── getting-started.md                 shown to the operator after install
├── disclaimer.md                      must-accept text: the residential exit
├── avatar.png                         MoaV logo, 300 x 300
├── prometheus-targets.json            two scrape targets for DMS
├── singbox-grafana-dashboard.json     generated, do not edit by hand
├── xray-grafana-dashboard.json        generated, do not edit by hand
├── CONTROL_PLANE.md                   what is stubbed, requirements, open decisions
├── admin/                             STUB: placeholder for the control plane
│   ├── Dockerfile
│   ├── entrypoint.sh
│   └── stub.html
├── singbox/
│   ├── Dockerfile
│   ├── dappnode-entrypoint.sh         waits for a config, pins egress isolation and the Clash API, starts the exporter
│   └── setpriv-shim.sh                stands in for the privilege drop MoaV does as root
├── xray/
│   ├── Dockerfile
│   └── dappnode-entrypoint.sh         waits for a config, pins egress isolation and the stats API
├── exporters/
│   ├── Dockerfile
│   └── entrypoint.sh                  runs the Xray exporter
└── scripts/
    ├── validate.py                    offline checks
    ├── gen-dms-dashboards.py          derives the dashboards from MoaV's
    ├── dev-install.sh                 builds and installs on a node, without IPFS
    └── dev-release.py                 the install request, with the release files folded in
```

The release files sit in the package root because DappNode only looks there.

## Services

| Service | Alias | What it runs | Published ports |
|---|---|---|---|
| `admin` (main) | `admin.moav.public.dappnode`, `moav.public.dappnode` | **Stub.** A static placeholder page on `:80` | none |
| `singbox` | `singbox.moav.public.dappnode` | sing-box under MoaV's entrypoint: Reality, Shadowsocks-2022, Snell. MoaV's sing-box exporter beside it on `:9102` | 443/tcp, 8388/tcp, 8388/udp, 8389/tcp |
| `xray` | `xray.moav.public.dappnode` | Xray under MoaV's entrypoint: VLESS + XHTTP + Reality | 2096/tcp |
| `exporters` | `exporters.moav.public.dappnode` | MoaV's Xray exporter on `:9103` | none |

Volumes: `state` (keys and users, `admin` only), `configs` (rendered configs; `admin` writes, `singbox` and `xray` read), `logs` (sing-box's scrubbed log and cache, `singbox` only), `metrics` (Xray's stats snapshots and access log; `xray` writes, `exporters` reads). The manifest's `backup` covers `state` and `configs`.

With no config on the `configs` volume, `singbox` and `xray` idle. That is the state the stub leaves them in. The sing-box exporter answers while `singbox` idles, so its scrape target is up whenever the container is.

## Metrics

Each exporter sits where its data is.

- **sing-box: inside the `singbox` container.** MoaV's exporter takes user names from the scrubbed log and everything else (traffic and connections by protocol, open connections, the sing-box version) from sing-box's Clash API. That API is a control API: `/connections` lists every client address next to what it is connected to. So it listens on `127.0.0.1:9090` of the `singbox` container and nowhere else, and the exporter runs in the same container to reach it. `dappnode-entrypoint.sh` fixes both ends of that address and overwrites whatever `clash_api` the rendered config carries.
- **The Clash API has a secret, and nothing carries it around.** The entrypoint makes 24 random bytes at every start, writes them into the runtime copy of the config and gives them to the exporter in that one process's environment. The secret is not stored, is not in the container's environment (which DAPPMANAGER shows to every package) and never leaves the container. The egress rules already stop a tunnelled client from dialling loopback; the secret is there so that rule is not the only thing between a user and `/connections`.
- **The exporter runs as the container's user**, uid 2000 with no capabilities, the same as sing-box. A container that starts unprivileged cannot switch to a second user, so this exporter is no longer `nobody` and can read what sing-box can, the `configs` volume included. It starts before the config gate and is restarted in place if it exits, so a metrics failure does not take the proxy down.
- **Xray: the stats API inside `xray`, the exporter in `exporters`.** Xray's counters come from its API, which is a control API as well: with `HandlerService` it adds and removes users and inbounds. MoaV already keeps it off the network: its Xray entrypoint asks `127.0.0.1:10085` for the counters every 15 seconds, inside the `xray` container, and writes them as snapshot files to the `metrics` volume. The exporter, in `exporters` as `nobody`, reads those files and the access log from the same volume, and never talks to Xray. So nothing moves here, and there is no secret.
- **The stats API is not left to the rendered config.** `xray/dappnode-entrypoint.sh` gives MoaV's entrypoint a copy of the config in which the API is `StatsService` alone, the per-user and per-inbound counters are on, the only way in is the `api-in` inbound on `127.0.0.1:10085`, and no other routing rule leads to it. A rendered config needs none of that, and one that asks for more, or for another address, does not get it.

The traffic series are labelled by inbound. sing-box: `protocol="<type>/<tag>"`, `vless/vless-reality-in` for Reality and `shadowsocks/shadowsocks-in` for Shadowsocks-2022. Xray: `inbound="<tag>"`, `vless-xhttp-reality` for XHTTP, on `xray_inbound_upload_bytes` and `xray_inbound_download_bytes`.

## Capabilities

**None.** Every service has `cap_drop: ALL`, no `cap_add`, `no-new-privileges`, no devices, and runs as a non-root user from its first process: uid 2000 for `admin`, `singbox` (sing-box and its exporter) and `xray`, `nobody` (65534) for `exporters`.

The roadmap allows `NET_BIND_SERVICE` in this phase. It is not used, for two reasons that were checked on Docker 29:

- Docker sets `net.ipv4.ip_unprivileged_port_start=0` inside a container's network namespace, so uid 2000 binds 443 and 80 with no capability.
- For a non-root user Docker puts an added capability in the bounding set only. With `no-new-privileges` the process can never raise it, so `cap_add: NET_BIND_SERVICE` would have no effect.

If a DappNode host turns out not to set that sysctl, the fallback is `cap_add: NET_BIND_SERVICE` plus a file capability on the two binaries, at the cost of `no-new-privileges` on those services.

MoaV itself runs sing-box differently: the container starts as root with `NET_ADMIN`, `SETUID`, `SETGID`, `CHOWN`, `DAC_OVERRIDE` and `FOWNER`, and drops to `moav` at the end of the entrypoint. Here the container starts as `moav`, and `setpriv-shim.sh` replaces that last step.

## What is reused from MoaV, and what is added

Nothing from MoaV is copied into this repo. The Dockerfiles fetch these files from MoaV at the release in `dappnode_package.json`, each checked against a SHA-256:

- `scripts/sing-box-entrypoint.sh`: config check, egress isolation, log scrubbing
- `scripts/xray-entrypoint.sh`: egress isolation, stats snapshots, access-log cap
- `scripts/lib/egress-isolation.sh`: the block list and the config rewrites (Phase 0)
- `exporters/singbox/main.py`, `exporters/xray/main.py`, `exporters/lib/geoip.py`

The dashboards are derived from MoaV's `singbox.json` and `xray.json` by `scripts/gen-dms-dashboards.py`. Only the datasource uid and the dashboard uid change.

Added for DappNode:

- **Start-up gate.** MoaV's entrypoints exit when there is no config. Here that would be a restart loop until the control plane exists, so `dappnode-entrypoint.sh` idles until a config appears.
- **Egress isolation pinned on.** MoaV has an `EGRESS_ISOLATION` switch. The entrypoints set it to `on` after reading the environment, and the compose does not carry it, so it is not a setting (DECISIONS, section 4).
- **Non-root from the start**, and the `setpriv` shim that follows from it.
- **`/tmp` emptied at every start** of `singbox`. MoaV runs the container read-only with a tmpfs on `/tmp`; DappNode accepts neither compose key, and a restarted container keeps its filesystem. MoaV's entrypoint skips log scrubbing when its FIFO in `/tmp` already exists, so without this a restart wrote user names next to destinations to the `logs` volume. The Dockerfile fails the build if the FIFO moves.
- **The Xray stats API pinned to localhost, read-only.** MoaV's template already renders it that way; here it does not depend on what is rendered ([Metrics](#metrics)). MoaV's entrypoint reads a fixed path, `/etc/xray/config.json`, and `configs` is read-only, so `/etc/xray` is the container's own directory and holds the pinned copy, mode 600, rewritten at every start. The Dockerfile fails the build if MoaV's entrypoint stops reading that path or stops querying `127.0.0.1:10085`.
- **The sing-box exporter inside `singbox`, the Clash API on localhost.** MoaV runs the exporter in its own container and opens the Clash API to its Docker network with a stored secret. DappNode has one flat network shared by every package, so here the API stays on `127.0.0.1` and the exporter moves in beside it ([Metrics](#metrics)). The Xray exporter keeps its own container, as `nobody`.
- **No GeoIP, no site analytics.** `maxminddb` and `exporters/lib/sitestats.py` are left out, so the exporters are stdlib-only.
- **No source-compile fallback for Xray.** MoaV compiles Xray when the release download fails. Here the build fails instead.

## Pins

| What | Version | Pinned by | Where |
|---|---|---|---|
| MoaV files | v2.5.2 | release tag + SHA-256 per file | manifest `upstream`, compose build args, Dockerfiles |
| sing-box | v1.14.6 | release tag + SHA-256 per architecture | manifest `upstream`, compose build arg, `singbox/Dockerfile` |
| Xray-core | v26.11.9 | release tag + SHA-256 per architecture | manifest `upstream`, compose build arg, `xray/Dockerfile` |
| `debian:bookworm-slim` | | digest `sha256:e67eeead…ce0e` | `singbox/Dockerfile` |
| `alpine:3.24` | | digest `sha256:f59abe65…c71bf` | `xray/Dockerfile` |
| `python:3.11-alpine` | | digest `sha256:a10f809a…665c` | `admin/Dockerfile`, `exporters/Dockerfile` |
| MoaV dashboards | v2.5.2 | SHA-256 per file | `scripts/gen-dms-dashboards.py` |

The release checksums were computed from the downloaded assets and match the digests GitHub reports for them, and Xray's published `.dgst` files. The versions are the ones MoaV v2.5.2 itself pins. The base images for sing-box, Xray and the exporters are the ones MoaV's own images use, and the `alpine` and `python` digests are the same as in `moav-snowflake`.

Packages installed with `apt-get` and `apk` are not version-pinned, as in `moav-snowflake`.

### Bumping

1. MoaV: change the MoaV entry in the manifest's `upstream`, and `MOAV_VERSION` in the compose and in the three Dockerfiles that use it. Update every `--checksum` for a MoaV file (the sing-box exporter and `geoip.py` are fetched in `singbox/Dockerfile`, `geoip.py` again in `exporters/Dockerfile`) and the two SHA-256 values in `scripts/gen-dms-dashboards.py`, then run that script.
2. sing-box or Xray: change the version in the manifest, the compose and the Dockerfile, and both architecture checksums. `gh api repos/<owner>/<repo>/releases/tags/<tag> --jq '.assets[] | "\(.name) \(.digest)"'` lists them.
3. A MoaV bump can break the assumptions the Dockerfiles check at build time: that the sing-box entrypoint ends in one `setpriv` call and keeps its log FIFO in `/tmp`, and that the Xray entrypoint reads `/etc/xray/config.json` and queries the stats API on `127.0.0.1:10085`.
4. Run `scripts/validate.py`. It fails if the versions disagree.

## Develop

```bash
scripts/validate.py                     # needs PyYAML
scripts/gen-dms-dashboards.py --check   # the committed dashboards match MoaV

docker compose build                    # Docker 26+ (BuildKit 0.13)
docker compose up -d
docker compose logs -f
```

`docker compose up` publishes 443, 8388, 8389 and 2096 on the machine it runs on. Nothing listens on them while the stub is in place.

To run the data plane without the control plane, write a sing-box and an Xray config to the `configs` volume by hand, as uid 2000, under the names in [CONTROL_PLANE.md](CONTROL_PLANE.md). That is how the checks below were made.

## Install on a node

Without IPFS and without publishing anything, through DAPPMANAGER's development install (`packageInstallDev`, present in 0.2.128). Copy the package to the node and run the script there as root:

```bash
rsync -a --delete moav/ root@<node>:/root/moav-build/
ssh root@<node> /root/moav-build/scripts/dev-install.sh
```

What it does, and what was learned getting there:

1. `docker compose build` on the node, so the images are native. The four tags are `<service>.moav.public.dappnode.eth:<version>`.
2. `docker save` of all four into one tarball. DAPPMANAGER refuses a tarball with a tag missing or a tag it does not expect.
3. `POST /upload` (multipart, field `file`) to DAPPMANAGER on `dncore_network`. The answer is a file id, valid for 30 minutes.
4. `POST /rpc` with `{"method": "packageInstallDev", "params": [{manifest, compose, setupWizard, imageFileId}]}`. `compose` and `setupWizard` are the file contents as strings.
5. Both calls need an admin browser session. The script mints one from the sessions secret in `DNCORE`, which root on the node can read. It is kept in memory and expires after 15 minutes. The MCP API key does not work for `/upload`.

Two things are easy to get wrong:

- **The manifest must already carry the release files.** For a release from IPFS, DAPPMANAGER folds `disclaimer.md`, `getting-started.md`, `prometheus-targets.json` and the dashboards into the manifest, and the DMS manager reads the last two back from `/package-manifest/<dnpName>`. The development install folds nothing. With the bare `dappnode_package.json` the package installs and DMS never hears of it. `dev-release.py` does the folding.
- **`/rpc` takes 100 kB at most.** The request with both dashboards is about 90 kB. `dev-release.py` stops with a message when it goes over. The MCP endpoint has a larger limit and would be the way round it.

- **DMS reads a package's targets and dashboards again only when its version changes.** The DMS manager keeps one record per package with the version it last imported. A reinstall at the same version leaves Prometheus scraping the old targets: moving the sing-box target from `exporters` to `singbox` showed as a target that was down until the manifest and the image tags went from 0.1.0 to 0.1.1. A real release always has a new version; in the dev loop, bump it whenever `prometheus-targets.json` or a dashboard changes. A bump with the same targets (0.1.1 to 0.1.2) leaves both targets up and both dashboards in place.

The package is listed under "My custom packages" (`dappnode.dnp.isDev`). Running the script again replaces the containers and keeps the volumes. The development path does not show the disclaimer and does not check a signature, so neither is tested by it.

`dappnodesdk build` is still the release path, and still not part of the dev loop: it uploads to IPFS, and a node can only install the result once it can fetch that hash. `dappnodesdk` 0.3.56 was run in its test mode, on a copy of the package: `build --skip_save --skip_upload` passes its validation, builds the four images and assembles a release directory with every release file. The upload, and an install from the hash it gives, have not been run.

## Checked so far

### Locally

On Docker 29 (arm64).

- `scripts/validate.py` passes, and so do DappNode's own published validators (`@dappnode/schemas` 0.1.21: manifest schema, setup-wizard schema, compose rules). All JSON files parse, and the shell scripts pass `bash -n`, `sh -n` and `shellcheck`.
- The four images build from the pinned inputs for arm64, and cross-build for amd64. Both binaries report the pinned version on both architectures.
- With empty volumes the four services start and stay up. `admin` answers on `:80` with the placeholder, `singbox` and `xray` idle, and both exporters answer on `/metrics`, the sing-box one from inside the idling `singbox` container.
- `docker inspect` shows the intended user, `CapDrop: [ALL]`, no `CapAdd`, `no-new-privileges`, and the `deploy` limits as memory and CPU limits.
- The shared volumes come out owned by uid 2000 whichever container is created first.
- With hand-written configs on the `configs` volume:
  - `singbox` and `xray` leave the gate within 10 seconds and start as uid 2000 with no effective capabilities. 443, 8388, 8389 and 2096 accept connections. Xray's stats API stays on localhost.
  - The egress rules are in both runtime configs.
  - Through a Shadowsocks-2022 client: a public site loads; the `admin` service by IP, the same service by name, `127.0.0.1` and `169.254.169.254` are all refused.
  - The sing-box log on the `logs` volume carries user names and no destinations, and the exporter counts the connections per user from it.
  - With a rendered config that asks for the Clash API on `0.0.0.0:9090` with its own secret, the runtime config has it on `127.0.0.1:9090` with this run's secret. Another container on the network is refused on 9090, a request on loopback without the secret gets 401, and the exporter's polls succeed. sing-box and the exporter both run as uid 2000 with no effective capabilities.
  - With one Reality and one Shadowsocks-2022 connection held open across a poll, the exporter reports `singbox_protocol_connections` and `singbox_protocol_bytes_up` and `_down` for `vless/vless-reality-in` and for `shadowsocks/shadowsocks-in`.
  - With a rendered Xray config that opens the API on `0.0.0.0:10085` under another tag, with `HandlerService`, and routes a second inbound to it: the runtime config has the API on `127.0.0.1:10085` with `StatsService` alone. Another container on the network is refused on 10085, the second inbound leads nowhere (its rule is gone, and the egress rules drop what dials loopback), and a `HandlerService` call on loopback answers `Unimplemented`.
  - With a rendered Xray config that has no `api`, `stats` or `policy` at all, the snapshots on the `metrics` volume still carry the inbound's counters.
  - With a config that is not JSON, the `xray` container says so and exits; Xray is not started on the previous run's copy.
- Every service stops in about a second, idle or running.

### On the test node

DappNode core with DAPPMANAGER 0.2.128 and DMS 2.0.3, Docker 29, amd64, a public IP and no UPnP. Installed with `scripts/dev-install.sh`.

- The four images build natively for amd64. DAPPMANAGER's validation accepts the manifest, the compose and the wizard, and all four containers start and stay up.
- `docker inspect` on the node shows uid 2000 (`nobody` for `exporters`), `CapDrop: [ALL]`, no `CapAdd`, `no-new-privileges`, and the `deploy` limits as memory and CPU limits. The four volumes come up owned by uid 2000 and survive a reinstall.
- `singbox` binds 443 and `admin` binds 80 as uid 2000 with no capability. `http://moav.public.dappnode` answers from another package's container; `admin` publishes no port.
- **Reality passes traffic.** The control plane is a stub, so the server config was written by hand: MoaV's template cut down to the `vless-reality-in` inbound, with a key pair, a short id and one user generated by `sing-box generate` on the node. The client side is what MoaV's `generate-user.sh` writes for a user.
  - A sing-box 1.14.6 client on another network, with a local SOCKS and HTTP port: `curl` through it reports the node's IP as the exit, and a direct `curl` reports the client's own.
  - moav-client 1.5.0 (`proxy-core` and its sing-box) with the same share link: the endpoint probes healthy and its SOCKS5 and HTTP ports exit from the node's IP. The dashboard itself was not looked at.
- **Egress isolation through Reality, TCP.** `my.dappnode`, DAPPMANAGER by address on both DappNode networks, this package's `admin` by name and by address, DMS's Prometheus by name, `127.0.0.1` and `169.254.169.254` are all refused, while a public site loads.
- **DMS.** The manager wrote both targets to Prometheus' `file_sd` directory and imported both dashboards, as `moav-public-singbox` and `moav-public-xray`, into a `moav.public dashboards` folder. Both targets are `up`. After Reality traffic, `singbox_user_connections{package="moav.public.dappnode.eth",user="…"}` returns the user's count from Prometheus and through Grafana's datasource, and `increase(…[5m])` follows it.
- A `docker restart` of `singbox` used to leave the log unscrubbed (see "Added for DappNode"). With `/tmp` emptied at start, scrubbing is on after every restart and the file on the `logs` volume holds no destination.

Since the sing-box exporter moved into `singbox` (installed as 0.1.1, over 0.1.0, volumes kept):

- `singbox` runs sing-box and the exporter as uid 2000 with no effective capabilities; `exporters` mounts the `metrics` volume only. No `CLASH_*` value is in any container's environment. The runtime config has the Clash API on `127.0.0.1:9090`; from inside the container it answers 401 without the secret, and the host shows no listener on 9090 or 9102.
- **Shadowsocks-2022 passes traffic.** The server config is the Reality one plus MoaV's template `shadowsocks-in` inbound (`2022-blake3-aes-128-gcm`, 8388, a server key and one user key from `sing-box generate rand` on the node). The client side is what MoaV's `generate-user.sh` writes for a user.
  - A sing-box 1.14.6 client on another network, with a local mixed port: `curl` through it reports the node's IP as the exit, and a direct `curl` reports the client's own. The Reality client still does the same.
  - moav-client 1.5.0 (`proxy-core` and sing-box 1.14.6) with the `ss://` share link: the endpoint probes healthy and its SOCKS5 and HTTP ports exit from the node's IP. The dashboard itself was not looked at.
- **Egress isolation through Shadowsocks-2022, TCP.** Each of these answers from inside the `singbox` container and is refused through the tunnel, while a public site loads: `my.dappnode`, DAPPMANAGER by address on both DappNode networks, this package's `admin` by name and by address, DMS's Prometheus and Grafana by name, this package's exporter by name and on loopback, `169.254.169.254`, and the Clash API as `127.0.0.1`, `localhost`, `0.0.0.0` and a public name that resolves to `127.0.0.1`.
- **DMS, per protocol.** Both targets are `up`, the sing-box one now at `singbox.moav.public.dappnode:9102`, and both dashboards are still in the `moav.public dashboards` folder. With a download held open on each protocol, `singbox_protocol_connections{package="moav.public.dappnode.eth"}` and `singbox_protocol_bytes_down` return one series for `protocol="shadowsocks/shadowsocks-in"` and one for `protocol="vless/vless-reality-in"`, from Prometheus and through Grafana's datasource.

Since the Xray stats API pin (installed as 0.1.2, over 0.1.1, volumes kept):

- `xray` runs Xray as uid 2000 with no effective capabilities. The runtime config has `StatsService` alone, behind `api-in` on `127.0.0.1:10085`. From the `admin` container, `xray.moav.public.dappnode:10085` is refused and `:2096` accepts; the host shows no listener on 10085 or 9103. After `docker restart` the pinned copy is written again, 2096 is back within seconds and the snapshots resume.
- **XHTTP passes traffic.** The server config is MoaV's `configs/xray/config.json.template` filled in by hand the way MoaV's bootstrap does it: port 2096, target `dl.google.com:443`, and the Reality key pair, short id and user of the Reality check, which MoaV reuses for XHTTP. The client side is the `vless://` share link MoaV's `xray_xhttp_link` writes for a user.
  - An Xray 26.11.9 client on another network, with a local SOCKS and HTTP port: `curl` through it reports the node's IP as the exit, and a direct `curl` reports the client's own. The Reality and Shadowsocks-2022 clients still do the same.
  - moav-client 1.5.0 (`proxy-core` and its Xray sidecar, 26.11.9) with the share link: the endpoint probes healthy and its SOCKS5 and HTTP ports exit from the node's IP. The dashboard itself was not looked at.
- **Egress isolation through XHTTP, TCP.** Each of these is refused through the tunnel while a public site loads: `my.dappnode`, DAPPMANAGER by address on both DappNode networks, this package's `admin` by name and by address, DMS's Prometheus and Grafana by name, both exporters by name, `169.254.169.254`, the node's private address, and the stats API as `127.0.0.1`, `localhost`, `0.0.0.0`, `::1` and a public name that resolves to `127.0.0.1`. From inside the `xray` container each of them answers, except the node's private address, where nothing listens on port 80, and `localhost` and `::1`, because the stats API listens on IPv4 only. An address is stopped by the routing rule and the connection closes at once. A name passes routing, is resolved by the `freedom` outbound and is stopped by its final rule, which holds the connection open (37 and 38 seconds in two tries) and then closes it without a byte; Xray's log names the address it resolved to.
- **DMS, XHTTP.** Both targets are `up` and both dashboards are still in the `moav.public dashboards` folder. With a download held open on each protocol, `xray_inbound_download_bytes{package="moav.public.dappnode.eth",inbound="vless-xhttp-reality"}` and `xray_inbound_upload_bytes` return the XHTTP inbound's counters, `xray_user_connections` and `xray_user_download_bytes` return the user's, and `singbox_protocol_connections` and `singbox_protocol_bytes_down` still return one series for `shadowsocks/shadowsocks-in` and one for `vless/vless-reality-in`. From Prometheus and through Grafana's datasource.

Not exercised: Snell on the node; UDP on any protocol, including 8388/udp (the Shadowsocks client multiplexes over TCP); an upload with `dappnodesdk` and an install from its hash; the moav-client dashboard.

Observations about MoaV, not this package:

- **The scrubbed log lags; the fix is [MoaV#403](https://github.com/MotherofallVPNs/MoaV/pull/403), open against `dev`.** The scrubber is `awk` reading a FIFO, `awk` is `mawk` in `debian:bookworm-slim`, and `mawk` fills a 4 kB block before it handles a line unless it is started with `-W interactive`. On the node, with the entrypoint this package pins (v2.5.2), five connections in a row left the log at 0 bytes and the per-user series empty. With the entrypoint from that pull request copied into the same container, every new connection moved `singbox_user_connections` within two seconds. The pinned file was put back: the fix reaches this package with the MoaV release that carries it, through the bump described under [Pins](#pins).
- **Xray's access log keeps destinations; sing-box's log does not.** MoaV scrubs the sing-box log before it reaches the disk, so that no file pairs a user with what they connected to. Xray has no such step. MoaV's template sends the access log to the `metrics` volume for the exporter, and every line there carries the client's address, the destination host and port, and the user: seen on the node after the XHTTP check. The exporter uses the user and the client address from it and nothing else. The file is capped at 32 MiB, is readable by every user in the two containers that mount the volume, and is not in the backup. This is MoaV as released (v2.5.2, and `dev` today), so it is listed under [Open points](#open-points) and not changed here.
- MoaV's Xray template still sets `freedom`'s `domainStrategy`, which Xray 26.11.9 reports as deprecated and moves to `sockopt.domainStrategy` by itself at start. It works today.
- The exporter learns traffic by polling the Clash API's open connections every 15 seconds, so a connection that opens and closes between two polls is not counted in the per-protocol series.
- The exporter asks the Clash API for sing-box's version on its first poll and then every three hours. Here it starts before sing-box, so the first poll finds nothing listening and `singbox_version_info` is missing for the first three hours after a start. Nothing in MoaV's compose orders its exporter after sing-box either. A retry until the version is known would be a small change in MoaV's exporter; it is not made here.
- A multiplexed client (MoaV's Shadowsocks-2022 bundle enables `h2mux`) opens one connection and carries its requests as streams. sing-box logs a stream without the user name, so `singbox_user_connections` counts multiplex sessions for such a client, not requests.

## To check on the test node

- [x] DAPPMANAGER's own validation accepts the manifest, compose and wizard.
- [ ] The disclaimer is shown as must-accept. The development install does not show it.
- [x] 443 and 80 bind as uid 2000 with no capability.
- [ ] The install fails cleanly when the HTTPS package already holds 443, and what the owner sees.
- [ ] UPnP forwards 443/tcp, 8388/tcp+udp, 8389/tcp and 2096/tcp. The test node has a public IP and no UPnP; 443/tcp is reachable from outside.
- [x] Egress isolation over TCP against `my.dappnode`, other packages and both DappNode networks.
- [ ] Egress isolation over UDP, and against a LAN and a router. The test node has neither.
- [x] The named volumes come up owned by uid 2000 under DAPPMANAGER's container creation order, and survive a reinstall.
- [ ] Backup and restore of `state` and `configs` as uid 2000.
- [x] DMS imports both dashboards as `moav-public-singbox` and `moav-public-xray`, and both targets are up.
- [x] `deploy.resources.limits` shows up in `docker inspect`.
- [x] `http://moav.public.dappnode` reaches the main service from inside DappNode's network, and `admin` publishes no port. Not tried over the owner's VPN.
- [x] A native amd64 build.
- [x] A build with `dappnodesdk`, in its test mode (no save, no upload).
- [ ] An upload with `dappnodesdk`, and an install from the IPFS hash it gives.

## Open points

Marked `TODO(Shayan)` because they need a decision, not more code.

- **TODO(Shayan): the control plane.** Everything in [CONTROL_PLANE.md](CONTROL_PLANE.md), starting with reuse or rewrite. Nothing else in this package can be finished before it.
- **TODO(Shayan): UDP egress isolation against the capability ceiling.** sing-box routes a UDP session on its first packet; later packets can name any destination. MoaV closes that with an `iptables` filter in the container, which needs `NET_ADMIN`. The roadmap allows nothing beyond `NET_BIND_SERVICE` in this phase, so the filter is not installed, and MoaV's entrypoint logs a warning and carries on. DECISIONS, section 4, says the package does not ship without egress isolation. The choices are `NET_ADMIN` on `singbox`, no UDP in Phase 2 (drop 8388/udp), or accepting the gap. Xray checks every packet and is not affected.
- **TODO(Shayan): the Xray access log.** It holds user, client address and destination for every XHTTP connection, on the `metrics` volume (see the observations above). `getting-started.md` tells the owner that the metrics do not include the sites users visit; that is true of the metrics and not of this file. The choices are a scrubber in MoaV's Xray entrypoint, as for sing-box (a core change); the same step in this package's entrypoint, which would then differ from MoaV; or accepting it and saying so to the owner. Xray's `log.maskAddress` hides the client address only.
- **TODO(Shayan): Reality on 443.** The brief's default, kept here. DappNode's HTTPS package holds 443, and on a node that has it this package's install fails and rolls back. Still open as Q7 in DECISIONS.
- **TODO(Shayan): lifetime totals.** DECISIONS, section 6, says the exporters carry lifetime counters on a named volume. MoaV's sing-box and Xray exporters keep their counters in memory, unlike its Snowflake exporter, and both dashboards only use range queries. Persisting them is either a change in MoaV core or a new package-side layer.
- **TODO(Shayan): GeoIP.** MoaV downloads a country database with a separate updater container. The brief says to fold that into the entrypoints. Not done: it is an unpinned download at start. Country panels show `XX` until it is decided.
- **TODO(Shayan): service keys.** `admin` and `exporters` are the names in DECISIONS, section 11, and they are generic as bare DNS names (RESEARCH-ANSWERS, Q4). `moav-snowflake` renamed its services for that reason. `exporters` now holds the Xray exporter alone; whether that one moves into `xray` the same way, which would remove the service and the `metrics` volume, is open. Nothing forces it: the stats API is already read inside `xray`.
- **TODO(Shayan): wizard defaults.** One user at first start (MoaV's default) and a wizard maximum of 10, which is this scaffold's number. Depends on the target operator (DECISIONS, still open, Q2).
- **TODO(Shayan): the `setpriv` shim.** A switch in MoaV's sing-box entrypoint to skip the privilege drop would remove it. That is a core change and needs sign-off.
- **TODO(Shayan): author contact, licence, minimum DappNode version.** Same three as in `moav-snowflake`: no email in `author`, `MIT` with no LICENSE file in this repo, and `0.3.28` as the version the research was done against.
- **Disclaimer wording.** `disclaimer.md` is our text. DappNode has been asked whether they require particular wording.
- **Registry.** `public.dappnode.eth` is proposed and waiting on DappNode. A change to `dnp.dappnode.eth` shortens every alias and the dashboard uids.
