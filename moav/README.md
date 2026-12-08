# moav

DappNode package `moav.public.dappnode.eth`: the MoaV core, domainless first. Reality, Shadowsocks-2022 and Snell on sing-box, XHTTP on Xray, and DMS monitoring. Phase 2 of [the roadmap](../docs/ROADMAP.md).

**State: scaffold. The images build and the package starts locally with Docker, but it relays nothing: the package-side control plane is a stub ([CONTROL_PLANE.md](CONTROL_PLANE.md)). Not yet installed on a DappNode.**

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
│   ├── dappnode-entrypoint.sh         waits for a config, pins egress isolation on
│   └── setpriv-shim.sh                stands in for the privilege drop MoaV does as root
├── xray/
│   ├── Dockerfile
│   └── dappnode-entrypoint.sh         waits for a config, pins egress isolation on
├── exporters/
│   ├── Dockerfile
│   └── entrypoint.sh                  runs both exporters
└── scripts/
    ├── validate.py                    offline checks
    └── gen-dms-dashboards.py          derives the dashboards from MoaV's
```

The release files sit in the package root because DappNode only looks there.

## Services

| Service | Alias | What it runs | Published ports |
|---|---|---|---|
| `admin` (main) | `admin.moav.public.dappnode`, `moav.public.dappnode` | **Stub.** A static placeholder page on `:80` | none |
| `singbox` | `singbox.moav.public.dappnode` | sing-box under MoaV's entrypoint: Reality, Shadowsocks-2022, Snell | 443/tcp, 8388/tcp, 8388/udp, 8389/tcp |
| `xray` | `xray.moav.public.dappnode` | Xray under MoaV's entrypoint: VLESS + XHTTP + Reality | 2096/tcp |
| `exporters` | `exporters.moav.public.dappnode` | MoaV's sing-box exporter on `:9102` and Xray exporter on `:9103` | none |

Volumes: `state` (keys and users, `admin` only), `configs` (rendered configs; `admin` writes, `singbox` and `xray` read), `logs` (sing-box's scrubbed log), `metrics` (Xray's stats snapshots and access log). `exporters` reads the last two. The manifest's `backup` covers `state` and `configs`.

With no config on the `configs` volume, `singbox` and `xray` idle. That is the state the stub leaves them in.

## Capabilities

**None.** Every service has `cap_drop: ALL`, no `cap_add`, `no-new-privileges`, no devices, and runs as a non-root user from its first process: uid 2000 for `admin`, `singbox` and `xray`, `nobody` (65534) for `exporters`.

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
- **One `exporters` container** for both exporters, as `nobody`. `CLASH_API` is the full alias, not MoaV's container name.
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

1. MoaV: change the MoaV entry in the manifest's `upstream`, and `MOAV_VERSION` in the compose and in the three Dockerfiles that use it. Update every `--checksum` for a MoaV file and the two SHA-256 values in `scripts/gen-dms-dashboards.py`, then run that script.
2. sing-box or Xray: change the version in the manifest, the compose and the Dockerfile, and both architecture checksums. `gh api repos/<owner>/<repo>/releases/tags/<tag> --jq '.assets[] | "\(.name) \(.digest)"'` lists them.
3. A MoaV bump can break the two assumptions the Dockerfiles check at build time: that the sing-box entrypoint ends in one `setpriv` call, and that the Xray entrypoint reads `/etc/xray/config.json`.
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

Do not run `dappnodesdk build` in the dev loop; it uploads to IPFS. Install on the test node with DappNode's MCP tools (`dappnode_validate_package`, `dappnode_install_dev_package`).

## Checked so far

Locally, on Docker 29 (arm64). Not on a DappNode.

- `scripts/validate.py` passes, and so do DappNode's own published validators (`@dappnode/schemas` 0.1.21: manifest schema, setup-wizard schema, compose rules). All JSON files parse, and the shell scripts pass `bash -n`, `sh -n` and `shellcheck`.
- The four images build from the pinned inputs for arm64, and cross-build for amd64. Both binaries report the pinned version on both architectures.
- With empty volumes the four services start and stay up. `admin` answers on `:80` with the placeholder, `singbox` and `xray` idle, and both exporters answer on `/metrics`.
- `docker inspect` shows the intended user, `CapDrop: [ALL]`, no `CapAdd`, `no-new-privileges`, and the `deploy` limits as memory and CPU limits.
- The shared volumes come out owned by uid 2000 whichever container is created first.
- With hand-written configs on the `configs` volume:
  - `singbox` and `xray` leave the gate within 10 seconds and start as uid 2000 with no effective capabilities. 443, 8388, 8389 and 2096 accept connections. Xray's stats API stays on localhost.
  - The egress rules are in both runtime configs.
  - Through a Shadowsocks-2022 client: a public site loads; the `admin` service by IP, the same service by name, `127.0.0.1` and `169.254.169.254` are all refused.
  - The sing-box log on the `logs` volume carries user names and no destinations, and the exporter counts the connections per user from it.
- Every service stops in about a second, idle or running.

Not exercised: Reality, Snell and XHTTP with a real client; UDP; a build with `dappnodesdk`.

One observation about MoaV, not this package: the scrubbed sing-box log stayed empty after a handful of connections and filled once more had accumulated, which looks like block buffering in the scrubber. On a quiet server the per-user panels would lag.

## To check on the test node

- [ ] DAPPMANAGER's own validation accepts the manifest, compose, wizard and `disclaimer.md`, and shows the disclaimer as must-accept.
- [ ] 443 and 80 bind as uid 2000 with no capability (`net.ipv4.ip_unprivileged_port_start` is 0 inside a package container).
- [ ] The install fails cleanly when the HTTPS package already holds 443, and what the owner sees.
- [ ] UPnP forwards 443/tcp, 8388/tcp+udp, 8389/tcp and 2096/tcp, and they are reachable from outside.
- [ ] Egress isolation against the real targets: `my.dappnode`, another package, `172.33.0.0/16`, `10.20.0.0/24`, the LAN and the router. TCP and UDP.
- [ ] The named volumes come up owned by uid 2000 under DAPPMANAGER's container creation order, and survive an update.
- [ ] Backup and restore of `state` and `configs` as uid 2000.
- [ ] DMS imports both dashboards as `moav-public-singbox` and `moav-public-xray`, and both targets are up.
- [ ] `deploy.resources.limits` shows up in `docker inspect`.
- [ ] `http://moav.public.dappnode` reaches the main service from the owner's VPN, and is not reachable from outside.
- [ ] A native amd64 build, and a build with `dappnodesdk`.

