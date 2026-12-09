# MoaV is installed

## First steps

Nothing has to be set up by hand. At first start the package made its own keys and its first users, and brought every protocol up.

1. **Open this page** (the package's page in the DappNode admin UI) and look for the two values the package put here: **`admin-url`** and **`admin-password`**. The password is shown once, on the first start; copy it now.
2. **Open the admin page** at `http://moav.public.dappnode:8443` with that password (your browser asks for a user name too; type anything, for example `admin`). It works from your DappNode VPN, Wi-Fi or LAN, and nowhere else.
3. **Hand out bundles.** Under **Users**, open a user to get their bundle: a `moav://` link and QR code for [moav-client](https://moav.sh/docs/client/), the link or file for each protocol, the Telegram proxy link, and a client guide. A bundle is a working credential. Send it the way you would send a password, and give each person their own.

## Adding and removing people

All of it is on the admin page, under **Users**. Every change makes the package update its server configs once; the protocol services restart for a few seconds when a change is made (sing-box, Xray and the Telegram proxy), while AmneziaWG takes the change without dropping anyone.

- **Add a person.** Type a name (letters, digits, `-` and `_`, up to 32), leave **How many** at 1 and press **Create**. The page opens that person's bundle. Hand them the **`moav://` link** (or show them the QR code on your screen) to open in [moav-client](https://moav.sh/docs/client/), or send the files in **Download all**. For the Telegram proxy, they open the `tg://proxy` link in a phone that has Telegram. Send it the way you would send a password.
- **Add several at once.** Put a prefix in **Name** and a number in **How many** (up to 20): `team` and 3 make `team-1`, `team-2` and `team-3`, in one change. Doing it again continues the numbering.
- **Revoke a person.** Next to a user, press **Revoke** and confirm. They are removed from every protocol at once and their bundle stops working. Their credentials are not deleted: they move to `revoked/` in the package's `state` volume, for your records, and nothing uses them. A name can be used again later; it then makes a new user.
- **Give someone new credentials.** Open the user's bundle and press **Regenerate credentials**. Every secret of that user changes (Reality and XHTTP ID, Shadowsocks key, AmneziaWG key pair, Telegram secret), and **the bundle you gave them before stops working**: hand them the new one. Use it when a bundle may have leaked, or to cut off one device without touching anyone else.
- **Last seen** in the list is when a user was last connected. It is exact for AmneziaWG. For sing-box and Xray it is noted by the page itself every half minute, and kept (names and times only) so that it survives a restart of the package. The Telegram proxy gives no per-user figure.

To change the password, see [Changing the admin password](#changing-the-admin-password) below. **If you lose it:** open the package's **File Manager** tab, go to the `state` volume, and delete `admin/password.hash`. Then restart the package. It makes a new password and puts it on this page; until then the admin page refuses every request.

MoaV turns your DappNode into a proxy server for people you choose. They connect to your node from a censored network and reach the open internet through it.

## Your home IP is the exit

**Everything your users do online leaves from your home IP address.** To every website and service they visit, the traffic looks like it comes from you.

- Abuse complaints, copyright notices and questions from the police go to the holder of the internet connection. That is you.
- Your ISP's terms may not allow running a proxy for other people.
- The law where you live applies to you, not to the people you help.
- Only give access to people you know and trust. The package starts with the number of users you chose in the setup (one by default) and has no public sign-up.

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

This package needs no domain name and no TLS certificate.

- **Protocols:** Reality, Shadowsocks-2022 and Snell (on sing-box), XHTTP with Reality (on Xray), Telegram MTProxy, AmneziaWG, and AmneziaWG over wstunnel for networks that block UDP. Reality borrows the TLS identity of an existing website, which is why no certificate is needed. AmneziaWG is a WireGuard tunnel made harder to recognise, and needs none either.
- **Not included:** anything that needs your own domain or certificate, such as Trojan, Hysteria2, CDN-fronted connections and DNS tunnels.
- **Clients connect to your home address.** The bundles carry the address DappNode reports as your public IP, or its host name if you pick that on the Users page. If your ISP changes the IP and the bundle carries the IP, it stops working until you give people a new one; a bundle that carries the host name keeps working.
- **There is no fallback.** If a censor blocks your home IP address, no CDN or second route stands in front of it.
- **You need a public IP address.** Behind carrier-grade NAT nobody can connect to your node from outside, and this package cannot work. The Status page tells you when it looks like that. Snowflake still can.

## Ports

- **4443/tcp**: Reality, on the `moav-singbox` service
- **8388/tcp and 8388/udp**: Shadowsocks-2022, on `moav-singbox`
- **8389/tcp**: Snell, on `moav-singbox`
- **2096/tcp**: XHTTP, on the `moav-xray` service
- **993/tcp**: Telegram MTProxy, on the `moav-telemt` service. Each user gets a `tg://proxy` link; it carries Telegram traffic only
- **8080/tcp**: AmneziaWG over wstunnel, on the `moav-wstunnel` service. It forwards to the AmneziaWG service and nowhere else; a user needs a small client program next to their AmneziaWG app
- **51821/udp**: AmneziaWG, on the `moav-awg` service

- If your router supports UPnP, DappNode forwards them for you. If it does not, forward them to your DappNode by hand. The admin page's Status page checks each port from outside the container and says which are not reachable.
- **Do not change the host ports in the package's Network tab.** The package cannot learn a remapped port, and the client configurations would point at the wrong one.
- **AmneziaWG is not DappNode's WireGuard.** DappNode's own WireGuard package, on 51820/udp, stays your private way into the node. This package does not touch it and runs no WireGuard of its own. The `moav-awg` service is the one part of the package with a network permission (`NET_ADMIN`, shown at install): a tunnel needs it.
- **Reality is on 4443, not 443.** Port 443 blends in best with ordinary HTTPS, but DappNode's HTTPS package holds it, and a package that asks for 443 next to it fails to install. So the default is 4443, and the bundles carry it.

## Admin page

`http://moav.public.dappnode:8443`, reachable only from inside your DappNode: over its WireGuard or Tailscale VPN, its Wi-Fi, or your LAN. It is never published to the internet. Every request needs the admin password, because other packages on your node can reach the page too.

The password is made inside the package and shown on this page through DappNode's own hand-off. It is not in the setup wizard, on purpose: every package on a DappNode can read another package's settings. It is stored as a hash, never logged, and a few wrong tries in a minute lock the address out for a minute.

The page shows which protocols are on, listening and serving, the users with when they were last seen, and each user's bundle, and it creates, revokes and regenerates users. It also changes the admin password and the address the bundles carry. A change from a browser must come from the page itself: a request without the header `X-Moav-Admin: 1` is refused, so that another website cannot make your browser change users with the saved password.

## Settings

Under the package's **Config** tab. DappNode restarts `moav-admin` when you save, and the change is applied at once: a protocol you switch off stops listening within about ten seconds, and one you switch on starts. Nothing else changes: the keys and the users stay.

- **Reality, XHTTP, Shadowsocks-2022, Snell, AmneziaWG** (default on): which protocols to offer.
- **Telegram MTProxy** (default on): the Telegram proxy on 993/tcp.
- **AmneziaWG over wstunnel** (default on): AmneziaWG carried in a WebSocket on 8080/tcp. It needs AmneziaWG on as well.
- **Reality target** (default `dl.google.com:443`): the website Reality imitates. Avoid very well-known sites. Changing it changes the bundles: hand out new ones.
- **Telegram proxy front domain** (default `dl.google.com`): the website the Telegram proxy imitates. Changing it changes the Telegram links.
- **Users to create** (default 1): a first-start value that can be raised later. After you raise it and the package restarts, the missing `user01`, `user02` and so on up to the new number are created. Lowering it removes nobody, and a user you revoked is not made again. Add or remove people one at a time on the admin page.

## Status: is it working, and can people reach it?

The admin page's **Status** page shows, for each protocol: whether you switched it on, whether its config is in place, whether it is **listening** (the port takes a connection from inside the package), whether it is **serving** (its metrics answer), and, if the package stopped it to load a changed config, when and why. For AmneziaWG it lists the peers with their last handshake and traffic (never an address) and says whether the host forwards packets (`ip_forward`). For the Telegram proxy it shows the live connections. Reload the page to look again; it looks at most every ten seconds.

**Can people reach it from outside?** The same page tries every published port on your node's public address and says, per port, *reachable from outside* or *not reachable: forward it on your router*. A one-line summary is also on this package's page in the DappNode admin UI, as **`reachability`**.

- If your router has UPnP, DappNode forwards the ports for you. If **UPnP is not available**, forward the ports in the Ports list on this page to your DappNode by hand, then press **Check again**.
- If no port is reachable at all, or your node's address starts with `100.64`-`100.127`, your internet provider probably shares one public address between many customers (**CGNAT**). Forwarding cannot help then. Ask the provider for a public address, or install Snowflake or Conduit instead, which need no inbound connection.
- If your router does not loop traffic back to the node's own public address, the package cannot test from inside and says so; try a port from another network, such as a phone on mobile data.
- A UDP port (Shadowsocks-2022 over UDP and AmneziaWG) cannot be confirmed by a probe: it counts as reachable when nothing refuses it.

## Which address the bundles carry

Under **Users**, **Address in bundles**: either your node's **IP address** (the default) or its **DappNode host name** (`<something>.dyndns.dappnode.io`, which DappNode's dynamic DNS keeps pointed at your IP). Pick the host name if your home IP changes: bundles keep working after a change. The cost is a name a censor can see and block. The next bundle you open carries the new choice; **a bundle you already handed out keeps the address it had** until you share a new one.

## Changing the admin password

Admin page, **Settings**, **Change the admin password**: type the current password and press the button. The package makes a new one (you do not choose it), shows it once and puts it on this page as `admin-password`. The old one stops working at once. The browser then asks for the new one.

## Dashboards

If you have the **DMS** package installed, four dashboards appear on their own within a minute:

1. Open Grafana at `http://dms.dappnode`.
2. Go to the folder **moav.public dashboards**.
3. Open **MoaV - sing-box**, **MoaV - Xray (XHTTP)**, **MoaV - AmneziaWG** or **MoaV - Telegram MTProxy**.

They show connections, traffic and active users. Country panels show where people connect from for sing-box and Xray (the package downloads a free country database from db-ip.com once a month; nothing about your users is sent) and `XX` for AmneziaWG. The site-analytics panels stay empty: this version has no site analytics. Totals cover the time range you select, within DMS's history (15 days by default).

DMS is optional. Without it the package runs the same; you only lose the dashboards.

## Good to know

- **Metrics are visible inside your DappNode.** Other packages on the same node can read this package's metrics, which include user names and per-user connection counts. They do not include the sites your users visit.
- **Backup.** The package's **Backup** tab saves the keys, the users and the rendered configurations. Restoring it brings back the same server with the same users, so every bundle you issued keeps working. The admin password comes back with it; the admin address is put on this page again.

## Links

- MoaV: https://moav.sh
- Documentation: https://moav.sh/docs
- Report a problem: https://github.com/MotherofallVPNs/moav-dappnode/issues
