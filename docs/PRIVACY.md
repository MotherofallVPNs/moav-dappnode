# Privacy

What the `moav` package writes down about the people who use it, as built. MoaV's rule is that no log, metric or label links a user to a destination ([What MoaV Records](https://moav.sh/docs/OPSEC/#what-moav-records); moav.sh has no separate privacy page). The package holds to it everywhere but one place.

| Where | What it holds | User linked to destination |
|---|---|---|
| sing-box log, on the `logs` volume | User name and client address per connection. Destinations and DNS names are stripped before the line reaches the disk | No |
| sing-box's Clash API | Every client address next to its destination, live | Never leaves the `moav-singbox` container: localhost only, behind a secret made at every start and never stored |
| AmneziaWG state, on the `awgmetrics` volume | Per peer: public key, name, allowed addresses, last handshake, byte counters. No client address, no private key, no obfuscation parameter | No. The state holds no destination |
| **Xray access log, on the `metrics` volume** | **User, client address and destination for every XHTTP connection** | **Yes** |
| GeoIP database, on the `geoip` volume | DB-IP's free country database: addresses to countries, nothing about anyone | No. It holds no user data |
| Metrics, in DMS | Counts, bytes and last-seen times per protocol and per user; the AmneziaWG peer's public key | No |

**The Xray access log is the gap, and the fix is on its way.** MoaV scrubs the sing-box log, and at the release this package pins (v2.5.2) it has no such step for Xray. The file is capped at 32 MiB, is not in the backup, and can be read by the `moav-xray` and `moav-exporters` containers. The fix is done in MoaV ([MotherofallVPNs/MoaV#404](https://github.com/MotherofallVPNs/MoaV/pull/404)): each access line is counted per user, per client country and per destination site inside the Xray container, and only then scrubbed, so what reaches the disk reads `from - accepted -` and the exporter sees numbers only. This package picks it up when it moves to a MoaV release that contains it; until then the gap stands as described here.

**Metrics are counts, not histories, and they are per user.** They carry user names, per-user connection counts and bytes, and AmneziaWG public keys. They carry no destination and no client address. The country label is the country of the client's address, looked up on the node in a local database (below), for sing-box and Xray; for AmneziaWG it is `XX`, because the filtered state `moav-awg` publishes has no client address. There are no site analytics. Any package on the same DappNode can read them, and DMS keeps them for its retention period, 15 days by default.

**GeoIP: one download a month, and nothing about users leaves the node.** The `moav-exporters` container fetches DB-IP's free country database (`dbip-country-lite`, CC BY 4.0, [db-ip.com](https://db-ip.com)) from `download.db-ip.com` when it starts with no database and once a month after that. It is a plain HTTPS GET of a public file: the request carries no user data, and DB-IP sees the node's address. It is the only download the package makes while it runs. The lookup of a client's address in that file is local, and only the country code reaches the metrics. The file is the one input that is not pinned by a checksum, because it changes every month; it is only used if MaxMind's reader opens it as a country database, and a failed download leaves the old file in place, or none, and then every country is `XX`.

This page covers the files and metrics the package keeps. What the containers print to their own output (`docker logs`) was not audited for it.

Two things the package adds to MoaV so that the table holds on DappNode: the scrubber stays on after a container restart, and the AmneziaWG state is filtered before the exporter sees it. Both are described in [moav/README.md, "What is reused from MoaV, and what is added"](../moav/README.md#what-is-reused-from-moav-and-what-is-added).
