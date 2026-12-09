# moav-conduit

DappNode package `moav-conduit.public.dappnode.eth`: a [Psiphon Conduit](https://github.com/Psiphon-Inc/conduit) station with a client limit, a bandwidth limit, and DMS monitoring with lifetime totals. Phase 3 of [the roadmap](../docs/ROADMAP.md), built last.

Conduit is a **donation relay**, like Snowflake and unlike the `moav` core package. It is not a user tunnel: there is no client config, no link and no invite. Psiphon app users, including people in Iran, are brokered to the station automatically through Psiphon's public pool as soon as it runs. Traffic goes on into the Psiphon network and does not exit from the operator's connection.

**State: running on the test node (0.1.0). Joined the Psiphon network, and its metrics are queryable in DMS. See [Checked on the test node](#checked-on-the-test-node).**

## Layout

```
moav-conduit/
├── dappnode_package.json              manifest
├── docker-compose.yml                 two services, no published ports
├── setup-wizard.json                  maximum clients, bandwidth limit
├── getting-started.md                 shown to the operator after install
├── avatar.png                         MoaV logo, 300 x 300
├── prometheus-targets.json            two scrape targets for DMS
├── conduit-grafana-dashboard.json     generated, do not edit by hand
├── relay/
│   ├── Dockerfile
│   └── dappnode-entrypoint.sh         validates the two settings, then runs conduit
├── exporter/
│   ├── Dockerfile
│   ├── main.py                        the cumulative exporter
│   └── test_main.py                   stdlib unit tests
└── scripts/
    ├── validate.py                    offline checks
    └── gen-dms-dashboard.py           derives the dashboard from MoaV's
```

The install tooling (`dev-install.sh`, `dev-release.py`) is shared by the three packages and lives in the repo's top-level [`scripts/`](../scripts/).

The release files sit in the package root because DappNode only looks there (see the `moav-snowflake` README).

## Services

| Service | Alias | What it runs |
|---|---|---|
| `conduit-relay` (main) | `conduit-relay.moav-conduit.public.dappnode` | Psiphon's `conduit start`, unmodified. Native metrics on `:9090/metrics`. |
| `conduit-exporter` | `conduit-exporter.moav-conduit.public.dappnode` | The cumulative exporter on `:9106/metrics`. Polls the relay, keeps lifetime totals on `exporter_state`. |

No ports are published. Conduit only dials out (to Psiphon's broker and to the clients it is introduced to), so nothing has to be forwarded and it works behind CGNAT.

**No capabilities at all.** Both services have `cap_drop: ALL` and nothing added. MoaV's own container needs `SETUID`, `SETGID`, `CHOWN`, `DAC_OVERRIDE` and `FOWNER` because its root entrypoint fixes volume ownership and drops to a user. Here the image creates `/data` owned by uid 10001 and runs as that user from the start, and a new named volume takes the ownership of the directory it covers. Both services also set `no-new-privileges`, and use named volumes only.

DappNode's compose allow-list has no `read_only` or `tmpfs`, which MoaV's container uses, so the root filesystem stays writable. That is the one hardening step of MoaV's recipe that is not carried over.

## The exporter

DMS keeps 15 days and loads no Prometheus rule files. MoaV's Conduit dashboard gets its lifetime totals from a recording rule (`conduit_lifetime.rules.yml`, updated by hand after each restart), which DMS cannot run (DECISIONS, section 11). So the totals are kept package-side, here.

Conduit's own byte counters (`conduit_bytes_downloaded`, `conduit_bytes_uploaded`) are in the relay process and go back to zero on every restart. `exporter/main.py` polls them every 15 seconds, adds the change to a lifetime total, detects a relay restart (uptime going backwards, or a counter dropping) and then adds everything the new process has counted, and writes the totals to a state file on its own named volume. At most one poll interval of traffic is lost each time the relay restarts, and the totals never go down. Unit tests: `python3 -I exporter/test_main.py`.

It publishes, all under `moav_conduit_*`:

| Series | Kind | |
|---|---|---|
| `moav_conduit_relayed_bytes_total{direction}` | counter | Lifetime bytes, `downloaded` and `uploaded` (Conduit's own directions). Reset-aware, so `rate()` works on it. |
| `moav_conduit_relay_restarts_total` | counter | Relay restarts seen. |
| `moav_conduit_last_client_timestamp_seconds` | gauge | When a client was last seen connected. 0 until the first. |
| `moav_conduit_connected_clients`, `_connecting_clients`, `_announcing` | gauge | Passed through from the relay. |
| `moav_conduit_idle_seconds`, `_is_live`, `_uptime_seconds` | gauge | Passed through. `is_live` is 1 while connected to the Psiphon broker. |
| `moav_conduit_max_common_clients`, `_bandwidth_limit_bytes_per_second` | gauge | The configured limits. |
| `moav_conduit_relay_reachable`, `_last_poll_timestamp_seconds`, `_exporter_up` | gauge | Exporter health. |

The relay's own series (`conduit_*`, including the per-region ones) are scraped directly by DMS as well. The exporter does not copy them. The exporter is new for this package and lives here, not in MoaV. It follows the shape of MoaV's Snowflake exporter and could be moved upstream.

## Pins

| What | Pinned by | Where |
|---|---|---|
| Conduit CLI `release-cli-2.1.0` (upstream's latest) | release tag + SHA-256 per architecture (amd64, arm64) | `relay/Dockerfile` (`ADD --checksum`), `docker-compose.yml` build arg, manifest `upstream` |
| `alpine:3.24`, `python:3.11-alpine` | digest | Dockerfiles |
| MoaV `v2.5.2` dashboard | SHA-256 | `scripts/gen-dms-dashboard.py` |

MoaV runs 2.1.0 as well. The checksums are the ones GitHub publishes for the release assets.

### Bumping

1. Conduit: change `CONDUIT_VERSION` in the compose, `relay/Dockerfile` and the manifest's `upstream`, then both `--checksum` values (they are in the release's `checksums.txt`).
2. MoaV dashboard: change `MOAV_VERSION` and `SOURCE_SHA256` in `scripts/gen-dms-dashboard.py` and run it.
3. Bump `version` in the manifest and the two image tags in the compose. DMS reads scrape targets only when the package version changes.
4. Run `scripts/validate.py`. It fails if the versions disagree.

## Defaults

`CONDUIT_BANDWIDTH=40` and `CONDUIT_MAX_COMMON_CLIENTS=50` are Conduit's own defaults. MoaV's compose uses 200 and 100, which suits a VPS. A home line shared with the rest of a DappNode is better served by the smaller figures; both are in the setup wizard. The package is held to half a core and 256 MB, as MoaV does.

## Develop

```bash
scripts/validate.py                    # needs PyYAML
scripts/gen-dms-dashboard.py --check   # the committed dashboard matches MoaV
python3 -I exporter/test_main.py

docker compose build                   # Docker 24+ (BuildKit 0.12) for ADD --checksum
docker compose up -d
```

Running it joins the real Psiphon network: the station registers with Psiphon's broker and may relay traffic for real people.

Do not run `dappnodesdk build` in the dev loop; it uploads to IPFS. Install on a node with the shared script, naming this package:

```bash
rsync -a --delete moav-dappnode/ root@<node>:/root/moav-dappnode/
ssh root@<node> /root/moav-dappnode/scripts/dev-install.sh moav-conduit
```

The request is about 60 kB and goes to `/rpc`; the `/mcp` fallback is kept for a larger one. This package has no `disclaimer.md` (it does not exit traffic from the operator's connection), and `dev-release.py` allows that.

## Checked

Locally and offline: `scripts/validate.py` passes, `scripts/gen-dms-dashboard.py --check` is clean, and the exporter's unit tests pass (deltas, a relay restart, a restart that outgrows the old counter, a partial scrape, last-client).

## Checked on the test node

Milestone 6. Installed with `scripts/dev-install.sh` on the DappNode test node (x86_64, Docker 29), next to the running `moav` core package, `moav-snowflake` and DMS 2.0.3, which were left alone. Package version 0.1.0; nothing needed changing after the first install, and the scrape targets were right from the start, so there was no version bump.

- [x] **Relay up.** `conduit-relay` runs Conduit CLI `release-cli-2.1.0` (the latest release; no fallback was needed), built from the pinned inputs. Both containers have 0 restarts. The relay runs as uid 10001 and the exporter as `nobody`. `cap_drop: ALL` with no `cap_add` on both. Memory 256 MB and 0.5 CPU on the relay, 64 MB and 0.25 CPU on the exporter. One named volume each, no bind mounts, no published ports.
- [x] **Joined the Psiphon network.** The log shows `inproxy proxy: running`, then `inproxy: selected broker`, then `Announcing: 50`, and `conduit_is_live` is 1.
- [x] **Relaying real traffic.** Joined and relaying, not just joined: within about four minutes of starting, a brokered client from the US connected and the byte counters moved from 0 to 8925 downloaded and 2612 uploaded, and the first per-region series (`conduit_region_bytes_downloaded{region="US"}`) appeared. That client was short-lived and then left; this is a few kilobytes, not sustained load. A short run of the same image before the install, with a throwaway volume (since removed), saw three or four clients from several regions at once. Real clients are brokered sparsely, so a quiet hour is normal.
- [x] **Both DMS targets are `up`** at the Prometheus on `172.33.0.13`: `conduit-relay` (native, `:9090/metrics`) and `conduit-cumulative` (exporter, `:9106/metrics`).
- [x] **The exporter's series are queryable in DMS.** `moav_conduit_relayed_bytes_total{direction}`, `moav_conduit_relay_restarts_total`, `moav_conduit_last_client_timestamp_seconds`, `moav_conduit_connected_clients`, `moav_conduit_connecting_clients`, `moav_conduit_announcing`, `moav_conduit_idle_seconds`, `moav_conduit_is_live`, `moav_conduit_uptime_seconds`, `moav_conduit_max_common_clients`, `moav_conduit_bandwidth_limit_bytes_per_second`, `moav_conduit_relay_reachable`, `moav_conduit_last_poll_timestamp_seconds` and `moav_conduit_exporter_up` all return data. The relayed-bytes total matches the relay's own counter (8925 and 2612), as it should with no relay restart yet.
- [x] **The dashboard queries real series.** Every `conduit_*` and `moav_conduit_*` series named in the dashboard's queries returns data in DMS, except the per-region byte series, which Conduit creates when the first client connects (they now exist for `US`). The two lifetime panels read `moav_conduit_relayed_bytes_total`.
- [x] No logs of client addresses: the relay's verbose log holds no IP addresses.
- [x] An amd64 build runs (the node is x86_64). The arm64 stage is checksummed like amd64 but was not built or run.

Not checked:

- [ ] Lifetime totals across a real relay restart on the node. The reset handling is covered by the unit tests only; restarting the relay was left out to keep the 0-restart record clean.
- [ ] The Grafana dashboard itself was not opened (Grafana asks for a login and no credentials were used). What was checked is that every series in its queries returns data in DMS.
- [ ] Behaviour with many clients at once, and the 0.5 CPU limit under load.

## Open points

Marked `TODO(Shayan)` because they need a decision, not more code.

- **TODO(Shayan): default limits.** 40 Mbit/s and 50 clients are Conduit's own defaults, chosen for a home line. MoaV uses 200 and 100. Depends on the target operator (DECISIONS, still open, Q2), as with Snowflake.
- **TODO(Shayan): minimum DappNode version.** `0.3.28` carried over from the research, not tested as a lower bound. Author contact (`info@moav.sh`) and the licence (MIT, LICENSE at the repo root) are settled.
- **No `notInstalledPackages`.** DappNode has no stock Conduit package, so nothing is replaced. Two copies of this package cannot run on one node anyway.
- **Registry.** `public.dappnode.eth` is proposed and waiting on DappNode (DECISIONS, section 9).
