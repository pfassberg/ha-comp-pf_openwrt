# Floor-plan view

Show a drawing of your home with each access point marked and a **live count of
connected wifi clients** next to it — using Home Assistant's built-in
**picture-elements** card. No custom frontend card is required.

![idea](https://img.shields.io/badge/card-picture--elements-blue)

## 1. Add your floor-plan image

Put an image (PNG/JPG/SVG) of your home in the Home Assistant `www` folder:

```
<config>/www/floorplan.png
```

It is then served at `/local/floorplan.png`. (Create the `www` folder if it
doesn't exist, and restart HA once so it's picked up.)

## 2. Find your entity ids

Under **Settings → Devices & Services → PF OpenWrt**, open each OpenWrt device
and note:

- the client-count sensor, e.g. `sensor.ap_livingroom_wifi_clients`
- the online binary sensor, e.g. `binary_sensor.ap_livingroom_online`

and the global `sensor.pf_openwrt_total_wifi_clients`.

## 3. Use the template

Copy [`dashboards/pf_openwrt_floorplan.yaml`](../dashboards/pf_openwrt_floorplan.yaml)
into a new dashboard (**Settings → Dashboards → + → Edit in YAML**). For each AP,
duplicate the "access point" block and set:

- `entity` to that AP's client-count sensor (and the online sensor on the icon),
- `top` / `left` to its position on the image, in percent (`0`–`100`).

Reload and nudge the `top`/`left` values until each marker sits on the right
room. The number updates live; tapping a marker opens its more-info dialog.

## How it looks

```
            Total: 7
   ┌───────────────────────────┐
   │  📶            📶          │
   │  👥 3          👥 1        │   living room / kitchen
   │                           │
   │        📶                 │
   │        👥 3               │   garage
   └───────────────────────────┘
```

## Next

A fully graphical network-topology card (APs with client nodes drawn as a graph)
would need a custom frontend card and is tracked as a possible future addition.
