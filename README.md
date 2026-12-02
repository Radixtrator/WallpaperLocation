<p align="center">
  <img src="docs/images/icon.svg" width="112" height="112" alt="">
</p>

<h1 align="center">Wallpaper Location</h1>

<p align="center">
  <b>Your GNOME wallpaper, picked by where you are and what time it is.</b>
</p>

<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/Install-3584e4?style=for-the-badge&logo=gnome&logoColor=white" alt="Install"></a>
  &nbsp;
  <a href="https://github.com/Radixtrator/WallpaperLocation/releases"><img src="https://img.shields.io/badge/Download-2ec27e?style=for-the-badge&logo=github&logoColor=white" alt="Download"></a>
  &nbsp;
  <a href="https://ko-fi.com/radixtrator"><img src="https://img.shields.io/badge/Support_on_Ko--fi-ff5e5b?style=for-the-badge&logo=ko-fi&logoColor=white" alt="Support on Ko-fi"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Linux_·_GNOME_47%2B-4a86cf" alt="Platform: Linux, GNOME 47 or newer">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/GTK4-libadwaita-62a0ea" alt="GTK 4 and libadwaita">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Radixtrator/WallpaperLocation?color=lightgrey" alt="MIT licence"></a>
</p>

<p align="center">
  <img src="docs/images/hero.png" alt="Wallpaper Location's main window listing places like Home, Office, Late Nights and Travelling with wallpaper previews, the place editor with its time and day settings, and the tray menu with Next Wallpaper, Move to Trash and Pause Slideshow">
</p>

One wallpaper at home, another at the office, a darker one late at night, something else when you're travelling. Set it up once and your desktop follows you around.

## Features

- **A wallpaper for every place.** Home, office, a favourite café, a whole country: match by Wi-Fi network, city, country or a spot on the map.
- **Follows the clock too.** A night wallpaper after 22:00, a work one on weekdays only, and you decide whether time or place wins when both match.
- **Slideshows that feel native.** Turn any folder into a slideshow with GNOME's own cross-fade. Shuffle shows every image once before repeating.
- **Switches before you've unlocked.** It checks as soon as you wake the laptop or join a network, so the right wallpaper is already there.
- **Handy tray icon.** Skip to the next image, trash ones you're tired of, pause the slideshow, or pick a place by hand.
- **Private if you want it.** Wi-Fi matching works fully offline, and the IP lookup can be switched off.
- **Fits right into GNOME.** A native GTK 4 / libadwaita app that follows your light or dark style.
- **Scriptable.** Plain TOML config and a command-line tool for everything the app does.

<details>
<summary><b>Everything it can do</b></summary>

- **Match places by** Wi-Fi network name, city, region, country, or distance from a point on the map. Combine them however you like.
- **Time conditions.** Match during certain hours (ranges can run past midnight) or on certain days, on their own or together with a location: a night wallpaper anywhere after 22:00, or a different one at the office on Fridays.
- **An image or a folder per place.** With a folder, a random image is picked from it, including its subfolders.
- **Slideshows.** Turn a folder into a slideshow and choose how long each image stays, in seconds, minutes or hours. Shuffle shows every image once per round, in a new random order each round. **Shuffle Slideshow Now** makes a new order straight away. GNOME plays the slideshow itself with a cross-fade, so it keeps going between location checks.
- **First match wins.** Reorder places to set priority, or choose under *When several places match* to always try places with a location condition first, or places with a time condition first. Set a fallback wallpaper for everywhere else, or leave it unset to keep your current wallpaper.
- **Tray icon** with *Next Wallpaper*, *Move to Trash* for weeding out images you don't want, when the wallpaper last changed, *Pause Slideshow*, a link to the image on screen, and a *Place* menu to pick a place by hand, overriding location detection until you switch back to *Automatic*.
- **Runs in the background.** It checks a few seconds after you wake the laptop or join a different network, as soon as a time condition starts or ends, and every 10 minutes and at login as a backup. It only changes the wallpaper when you've moved to a different place, so open the lid somewhere new and the right wallpaper is usually up by the time you've unlocked.
- **One-click helpers** fill in your current Wi-Fi, city or coordinates while you edit a place.
- **CLI too.** `wallpaper-location where` / `run` work without the GUI.
- **Copes with cloud drives.** If the wallpaper folder is on a drive that hasn't mounted yet (Proton Drive, for example), it leaves your wallpaper alone instead of failing, and reloads it once the drive is there at login.

