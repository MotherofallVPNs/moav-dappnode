# MoaV Snowflake is running

Your DappNode is now a [Tor Snowflake](https://snowflake.torproject.org/) proxy. People in countries that block Tor connect to it, and it relays their traffic into the Tor network.

**Your home IP is not an exit.** The traffic you relay goes on to a Tor bridge and leaves the Tor network somewhere else. Websites never see your address. You are donating bandwidth, nothing more.

## Ports

The package uses UDP ports **28000 to 28063**.

- If your router supports UPnP, DappNode forwards them for you. Nothing to do.
- If it does not, forward 28000 to 28063/udp to your DappNode by hand.
- Do not change the host ports in the package's **Network** tab. The proxy cannot learn a remapped port, and clients would be sent to the wrong one.

Without forwarded ports the proxy still works, but fewer people can use it.

## Settings

Both are under the package's **Config** tab.

| Setting | Default | What it does |
|---|---|---|
| Maximum clients | 20 | People served at the same time. The highest value is 32. |
| Upload limit (Mbit/s) | 5 | A cap on Snowflake's upload. Enter 0 for no limit. |

The upload limit applies to this package only. Your validators, nodes and other packages keep their full speed.

## Check that it works

Open the package's **Logs** tab and choose the `snowflake-proxy` service.

- `NAT type: unrestricted` is the best result. Any other value means the ports are not reachable from outside, so check the port forwarding above.
- Every 90 seconds the proxy prints a summary: how many connections it completed and how much traffic it relayed. Zero is normal for the first hours.

## Dashboard

If you have the **DMS** package installed, a dashboard appears on its own within a minute:

1. Open Grafana at `http://dms.dappnode`.
2. Go to the folder **moav-snowflake.public dashboards**.
3. Open **MoaV - Snowflake**.

It shows the people you have helped, by country, and the bandwidth you have donated. The all-time totals are kept by this package, so they survive restarts and updates and are not limited by DMS's 15 days of history.

DMS is optional. Without it the proxy runs the same; you only lose the dashboard.

## If the proxy keeps restarting

Look at the logs. If you see `could not install the bandwidth limiter`, your machine is missing a kernel feature the upload limit needs. Set **Upload limit** to 0 and the proxy will start. This is deliberate: when you ask for a limit, the proxy does not run without one.

## Good to know

- **This replaces DappNode's Snowflake package.** The two cannot be installed together. Remove `snowflake.public.dappnode.eth` first.
- **Metrics are visible inside your DappNode.** Other packages on the same node can read this package's metrics. They hold totals and per-country counts only. No addresses of the people you help are stored or shown.
- **Behind CGNAT** (no public address of your own) the proxy still helps, at a lower rate.

## Links

- MoaV: https://moav.sh
- Snowflake: https://snowflake.torproject.org/
- Report a problem: https://github.com/MotherofallVPNs/moav-dappnode/issues
