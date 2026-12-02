# Hermes host browser stack (browser-vnc-*)

On Hermes cloud/VNC images the browser automation engine is a Chrome instance exposed over CDP plus a virtual desktop that lets a human watch it.

## Pieces

| Unit | Role |
| --- | --- |
| `browser-vnc-chromium.service` | `/usr/bin/google-chrome-stable` launched by `/opt/browser-vnc/start-chromium.sh`, non-headless on `DISPLAY=:99`, `--remote-debugging-port=9222`, profile `--user-data-dir=/opt/browser-vnc/chrome-data` |
| `browser-vnc-xvnc.service` | `Xvnc :99` 1920x1080 virtual X server |
| `browser-vnc-session.service` | dbus + input method for the desktop session |
| `browser-vnc-openbox.service` | window manager (Chrome waits for it so `--start-maximized` sticks) |
| `browser-vnc-websockify.service` | noVNC WebSocket proxy, VNC 5900 → 6080 |
| `browser-vnc-healthcheck.timer` / `.service`, `-alert`, `-update-devtools-port` | auto-repair of DevToolsActivePort drift, alerts on failure |

`browser_exec` finds the browser through `BROWSER_CDP_URL=http://127.0.0.1:9222`. `web_search` / `web_extract` are pure HTTP and never touch this stack.

## Cost on a small box

Chromium at rest with one heavy page open: ~12 processes, ~2.2 GB summed RSS (real reclaim nearer 0.9 GB), one renderer pinning 36-78% CPU when the page runs animation/video ads. The desktop half (Xvnc + xfdesktop + settings daemon) adds only ~250 MB — the browser dwarfs it, so "delete just the desktop" is a poor trade.

## Stop it (frees RAM, keeps files and logins)

```bash
UNITS="browser-vnc-chromium.service browser-vnc-xvnc.service browser-vnc-websockify.service \
 browser-vnc-openbox.service browser-vnc-session.service browser-vnc-healthcheck.timer \
 browser-vnc-healthcheck.service browser-vnc-healthcheck-alert.service browser-vnc-update-devtools-port.service"
sudo systemctl disable --now $UNITS; sleep 5; sudo systemctl stop $UNITS
systemctl is-active $UNITS | tr '\n' ' '; pgrep -af 'google-chrome|Xvnc|openbox|websockify'
```

Stopping only `chromium` leaves `xvnc`/`openbox` up (dependencies re-pull each other); disable the whole set. The healthcheck timer can otherwise relaunch the browser.

## Restore on demand

```bash
sudo systemctl start browser-vnc-xvnc browser-vnc-session browser-vnc-openbox \
  browser-vnc-websockify browser-vnc-chromium
```

Start order matters: Xvnc → session → openbox → websockify → chromium. Roughly 5 s to a usable CDP endpoint; verify with `curl -s http://127.0.0.1:9222/json/version`.

## Headless instead of the desktop

Chrome can run `--headless=new` with no X server at all, dropping Xvnc/openbox (~250 MB). Do it as a separate unit with its own `--user-data-dir`, and point `BROWSER_CDP_URL` at it — do not rewrite `/opt/browser-vnc/start-chromium.sh`, which is image-managed and waits on `xdpyinfo :99`. Tradeoffs to state up front: some sites treat headless as a bot signal, and the visual/watch-along debugging path disappears.

## Deleting vs disabling

`/opt/google/chrome` is ~434 MB of disk and zero RAM when stopped; the host usually has tens of GB free. Deleting buys disk, not memory, and permanently removes browser automation — keep the files, keep the units disabled.
