# MoaV Conduit is running

Your DappNode is now a [Psiphon Conduit](https://github.com/Psiphon-Inc/conduit) station. People in countries that block the internet use the Psiphon app, and Psiphon connects some of them to your station, which relays their traffic into the Psiphon network. Psiphon finds your station on its own a minute or two after it starts: no link, no invite, no account.

**Your home IP is not an exit.** The traffic goes on into the Psiphon network and leaves it somewhere else. Websites never see your address. You are donating bandwidth, nothing more.

## Claim your station in Ryve

Psiphon's **Ryve** app lets you watch your station from your phone and make **Personal Pairing** links for friends, who then connect to your station directly. It is optional: the station relays for everyone else without it.

1. Install Ryve on your phone.
2. Find your claim link: on this package's page in the DappNode admin UI as **`ryve-claim-link`**, and in the `conduit-relay` **Logs** tab with a QR code under it (shown again after every restart). Only the node admin can see them. The package page shows text only, so the QR is in the Logs.
3. Open the link on your phone, or scan the QR in the Logs with Ryve, and claim the station.
4. In Ryve, turn on **Personal Pairing** and create a link for each friend.

**The claim link is your station's private key.** Never post it or send it to anyone. What you give a friend is a Personal Pairing link made inside Ryve. The QR is also kept as `ryve-claim-qr.png` on the package's `data` volume: treat it like the key.

## Ports

None. Conduit connects outwards to Psiphon: nothing to forward, and it works behind CGNAT.

## Settings

Under the **Config** tab. They apply to this package only.

- **Maximum clients** (default 50): people served at the same time. The highest value is 1000.
- **Bandwidth limit, in Mbit/s** (default 40): the most bandwidth the station uses, shared by everyone connected.

The package is held to half a processor core: a very high client count on a small machine will be slow rather than fast.

## Check that it works

Open the **Logs** tab and choose `conduit-relay`. `inproxy proxy: running` and `selected broker` mean the station has joined the Psiphon network. Every few seconds a `[STATS]` line shows clients announcing, connecting and connected, and the traffic relayed. The first person can take a few minutes, and quiet hours are normal.

## Dashboard

With the **DMS** package installed, a dashboard appears within a minute: open Grafana at `http://dms.dappnode`, folder **moav-conduit.public dashboards**, **MoaV - Conduit**. It shows who is connected, by country, and the bandwidth you have donated. All-time totals are kept by this package, so they survive restarts and updates. DMS is optional.

## Privacy and good to know

- Metrics hold totals and per-country counts only: no addresses of the people you help. Other packages on your node can read them.
- The first start creates your station's identity (a key in the `data` volume): it is what Psiphon knows you by and what the claim link carries. Removing the package with its volumes makes a new one and a new claim link.
- Conduit's own counters go back to zero when it restarts; the dashboard's lifetime totals keep growing.

## Links and help

- MoaV: https://moav.sh, documentation: https://moav.sh/docs, this protocol: https://moav.sh/docs/protocols/#psiphon-conduit
- Source: https://github.com/MotherofallVPNs/MoaV and Conduit: https://github.com/Psiphon-Inc/conduit
- Report a problem for this package: https://github.com/MotherofallVPNs/moav-dappnode/issues
