# MoaV is installed

> **Setup is manual in this release.** The built-in setup that creates keys, users and client configurations is not finished yet. Until it is, you place the server configurations on the package's `configs` volume yourself, following [the install guide](https://github.com/MotherofallVPNs/moav-dappnode/blob/main/docs/INSTALL.md), and `http://moav.public.dappnode` shows a placeholder page. With a configuration in place, every protocol below relays traffic as described.

MoaV turns your DappNode into a proxy server for people you choose. They connect to your node from a censored network and reach the open internet through it.

## Your home IP is the exit

**Everything your users do online leaves from your home IP address.** To every website and service they visit, the traffic looks like it comes from you.

- Abuse complaints, copyright notices and questions from the police go to the holder of the internet connection. That is you.
- Your ISP's terms may not allow running a proxy for other people.
- The law where you live applies to you, not to the people you help.
- Only give access to people you know and trust. The package starts with one user and has no public sign-up.

You accepted the [disclaimer](disclaimer.md) at install. If this is not a risk you want, remove the package.

**Snowflake and Conduit are different.** The `moav-snowflake` package relays traffic into the Tor network, and Psiphon Conduit relays it into the Psiphon network. In both cases the traffic leaves somewhere else, and websites never see your address. If you want to donate bandwidth without being an exit, install `moav-snowflake.public.dappnode.eth` instead of this package.

## Egress isolation: users cannot reach your network

People who use your MoaV server can reach the public internet and nothing else. Connections to these destinations are refused:

- your home network (`192.168.x.x`, `10.x.x.x`, `172.16.x.x` to `172.31.x.x`): your router, NAS, cameras and computers
- your DappNode itself: `my.dappnode`, every other package, and the internal networks `172.33.0.0/16` and `10.20.0.0/24`
- carrier-grade NAT, link-local and loopback addresses, and their IPv6 equivalents

A name that resolves to one of these addresses is refused as well. Egress isolation is always on. This package has no setting to turn it off.

**One gap in this version.** For UDP traffic through sing-box (Shadowsocks over UDP, for example), the block is checked when a UDP session opens. MoaV normally adds a second filter for every later packet, and that filter needs a capability the `moav-singbox` service does not have. Until that is settled, treat UDP isolation through sing-box as weaker than TCP isolation. Xray (XHTTP) and AmneziaWG check every packet and are not affected. Telegram MTProxy needs no such rules: a Telegram client cannot ask it for any address, only for Telegram's own servers.

## What "domainless" means

This first release needs no domain name and no TLS certificate.

- **Protocols:** Reality, Shadowsocks-2022 and Snell (on sing-box), XHTTP with Reality (on Xray), Telegram MTProxy, AmneziaWG, and AmneziaWG over wstunnel for networks that block UDP. Reality borrows the TLS identity of an existing website, which is why no certificate is needed. AmneziaWG is a WireGuard tunnel made harder to recognise, and needs none either.
- **Not included:** anything that needs your own domain or certificate, such as Trojan, Hysteria2, CDN-fronted connections and DNS tunnels.
- **Clients connect to your home address.** If your ISP changes your IP address, the configurations you handed out may stop working until they are issued again.
- **There is no fallback.** If a censor blocks your home IP address, no CDN or second route stands in front of it.
- **You need a public IP address.** Behind carrier-grade NAT nobody can connect to your node from outside, and this package cannot work. Snowflake still can.

## Ports

- **4443/tcp**: Reality, on the `moav-singbox` service
- **8388/tcp and 8388/udp**: Shadowsocks-2022, on `moav-singbox`
- **8389/tcp**: Snell, on `moav-singbox`
- **2096/tcp**: XHTTP, on the `moav-xray` service
- **993/tcp**: Telegram MTProxy, on the `moav-telemt` service. Each user gets a `tg://proxy` link; it carries Telegram traffic only
- **8080/tcp**: AmneziaWG over wstunnel, on the `moav-wstunnel` service. It forwards to the AmneziaWG service and nowhere else; a user needs a small client program next to their AmneziaWG app
- **51821/udp**: AmneziaWG, on the `moav-awg` service

- If your router supports UPnP, DappNode forwards them for you. If it does not, forward them to your DappNode by hand.
- **Do not change the host ports in the package's Network tab.** The package cannot learn a remapped port, and the client configurations would point at the wrong one.
- **AmneziaWG is not DappNode's WireGuard.** DappNode's own WireGuard package, on 51820/udp, stays your private way into the node. This package does not touch it and runs no WireGuard of its own. The `moav-awg` service is the one part of the package with a network permission (`NET_ADMIN`, shown at install): a tunnel needs it.
- **Reality is on 4443, not 443.** Port 443 blends in best with ordinary HTTPS, but DappNode's HTTPS package holds it, and a package that asks for 443 next to it fails to install. So the default is 4443. The port can change in a later release, once the control plane can carry it into the client configs.

## Admin page

`http://moav.public.dappnode`, reachable only from inside your DappNode: over its WireGuard or Tailscale VPN, its Wi-Fi, or your LAN. It is never published to the internet.

In this version it is a placeholder. No password is asked for in the setup wizard, on purpose: every package on a DappNode can read another package's settings.

## Settings

Under the package's **Config** tab. In this release they are stored for the built-in setup and not yet applied.

- **Reality, XHTTP, Shadowsocks-2022, Snell, AmneziaWG** (default on): which protocols to offer.
- **Telegram MTProxy** (default on): the Telegram proxy on 993/tcp.
- **AmneziaWG over wstunnel** (default on): AmneziaWG carried in a WebSocket on 8080/tcp.
- **Reality target** (default `dl.google.com:443`): the website Reality imitates. Avoid very well-known sites.
- **Telegram proxy front domain** (default `dl.google.com`): the website the Telegram proxy imitates.
- **Users to create** (default 1): users created at first start.

## Dashboards

If you have the **DMS** package installed, four dashboards appear on their own within a minute:

1. Open Grafana at `http://dms.dappnode`.
2. Go to the folder **moav.public dashboards**.
3. Open **MoaV - sing-box**, **MoaV - Xray (XHTTP)**, **MoaV - AmneziaWG** or **MoaV - Telegram MTProxy**.

They show connections, traffic and active users. Country panels show where people connect from for sing-box and Xray (the package downloads a free country database from db-ip.com once a month; nothing about your users is sent) and `XX` for AmneziaWG. The site-analytics panels stay empty: this version has no site analytics. Totals cover the time range you select, within DMS's history (15 days by default).

DMS is optional. Without it the package runs the same; you only lose the dashboards.

## Good to know

- **Metrics are visible inside your DappNode.** Other packages on the same node can read this package's metrics, which include user names and per-user connection counts. They do not include the sites your users visit.
- **Backup.** The package's **Backup** tab saves the keys, users and rendered configurations. Restoring it brings back every configuration you issued.

## Links

- MoaV: https://moav.sh
- Documentation: https://moav.sh/docs
- Report a problem: https://github.com/MotherofallVPNs/moav-dappnode/issues
