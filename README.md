<div align="center">
  <img src="logo.svg" width="150" height="150" />
</div>

# UniFi simplified device tracking

Simplified tracking for UniFi clients, combining them into one tracker per UniFi server. The approach is blacklisting fixed/stationary devices, anything else will be used for presence detection.

## Installation

Requires Home Assistant 2026.9 or newer and UniFi Network 9.0 or newer.

1. Go to **Settings → Marketplace** and choose **Add from link**. This needs a GitHub connection, which you can set up with **Reconfigure** on the Marketplace integration.
2. Enter `lexbrugman/ha-unifi-aggregate-presence` and choose **Add**.
3. Open **UniFi simplified device tracking** in the list, choose **Install**, and restart Home Assistant if it asks for it.

The Marketplace is built in since Home Assistant 2026.11. On older versions, add this repository to HACS as a custom repository of type **Integration**.

To install by hand, copy `custom_components/unifi_aggregate_presence` to the `custom_components` folder of your Home Assistant configuration and restart.

## Configuration

1. Go to **Settings → Devices & Services → Add Integration**.
2. Select **UniFi simplified device tracking**.
3. Fill in controller host, API key, site id, SSL verification, home subnet, fixed hosts, and scan interval. Disable SSL verification if your console uses a self-signed certificate.

The API key can be generated in the UniFi OS console under **Integrations → Create New API Key**. The integration uses the official UniFi Network Integration API.

The site id is the site reference shown in the UniFi Network URL (usually `default`) or the site UUID.

The scan interval can be 10 to 120 seconds. The maximum leaves room for a missed poll or two before a tracker is considered away.

To change any of these later, choose **Reconfigure** in the tracker's menu on the integration page. If the controller rejects the API key, Home Assistant asks for a new one, and withdraws that request when the key is accepted again.

### Entities

Each tracker is a device with two entities, named after it. For a tracker named `Anyone`:

- `device_tracker.anyone` is home while any device that counts was seen in the last 5 minutes. While none are online, its `last_seen` attribute is the time of the last poll that saw one.
- `sensor.anyone_online_device_count` is the number of those devices online right now. It keeps long-term statistics.

The tracker represents anyone at home, so don't link it to a person unless you limited it to that person's devices.

### When the controller can't be reached

Both entities become `unavailable` when a poll fails, for example because the controller is offline, rejects the API key or gives an incomplete answer. Polling continues, so they recover by themselves.

`unavailable` means unknown, not away. Keep that in mind in automations:

- Someone arriving during an outage shows up as a change from `unavailable` to `home`, not from `not_home`.
- If you rely on the tracker while away, add an automation that notifies you when it has been `unavailable` for, say, 15 minutes.

### Multiple trackers

Add the integration again to add a tracker for another UniFi server. You can also add a second tracker for the same server, with a different home subnet or fixed hosts.

To track only specific devices, exclude everything else with a negative lookahead: `re:(?!lex-|anna-).*` counts only names starting with `lex-` or `anna-`.

### Fixed hosts

- Rules match the client name as shown in UniFi: the alias when one is set, otherwise the hostname.
- Plain values are treated as case-insensitive literal names.
- Regex values can be supplied using the `re:` prefix (for example: `re:^shelly[a-z0-9]+-[a-f0-9]+$`).
- Add each rule as a separate entry in the form. Rules are sorted alphabetically when saved, ignoring `re:` and `^`.

## Development

Run the test suite (requires Python 3.14):

```sh
python -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```