</details>

## Screenshots

<p align="center">
  <img src="docs/images/screen-main.png" width="24%" alt="Main window with the current location, the wallpaper chosen for it, and the list of places">
  <img src="docs/images/screen-slideshow.png" width="24%" alt="Editing the Home place: a wallpaper folder played as a 30-minute shuffled slideshow, matched on a Wi-Fi network">
  <img src="docs/images/screen-time.png" width="24%" alt="Editing the Office place: near a point on the map, 09:00 to 17:30, Monday to Friday">
  <img src="docs/images/screen-tray.png" width="24%" alt="Tray menu: current image, last changed time, Next Wallpaper, Move to Trash, Pause Slideshow and the Place submenu">
</p>

## How location is detected

Every check uses all of these sources and combines what each one finds:

| Source | Gives | Notes |
| --- | --- | --- |
| **Wi-Fi SSID** (`nmcli`) | Network name | Most reliable way to tell home from work. Fully offline. |
| **GNOME Location Services** (GeoClue) | Coordinates | Needs *Settings → Privacy → Location* turned on. |
| **IP lookup** ([ipinfo.io](https://ipinfo.io)) | City, region, country, rough coordinates | Sends your public IP to ipinfo.io. Turn it off in the app or config to stay offline. |

## Requirements

- GNOME 47 or newer (GTK 4, libadwaita ≥ 1.6)
- Python 3.11+ with PyGObject
- NetworkManager (for Wi-Fi matching), GeoClue (optional)
- For the tray icon: libappindicator (GTK 3) and the GNOME extension [AppIndicator and KStatusNotifierItem Support](https://extensions.gnome.org/extension/615/appindicator-support/)

On Arch / CachyOS, all of these are usually already installed with GNOME:

```bash
sudo pacman -S --needed python-gobject gtk4 libadwaita geoclue networkmanager \
    gtk3 libappindicator gnome-shell-extension-appindicator
```

## Install

```bash
git clone https://github.com/Radixtrator/WallpaperLocation.git
cd WallpaperLocation
./install.sh
```

This installs everything for your user only (no root):

- the app into `~/.local/share/wallpaper-location/`, with `wallpaper-location` and `wallpaper-location-gui` linked into `~/.local/bin/`
- a launcher entry, so **Wallpaper Location** shows up in the app grid
- the tray icon (`wallpaper-location-tray`), started now and at every login; switch it off with **Show tray icon** in the app
- the systemd user timer `wallpaper-location.timer` and the watcher `wallpaper-location-watch.service` (checks after waking up or changing networks), enabled and started
- an empty config at `~/.config/wallpaper-location/config.toml`, so your wallpaper isn't touched until you add places

To remove everything except your config:

```bash
./uninstall.sh
```

## Usage

Open **Wallpaper Location**, click **+** to add a place, pick a wallpaper and choose what it matches on. If you pick a folder, turn on **Slideshow** right below it and set how long each image stays. Changes are saved straight away. Click **Apply Now** to switch immediately; otherwise the background timer picks the change up within 10 minutes.

### Tray icon

| Menu item | What it does |
| --- | --- |
| **Current: *name*** | Opens the image on screen. **Show in Files** opens its folder. |
| **Last changed** | Date and time the image on screen last changed, including slideshow changes GNOME made on its own. |
| **Next Wallpaper** | Skips to the next image in a slideshow, or picks another random image from a folder. Middle-clicking the icon does the same. |
| **Move *name* to Trash** | Moves the image on screen to your Trash and shows the next one. Works only for places that use a folder. The file goes to the normal Trash, even from another drive or a cloud-sync folder (copied across, then deleted), so you can restore it from **Files › Trash**. If the folder syncs to the cloud, the file is removed there too. |
| **Pause Slideshow** | Keeps the current image on screen. Unpausing carries on from that image. The pause stays on when you move to another place, until you turn it off. |
| **Place** | *Automatic* chooses by location. Choosing a place keeps it, and the background timer, on that place wherever you are, until you switch back to *Automatic*. The app shows this too and has **Pick by Location Again**. |

From a terminal:

```bash
wallpaper-location where          # print what was detected
wallpaper-location run            # apply if the matched place changed
wallpaper-location run --force    # apply even if it didn't (re-rolls folder picks / reshuffles slideshows)
wallpaper-location run --dry-run  # show what would happen
wallpaper-location shuffle        # re-apply with a freshly shuffled slideshow order
wallpaper-location next           # skip to the next image
wallpaper-location trash          # move the image on screen to the Trash, show the next
wallpaper-location pause          # freeze the slideshow (resume to continue)
wallpaper-location watch          # stay running; check after waking up or changing networks
```

## Configuration

The GUI edits `~/.config/wallpaper-location/config.toml`, but it's plain TOML if you prefer editing by hand. See [`config.example.toml`](config.example.toml).

```toml
options = "zoom"          # zoom, scaled, centered, stretched, spanned, wallpaper
precedence = "order"      # when several match: "order", "location" first, or "time" first

[detection]
geoclue = true
ip_lookup = true

[[rule]]                  # checked top to bottom; first match wins
name = "home"
ssid = "MyHomeWifi"       # or a list: ["Wifi-A", "Wifi-B"]
wallpaper = "~/Pictures/Wallpapers/home"   # file or folder
slideshow = 30            # folder only: minutes per image, or "45s" / "2h"
shuffle = true            # default: no repeats, new random order each round; false = name order

[[rule]]
name = "office"
lat = 45.5231
lon = -122.6765
radius_km = 1.5
time = "09:00-17:30"      # an end before the start runs past midnight
days = ["mon", "tue", "wed", "thu", "fri"]
wallpaper = "~/Pictures/Wallpapers/office.jpg"
options = "scaled"        # per-place override

[[rule]]
name = "late nights"      # time only: matches anywhere
time = "22:00-06:00"
wallpaper = "~/Pictures/Wallpapers/night.jpg"

[[rule]]
name = "travelling"
country = ["CA", "MX", "JP"]
wallpaper = "~/Pictures/Wallpapers/travel"

[default]                 # optional fallback
wallpaper = "/usr/share/backgrounds/gnome"
```

If a place has several conditions, **all** of them must match. Text matches ignore upper/lower case.

The wallpaper is set for both light and dark style (`picture-uri` and `picture-uri-dark`).

Slideshows are written as GNOME background XML files in `~/.local/state/wallpaper-location/` and replaced each time the wallpaper is applied. The folder is read when the place is applied, so images added later are picked up next time you move there or click **Apply Now**.

## Troubleshooting

- **"Geolocation disabled" in the log:** turn on *Settings → Privacy → Location*, or rely on Wi-Fi and IP lookup.
- **Check the background job:**
  ```bash
  journalctl --user -u wallpaper-location.service -u wallpaper-location-watch.service -n 20
  ```
- **No tray icon:** enable the *AppIndicator and KStatusNotifierItem Support* extension, then run `wallpaper-location-tray` or turn on **Show tray icon** in the app.
- **Lock screen shows the old place's wallpaper after waking up:** that's expected. GNOME's lock screen shows a blurred copy of the wallpaper you had when the laptop went to sleep. The check runs once the network reconnects, usually before you've finished unlocking. If you're not connected to any network, it waits 20 seconds after waking before checking.
- **"Change automatically" is greyed out:** the timer isn't installed. Run `./install.sh`.

## Support

Wallpaper Location is free and always will be. If it brightens your desktop, you can [buy me a coffee on Ko-fi](https://ko-fi.com/radixtrator). Starring the repo, [reporting bugs](https://github.com/Radixtrator/WallpaperLocation/issues) and telling a friend help just as much.

<a href="https://ko-fi.com/radixtrator"><img src="https://img.shields.io/badge/Support_on_Ko--fi-ff5e5b?style=for-the-badge&logo=ko-fi&logoColor=white" alt="Support on Ko-fi"></a>

## Credits

The sample wallpapers in the screenshots come from [GNOME Backgrounds](https://gitlab.gnome.org/GNOME/gnome-backgrounds) by the GNOME design team, licensed [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). The places, network name and location shown are made up.

## License

[MIT](LICENSE)
