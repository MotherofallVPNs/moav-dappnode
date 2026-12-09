# Control plane

The design is [docs/DESIGN-control-plane.md](../docs/DESIGN-control-plane.md). This page only says where it lives in the package and what the protocol services expect of the configs it renders.

**State: all three phases are built** (version 0.5.0): `moav-admin` makes the keys and the first users, renders every enabled protocol's config, tells the protocol services when a config changes, hands the owner an admin address and password through `data-send`, serves the UI, and creates, revokes and regenerates users (section 7 of the design says how). Phase 3 adds the status page, the password change, the IP or host name choice and the reachability warning (section 8). [ARCHITECTURE.md, "Control plane status"](../docs/ARCHITECTURE.md#control-plane-status) has the table.

## Where it lives

| What | Where |
|---|---|
| The reconcile: keys, users (and their create, revoke, regenerate actions), configs, generation | [admin/bin/reconcile.sh](admin/bin/reconcile.sh) |
| The users API, the last-seen tracker | [admin/app/users.py](admin/app/users.py), [admin/app/lastseen.py](admin/app/lastseen.py) |
| The UI, the API, the password and the hand-off | [admin/app/](admin/app/) |
| The status page, the reachability check, password rotation, the bundle address setting | [admin/app/status.py](admin/app/status.py), [admin/app/reach.py](admin/app/reach.py), [admin/app/rotate.py](admin/app/rotate.py), [admin/app/settings.py](admin/app/settings.py) |
| What is fetched from MoaV, by checksum | [admin/Dockerfile](admin/Dockerfile) |
| The generation watchers | the `watch_generation` function in each protocol service's `dappnode-entrypoint.sh` |

## What the protocol services expect of a config

The reconcile writes these, and the entrypoints pin or overwrite the rest, so a rendered config needs none of it. Change both sides together.

- **Location, owner and mode.** The `configs` volume: `sing-box/config.json`, `xray/config.json`, `telemt/config.toml`, `amneziawg/awg0.conf` (with `server.pub` beside it), `wstunnel/path.secret`, and `.generation`. Owned by uid 2000, gid 2000; directories 750, files 640 (`.generation` and `server.pub` 644). `moav-awg` is root with gid 2000 and without `DAC_OVERRIDE`, so it reads through the group. The protocol services mount `configs` read-only. `state` is mounted by `moav-admin` only.
- **A config appears whole.** A service starts as soon as its config exists, so every file is written under a temporary name and renamed. `.generation` is written last, and the services wait for it too.
- **A disabled protocol has no config.** The reconcile removes it, and the service goes back to idling at its gate. A service that serves several protocols (`moav-singbox`: Reality, Shadowsocks-2022, Snell) gets a config without the inbounds that are off, and none when all are off. `moav-wstunnel` is on only while AmneziaWG is.
- **Why a service stopped.** Before a watcher stops its container it writes one line, `<epoch> <reason>`, to `/var/lib/moav-status/<service>.restart` on the `status` volume (mounted read-only in `moav-admin`); `moav-awg` writes `restart-reason` on `awgmetrics` instead, where it also publishes `ip-forward`. The status page shows them. The reasons are fixed text with no key or name in them.
- **`.generation`** is a digest of the installed configs: it changes when a config does and not otherwise, so restarting `moav-admin` restarts nothing. Each service polls it every 5 seconds; when it changes and the service's own config differs from the one it started on, the service exits and Docker starts it again on the new one. `moav-awg` applies a changed peer list with `awg syncconf` and no restart, and exits only when the interface section changed or the config is gone. It also compares the interface's peers with the pinned config every 5 seconds, and applies the config again if they differ, which is what happens when `amneziawg-go` crashes and MoaV's monitor recreates the interface from the peer list it read at its own start.
- **Egress isolation, the Clash API, Xray's stats API, telemt's port and API, wstunnel's destination, AmneziaWG's listen port and what its exporter may see** are the services' business. They are set in the runtime copy at every start. A rendered config needs none of them, and one it carries is overwritten (README, "What is reused from MoaV, and what is added").
- **What MoaV's unmodified entrypoints and exporters expect:**
  - sing-box: no `log.output`, the cache file under `/var/log/sing-box/`, users with a `name`, inbounds on 4443, 8388 and 8389.
  - Xray: `log.access` at `/var/lib/moav-metrics/xray-access.log`, user emails of the form `<name>@moav`, users at policy level 0, the inbound on 2096.
  - AmneziaWG: an `[Interface]` with `Address`, `PrivateKey`, `MTU` and the AmneziaWG parameters, and one `[Peer]` per user with a `# <name>` line directly above its `PublicKey`. `moav-awg` hands the name to the exporter only if it is made of letters, digits and `._@-`. `ListenPort` is 51821 in the runtime copy whatever the config says, and `PostUp` and `PostDown` are never run.
  - telemt: the user secrets under `[access.users]`; the path secret of wstunnel is 16 to 128 characters of `A-Z a-z 0-9 _ -`.
