# MoaV Conduit is running

Your DappNode is now a [Psiphon Conduit](https://github.com/Psiphon-Inc/conduit) station. People in countries that block the internet use the Psiphon app, and Psiphon connects some of them to your station. It relays their traffic into the Psiphon network.

**Your home IP is not an exit.** The traffic you relay goes on into the Psiphon network and leaves it somewhere else. Websites never see your address. You are donating bandwidth, nothing more.

**There is nothing you have to share.** Psiphon finds your station on its own, a minute or two after it starts. No link, no invite, no account. If you want to hand your station to friends yourself, see the next section.

## Claim your station in Ryve

Psiphon's **Ryve** app manages Conduit stations. Claiming your station in it lets you watch it from your phone and make **Personal Pairing** links for friends, who then connect to your station directly.

1. Install Ryve on your phone.
2. Get your claim link. It is in two places that only you, the node admin, can see: on this package's page in the DappNode admin UI, as `ryve-claim-link`, and in the `conduit-relay` service's **Logs** tab, right after start, with a QR code under it. The log shows it again after every restart.
3. Open the link on your phone, or scan the QR code in the logs with Ryve. Ryve asks to claim the station.
4. In Ryve, turn on **Personal Pairing** for the station and create a link for each friend.

**The claim link is your station's private key.** Anyone who has it can take over your station in Ryve. Keep it to yourself, and never post it or send it to the people you want to help. What you give a friend is a **Personal Pairing link made inside Ryve**, never the claim link.

The link is for your own phone. You do not need it at all for the station to relay for everyone else.

The QR code is also kept as an image, `ryve-claim-qr.png`, on the package's `data` volume, next to the key, and treat it like the key. It is not shown anywhere else.

## Ports

None. Conduit connects outwards to Psiphon, so you do not need to forward anything on your router. It also works behind CGNAT.

## Settings

Both are under the package's **Config** tab.

- **Maximum clients** (default 50): people served at the same time. The highest value is 1000.
- **Bandwidth limit, in Mbit/s** (default 40): the most bandwidth the station uses, shared by everyone connected.

The limit applies to this package only. Your validators, nodes and other packages keep their full speed.

The package is held to half a processor core. Relaying is CPU-bound, so a very high client count on a small machine will be slow rather than fast.

## Check that it works

Open the package's **Logs** tab and choose the `conduit-relay` service.

- `inproxy proxy: running` and `selected broker` mean the station has joined the Psiphon network.
- Every few seconds a `[STATS]` line shows how many clients are announcing, connecting and connected, and how much traffic was relayed.
- It can take a few minutes before the first person connects, and quiet hours are normal.

## Dashboard

If you have the **DMS** package installed, a dashboard appears on its own within a minute:

1. Open Grafana at `http://dms.dappnode`.
2. Go to the folder **moav-conduit.public dashboards**.
3. Open **MoaV - Conduit**.

It shows who is connected, by country, and the bandwidth you have donated. The all-time totals are kept by this package, so they survive restarts and updates and are not limited by DMS's 15 days of history.

DMS is optional. Without it the station runs the same; you only lose the dashboard.

## Good to know

- **Your station has an identity.** The first start creates a key in the package's `data` volume. It is what Psiphon knows your station by, and what the Ryve claim link carries. Removing the package with its volumes creates a new one next time, and a new claim link.
- **Metrics are visible inside your DappNode.** Other packages on the same node can read this package's metrics. They hold totals and per-country counts only. No addresses of the people you help are stored or shown.
- **Counters restart with the station, the totals do not.** Conduit's own counters go back to zero whenever it restarts. The lifetime totals in the dashboard are kept separately and keep growing.

## Links

- MoaV: https://moav.sh
- Conduit: https://github.com/Psiphon-Inc/conduit
- Report a problem: https://github.com/MotherofallVPNs/moav-dappnode/issues