## Open points

Marked `TODO(Shayan)` because they need a decision, not more code.

- **TODO(Shayan): the control plane.** Everything in [CONTROL_PLANE.md](CONTROL_PLANE.md), starting with reuse or rewrite. Nothing else in this package can be finished before it.
- **TODO(Shayan): UDP egress isolation against the capability ceiling.** sing-box routes a UDP session on its first packet; later packets can name any destination. MoaV closes that with an `iptables` filter in the container, which needs `NET_ADMIN`. The roadmap allows nothing beyond `NET_BIND_SERVICE` in this phase, so the filter is not installed, and MoaV's entrypoint logs a warning and carries on. DECISIONS, section 4, says the package does not ship without egress isolation. The choices are `NET_ADMIN` on `singbox`, no UDP in Phase 2 (drop 8388/udp), or accepting the gap. Xray checks every packet and is not affected.
- **TODO(Shayan): Reality on 443.** The brief's default, kept here. DappNode's HTTPS package holds 443, and on a node that has it this package's install fails and rolls back. Still open as Q7 in DECISIONS.
- **TODO(Shayan): Clash API.** "Control APIs on localhost" and MoaV's exporter in its own container do not fit together. See CONTROL_PLANE.md, open decision 4.
- **TODO(Shayan): lifetime totals.** DECISIONS, section 6, says the exporters carry lifetime counters on a named volume. MoaV's sing-box and Xray exporters keep their counters in memory, unlike its Snowflake exporter, and both dashboards only use range queries. Persisting them is either a change in MoaV core or a new package-side layer.
- **TODO(Shayan): GeoIP.** MoaV downloads a country database with a separate updater container. The brief says to fold that into the entrypoints. Not done: it is an unpinned download at start. Country panels show `XX` until it is decided.
- **TODO(Shayan): service keys.** `admin` and `exporters` are the names in DECISIONS, section 11, and they are generic as bare DNS names (RESEARCH-ANSWERS, Q4). `moav-snowflake` renamed its services for that reason.
- **TODO(Shayan): wizard defaults.** One user at first start (MoaV's default) and a wizard maximum of 10, which is this scaffold's number. Depends on the target operator (DECISIONS, still open, Q2).
- **TODO(Shayan): the `setpriv` shim.** A switch in MoaV's sing-box entrypoint to skip the privilege drop would remove it. That is a core change and needs sign-off.
- **TODO(Shayan): author contact, licence, minimum DappNode version.** Same three as in `moav-snowflake`: no email in `author`, `MIT` with no LICENSE file in this repo, and `0.3.28` as the version the research was done against.
- **Disclaimer wording.** `disclaimer.md` is our text. DappNode has been asked whether they require particular wording.
- **Registry.** `public.dappnode.eth` is proposed and waiting on DappNode. A change to `dnp.dappnode.eth` shortens every alias, the `CLASH_API` value and the dashboard uids.
