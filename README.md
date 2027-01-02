# case-os

A bootable container image: Fedora Sway Atomic 45 with MangoWC in place of sway, built into an
installer ISO. The laptop and the desktop it remotes into both install this one image.

Nothing here is installed by hand on the machine. A change is an edit to `build_files/build.sh` or
`system_files/`, a rebuild, and `bootc upgrade`.

## What the image is

| Layer | What it is | Why |
| --- | --- | --- |
| Base | `quay.io/fedora/fedora-sway-atomic:45` | Fedora's maintained wlroots desktop: audio, portals, polkit agent, network, firmware, `tuned-ppd`, `thermald`, `intel_lpmd`, `systemd-resolved`. SELinux enforcing. The kernel is signed by Fedora, so Secure Boot works with no key to enrol. Updates are whole images and the previous one stays in the boot menu, which is the rollback. |
| Compositor | `mango` 0.19.8, Fedora's package | Tiled layouts with nothing off screen, key modes built in, monitor rules by name, virtual outputs for remote streaming, plain-text config. Fedora's packaged version, not upstream's tip, which releases several times a week. |
| Login | `greetd` running `/usr/libexec/case-os/greeter` (`gtkgreet` inside `cage`), all Fedora packages | A styled graphical login over the logo-less `default.png` matching the lock screen's card (the centred card would cover the wordmark); the pixel-art wave SVG sits above `label#clock` via GTK CSS, whose `shape-rendering="crispEdges"` keeps it crisp since GTK3 has no `image-rendering`. Inside cage the launcher picks the one output with the largest preferred mode (by width, then height), moves it to 0,0, sets its scale with `wlr-randr` (since GTK3 ignores `GDK_SCALE` on Wayland) from that output's own width: 2 at 2800 px and up (2880x1800 panels and 4K) and 1 below (2560x1440 stays at 1), unless `/etc/case-os/greeter-scale` holds 1, 2 or 3, and turns the other outputs off (a failed `--off` is ignored). While gtkgreet runs, a watcher polls every 2 s and turns on and scales a remaining output if the chosen one disappears. `ReGreet` was declined (not packaged in Fedora; heavy Rust/GTK4/Relm4 build for a single-session system). Unused `tuigreet` and `sddm` are removed. |
| Lock and idle | `gtklock`, `gtklock-{userinfo,playerctl,battery}-module` (built in a Containerfile stage for gtklock 4.0), `swayidle`, `wlopm` | Clock, date, user/avatar line, media controls (when playing) and battery pill (when present) over the logo-less `default.png`, with the same SVG mark above `#clock-label` for the same reason; userinfo uses AccountsService's icon (new accounts get `~/.face` from `/etc/skel`) and falls back to `/usr/share/pixmaps/case-os.png` when none is set. After 15 s without input only the clock stays (screensaver). Unused `swaylock` is removed. Dims at 4 min, locks at 5, screens off at 6, and always locks before sleep. Not in a VM. |
| Boot splash | Plymouth `two-step` (Fedora's own plugin), with a case-os theme generated at build time | The wave on the wallpaper's navy, a pixel ring while booting and a passphrase card in the login screen's style. See [Boot splash](#boot-splash). |
| Bar, notifications, menus | `waybar` (in `/etc/xdg/waybar`), `swaync`, `swayosd` (`erikreider/swayosd` COPR), `vicinae` (`scottames/vicinae` COPR), `fuzzel`, `wlr-which-key` (v1.3.0, built in a Containerfile stage) | Pill-shaped modules with Nerd Font icons; a notification centre with a Notifications title and Clear all, do-not-disturb, a Summarize button (`case-os notify-summary`), media controls, compact cards and a critical-urgency stripe; `swayosd` (replacing `wob`) for volume, brightness and caps-lock OSD, with SwayOSD's own keycap icons for the lock keys and its volume and microphone names linked to Adwaita's symbolic icons, which its GResource lacks; Vicinae as the app launcher (see [Launcher](#launcher)); Vicinae also for clipboard history, the window list and the power, Wi-Fi, keybind, display and share pickers; `fuzzel` (replacing `rofi` and `wlogout`) for those pickers and the launcher while Vicinae's server is down; a layer-shell which-key popup (`$mod+d`). All Dark Modern HC, the dotfiles' palette. |
| Bar widgets | `calinator` v0.2.8 (pinned release tarball in a Containerfile stage), `oo7-daemon` (Fedora's Secret Service, enabled for every user), `/usr/libexec/case-os/agent-usage` | The next meeting beside the clock, from Calinator's own `--bar` mode; Calinator opens in the Ghostty popup from the clock, the module or the launcher. Its reminder daemon is `calinator.service` in the image, tied to the graphical session and started by `calinator.path` once a calendar file exists, instead of the unit `calinator daemon --install` writes into the home directory. Agent quota (Claude Code, agy, OpenCode) and a notification count with a do-not-disturb state. See [Bar](#bar). |
| Displays | `ddcutil` (Fedora), `wlr-randr` (in the base), `wl-mirror` (Fedora), `/usr/libexec/case-os/brightness`, `/usr/libexec/case-os/display` | Brightness keys and `$mod+d h d b`/`B` act on the focused monitor: the laptop panel through its backlight, any other monitor over DDC/CI with `ddcutil` (its I2C bus found once with `ddcutil detect` and cached in `$XDG_RUNTIME_DIR`; a held key is coalesced into writes of the newest value only). Fedora's package loads `i2c-dev` and tags the buses `uaccess`, so there is no `i2c` group and no out-of-tree `ddcci` driver, which Secure Boot would refuse to load. `$mod+d h d s` sets the focused monitor's scale (with a suggestion from its EDID size, about 110 logical PPI) and its place left of, right of or above the other monitor, by writing one `monitor_rule` per monitor, matched by make, model and serial, into `~/.config/mango/monitors.conf`, which MangoWC re-applies on hotplug and reloads on change. `kanshi` and `wdisplays` were declined: that file is the setting. `$mod+d h d m` (or a row in the `s` menu) mirrors the focused monitor onto the other one, and stops it again: MangoWC has no mirror mode, so `display mirror [on\|off\|toggle] [--output NAME]` runs `wl-mirror` full screen there, letterboxed where the shapes differ, without touching `monitors.conf`; with three or more monitors it asks which one. It never takes focus, and stops if either monitor is unplugged. Limits: it costs some GPU, the copy lags slightly, and windows on the receiving monitor stay hidden behind it (a new one opened there takes it out of full screen). |
| Audio, network and Bluetooth | `wiremix`, `bluetui` (v0.8.3, pinned musl binary in a Containerfile stage), `nmtui`, `nm-applet`, `nm-connection-editor` | Keyboard TUIs in a floating Ghostty popup (`org.case_os.popup`) opened from the leader menu or bar icons. `bluetui` exits while Bluetooth is blocked, so both open it through `/usr/libexec/case-os/bluetooth open`, which turns Bluetooth on first; `$mod+d h B`, or a right-click on the bar icon, switches it on or off. `pavucontrol` and `blueman` were removed (Waybar's native Bluetooth module replaces `blueman-applet`). |
| Screenshots | `grim`, `slurp`, `swappy`, `/usr/libexec/case-os/color-picker` | Region, focused-window (via MangoWC IPC) and full-screen captures annotated in `swappy` (whose desktop entry `build.sh` repairs, so "Open with" lists offer it for PNG and JPEG), plus a zero-dependency colour picker (`slurp -p` + `grim` PPM + `wl-copy` + swatch notification) instead of `hyprpicker` so the Hyprland stack stays out of the image. |
| Theme | `adw-gtk3-dark`, Adwaita icons and cursor, libadwaita `blue` accent, IBM Plex, BlexMono Nerd Font | Generated from one palette (`theme/dark-modern-hc.toml`) by `build_files/gen-theme.py` and checked at build time, so Ghostty, MangoWC, waybar, swaync, fuzzel, Vicinae, gtklock and gtkgreet share the dotfiles' Dark Modern HC colours. The same palette generates bat, btop, eza, lazygit, ripgrep, herdr, OpenCode, Antigravity CLI (agy), Codex, wiremix and Calinator themes, plus the shell's colour variables (LS_COLORS, fzf, grep, jq, less, gh's glamour style), written to `/usr/share/case-os/` (btop's to `/usr/share/btop/themes/`), and git's colours in `/etc/gitconfig`, which also sets `init.defaultBranch = main`. OpenCode, Codex, agy and wiremix are seeded per user by `17-tui-themes`; yazi and starship use ANSI colour names so they follow Ghostty's palette, and bluetui and nmtui use the terminal's ANSI colours; Calinator has built-in palettes only, so it is left at its own theme. `papirus-icon-theme` was declined in favour of keeping the base Adwaita icons. Default wallpaper generated with ImageMagick (`build_files/gen-wallpaper.sh`). |
| File managers | `yazi` & `ya` (v26.9.1 musl zip in a Containerfile stage), `Thunar`, plus preview deps (`file`, `ffmpeg` (RPM Fusion, see Media codecs), `7zip`, `jq`, `poppler-utils`, `fd-find`, `ripgrep`, `fzf`, `zoxide`, `ImageMagick`, `wl-clipboard`) | `yazi` in a floating Ghostty popup (`$mod+e`) is the primary keyboard file manager with image/video/PDF/archive previews; its default config is `/usr/share/case-os/yazi` (git signs, `user@host` in the header, Zed as a second opener, `O` for [Open with](#open-with), smart-enter, toggle-pane, mount and chmod plugins), used through `YAZI_CONFIG_HOME` unless `~/.config/yazi` exists; it is read-only, so `ya pkg` needs a copy in `~/.config/yazi` first. `Thunar` stays as the graphical fallback (`$mod+Shift+e`). |
| Terminal | `ghostty` (`scottames/ghostty` COPR, disabled after install), `/usr/share/case-os/ghostty/config`, `case-os-ghostty-config.service` | Image defaults live in `/usr/share/case-os/ghostty/config` so every `bootc upgrade` reaches existing accounts. Because Ghostty loads `config-file` entries *after* the file that declares them, `/etc/skel/.config/ghostty/config.ghostty` (and `case-os-ghostty-config.service`, which migrates unedited pre-existing skel copies by exact SHA-256 and leaves edited files alone) includes `/usr/share/case-os/ghostty/config` followed by `?local.conf` so per-user overrides in `~/.config/ghostty/local.conf` win. Defaults tuned for a keyboard-driven tiling session: `mouse-hide-while-typing`, `window-padding-balance`, `resize-overlay = never`, `confirm-close-surface = false` (no modal nag on `Super+q` for TUI popups or herdr), unfocused command-finish notifications after 15 s (`bell,notify` -> swaync + MangoWC urgent hint for `Super+u`), and a wlroots layer-shell quick-terminal dropdown (`Super+Shift+s`, `ghostty +toggle-quick-terminal`). `copy-on-select` stays at `primary` so selecting text never pollutes Vicinae's clipboard history; `sudo` shell integration stays off because Fedora installs `/usr/share/terminfo/x/xterm-ghostty` system-wide; scrollback (50 MB, compressed), working-directory inheritance and URL/OSC 8 links stay at Ghostty 1.4's defaults. |
| Command-line tools | `bat`, `btop`, `duf`, `eza`, `fd-find`, `fzf`, `gh`, `jq`, `lazygit`, `ripgrep`, `zoxide` from Fedora; `starship` v1.28.0 as a pinned musl release in a Containerfile stage | The default tool set updates with the image (`duf` gives a clean, readable disk-free table on composefs/btrfs where raw `df -h` is noisy). `/etc/profile.d/zz-case-os-shell.sh` turns them on for an account without the dotfiles: starship's plain two-line prompt from `/usr/share/case-os/starship.toml` (unless `STARSHIP_CONFIG` or `~/.config/starship.toml` exists), a 100000-line timestamped history appended after every command, `zoxide init`, `fzf --bash` with `fd` as the search command and previews (bat for files, `eza --tree` for directories, the whole command for Ctrl-R with Ctrl-Y to copy), `eza` aliases for `ls`/`ll`/`la`/`lt`, the `lg`/`cm` aliases, `y` (yazi that leaves the shell where yazi was), mise activation when the account has mise, `EDITOR=zed --wait` in a graphical session when Zed is installed, and `bat` as `MANPAGER` (only when unset). The text the tools print for `eval` is cached in `~/.cache/case-os/bash/`, keyed on the binary and on a build-time stamp for `/usr` (ostree's mtimes are all 0), so a shell starts without running them. Their configs and colours are image defaults too — bat (theme and a cache built at image build time), eza, lazygit, ripgrep, yazi, readline (`inputrc`) and the shell's colour variables, all generated from the palette except yazi's config and the inputrc. Each is reached through an environment variable set only while the account has no file of its own, re-decided in every shell; lazygit layers the user's `config.yml` over the image's. The interactive part is bash and interactive only, skips its interactive part when `CASE_OS_SHELL=off`, and a user's own `~/.bashrc` wins. The agent CLIs, language toolchains and servers come from `/etc/mise/config.toml` and install per user at login (see [Per-user setup](#per-user-setup)); that file leaves out the tools the image ships. `starship` is not packaged in Fedora and the `atim/starship` COPR has failed every Fedora build since 1.19. `git-delta` was not added because nothing uses it. |
| Homebrew | `ublue-os/brew`'s OCI image, pinned by digest (`latest.20261213`, Homebrew 5.0.8) | The tarball, `brew-setup.service` unpacking it to `/var/home/linuxbrew` owned by the first user on the first boot, `/etc/profile.d/brew.sh` (which puts brew after the system's directories in PATH, guarded by uid >= 1000 because Homebrew belongs to uid 1000 and SELinux denies the greeter's xdm_t executing it). ublue's `brew-update` and `brew-upgrade` timers are disabled; `case-os-update-user.timer` runs `brew update` and `brew upgrade` on AC and unmetered networks (see [Flatpak, Homebrew and mise](#flatpak-homebrew-and-mise)). The dotfiles' Brewfile needs a Homebrew, and only root can create `/home/linuxbrew` on this system. |
| Apps | 1Password, Zed, Zen, Moonlight, `chezmoi`, Flathub | 1Password is installed with BlueBuild's script, into an `/opt` that is part of the image so updates reach it. Zed is a pinned release tarball in a Containerfile stage, installed at `/usr/lib/zed.app` with `/usr/bin/zed` and its desktop entry; it is not the Flatpak, whose sandbox hides mise's language servers on `PATH`. Updates come with image releases, never from Zed's own updater, since `/usr` is read-only. Settings, keymap and tasks are seeded once per user from `/usr/share/case-os/zed/` by `/usr/libexec/case-os/zed-config`, the theme is linked so it stays current, `auto_update` is off, and anything naming hosts (`ssh_connections`) is the user's own to add. Zen and Moonlight are installed from Flathub by `case-os-flatpaks.service`, which runs on the first boot with a network and again whenever an image update changes `/usr/share/case-os/flatpaks.txt` (its stamp is a copy of the list last installed); Zen opens web links through the link chooser (see [Links and web apps](#links-and-web-apps)) and opens PDFs. Zen's prefs that case-os owns — hiding the container indicator (`zen.workspaces.hide-default-container-indicator` off), turning on web apps (`browser.taskbarTabs.enabled` on) and keeping native-messaging hosts in the sandbox's own `~/.mozilla` (`widget.use-xdg-desktop-portal.native-messaging` 0) — are pinned in the profile's `user.js` at each login by `/usr/libexec/case-os/zen-prefs`; brotab (`bt`, from mise) drives Zen's tabs through a mediator that `/usr/libexec/case-os/brotab-mediator` vendors into Zen's sandbox, which needs the image's Zen override (`persistent=.mozilla`, linked into `/var/lib/flatpak/overrides` by tmpfiles because Flatpak has no other system-wide override location); install the BroTab extension in Zen and restart Zen once. Firefox is removed. `foot`, Print Settings, Thunar's Bulk Rename and Preferences, Xfce's "Panel", `btop`, Sunshine's three launcher entries and Vicinae's own are hidden from the launcher with `NoDisplay` (`foot` stays as the `$mod+Shift+Return` fallback terminal; `xfce4-panel` stays because Thunar links its library; `case-os remote-host` is the door to Sunshine, and Vicinae's entry would start a second server beside its unit). |
| Tooling and updates | `/usr/bin/case-os`, `restic`, `case-os-groups.service`, `case-os-stage-updates.timer`, `case-os-update-flatpaks.{service,timer}`, `case-os-update-user.{service,timer}`, `xdg-desktop-portal-{wlr,gtk}`, `lswt` v2.0.0 (GPL-3.0-only, pinned tarball in a Containerfile stage), `10-composefs.conf`, `mango-session.target.d/10-xdg-autostart.conf` | `case-os` CLI (`update`, `update --check`, `update --status`, `rollback`, `status`, `keys`, read-only `tpm`, `remote-host`, `tailscale-operator`, `doctor`, `backup`, `notify-summary`, `webapp`); `restic` for the USB backup of the home directory (see [Backup](#backup)); `case-os-groups.service` adds wheel users to `docker` (adapted from Bluefin's `bluefin-dx-groups`); daily update staging (`bootc upgrade --quiet`, never `--apply`/auto-reboot); daily system Flatpak and per-user Flatpak/Homebrew/mise updates on AC and unmetered networks (see [Flatpak, Homebrew and mise](#flatpak-homebrew-and-mise)); `xdg-desktop-portal-wlr` 0.9.0 with `chooser_type=dmenu` and `/usr/libexec/case-os/share-picker`, offering whole screens and single windows in the Vicinae list (`fuzzel` fallback) for screen sharing in Zen (see [Screen sharing](#screen-sharing)); `systemd-remount-fs.service` drop-in (`ConditionPathIsReadWrite=/`) skipping remount on read-only composefs roots; XDG autostart works through a `mango-session.target` drop-in (mango starts that target itself), which is what starts 1Password `--silent` through `/etc/xdg/autostart/com.onepassword.OnePassword.desktop` (the image ships it with `NoDisplay=true`; a user hides it with their own `~/.config/autostart` copy containing `Hidden=true`). |
| Network and containers | `tailscale`, `moby-engine`, `docker-compose` | All from Fedora's repositories. |
| Remote desktop | `Sunshine` (LizardByte's `lizardbyte/stable` COPR, disabled after the install), Moonlight (`com.moonlight_stream.Moonlight`, Flathub), the firewalld zone `tailscale`, `/usr/libexec/case-os/stream-output` | Every machine is both a Moonlight client and a possible Sunshine host, with no difference between images. Sunshine stays off until `case-os remote-host enable <user>`. It captures a MangoWC virtual output (`HEADLESS-1`) through wlroots screencopy and encodes with VA-API; input arrives through `/dev/uinput`, which the RPM's udev rule gives the active session (`uaccess`) on every machine. `cap_sys_admin` is stripped from `/usr/bin/sunshine` (only needed for KMS capture), `cap_sys_nice` kept. Rejected: the Sunshine Flatpak (portal-only capture asks a chooser nobody at the host can answer), wayvnc (no audio, no hardware H.264 a tablet can use), RDP (no server works with wlroots), RustDesk (xdg-desktop-portal-wlr has no RemoteDesktop portal, so no input), Fedora's `moonlight-qt` (its `ffmpeg-free` has no H.264/HEVC); Moonlight from Flathub carries its own FFmpeg and gets the Intel VA-API driver from the Flathub runtime. |
| Media codecs | `intel-media-driver` and `ffmpeg` from RPM Fusion (swapped for Fedora's `libva-intel-media-driver` and `ffmpeg-free`), `libva-utils` | Fedora's Intel VA-API driver is built with H.264 and HEVC compiled out, and Sunshine refuses an encoder without H.264; `ffmpeg-free` cannot decode H.264 or HEVC, which yazi's video previews need. Fedora's `libva` stays. The RPM Fusion release packages are removed again in the same build step, so nothing else comes from RPM Fusion. Packages that linked the `-free` libraries (`gstreamer1-plugin-libav`, `libheif-ffmpeg`, `libchromaprint`) move to `ffmpeg-libs`; Thunar's thumbnailer has no FFmpeg plugin here. No GStreamer freeworld plugins. negativo17 (Universal Blue's source) was declined in favour of RPM Fusion. `vainfo` is for `case-os doctor`. |

### Why this base and not the others

- **Not secureblue.** Its hardening sits on the hot path (a hardened allocator in every process,
  kernel allocator checks, forced CPU mitigations) and its kernel is its own build, enrolled by
  hand at first boot. With those removed for speed, what is left is a handful of files, and the
  one that matters here — the TPM enrolment script — is copied in.
- **Not a bare `fedora-bootc`.** That starts with no desktop plumbing at all.
- **Not traditional Fedora.** It has no supported way to boot the system as it was before an update.

### What is weaker than the Tumbleweed install it replaces

Disk unlock is the TPM alone, bound to Secure Boot state (PCRs 7 and 14), sealed automatically on
the first boot. Fedora's initramfs is not signed, so someone who can modify `/boot` while the
machine is unattended is not stopped by the seal, and someone who has the whole machine gets as
far as the login screen. A disk taken out of the machine stays locked.

## Identity

The case-os mark is a pixel-art wave, sourced at `/usr/share/case-os/case-os.svg` with
`shape-rendering="crispEdges"`. It ships as the `case-os` icon from 16 to 512 px plus a scalable
SVG and `case-os-symbolic`, with `places/distributor-logo.png` and `places/start-here.png` links
in every size so anything asking for the distribution logo finds it (the hicolor cache is rebuilt
after the files are copied); `/usr/share/pixmaps/case-os.png` and `/etc/skel/.face` (with
`.face.icon` linked to it) give new users the same mark as their avatar. The desktop wallpaper
uses the logo version at 3840x2160, 2560x1440 and 1920x1200 because pixel art only stays crisp at
whole-number scale factors: the 1920x1200 image is a 480x300 crop of the native art at x4
nearest neighbour (keeping the bright diagonal beam and dark lower-right corner), rendered by
`build_files/wallpaper/render.py` with the wordmark sized for a 1920-wide canvas.
`/usr/libexec/case-os/wallpaper` picks 3840 fill for outputs whose current mode exact-fits it
(1920/3840/7680 wide), 2560 fill for 1280/2560/5120, the 1920x1200 fill where it is an exact
whole or reciprocal scale (1920x1200, 3840x2400), and only then the fit choices, with a `*`
default for later hotplugs, before `swaybg` renders it; login and lock keep the logo-less
`default.png` because their centred card would cover the wordmark.
`/usr/lib/os-release` keeps `ID=fedora` and gets `VARIANT_ID=case-os`, `VARIANT="case-os"`,
`IMAGE_ID="case-os"`, `LOGO=case-os`, and `(case-os)` in place of `(Sway Atomic)` in
`VERSION`/`PRETTY_NAME`; `LOGO=case-os` points menus and system pages at the icon above.
`/usr/share/case-os/image-info.json` holds image-name, vendor, ref, tag, base image and Fedora
version, Bluefin's format. The dotfiles detect the machine by `VARIANT_ID`.

## Boot splash

Plymouth draws the case-os boot splash with `two-step`, the plugin Fedora's own `spinner` and
`bgrt` themes use, so the built-in password dialog, the progress bar for offline-update modes and
console messages come with it. The theme is in `/usr/share/plymouth/themes/case-os/`. It is not a
script theme.

The background is solid `#0c141c`, the wallpaper's darkest navy (the wallpaper dithers `#080b10`
with `#101c27` there; `#0c141c` is their 50/50 mix). The wave mark sits at 2x, 340 logical px,
100 px above the centre. Below it a ring of pixels runs a bright comet whose tail steps down the
logo's own seven blues and throws a dithered spray, in 24 frames over Plymouth's fixed two-second
throbber loop. When boot finishes the ring fades and a highlight band sweeps across the wave
(24 frames at 30 fps, 0.8 s), leaving the plain logo. Shutdown and reboot keep the ring and skip
the sweep.

The passphrase prompt is a dark translucent card with a 1-px border in the login card's colours, a
pixel padlock, an entry with an accent border, square bullets and a caps-lock arrow; there is no
keymap indicator. The prompt text is drawn by Plymouth's FreeType label plugin in the initramfs,
which takes only the size from the theme's `Font=` and uses fontconfig's default font at the time
the initramfs is built: IBM Plex Sans on this image.

- **Generated, not committed.** `build_files/gen-plymouth.py` renders every PNG and
  `case-os.plymouth` from `case-os.svg` and `theme/dark-modern-hc.toml` in the Containerfile's
  `plymouth-theme` stage. The SVG is rasterised once at 1:1 by `rsvg-convert` and only ever scaled
  by whole numbers with nearest-neighbour; the script fails if the raster has anything but the
  logo's seven colours (anti-aliasing would add more). Committing ~55 frames would add files whose
  diffs cannot be read, and a `--check` like gen-theme.py's would need rsvg-convert and Pillow in
  the image or in a stage anyway. To look at a change without building the image, run it with
  `--preview` in any Fedora container with librsvg2-tools and python3-pillow, the repo piped in by
  tar and the previews piped back out:

  ```sh
  mkdir -p .build/plymouth-preview
  tar -c build_files/gen-plymouth.py system_files/usr/share/case-os/case-os.svg theme/dark-modern-hc.toml |
    docker run --rm -i --network=host quay.io/fedora/fedora:45 bash -c '
      dnf5 install -yq --setopt=install_weak_deps=False librsvg2-tools python3 python3-pillow ibm-plex-sans-fonts >&2 &&
      mkdir /r && cd /r && tar -x &&
      python3 build_files/gen-plymouth.py /tmp/theme --preview /prev \
          --font /usr/share/fonts/ibm-plex-sans-fonts/IBMPlexSans-Regular.otf >&2 &&
      tar -c -C /prev .' | tar -x -C .build/plymouth-preview
  ```

  It writes `splash.png` (APNG) and `splash.gif` at 1920x1080, the same cropped to the logo
  (`splash-crop.*`), the prompt with and without caps lock (`dialog*.png`) and a 4x contact sheet of
  every ring frame (`frames.png`); `--font` only affects the preview's prompt text.
- **Placement.** Two-step centres the watermark, the throbber and the end animation on the screen
  centre, so the logo's offset above the centre, the ring's below it, and the end animation
  sitting pixel-exactly on the watermark are transparent padding inside canvases that share that
  centre, every canvas an even size. The dialog's position is proportional to the screen height
  (`DialogVerticalAlignment=.7`), which keeps it below the logo on screens down to 720 logical px.
- **HiDPI.** Plymouth chooses device scale 2 itself (from the panel's DPI, or for modes of at
  least 2880x1620 when it cannot tell) and scales images bilinearly, so at scale 2 an edge between
  two art pixels gets one device pixel of 50/50 blend in every four. Exactly crisp only at scale 1.
- **Default theme.** `Theme=case-os` in `/usr/share/plymouth/plymouthd.defaults`, in place of
  `bgrt`, so the choice ships in `/usr`; `/etc/plymouth/plymouthd.conf` stays empty. A local change
  there would only reach the boot after a client-side initramfs rebuild
  (`rpm-ostree initramfs --enable`), since the initramfs is the image's.
- **Initramfs.** Plymouth runs from the initramfs, so build.sh rebuilds
  `/usr/lib/modules/<kver>/initramfs.img` with `DRACUT_NO_XATTR=1 dracut --force <img> <kver>`
  (the form in bootc's documentation), relying on the base image's dracut.conf.d. The build fails
  if the new initramfs's dracut module list differs from the base image's (crypt,
  systemd-cryptsetup and tpm2-tss are what the TPM unlock needs), or if it lacks the theme, the
  two-step plugin, systemd-cryptsetup, the TPM2 token plugin or the CPU microcode.
- **Kernel arguments.** Without `rhgb` (or `splash`) Plymouth runs its text `details` plugin,
  which is all the test VM had shown until now. `10-case-os-splash.toml` in
  `/usr/lib/bootc/kargs.d` adds `rhgb quiet`; bootc applies the difference between the booted
  image's kargs.d and the new one's on `bootc upgrade`, so installed machines get them with their
  next upgrade. Anaconda's `ostreecontainer` install sets the kernel arguments itself and adds
  `rhgb quiet` when it installs from a virtual terminal and the target provides plymouth
  (pyanaconda's `_set_graphical_boot_args`), which covers the ISO; not yet checked on an ISO
  install. The test VM installs over a serial console, so vm/ks.cfg adds them and
  `plymouth.ignore-serial-consoles`.
- **TPM seal.** Unaffected. The seal is PCRs 7 and 14; GRUB measures the kernel command line into
  PCR 8 and the kernel and initramfs into PCR 9, neither of which is in it. Plymouth only answers
  systemd-cryptsetup's password request; systemd-cryptsetup caches the passphrase in the kernel
  keyring whichever agent answered, and that is what case-os-tpm-enroll.service reads.
- **The handover to the login screen.** `greetd.service` is ordered after
  `plymouth-quit-wait.service`, so the splash has gone before cage takes the display. The end
  animation can hold that for up to 0.8 s when it has not already played (two-step starts it at
  90% of the boot's estimated progress).

## Layout

| Path | What it holds | Origin |
| --- | --- | --- |
| `Containerfile`, `Justfile`, `.github/workflows/`, `disk_config/disk.toml`, `image-template.env` | build, sign, and disk-image scaffolding | Universal Blue `image-template`, commit `43906e4` |
| `build_files/build.sh` | every package and service change | ours |
| `theme/dark-modern-hc.toml`, `build_files/gen-theme.py`, `build_files/gen-wallpaper.sh` | single palette source of truth, stdlib theme generator (`--check` in `build.sh`), and ImageMagick wallpaper script | ours (palette shared with dotfiles) |
| `build_files/keys.toml`, `build_files/gen-keys.py`, `build_files/mango-keys.conf` | single source of truth for keys and the curated app defaults under `In app › …`; generates `mango-keys.conf`, `wlr-which-key/config.yaml`, and `keys.tsv` (app keys come from the shipped Ghostty, Zed, herdr, yazi and mpv configs where they exist; `--check`, `--verify-ghostty` and `--verify-mpv` in `build.sh`) | ours |
| `system_files/etc/mpv/` | mpv's system defaults: `mpv.conf`, `input.conf`, `script-opts/uosc.conf`; `/etc/mpv/scripts/uosc` and `/etc/mpv/fonts` are linked to the uosc stage at build time | ours |
| uosc 5.13.0 (Containerfile `uosc-fetch` stage) | `/usr/share/case-os/mpv/uosc/`: scripts and fonts, `ziggy-linux` kept, the "Update uosc" menu entry patched out (LGPL-2.1, `LICENSE.LGPL` kept) | tomasklaen/uosc 5.13.0 |
| `system_files/usr/libexec/case-os/power-profile`, `system_files/usr/libexec/case-os/battery-limit-toggle`, `system_files/usr/libexec/case-os/selinux-report`, `system_files/usr/libexec/case-os/hold` | `power-profile` sets or prints the system D-Bus `org.freedesktop.UPower.PowerProfiles` active profile and notifies; `battery-limit-toggle` checks `case-os battery-limit available`, toggles it with `case-os battery-limit toggle`, notifies the result and signals Waybar (`RTMIN+10`); `selinux-report` prints the latest 200 setroubleshoot alerts or this boot's AVC denials; `hold` runs a command in a Ghostty popup and waits for Enter so its output stays readable | ours |
| `build_files/gen-plymouth.py`, `system_files/usr/lib/bootc/kargs.d/10-case-os-splash.toml` | the Plymouth theme generator (run in the Containerfile's `plymouth-theme` stage; `--preview DIR` renders a review GIF/APNG and the prompt) and the kernel arguments that turn the splash on | ours |
| `system_files/usr/libexec/case-os/stream-output` | creates `HEADLESS-1` and fits it to the client's resolution and refresh rate for Sunshine | ours (after Bazzite's `sunshine-start-vmon`) |
| `system_files/usr/libexec/case-os/zen-prefs`, `system_files/usr/libexec/case-os/brotab-mediator`, `system_files/usr/libexec/case-os/user-setup.d/40-zen-prefs`, `system_files/usr/libexec/case-os/user-setup.d/41-brotab-mediator`, `system_files/usr/share/case-os/flatpak/overrides/app.zen_browser.zen`, `system_files/usr/lib/tmpfiles.d/case-os-flatpak-overrides.conf` | pins the image's Zen prefs in the profile's `user.js` at login, vendors brotab's mediator into Zen's sandbox, and links Zen's Flatpak override into `/var/lib/flatpak/overrides` at boot | ours |
| `system_files/etc/xdg/autostart/com.onepassword.OnePassword.desktop` | 1Password's autostart entry (`NoDisplay`, starts `1password --silent` with the session) | ours |
| `system_files/usr/share/case-os/sunshine/` | Sunshine's seed config and apps, copied to `~/.config/sunshine/` only when missing | ours |
| `system_files/usr/lib/systemd/user/app-dev.lizardbyte.app.Sunshine.service.d/10-case-os.conf` | Sunshine's user-unit drop-in: it runs only with `/etc/case-os/remote-host`, and the RPM's `sleep 5` becomes `stream-output seed` and `ensure` | ours |
| `system_files/usr/lib/firewalld/{zones/tailscale.xml,services/sunshine.xml,services/localsend.xml,policies/case-os-localsend.xml}` | the `tailscale` zone (interface `tailscale0`, with ssh), the Sunshine service ports, LocalSend's 53317/tcp+udp service and its policy for the public, home and work zones | ours |
| `system_files/usr/libexec/case-os/nightlight`, `system_files/usr/lib/systemd/user/case-os-nightlight.service` | wlsunset night light on fixed times, off by default, toggled from the bar or `$mod+d h d n`, with its optional config in `~/.config/case-os/nightlight.conf` | ours |
| `system_files/usr/libexec/case-os/moonlight` | launches Moonlight, or streams a host from `CASE_OS_REMOTE,<host tailnet IP>` in `/etc/mango/local.conf` | ours |
| `system_files/usr/lib/systemd/user/vicinae.service.d/10-case-os.conf`, `system_files/usr/share/case-os/vicinae/`, `system_files/usr/libexec/case-os/launcher`, `system_files/usr/libexec/case-os/menu` | Vicinae's unit drop-in, the `settings.json` it seeds and the defaults that imports, and `$mod+Space`'s Vicinae-or-fuzzel wrapper and its clipboard/windows deeplinks, and the pickers' dmenu helper | ours |
| `system_files/usr/libexec/case-os/navigator`, `system_files/usr/share/case-os/navigator.conf`, `build_files/test-navigator.py` | `$mod+a`'s panel of numbered app slots, the default slots, and its tests (run in `build.sh`); see [Navigator](#navigator) | ours |
| `system_files/usr/libexec/case-os/open-with`, `build_files/test-open-with.py` | the chooser behind `case-os open-with` and yazi's `O`, and its tests (run in `build.sh`); see [Open with](#open-with) | ours |
| `system_files/usr/libexec/case-os/share-picker`, `system_files/etc/xdg/xdg-desktop-portal-wlr/config` | the screen-share chooser, turning xdpw's monitor and window candidates into Screen and Window rows for `menu`, and the xdpw config that selects it with `chooser_type=dmenu` | ours |
| `system_files/usr/share/case-os/ghostty/`, `system_files/usr/libexec/case-os/ghostty-config-migrate`, `system_files/usr/lib/systemd/user/case-os-ghostty-config.service` | Ghostty's image defaults, the `config-file` + `?local.conf` stub (mirrored in `/etc/skel`), and the one-shot user unit that seeds or migrates unedited skel copies | ours |
| `system_files/etc/mise/config.toml`, `system_files/usr/lib/systemd/user/case-os-user-setup.service`, `system_files/usr/libexec/case-os/user-setup{,.d/}`, `system_files/usr/lib/mise/.disable-self-update` | the system toolchain config, the per-login user unit, its runner and install step, and mise's package-manager marker that turns off self-update | ours |
| `system_files/usr/share/case-os/zed/`, `system_files/usr/libexec/case-os/zed-config`, `system_files/usr/libexec/case-os/user-setup.d/16-zed-config` | Zed's seed settings, keymap, tasks and generated theme, and the setup step that copies them once per user and links the theme | ours |
| `system_files/usr/libexec/case-os/agent-usage` | the bar's agent quota line: reads the Claude Code limits file the image's status line writes, `agy usage --json` (cached, refreshed in the background) and `opencode stats` | ours |
| `system_files/usr/libexec/case-os/backup`, `system_files/usr/lib/systemd/user/case-os-backup{,-plug}.service`, `system_files/usr/lib/systemd/user/case-os-backup.timer`, `system_files/usr/share/case-os/backup/excludes` | USB restic backup of the home directory: the `case-os backup` implementation, the plug and hourly timer units, and the generic restic exclude list | ours |
| `system_files/usr/libexec/case-os/{notify-capture,notify-summary}`, `system_files/usr/lib/systemd/user/case-os-notify-capture.service`, `system_files/usr/share/case-os/notify-summary/opencode.json` | passive Notify capture service with open/closed server ids in the per-user store, the on-demand D-Bus notification summarizer (resident, clickable, with `--show` and app buttons), and its tool-less OpenCode agent config | ours |
| `system_files/usr/libexec/case-os/claude-statusline`, `system_files/usr/libexec/case-os/user-setup.d/`, `system_files/usr/share/case-os/{claude,herdr,opencode,agy,codex,wiremix}/`, `system_files/etc/skel/.config/btop/btop.conf` | Claude Code's status line wrapper (caches the `rate_limits` object `agent-usage` reads and draws the model · directory line), the `case-os-user-setup` steps that seed or merge per-account configs, and the seeded herdr and OpenCode configs, Claude theme, generated herdr theme, generated OpenCode/agy/Codex/wiremix themes and btop default | ours |
| `system_files/usr/lib/systemd/user/calinator.{service,path}`, `system_files/usr/share/applications/calinator.desktop`, `system_files/etc/skel/.config/calinator/config.toml` | Calinator's reminder daemon, its launcher entry (opens in the Ghostty popup; upstream's is `Terminal=true`, which fuzzel cannot open) and a first config that turns its self-updater off | ours |
| `system_files/usr/libexec/case-os/ticktick` | TickTick quick-add tool (`case-os ticktick add\|login\|logout\|status\|retry`): parses a due time and reminder, queues when offline or signed out, and replays the queue | ours |
| `system_files/usr/share/applications/case-os-ticktick.desktop` | "Add to TickTick" launcher entry running `/usr/libexec/case-os/ticktick add` | ours |
| `system_files/usr/lib/systemd/user/case-os-ticktick-retry.{service,timer}` | 5-minute user timer that replays the TickTick queue when `~/.local/state/case-os/ticktick-queue.jsonl` exists | ours |
| `build_files/test-ticktick.py`, `build_files/ticktick-mock.py` | tests for the TickTick tool (parser, login, add, queue and config) and the loopback-only test mock of its endpoints | ours |
| `system_files/usr/lib/systemd/user/oo7-daemon.service.d/10-case-os.conf` | keeps the Secret Service out of system users' managers (the greeter) | ours |
| `build_files/1password.sh` | 1Password install for an image-based system | BlueBuild `modules`, commit `15f6d53`, unmodified, Apache-2.0 |
| `system_files/etc/mango/`, `system_files/etc/greetd/` | session autostart, bar, login screen | ours; bar modules as MangoWC documents them |
| `system_files/usr/libexec/case-os/tpm-enroll`, `case-os-tpm-enroll.service` | automatic TPM sealing at boot | ours |
| `system_files/usr/libexec/case-os/selinux-alerts`, `system_files/usr/lib/systemd/user/case-os-selinux-alerts.service` | notifies desktop sessions of new SELinux denials with setroubleshoot's summary | ours |
| `system_files/usr/libexec/case-os/notify-session` | sends a desktop notification to every active local graphical session, or directly as a user | ours |
| `system_files/usr/libexec/case-os/smartd-alert-hook`, `system_files/usr/libexec/case-os/smartd-notify`, `system_files/etc/smartmontools/smartd.conf`, `system_files/etc/sysconfig/smartmontools`, `system_files/usr/lib/systemd/system/case-os-smartd-notify.service`, `system_files/usr/lib/systemd/system/smartd.service.d/10-case-os.conf` | smartd records health warnings in the journal and a system service notifies desktop sessions | ours |
| `system_files/usr/libexec/case-os/groups`, `case-os-groups.service` | adds wheel users to the `docker` group at boot | Universal Blue `bluefin-dx-groups`, commit `86422ce`, Apache-2.0, adapted |
| `system_files/usr/libexec/case-os/doctor`, `after-update`, `health-lib.sh`, `system_files/usr/lib/systemd/user/case-os-after-update.{service,timer}` | `case-os doctor`'s read-only health report and the after-update notification, sharing the failed-unit, AVC and image checks | ours |
| `/usr/share/case-os/` | `flatpaks.txt`, `keys.tsv`, `image-info.json` | image data; the directory and `VARIANT_ID=case-os` in `/usr/lib/os-release` mark a case-os machine |
| `system_files/usr/lib/systemd/system/case-os-update-flatpaks.{service,timer}`, `system_files/usr/lib/systemd/user/case-os-update-user.{service,timer}`, `system_files/usr/libexec/case-os/{update,update-apps,update-conditions}` | daily system and user app updates (Flatpaks, Homebrew, mise tools), the parts that write their stamps, and the AC/metered/connectivity gate | ours |
| `system_files/usr/libexec/luks-*-tpm2-autounlock.sh` | optional TPM + PIN enrolment and removal | secureblue, unmodified, Apache-2.0 header kept |
| `system_files/usr/libexec/case-os/battery-limit`, `system_files/usr/lib/systemd/system/case-os-battery-limit.service`, `system_files/usr/lib/udev/rules.d/70-case-os-battery-limit.rules`, `system_files/usr/share/polkit-1/actions/org.case-os.battery-limit.policy` | the battery charge-limit knob (`charge_types`, charge-control thresholds or ideapad `conservation_mode`), restored at boot when on and toggled from the bar without a prompt in the active session | ours |
| `disk_config/iso.toml` | installer settings | shape from the template's KDE variant |
| `system_files/usr/share/case-os/yazi/plugins/` | vendored yazi plugins: chmod, git, mount, smart-enter, toggle-pane | yazi-rs/plugins at `8fcb469`, MIT, LICENSE files kept |

## Keys

Everything the window manager takes is on `Super`, except `Alt+Tab` and `Alt+Shift+Tab`; the rest of
`Alt` and all of `Ctrl` are left to applications.
The modifier is one variable, `mod`; a machine can change it in `/etc/mango/local.conf`. The window
switcher's `Alt` is a second one, `switcher_mod`: a machine that sets `mod` to `ALT` has to move it
too (`var=switcher_mod,SUPER`), because `mod` with `Tab` is the last-used tag, and MangoWC 0.19.8 runs
only the first of two binds on one chord and shows a config error at every start.
Animations stay on but short, so motion shows where a window went without making a key press wait; layer surfaces (bar, launcher, popups, notifications) stay instant.

| Key | Does |
| --- | --- |
| `Super+Return`, `Super+Shift+Return`, `Super+Shift+s` | Ghostty, foot, quick-terminal dropdown |
| `Super+e`, `Super+Shift+e` | file manager: `yazi` (floating Ghostty popup; `O` opens a file with an app you choose, see [Open with](#open-with)), `Thunar` (graphical fallback) |
| `Super+Space` | launcher (Vicinae; `fuzzel` while Vicinae's server is down) |
| `Super+q` | close the window |
| `Super+h/j/k/l` or arrows | focus; with `Shift`, swap with the neighbour |
| `Super+Tab`, `Super+Shift+Tab`, `Super+u` | last-used tag, last-focused window, focus urgent window |
| `Alt+Tab`, `Alt+Shift+Tab` | window switcher over every tag and monitor, most recent first; with `Shift`, backwards. Letting go of `Alt` (or `Shift`) goes to the marked window |
| `Super+a` | navigator: jump to an app by its number, pin a window (see [Navigator](#navigator)) |
| `` Super+` ``, `` Super+Shift+` ``, `Super+o` | workspace overview (drag windows between workspaces), window overview (all windows as a grid), jump to a window by its label |
| `Super+1..9` | show a tag; with `Shift`, send the window there |
| `Super+,` `Super+.` | focus the other monitor; with `Shift`, send the window there |
| `Super+f`, `Super+m`, `Super+Shift+Space` | fullscreen, maximise, float |
| `Super+n`, `Super+r`, `Super+-`, `Super+=` | next layout, resize mode (`h/j/k/l`, `Esc`), narrower or wider main area |
| `Super+b`, `Super+g`, `Super+Shift+r` | toggle status bar, toggle gaps, reload config |
| `Super+v`, `Print`, `Super+Print`, `Super+Ctrl+Print`, `Super+Shift+Print`, `Super+Shift+c` | clipboard history, region screenshot to clipboard, region/window/full-screen to swappy, colour picker |
| `Super+Escape` | lock |
| `Super+d` | leader popup (`wlr-which-key`) |
| `Super+/` | searchable list of every binding, including the keys inside Ghostty, Zed, herdr, yazi, Zen, mpv, Vicinae and Text Editor under `In app › …` (generated from `keys.toml` and the shipped app configs where they exist; Enter runs the choice, while Enter on an app row or on `Alt+Tab` only closes the picker) |

`Super+x` opens the notification centre. The bar's icons are clickable: Bluetooth, network and
volume open their tool, the bell toggles the notification centre (right click: do not disturb),
the clock and the next meeting open Calinator, and the power button, in the drawer behind `<` on
the right, opens the power menu.

`Super+d` opens `wlr-which-key` (`Escape` closes). Every menu lists the entries that open a submenu
first, then the rest in `keys.toml` order. Its root keys and submenus:

| Root key | Opens |
| --- | --- |
| `Space` | launcher (Vicinae) |
| `a` | apps: `t` Ghostty, `b` Zen, `e` Zed, `f` yazi, `F` Thunar, `o` 1Password, `s` LocalSend, `w` web apps (show or hide), `W` web apps (list), `r` Moonlight |
| `w` | windows: `w` window list (Vicinae), `o` overview of this tag (`toggleoverview,1`), `O` overview of every tag (`toggleoverview`), `j` jump to a window (`togglejump`) |
| `c` | clipboard history (Vicinae) |
| `t` | add a TickTick task (quick add) |
| `s` | screenshots: `r` region to clipboard, `a` region in swappy, `w` focused window, `f` full screen, `c` colour picker, `v` record screen (Kooha) |
| `n` | notifications: `n` notification centre, `s` summarize, `d` do not disturb, `c` clear all |
| `h` | hardware: `v` audio (wiremix), `b` Bluetooth (turned on if it is off, then bluetui), `B` Bluetooth on or off, `n` network (nmtui), `W` Wi-Fi picker, `d` display (`b`/`B` brightness on the focused monitor, held to repeat; `s` scale and position; `m` mirror on or off; `n` night light), `p` power profile (`s` power saver, `b` balanced, `p` performance), `l` battery charge limit |
| `m` | maintenance: `d` doctor, `u` updates (`n` update now, `s` status), `b` backup (`n` back up now, `s` status, `b` browse, `S` set up), `e` SELinux alerts, `r` reload MangoWC config |
| `p` | session: `l` lock screen, `s` suspend, `r` reboot, `o` power off, `e` log out |
| `?` | searchable list of every binding |

`?` inside the leader and `Super+/` both open the searchable list of every direct and leader binding
generated from `build_files/keys.toml`, plus the keys inside Ghostty, Zed, herdr, yazi, Zen, mpv,
Vicinae and Text Editor under `In app › …`, generated from the shipped configs where they exist
and curated in `keys.toml` otherwise (`keys-picker` reading `/usr/share/case-os/keys.tsv`). Type
to filter by group, chord or description; `Enter` runs the chosen binding, spawning its command or
sending its MangoWC dispatch, while Enter on an app row only closes the picker, and `Escape`
cancels. The `Alt+Tab` rows are information too: the switcher picks when a held key is let go, so
started from a list it would stay open. The overview rows use `toggleoverview,1` (this tag's
windows), `toggleoverview` (every tag's windows) and `togglejump` (jump by label); MangoWC 0.19.8's
`docs/bindings/keys.md` says "Passing `1` only shows the current tagset's windows in the overview instead of all tags".

### Navigator

`Alt+Tab` is MangoWC's own switcher: live thumbnails of the windows on every tag and monitor. It
leaves out hidden (minimized) windows, such as background web apps; the navigator can show those.

`Super+a` runs `/usr/libexec/case-os/navigator`, which opens a `wlr-which-key` panel made at that
moment (`Escape` closes). It lists the slots, up to nine, each with a name and where its window is
(`tag 3`, `hidden` or `not running`), then the rest:

| Key | Does |
| --- | --- |
| `1`..`9` | jump to that slot |
| `a` | pin the focused window: its app becomes the next slot, or, if the app already has a slot with no window of its own yet, that slot becomes this window |
| `e` | edit the slots in `$EDITOR` |
| `w` | every window (Vicinae's Switch Windows) |
| `/` | the searchable list of keys, the same as `Super+/` |
| `Space` | launcher |

A jump goes to the slot's window on whatever tag or monitor it is, shows it if it is hidden, and
starts the app if it has no window. Jumping to the window you are already on goes back: to the window
you came from, or, if the navigator had just shown a hidden window, by hiding it again.

The image's slots are Terminal (Ghostty), Browser (Zen), Editor (Zed) and TickTick (its web app, if
you have made one), from `/usr/share/case-os/navigator.conf`. Your own list is
`~/.config/case-os/navigator.conf`, made from the image's the first time you pin or edit. From then on
only yours is read, so a later image's changes to the default no longer reach you; deleting it brings
the default back. It has one slot per line, and the place in the list is the number:

```
Terminal (Ghostty) | com.mitchellh.ghostty | ghostty
TickTick | webapp:TickTick
```

That is a name, the window's app id and the command that starts it; a web app is `webapp:` and the
name `case-os webapp list` shows, with no command. The comments in the file say the rest. To remove a
slot or change its number, delete or move its line.

The list survives a reboot. Which window belonged to a slot does not: window ids live in
`$XDG_RUNTIME_DIR/case-os-navigator` and end with the session, and the first jump after that finds
the app's window again. Each jump adds a line to `~/.local/state/case-os/navigator.log` with the
time, the slot's number and the outcome (`visible`, `other-tag`, `shown`, `launched`, `back` or
`failed`), never a window title or an app name. The file is kept short, stays on this machine and can
be deleted.

Nothing runs until you press the key, so not using it is enough to turn it off. To free `Super+a` for
something else, delete its `bind=$mod,a,` line from `/etc/mango/config.conf`; as with any edited file
in `/etc`, image updates then stop changing that file.

## Launcher

Vicinae 0.31.2, from the `scottames/vicinae` COPR (switched off after the install, like Ghostty's),
is the launcher on `Super+Space` and the leader's `Space`. Its server is the RPM's user unit,
`vicinae.service`, enabled for every user and started with `graphical-session.target`.
`/usr/libexec/case-os/launcher` sends it `vicinae toggle` and opens `fuzzel` instead when no
server answers. The window is a layer-shell surface (`layer-shell-qt`), so it floats over the
tiles by itself.

`Super+v` and the leader's `c` open Vicinae's clipboard history and the leader's `w w` its Switch
Windows, through `launcher clipboard|windows` (deeplinks `vicinae://launch/clipboard/history` and
`vicinae://launch/wm/switch-windows`); with the server down they only send a notification, since
there is no second history. The other pickers (`Super+/`, the leader's `h W` and `h d s`,
yazi's `O`) go through `/usr/libexec/case-os/menu`, a dmenu wrapper that runs `vicinae dmenu` when
`vicinae ping` answers and `fuzzel --dmenu` otherwise, with the same interface either way (`--index` numbers from
0 in both, empty lines dropped; `--password` redacts). fuzzel stays installed for that fallback and
for the launcher's.

What works on MangoWC, read from the sources of Vicinae 0.31.2 and MangoWC 0.19.8 and seen in the test VM on 2026-12-19 (window switching, clipboard history with text and images, paste into the focused window, and every picker through `menu`, with fuzzel taking over while the server is stopped):

- **Window switching:** Vicinae has a MangoWC backend of its own, which talks to MangoWC's IPC
  socket (`get all-clients`, `watch focusing-client`, `dispatch focusid`) and finds it through
  `MANGO_INSTANCE_SIGNATURE`. MangoWC imports that variable into the user manager before it
  starts `mango-session.target`, so the unit has it.
- **Clipboard history:** through `ext-data-control-v1`, which MangoWC has. Copies marked with
  `x-kde-passwordManagerHint` are not kept (Vicinae's default). It is the only clipboard history.
- **Paste into the focused window** (clipboard, emoji, calculator results): through
  `zwp_virtual_keyboard_v1`, which MangoWC has.
- **Calculator** (libqalculate), **emoji**, **file search** and **script commands** do not depend
  on the compositor.
- **Raycast-style extensions:** run with Fedora's `nodejs`, installed for them; the COPR build
  never downloads a node of its own.
- **Snippet keyword expansion does not work:** it reads `/dev/input/event*`, which only root and
  the `input` group can, and nobody is in that group here.
- **Vicinae's own global shortcuts do not work:** it binds them only through the `xx-hotkey` and
  `vicinae-hotkey` protocols, which MangoWC does not have. `Super+Space` is MangoWC's bind.

Vicinae has no system-wide config, only `~/.config/vicinae/settings.json` and what it imports.
The unit's drop-in gives a user without that file one that imports
`/usr/share/case-os/vicinae/case-os.jsonc`, the image's defaults: the Dark Modern HC theme
(`/usr/share/vicinae/themes/dark-modern-hc.toml`, generated by `gen-theme.py`), IBM Plex Sans, no
telemetry report, no tray icon, and `pop_to_root_on_close`, so the launcher always reopens on its
root search rather than the last view used (Vicinae's default keeps e.g. Switch Windows open next
time). A later image can change those, and whatever the settings window
writes wins over them. `VICINAE_OVERRIDES` was declined because it would win over the settings
window too. Apps Vicinae starts are children of `vicinae.service` and get its environment rather
than MangoWC's, so the drop-in repeats MangoWC's `QT_QPA_PLATFORMTHEME=gtk3`. The drop-in also sets
`RestartSec=2` because the RPM's `RestartSec=60` left a minute after a failed start in which
`$mod+Space` got fuzzel instead.

### Screen sharing

`xdg-desktop-portal-wlr` 0.9.0 runs with `chooser_type=dmenu` and
`chooser_cmd=/usr/libexec/case-os/share-picker`. xdpw offers only the source types the app asked
for, one `Monitor: <output> <description>` or `Window: <title> (<identifier>)` line per
candidate; the picker turns those into Screen rows (output name, current resolution and scale
from `wlr-randr --json`, and the focused output from `mango-ipc`) and Window rows (the title,
prefixed by the application name found in `lswt -j` by the ext-foreign-toplevel identifier, using
the desktop entry's `Name=` when one exists), shows them through `/usr/libexec/case-os/menu`
(Vicinae's list, `fuzzel` while its server is down), and prints the original xdpw line back.
`dmenu` rather than `simple` keeps that per-request type mask: a monitors-only request never gets
a Window answer. Window capture needs MangoWC's `ext-image-copy-capture-v1` and
`ext-foreign-toplevel-image-capture-source-v1`, which 0.19.8 has. `lswt` v2.0.0 is built from a
pinned tarball in a Containerfile stage with its JSON identifier quoting patched (2.0.0 prints the
identifier unquoted, which is not JSON). xdpw runs the chooser during `SelectSources`, so Esc ends
the request there with response 1. Seen in the test VM on 2026-12-20: a screen and a single Ghostty
window both streamed through PipeWire, a monitors-only request listed only the screen, Esc left xdpw
running, and fuzzel took over with the same rows while Vicinae's server was stopped.

A video call in Zen, checked in the test VM on 2026-12-20 with a local WebRTC page (no accounts):
one click asked for the microphone and the screen at once, Zen showed its own permission prompts
(for the screen: "Allow 127.0.0.1:8765 to see your screen?" with "Use operating system settings"),
the share picker listed the screen and the open windows, and a loopback `RTCPeerConnection`
carried the shared screen (1280x800) or a single window (1498x980) and the microphone (a virtual
PipeWire source in the VM). The VM has no camera, so the camera is untested. The same page as a
Zen web app was not tested. A first attempt failed with `getDisplayMedia: NotFoundError` only
because that Zen had been started from a serial console with `XDG_SESSION_TYPE=tty`; MangoWC
imports `XDG_SESSION_TYPE=wayland` into the session, so apps started there are not affected.

### Screen recording

Kooha (`io.github.seadve.Kooha`, from Flathub) records the screen through the ScreenCast portal,
so the share picker chooses the screen. `$mod+d s v` opens it, and its small control
panel floats (`window_rule` in `/etc/mango/config.conf`). Kooha 2.3.2 asks the ScreenCast portal
for monitors only (`SelectSources` types=1), so the share picker shows only Screen rows and Kooha
cannot record a single window; it records a whole screen or an area of one. Recordings land in
`~/Videos/Kooha/Kooha-<date>-<time>.webm` (VP8 + Opus by default; `saving-location` empty means
the XDG videos directory).

Seen in the test VM on 2026-12-20 (Kooha 2.3.2): `$mod+d s v` opened it floating; a full-screen
recording with the microphone and desktop audio on (virtual PipeWire sources standing in for a
sound card) gave a 1280x800 VP8/Opus WebM in `~/Videos/Kooha/` in which both test tones were
present, and it played back. The share picker showed the one Screen row. **Known issue:** in
area mode the selector opened as a small floating window stuck at "Loading..." after the screen
was chosen, so no area could be drawn; not diagnosed (the VM renders in software, so it may not
happen on real hardware). Not verified on the laptop.

## Links and web apps

`/usr/share/applications/case-os-links.desktop` makes `/usr/libexec/case-os/open-url` the handler
for web links and pages in `/etc/xdg/mimeapps.list` (`about:` and `unknown:` stay on Zen; the
user's own `~/.config/mimeapps.list` wins). An http(s) link opens `/usr/libexec/case-os/menu`,
headed by host and path only, never the query. `Esc` does nothing; when no list can be shown the
link opens in Zen with a notification. `CASE_OS_OPEN_URL_GUARD=1` skips the chooser on re-entry.
Local files go straight to Zen.

When Firefox's "Open external links in a container" extension
(`{f069aec0-43c5-4bbf-b6b4-df95c4326b98}`) is installed and active in the profile's
`extensions.json` and `containers.json` has public containers, the rows are the default row, one
row per public container in `containers.json` order labelled with the container's name (also for
routed links), and `Copy link`; there are no Space rows. A container row runs `flatpak run
app.zen_browser.zen ext+container:id=firefox-container-<userContextId>&url=<urlencoded url>`,
with that ext+container URL as one argv element (`ext+container:` is never accepted as an input
scheme). Without the extension or with no containers, the rows are the default row, one per Space,
and `Copy link`.

The default row runs `flatpak run app.zen_browser.zen <url>`, so Zen applies its Space Routing.
Seen in the test VM on 2026-12-20 with Zen 1.27.1b: a matching route opens a full-window tab
there with that Space's container; otherwise `little-window` opens Little Zen with the container
of the Space in front (0 if none). It is labelled `<Space> (routed by Zen)`, `Little Zen`, or
`Zen (Space in front)`.

Without the extension, a Space row's `flatpak run app.zen_browser.zen -space <uuid> <url>` switches
the main window to that Space and opens the link in Little Zen with its container; `Ctrl+O`
("Open in <Space>") then moves it in, keeping the container. Rows are `Little Zen · <Space>` under
`little-window` or `Zen · <Space>` otherwise, plus ` · <container>` if the Space's container is in
`containers.json`. They are hidden for a routed link because a Space route matches before `-space`
(`-space X <url>` routed to Y still lands in Y).

There are no "open in web app" rows: `-taskbar-tab <id>` opens the web app's start URL
(`TaskbarTabs.openWindow` uses `aTaskbarTab.startUrl`).

### Little Zen

Zen's "Links from other apps open in Little Zen" setting (Settings › Links) is on by default, so a
link from another app opens in Little Zen, a small window with only a URL bar; `Ctrl+O` moves the
page into a full window. A `window_rule` in `/etc/mango/config.conf` floats it, centred at 60% × 70%
(app id `app.zen_browser.zen`, title ending `Little Zen`). `Alt+L` inside Zen opens an empty one.

### Web apps

Zen's "Add tab to taskbar" web apps use `browser.taskbarTabs.enabled`
(`/usr/libexec/case-os/zen-prefs`). The URL bar's "Add tab to taskbar" button makes the
DynamicLauncher portal write the desktop entry, a `~/.local/share/applications` symlink and an
icon; the site then launches as its own window. Do not create them by hand: Zen re-creates an
unknown id under a new uuid, leaving the hand-written one an orphan.

Zen 1.27.1b's `Exec=` is broken (`--command=/app/zen/zen app.zen_browser.zen`, `-profile` path)
and fails while Zen runs. `case-os webapp fix` rewrites it to `flatpak run app.zen_browser.zen
-taskbar-tab <id> -new-window <url> -container <n>`. `case-os-webapp-fix.path` fixes new entries
(seen in the test VM on 2026-12-20: about 50 ms after the portal wrote one); `42-webapp-fix` runs
at login. Use `case-os webapp list` (also `$mod+d a W`) and `case-os webapp remove <name-or-id>`;
remove matches the launcher's name or the id. When only web app windows are open, remove closes
them, lets Zen exit, deletes the app (and its autostart entry) and reopens the other web apps that
were open, hidden ones hidden and visible ones visibly; it refuses while a normal Zen window is
open.

For a site without a web manifest the DynamicLauncher portal's dialog opens with an empty name
field. Type a name: accepted blank, the portal writes no launcher. A JSON entry without a
desktop file lists as `no launcher` under its id, and `case-os webapp remove <id>` clears it. The
launcher's display name is the JSON name when non-empty, else the desktop entry's `Name=`, else the
id.

`~/.local/share/applications` must exist before Vicinae starts (it only watches directories present
then); both `05-applications-dir` and a `mkdir -p` in the Vicinae drop-in ensure it
(case-os-user-setup is `Type=exec` and not ordered before Vicinae).

Chrome profiles were dropped (no Chrome in the image), and no Chromium either: Zen's web apps give
a site its own window without a second engine.

#### Background web apps

`case-os webapp autostart <name-or-id>` writes `~/.config/autostart/case-os-webapp-<id>.desktop`
for a taskbar tab with a launcher (orphans and `no launcher` entries are refused);
`case-os webapp autostart --off <name-or-id>` removes it, and also clears a stale entry whose web
app no longer exists. `case-os webapp remove` deletes the app's autostart entry too. The session's
XDG autostart runs that entry at login, like 1Password's.
`case-os webapp list` (`$mod+d a W`) has a fifth column, `autostart`, and lists an entry whose web
app no longer exists as `missing`. `$mod+d a w` (or `case-os webapp toggle` with no name) opens a
picker of web apps that have a launcher, autostarted ones first, each row `<name> — hidden`,
`shown` or `not running`. `case-os webapp toggle <name-or-id>` acts without the picker: a web app
that is not running starts visibly, visible clients are minimized, and a hidden one is focused.
`case-os webapp start [--hidden] <name-or-id>` starts a web app or focuses an existing window;
with `--hidden` an existing client is left alone, otherwise it launches the app and hides it as
soon as its window appears. Hidden starts take an exclusive lock on
`$XDG_RUNTIME_DIR/case-os-webapp-start.lock` until the window is minimized, so simultaneous
autostart entries do not launch Zen cold twice; each waits up to 120 s for its turn, then logs one
line and carries on without the lock. `start --hidden` keeps the
window hidden for 20 s after it first appears (re-hiding it if Zen maps or activates it again,
which happened at login in the test VM), so showing it in those first seconds from the picker can
be undone once.

Hiding is MangoWC's own minimize through `/usr/libexec/case-os/mango-ipc`: `mango-ipc dispatch
minimized,client,<id>` puts the client in the scratchpad pool (hidden), and `mango-ipc dispatch
focusid,client,<id>` shows it on the current tag and focuses it. `toggle_named_scratchpad`
without a command argument is not used: MangoWC 0.19.8 dereferences NULL when no client matches
and no command is given, which crashes the compositor. The window maps for a moment at login
before it is hidden, so a hidden web app can flash on screen once. The autostart entry lives in
`~/.config/autostart` and is run by the session's XDG autostart, like 1Password.

Memory, measured in the test VM as PSS summed over every process of Zen's sandbox, each after 90 s
idle: Zen with its main window and one new tab used 492 MiB; adding the hidden Notify Test web app
(a local test page sending a notification every 20 s) made it 566 MiB, 75 MiB more, of which the
web app's own content process (`http://localhost` in `about:processes`) was 30 MiB, three
preallocated content processes about 43 MiB and the parent the rest. With the main window closed
and only the hidden web app left, Zen used 491 MiB, the same as a plain Zen. A real site such as
Slack adds its own page weight on top of the 30 MiB.

Seen in the test VM on 2026-12-20 (Zen 1.27.1b): the autostart entry was run by the session at
login (`app-case\x2dos\x2dwebapp\x2d<id>@autostart.service`); notifications from the web app reached
swaync and the notification capture store while it was hidden and while Zen's main window was
closed. Clicking one did not bring the hidden window forward: Zen asks to activate it, and MangoWC
honours that only for a token from a focused surface, so the window was only flagged urgent. With
`window_rule=activation_bypass:1` for web app ids (now in `/etc/mango/config.conf`) the click
showed it. The first build read MangoWC's `get all-clients` reply as a bare list (it is
`{"clients": [...]}`) and dispatched `focus_by_id` (the IPC name is `focusid`), so hiding fell back
to a visible launch; both are fixed, and the fixed reply parsing and `focusid` were run in the test
VM on 2026-12-20 (picker, `toggle`, notification click all worked; the login race described above
was found then).

### PDFs

Zen's pdf.js is the PDF reader: `/etc/xdg/mimeapps.list` maps `application/pdf` to Zen's desktop
entry, and nothing else in the image claims PDFs. Files reach the Flatpak sandbox through the
document portal, so any folder works (checked: `~/Documents`, `~/Projects`). A PDF opened from
another app lands in Little Zen. To save annotations use pdf.js's Save button (Ctrl+S did nothing
while an annotation tool had focus), which opens the Save As dialog on the same file name and
overwrites the original after confirming. Local files never go through the link chooser: `open-url`
hands a `file:` URL straight to Zen.

### Text editor

GNOME Text Editor (`org.gnome.TextEditor`, from Flathub) is the default for plain text:
`text/plain`, `application/x-zerosize` (empty files), `text/x-log`, `text/x-readme`,
`text/x-authors`, `text/x-changelog`, `text/x-copying`, `text/x-install`, `text/csv` and
`text/tab-separated-values`, in `/etc/xdg/mimeapps.list`. Zed stays the default for code and source
types, listed explicitly there because the shared MIME database makes most source types subclasses
of `text/plain`, so without their own entries they would fall through to `text/plain`'s default.
`yazi` opens plain text with Text Editor through its `open` opener (`xdg-open`) and source files in
`$EDITOR`, `Shift+Enter` shows yazi's own short list and `O` every app ([Open with](#open-with));
Thunar follows `mimeapps.list` through GIO. A user's own `~/.config/mimeapps.list` wins.
Outside GNOME and KDE, `xdg-open` detects types through `mimetype` (perl-File-MimeInfo), which
uses the shared MIME database's file-name globs, so a `.py` holding `print(1)` is `text/x-python`
and opens in Zed even when its contents look like plain text; without it `file` called such files
`text/plain`.

Seen in the test VM on 2026-12-20: Text Editor is the `text/plain` default, opens and saves in
place in `~/Documents`, saves a new file to `~/Projects` through the portal dialog, follows the
dark style (`color-scheme` 1), is listed in Vicinae, and yazi opens `.txt` files with it.

### Open with

`O` in yazi, or `case-os open-with FILE...`, asks which app should open the files: the selected ones,
or the one under the cursor when none is selected. It works for any type and any installed app,
because `/usr/libexec/case-os/open-with` has no list of its own. It reads the installed `.desktop`
files and `mimeapps.list` through GLib, as Thunar does. `xdg-open`, `Enter` in yazi and the link
chooser work as before.

The default app comes first, then the apps registered for the type, then those for its parent types
(a Python file is also plain text). Apps hidden from the launcher, such as `imv`, are included. Below
them are two more rows:

- **Other application...** lists every app that takes a file. The one you choose is also added to the
  type's `[Added Associations]`, so next time it is in the first list. The default stays the same: for
  a type with no default of its own, the present one is written in front of the new app, because the
  first association would otherwise become the default.
- **Set the default for ...** shows the list again and changes the default for that type, without
  opening anything. A notification names the type and the app.

Both change only that type's line in your own `~/.config/mimeapps.list`, also when it is a symlink. Any
other choice writes nothing, and `Escape` leaves without doing anything.

For several files the list has the apps that all their types share, and an app that accepts several
files is started once. When the types share no app, "Other application..." opens directly. A folder
works like a file (`inode/directory`), and a URL goes to `xdg-open` unchanged.

GLib starts the app, so Flatpak apps get the file through the portal as usual. A terminal app opens in
Ghostty. The app does not depend on the terminal or yazi it was started from. If it cannot start, or
ends with an error within five seconds, a notification says so.

`case-os open-with --list FILE...` prints the choices without opening anything: desktop id, name and
`default`, separated by tabs. `build.sh` fails if GLib cannot load an app's desktop entry, because such
an app would be missing from every list.

## Reminders (TickTick)

`/usr/libexec/case-os/ticktick` adds tasks to TickTick from `$mod+d t` or Vicinae's "Add to TickTick"
entry. The reminder notification itself comes from the TickTick web app kept running in the
background and from the phone; this tool only creates the task with its due time and an at-time
reminder.

One-time setup:

1. Register an app at <https://developer.ticktick.com/manage> with redirect URI
   `http://127.0.0.1:38491/callback`.
2. Put the client id and secret in 1Password and their `op://` references as
   `TICKTICK_CLIENT_ID` and `TICKTICK_CLIENT_SECRET` in your private dotfiles'
   `~/.config/secrets/op.env` (or put `client_id` and `client_secret` in
   `~/.config/case-os/ticktick.conf` at mode 0600).
3. Run `with-secrets case-os ticktick login` (or
   `op run --env-file ~/.config/secrets/op.env -- case-os ticktick login`).
4. Install TickTick as a Zen web app and run `case-os webapp autostart TickTick` so its reminders
   pop up on the desktop (see Background web apps).

As an alternative to OAuth, TickTick's personal API token from the docs' "Quick option" works with
`case-os ticktick login --token` (it reads the token from `TICKTICK_TOKEN` or asks on stdin without
echo). The token is verified with `GET /open/v1/project` before anything is stored.

Type the task in the menu. What it understands:

| Input | Result |
| --- | --- |
| `call bank today` | all day today, no reminder |
| `call bank tomorrow` | all day tomorrow |
| `call bank tonight` | today at 20:00 |
| `call bank tonight 9:30` | today at 21:30 |
| `call bank fri 17:30` | the coming Friday at 17:30 |
| `call bank 24 dec` | 24 December, all day |
| `call bank 24 dec 2027 17:30` | 24 December 2027 at 17:30 |
| `call bank 2026-12-24 5pm` | 24 December 2026 at 17:00 |
| `call bank next week` | next Monday, all day |
| `call bank in 2 hours` or `call bank 20m` | now plus that duration, timed |
| `call bank 5pm` | today at 17:00, or tomorrow if 17:00 has passed |

The rules are: a task with a time gets one reminder at that time (`TRIGGER:PT0S`); no
time means an all-day task with no reminder; a time already past today means tomorrow, and the
confirmation row shows the date it chose; a weekday is the next one strictly after today; a date
without a year that has passed this year means next year; `tonight` alone is 20:00;
`next <weekday>` and numeric `12/24`-style dates are ambiguous, add nothing and offer only
"without date", as do invalid times and dates. The menu shows the confirmation row `Add "<title>" · <when> · reminder at time` (or the
all-day/no-date/error row) and a second "without date" row when a date was parsed; `Esc` cancels
without adding or notifying anything. On the command line,
`case-os ticktick add [--yes] [--dry-run] [--no-date] TEXT...` does the same parse; without `--yes`
on a non-terminal stdin it exits 2 asking for `--yes`.

Weekday words are matched anywhere, so "sun cream" reads as Sunday; the confirmation row shows that
before anything is added, and the "without date" row keeps the text as typed.

The token is stored only in the Secret Service through `secret-tool`, under
`service case-os-ticktick account default`. No token, OAuth code or client secret is written to a
file or passed on a command line. Metadata (kind, sign-in time, optional expiry, scope) and the
queue live under `${XDG_STATE_HOME:-~/.local/state}/case-os/` as `ticktick.json` and
`ticktick-queue.jsonl`. The optional config file
`${XDG_CONFIG_HOME:-~/.config}/case-os/ticktick.conf` is read only when it is a regular file owned
by you at mode 0600; it accepts `client_id`, `client_secret`, `project` and `redirect_uri`
(`127.0.0.1` or `localhost` with a port and path only), and environment variables win over it.

When the API returns 401 the task is kept in the queue with reason `auth` and a notification says
to run `case-os ticktick login`; when signed out it is queued as `signed-out`. A network error, 429
or 5xx queues it as `offline` or `server` and notifies that it retries every 5 minutes and on the
next add. The queue is replayed after the next add, by `case-os-ticktick-retry.timer` every 5
minutes (when the queue file exists), and after login. Before resending an entry the replay
searches TickTick for the same title and due instant, so an attempt that reached the server before
the connection dropped does not create a duplicate; if the entry may have been sent and the search
itself fails, it stays queued. Other 4xx refusals are not queued and notify critically with the
original text. `case-os ticktick retry [--quiet]` replays the queue by hand, and `case-os ticktick
status [--doctor]` shows sign-in state, redirect URI, credential source, project and queue age
without unlocking the keyring.

The endpoints used are the TickTick Open API's OAuth authorize and token endpoints
(`GET https://ticktick.com/oauth/authorize`, `POST https://ticktick.com/oauth/token`) and
`POST https://api.ticktick.com/open/v1/task`, `POST https://api.ticktick.com/open/v1/task/search`
and `GET https://api.ticktick.com/open/v1/project` (see <https://developer.ticktick.com/docs#/openapi>).
`projectId` is `inbox` by default: the docs name `inbox` as the inbox's id for the task-list
endpoints, and that the create endpoint takes it too is not yet confirmed against the real API;
`project = <id>` in `ticktick.conf` changes it. For tests only, `CASE_OS_TICKTICK_API_BASE`
replaces both API bases and must be a loopback `http://127.0.0.1[:port]` or
`http://localhost[:port]` URL, `CASE_OS_MENU` replaces the `/usr/libexec/case-os/menu` path, and
`build_files/ticktick-mock.py` is the local mock the tests run against.

Tested on 2026-12-20 against the local mock only; the first real sign-in is the owner's step.

## Media player

Fedora's `mpv` 0.41.0 plays video and audio. `yazi`'s default `play` opener is `xdg-open`, which
reads `/etc/xdg/mimeapps.list`; that file makes `mpv.desktop` the default for every `video/*` and
`audio/*` MIME type in Fedora mpv 0.41.0's `MimeType=` list, and `imv-dir.desktop` the default for
every `image/*` MIME type in Fedora imv's `MimeType=` list (imv-dir opens the file with its folder,
so the arrow keys browse its neighbours). Images need the explicit block: Zen's Flatpak export
also claims image types, and `xdg-mime query default image/png` answered Zen in the live VM.

It is the RPM, not Flathub's `io.mpv.Mpv`: the Flatpak keeps its config in
`~/.var/app/io.mpv.Mpv/config/mpv`, so a system `/etc/mpv` (uosc, `mpv.conf`, `input.conf`) is
invisible to it and every account would need a seeding step. In the test VM inside `io.mpv.Mpv`
0.42.0, with `XDG_CONFIG_HOME` at `~/.var/app/io.mpv.Mpv/config`, `mp.find_config_file` found only
`/app/etc/mpv/mpv.conf` and nothing for `input.conf`, `scripts/uosc/main.lua`,
`script-opts/uosc.conf` or the fonts — that is the deciding fact, since both play every sample. The
RPM reads `/etc/mpv` for every account with no per-user action, and links RPM Fusion's
`ffmpeg-libs` (the full codecs already in the image for Sunshine and yazi previews) rather than
Fedora's `ffmpeg-free`. The codec table is equal to the Flatpak's only because the image already
carries RPM Fusion's FFmpeg; the probe compared decoders and files in a container of this image
with the RPM installed after the swap.

uosc 5.13.0 (LGPL-2.1, licence at `/usr/share/case-os/mpv/uosc/LICENSE.LGPL`) is the interface,
from the Containerfile's `uosc-fetch` stage at `/usr/share/case-os/mpv/uosc/`. Only Linux's static
`ziggy` helper is kept (the Darwin and Windows binaries are deleted). Its default menu's "Update
uosc" entry is patched out at build time: uosc's updater runs `curl | bash` from upstream into
`~/.config/mpv`, which would put a second uosc beside the image's and fight the image's updates.
mpv loads scripts from every config directory, so a user who installs uosc into
`~/.config/mpv` themselves gets two copies loaded.

| File | Fedora's stock `ffmpeg-free` (decoder listings, not playback) | case-os (RPM Fusion `ffmpeg-libs`) | Flathub `io.mpv.Mpv` 0.42.0 |
| --- | --- | --- | --- |
| H.264/AAC `.mp4` | decoders: h264 only via OpenH264 (Cisco's separately downloaded decoder), aac via libfdk_aac | decodes (h264, aac) | plays (h264, aac; software) |
| HEVC/AAC `.mkv` | no HEVC decoder | decodes (hevc, aac) | plays (hevc, aac; software) |
| AV1/Opus `.mkv` | decoders: av1 via libdav1d/libaom, opus via libopus | decodes (libdav1d, opus) | plays (libdav1d, opus; software) |
| VP9/Opus `.webm` | decoders: vp9 via libvpx-vp9, opus via libopus | decodes (vp9, opus) | plays (vp9, opus; software) |
| AAC `.m4a` | decoder: aac via libfdk_aac | decodes (aac) | plays (aac; software) |
| Opus | decoder: opus via libopus | decodes (opus) | plays (opus; software) |

Seen in the test VM on 2026-12-20, with the previous build run as `mpv --gpu-sw` (the
`gpu-sw=yes` line came out of that run; the build that carries it has not been run in the VM):
every sample played, both with this image's mpv and with
Flathub's `io.mpv.Mpv` 0.42.0 (`stable`, on org.freedesktop.Platform 26.08 with `codecs-extra`),
all software decoding. The VM has no VA-API (virtio-gpu's VA driver fails to initialise) and
Vulkan hwdec failed, so `hwdec=auto-safe` fell back to software decoding as designed; hardware
decoding on a real Intel GPU (RPM Fusion's `intel-media-driver`) is not verified yet. The window's
app_id is `mpv` and no MangoWC window rule is needed: it tiles, `f` (mpv) and `$mod+f` (MangoWC)
both go fullscreen and back with uosc laid out across the screen; uosc's timeline showed chapter
marks and its icons rendered from `/etc/mpv/fonts`; right click opened its menu with no "Update
uosc" entry; TAB keeps the UI shown; `xdg-open` on an `.mkv` and Enter in yazi both started mpv,
which then hit the abort below.
The `gpu-context`/`gpu-sw` lines exist because without them the VM's software renderer fell
through to X11 and mpv aborted there. uosc's top bar (title and window buttons) appeared in
fullscreen; in the tiled window it did not appear on hovering the top edge (not investigated).

The files and which user file overrides which:

- `/etc/mpv/mpv.conf` holds the image defaults: `osc=no`, `osd-bar=no` and `border=no` (uosc
  replaces mpv's OSC and draws its own timeline, volume and window controls), `hwdec=auto-safe`,
  `vo=gpu-next`, `gpu-context=waylandvk,wayland` and `gpu-sw=yes` (Wayland contexts only, and a
  software renderer permitted, so a VM renders on llvmpipe instead of falling through to X11 and
  aborting), and `keep-open=yes`. `save-position-on-quit` stays at mpv's default (off). A user's
  `~/.config/mpv/mpv.conf` is read after this file and wins per option.
- `/etc/mpv/input.conf` binds uosc's commands: `MBTN_RIGHT`, `MENU` and `Alt+m` open uosc's menu,
  `TAB` shows or hides the UI, and `Alt+t`, `Alt+a`, `Alt+p`, `Alt+c`, `Alt+o` and `Alt+i` open
  subtitles, audio, playlist, chapters, open-file and keybindings (`Alt+s` is mpv's own
  screenshot-each-frame, so subtitles is `Alt+t`). No `#!` comments are in the file, so uosc
  builds its default menu. A user's `~/.config/mpv/input.conf` replaces this file: mpv reads only
  the highest-priority `input.conf`.
- `/etc/mpv/script-opts/uosc.conf` carries only the colour overrides; every other option keeps
  uosc's default. `foreground=9bdcf8` and `background_text=d3e6f5` are the wallpaper wordmark's
  lower and upper halves, `match=45abe8` and `heatmap=45abe8` its hyphen, `background=101c27`,
  `foreground_text=101c27` and `window_border=101c27` the wallpaper's navy, `curtain=0c141c` the
  boot splash background, and `success=37a74a`/`error=ff5553` the palette's green and red. A
  user's `~/.config/mpv/script-opts/uosc.conf` replaces this file.
- `/usr/share/case-os/mpv/uosc/` is linked into `/etc/mpv/scripts/uosc` and `/etc/mpv/fonts`, the
  system config directory mpv reads for every account.
- The keys inside mpv and uosc are in `keys.tsv` under `In app › mpv` (curated built-in bindings
  in `keys.toml`, the shipped `input.conf` bindings matched against them), searchable from
  `Super+/`. `case-os doctor`'s Media section reports `mpv <version> with uosc <version>`.

## LocalSend

LocalSend (`org.localsend.localsend_app`, from Flathub) sends files and messages to other
LocalSend devices on the local network. It uses port 53317 for discovery (multicast UDP) and
transfer (HTTPS over TCP). The image ships the firewalld service `localsend`
(`/usr/lib/firewalld/services/localsend.xml`) and the policy `case-os-localsend`
(`/usr/lib/firewalld/policies/case-os-localsend.xml`), which allows the `localsend` service
(53317/tcp+udp) from the `public`, `home` and `work` zones to `HOST`. Nothing answers on the port
unless LocalSend is running. It is one port, not a range, because LocalSend uses 53317 for both
protocols.

The policy lives in `/usr/lib` rather than editing the `public` zone because zones live in
`/etc/firewalld/zones/public.xml` on an installed machine, and bootc's `/etc` merge keeps the
installer's copy, so a zone edit in the image never reached upgraded machines. `/usr/lib` updates
with the image, and no `/etc` file overrides the policy unless an admin writes one of the same
name. To close it again:

    sudo firewall-cmd --permanent --policy=case-os-localsend --remove-service=localsend && sudo firewall-cmd --reload

That writes `/etc/firewalld/policies/case-os-localsend.xml`, which then wins over the image's copy.
`$mod+d a s` opens LocalSend. `case-os doctor` reports whether firewalld's `case-os-localsend`
policy allows the service (as root it queries firewalld and warns if firewalld is not running; as
a user it checks that the policy file exists and points to `sudo case-os doctor`).

Seen in the test VM on 2026-12-20 (LocalSend 1.19.1): `$mod+d a s` opened it on its Receive
screen with its device name, listening on 53317 over TCP and UDP. Its API answered only with a
client certificate (LocalSend 2.x uses mutual TLS), returning the same alias as the window. A
first build edited the public zone and the upgraded VM never got the port, because its own
`/etc/firewalld/zones/public.xml` won the `/etc` merge; that is why the policy exists, and the
policy itself has not been run in the VM yet. Discovery by a second device was not tested: QEMU's
user-mode network carries no multicast.

## Bar

Waybar's default config is `/etc/xdg/waybar/config.jsonc` with `style.css` and the generated
`colors.css`; a user's `~/.config/waybar/` replaces it.

- **Left:** the case-os logo button (the SVG mark; clicking it runs `/usr/libexec/case-os/launcher`, so the launcher is one click from the bar), tags, layout, key mode, window title.
- **Centre:** the clock and the next meeting.
- **Right:** agent usage, backup, notifications, then one pill with network, Bluetooth, audio, the
  charge-limit indicator (when the machine has a knob) and battery. Tray, idle inhibitor, power
  profile, backlight and the power button sit in a drawer that slides out of the `<` at the pill's
  left edge on hover.

Every module that can be empty hides itself: the calendar before Calinator has a calendar file or
when nothing is coming up, agent usage when no source answers, the notification count at zero.

### Calendar

Calinator (MIT, Rust) is a terminal calendar that syncs with Google, Outlook, iCloud and CalDAV.
The bar runs `calinator --bar` every minute, which prints the next event with a countdown (classes
`now`, `soon`, `later`, `none`; the tooltip is today). The module's `exec-if` waits for
`~/.local/share/calinator/calinator.db`, because `--bar` creates an empty one; open Calinator once
from the clock to start.

- **Updates come with the image.** The binary is `/usr/bin/calinator`, read-only. Calinator's
  updater is off by default and asks at the first start; when asked to update it finds `/usr/bin`
  not writable and offers its `curl … | sh` installer, which would put a second copy in
  `~/.local/bin` that shadows the image's. `/etc/skel/.config/calinator/config.toml` sets
  `update_check = false` and `update_asked = true`, so the question never comes. There is no
  environment variable for it, and the setting lives only in that file (or the app's own store),
  so `case-os-user-setup` adds those two lines when they are missing, for accounts created before
  this image too.
- **Reminders with the app closed** come from `calinator.service` (`calinator daemon`), which
  `calinator.path` starts once the calendar file exists. It is the unit `calinator daemon --install`
  would write, under the same name, so the app's doctor and its post-update restart find it; it is
  part of the graphical session because reminders are notifications.
- **Sign-ins live in the Secret Service.** Fedora 45's is oo7 (`oo7-daemon`, `pam_oo7`), not
  gnome-keyring. Its user unit is `WantedBy=default.target`, Fedora's user preset leaves it
  disabled, and nothing D-Bus-activates `org.freedesktop.secrets`, so a MangoWC session had no
  Secret Service at all; `build.sh` enables it globally. greetd's PAM stack (`/usr/lib/pam.d/greetd`)
  already carries `pam_oo7.so` in `auth` and `session … auto_start`, which hands the login password
  to `oo7-daemon-login`, from which the daemon unlocks the login keyring. 1Password is not a Secret
  Service. On a remote host that logs in by itself there is no password, so the keyring stays locked
  until something asks to unlock it.

### Agent usage

`/usr/libexec/case-os/agent-usage` prints `CC 43% AG 21% OC 5.1k`: the highest used share of each
tool's limits, and OpenCode's tokens today. Yellow from 80 %, red from 95 %. A click refreshes agy
at once. Each source is optional and a missing one is left out:

- **Claude Code** from `${XDG_CACHE_HOME:-~/.cache}/case-os/claude-rate-limits.json`,
  `{"written_at": <unix seconds>, "rate_limits": …}`, where `rate_limits` is the status line input's
  object of that name (`five_hour` and `seven_day`, each `used_percentage` and `resets_at` in unix
  seconds; Claude Code sends it to subscribers once a session has had a reply). The image's
  `/usr/libexec/case-os/claude-statusline` writes the file; `case-os-user-setup` sets it as Claude
  Code's `statusLine` when the account has none. A window past its reset time is dropped, and a
  file older than 8 days is ignored.
- **agy** from `agy usage --json` (per model group, five-hour and weekly remaining fractions). It
  goes to the network and takes about 7 s, so its answer is cached in
  `~/.cache/case-os/agy-usage.json` and refreshed in the background every 5 minutes.
- **OpenCode** from `opencode stats --days 0 --json --standalone` (a private server, so the bar
  never leaves OpenCode's background service running) and, where the loop is installed,
  `opencode-delegate budget --json`: a pace of `over` turns the module yellow, `capped` red. OpenCode
  Go has no quota a script can read.

Tools are looked up on `PATH`, then `~/.local/bin` and mise's shims, because Waybar starts without
mise's `PATH`.

### Notifications

`swaync-client -swb` drives the bell. swaync prints the count as the module's text, `0` included,
so `jq` blanks it at zero. Under do-not-disturb the bell is crossed out and yellow.

The centre has a "Notifications" title with a "Clear all" button, a Do Not Disturb switch, a
Summarize button that runs `case-os notify-summary --from-panel` in its own systemd user scope,
media controls, inhibitors and compact palette cards with the app icon, semibold summary, muted
body and time, a 1-px border and 12-px rounding. Popups use the same cards, critical notifications
get an error-coloured left stripe and summary, and an empty list shows a centred, dim "No
notifications".

### Notification summary

Nothing is sent anywhere until you press `Super+d n s` or the notification centre's Summarize
button, which run `case-os notify-summary`. Its user service, `case-os-notify-capture.service`,
runs with the graphical session and passively monitors the notification server's
`org.freedesktop.Notifications.Notify` calls, replies, `NotificationClosed` signals and
`NameOwnerChanged` on the session bus, recording one JSON object per line in
`${XDG_STATE_HOME:-~/.local/state}/case-os/notifications.jsonl` (0700 directory, 0600 file, only
the last 48 hours and at most the newest 500 entries). Each record has the server's notification
id, its open/closed state, the `desktop-entry` hint and the session-bus id and notification-server
instance, so records from an earlier session or server are not open and restarting only
`notify-capture` keeps the open state. It drops 1Password notifications, its own `case-os summary`
notifications and apps listed one per line in
`${XDG_CONFIG_HOME:-~/.config}/case-os/summarize-exclude`. Before writing, summaries and bodies
mask text after a password/passcode/passwd/pin/otp/code/token/secret/key keyword, groups of 4-10
digits, and 12+ character letter-and-digit tokens (API keys, base64, hex).

On demand, it takes every notification still open on the current server, caps the list at the
newest 200 entries / 24 kB, and sends it on stdin, never in argv, to OpenCode Go's DeepSeek V4.1
Flash by default: `opencode run --standalone --model opencode-go/deepseek-v4.1-flash --agent
case-os-summarize` runs in a fresh temporary directory with `OPENCODE_CONFIG` pointing at
`/usr/share/case-os/notify-summary/opencode.json`, an agent with every permission denied and no
tools, and a 60-second timeout. The notification is sent over D-Bus with Gio: first
`Summarizing N notifications…`, then the result replaces it with the same id, titled `Summary of N
notifications` with the body Pango-escaped and truncated to 1500 characters. It never expires
(`expire_timeout 0`) and has the `resident` hint so clicking does not remove it. With nothing open
it sends `No notifications to summarize`. If OpenCode is missing or `opencode auth list` shows no
OpenCode credential, it replaces the progress notification with `Notification summary needs
OpenCode` (install with mise and run `opencode auth login`, choosing OpenCode Go) and exits 1;
model errors, timeouts and empty output replace it with `Notification summary failed` and a
one-line reason.

A click runs the default action `ghostty --class=org.case_os.popup --title=Summary -e
/usr/libexec/case-os/hold case-os notify-summary --show`, which prints the last summary (saved
0600 as `${XDG_STATE_HOME:-~/.local/state}/case-os/notify-summary.json`) followed by the
notifications it covered grouped by app with their times. Up to three buttons `Open <app>` are
added for the most important apps in the captured records (critical urgency first, then most
recent) when they resolve to a running window (`mango-ipc get all-clients`, focused with
`dispatch focusid,client,<id>`) or an installed desktop entry (`gtk-launch`). The process stays to
handle clicks until its notification is closed or the server goes away; a new run closes the
previous summary first, so there is at most one listener. The Summarize button runs `notify-summary
--from-panel` in its own `systemd-run --user --scope` so swaync crashing cannot kill the summary;
it selects the open entries first, then closes the centre with `swaync-client -cp`, then posts its
progress. If the notification daemon restarts meanwhile, the summary is posted to the new one as a
new notification.

`${XDG_CONFIG_HOME:-~/.config}/case-os/summarize.toml` can override `model` (default
`opencode-go/deepseek-v4.1-flash`), `timeout` (60 seconds) and `command` (an argv run instead of
OpenCode, with the same stdin, cwd and timeout). An old `hours` key is ignored.

### Night light

`wlsunset` (in the image) warms the screen on fixed times, never by location: no `-l`/`-L` is
ever passed. `case-os-nightlight.service` is not enabled globally, so night light is off until
turned on. The bar's moon toggles it (dim when off, yellow when on, red when enabled but not
running), as does `$mod+d h d n`; `nightlight on` and `off` enable or disable the user unit, and
its enablement is the remembered state across logins. The defaults are 6500 K by day and 5000 K
at night for rooms lit by cool-white tube and LED light, where a strongly warm screen looks
wrong against the room, so the night shift is mild; set `night_temp` lower for a warmer evening.

The optional config is `${XDG_CONFIG_HOME:-~/.config}/case-os/nightlight.conf`, one `key = value`
per line (`#` starts a comment, spaces around `=` are optional):

| Key | Default | Range |
| --- | --- | --- |
| `day_temp` | `6500` | integer 1000..10000, above `night_temp` |
| `night_temp` | `5000` | integer 1000..10000, below `day_temp` |
| `sunrise` | `07:00` | `HH:MM`, 00:00..23:59 |
| `sunset` | `19:00` | `HH:MM`, 00:00..23:59 |
| `duration` | unset | integer 1..86400 seconds; passed as `wlsunset -d` |

An invalid or unknown line is reported on stderr as `nightlight: <file>:<line>: <reason>, using
<default>` and that key keeps its default; a bad config never stops `run`. `case-os nightlight
status` prints the state (`status --json` is the bar's module) and `case-os nightlight config`
prints the effective values and any warnings. `case-os doctor` checks the unit, `wlsunset` and the
config warnings.

Seen in the test VM on 2026-12-20: the bar's click and `$mod+d h d n` turned it on and off,
`wlsunset -T 6500 -t 5000 -S 07:00 -s 19:00` ran with no location, an override file changed the
arguments and a bad line was reported, and the state held across logout and login both ways. The
VM's virtio GPU has no gamma control (`gamma control of output Virtual-1 failed`), so no colour
change could be seen there. The moon did not draw in that build because `status --json` printed
several lines and Waybar's json module reads one; it now prints one line, not yet seen in the VM.

## Per-user setup

`case-os-user-setup.service` (in `/usr/lib/systemd/user`, enabled for every user from `build.sh`,
`ConditionUser=!@system`) brings an account up to the image's defaults once per login and only
acts when something is missing. It is `Type=exec` with `RemainAfterExit=no`, not `Type=oneshot`:
`user@.service` reports ready only when `default.target` is reached, and a target waits for the
oneshot units it wants, so a slow install would delay login. With `Type=exec` the service counts
as started once the runner execs, and the install continues in the background at `Nice=10`,
`IOSchedulingClass=idle` and `TimeoutStartSec=infinity`. There is no `After=network-online.target`,
which is a system target a user manager cannot see; a step that needs the network waits for it.

Steps are executable files in `/usr/libexec/case-os/user-setup.d/`, named `NN-name` and run in
name order with the working directory set to `$HOME` by `/usr/libexec/case-os/user-setup`. Their
output is relayed line by line, each line prefixed `[<name>] `, so a long install streams into the
journal. The step contract:

- exit 0: done, or nothing to do; a step that changed nothing prints nothing;
- exit 75: skipped for now because a prerequisite such as the network or a tool is missing; the
  runner logs it at notice level;
- any other exit status: a failure, logged at warning level (`<4>`, journald's
  `SyslogLevelPrefix`), and the runner carries on with the next step.

The runner itself exits 0 even when a step failed, so an offline login leaves no failed unit; the
warnings in the journal are what show a failure. A step is skipped when its name without the
number (for example `mise-install`) is listed, one per line, in
`${XDG_CONFIG_HOME:-$HOME/.config}/case-os/user-setup-skip` (blank lines and text from `#` on are
ignored). `CASE_OS_USER_SETUP_DIR` overrides the step directory for testing.

Run it by hand with `systemctl --user start case-os-user-setup` and read its output with
`journalctl --user -u case-os-user-setup`.

### Toolchain (mise)

`mise` v2026.12.5 is the pinned static musl release in the `mise-fetch` stage of the Containerfile,
copied to `/usr/bin/mise`. `/usr` is read-only, so `/usr/lib/mise/.disable-self-update` is mise's
package-manager marker: `mise self-update` refuses and automatic updates stay off, and the binary
updates with the image. `disable_update_warning = true` in the system config's `[settings]`
silences the "mise version X available" notice; the marker alone does not.

`/etc/mise/config.toml` is the toolchain every user gets. mise layers the system config under the
user's own `~/.config/mise/config.toml` and `conf.d/*.toml`, which win per tool, so a user can pin
a different version or add a tool of their own; a stale copy of a tool in the user's config can
keep an old version installed until it is changed or removed. The image's own command-line tools
are not in the file because they update with the image. The tools install per user into
`~/.local/share/mise` by `20-mise-install`, which checks `mise -C / install --dry-run` first
under `MISE_OFFLINE=1` (online, a dry run for a tool not yet installed resolves `latest` over the
network, and with the link gone it hung for minutes), prints nothing when everything is already
there, waits up to 120 s for the network when it is not, and exits 75 if it is still offline.
Every mise call in the steps has a `timeout`, and the install's progress redraws are filtered out
of the journal, keeping each tool's result line and any error. Alongside the agent CLIs, runtimes, language servers
and linters it lists brotab (`pipx:brotab`, the `bt` CLI for Zen's tabs) with `--python 3.9`
through uv because brotab's pinned dependencies need it. A system config is trusted without `mise trust`
(only project configs need it); proved in a Fedora 45 container with the pinned binary
and an empty home: `mise config ls` listed `/etc/mise/config.toml`, `mise install --dry-run` and
`mise install` ran without a trust prompt, and `eval "$(mise activate bash)"` worked with a user
config present. All installed tools, the image's and the user's, are upgraded by
`case-os-update-user.timer` (see [Flatpak, Homebrew and mise](#flatpak-homebrew-and-mise)) within
their pins, so pinned tools keep their versions.

### Agents and seeded configs

The `case-os-user-setup` steps in `/usr/libexec/case-os/user-setup.d/` give a new account Claude
Code's theme and status line, OpenAI's Codex plugin for Claude Code, herdr's integrations,
Zed's seed config, Zen's pinned prefs and brotab's mediator, and a few seeded configs. A step
only adds what is missing: a file or key an account already has is left alone, so the user's
choice wins and a pre-existing dotfiles setup keeps its own files.

- **`05-applications-dir`** creates `~/.local/share/applications` when missing, printing one line only when it created it. Vicinae only watches application directories that existed when it started, so a web app added later would stay invisible in the launcher until it restarts.
- **`10-herdr-config`** seeds `~/.config/herdr/config.toml` from `/usr/share/case-os/herdr/config.toml`
  followed by the generated `theme.toml` when the file does not exist (a dangling symlink counts as
  existing). When the file is there and its `[theme]` table still carries the
  `# generated by build_files/gen-theme.py` marker, its `[theme]` and `[theme.*]` tables are
  replaced with the current image theme and everything else is kept, through symlinks and keeping
  the file's mode. A `[theme]` without the marker is the user's and is never touched. The seed
  keeps `onboarding = false` and the sidebar rows, with `$oc_budget`, `$oc_running`, `$model` and
  `$ctx` as herdr tokens other tools may set (rows whose tokens are unset drop out); pane focus is
  on herdr's native `ctrl+alt+h/j/k/l` bindings beside the default prefix keys.
- **`11-opencode-config`** seeds `~/.config/opencode/opencode.json` with `share: disabled` and
  `update: disable` (mise pins opencode) when neither it nor `opencode.jsonc` exists. Any existing
  file is left alone.
- **`12-btop-theme`** sets `color_theme = "dark-modern-hc"` once per account: in an existing
  `~/.config/btop/btop.conf` it replaces or appends the line, and when the file is missing it
  copies the skel file, which lets btop fill out the rest on exit. The stamp in
  `~/.local/state/case-os/user-setup/btop-theme` means a theme the user picks later is kept.
- **`13-calinator-pins`** seeds `~/.config/calinator/config.toml` from `/etc/skel` when missing.
  In an existing file it adds `update_check = false` and `update_asked = true` at the top, before
  any table, but only when that key is absent from the top level; a value the user set is left
  alone.
- **`14-claude-theme`** symlinks `~/.claude/themes/vscode-dark-modern.json` to the image's
  `/usr/share/case-os/claude/themes/vscode-dark-modern.json` when nothing is there, so image
  updates reach it. An existing file or link is left alone.
- **`15-claude-settings`** adds missing top-level keys to `~/.claude/settings.json`:
  `idleCompaction: false`, `statusLine` running `/usr/libexec/case-os/claude-statusline` every 10
  seconds, and `theme: "custom:vscode-dark-modern"` only when the theme file resolves. It never
  changes or removes an existing key, writes through symlinks keeping the mode, and prints which
  keys it added. An existing file that is not valid JSON gets a warning and is not written.
- **`16-zed-config`** runs `/usr/libexec/case-os/zed-config`: seeds `~/.config/zed/settings.json`, `keymap.json` and `tasks.json` once per user and links the generated theme, leaving existing files and links alone.
- **`17-tui-themes`** links the generated Dark Modern HC themes into `~/.config/opencode/themes/dark-modern-hc.json`, `~/.codex/themes/dark-modern-hc.tmTheme` and `~/.gemini/antigravity-cli/themes/dark-modern-hc.json`, and seeds `cli.json` (`theme.name = "dark-modern-hc"`, `mode = "dark"`), Codex `config.toml` (`[tui] theme = "dark-modern-hc"`), agy `settings.json` (`colorScheme = "Dark Modern HC"`) and `~/.config/wiremix/wiremix.toml` (`theme = "dark-modern-hc"` and its `[themes.dark-modern-hc]` table). Calinator's only custom theme follows Omarchy's colours, so without an Omarchy directory `~/.config/omarchy/current/theme` is linked to `/usr/share/case-os/calinator/dark-modern-hc`; a theme picked in the app still wins. It adds only missing files and keys, preserves existing files, symlinks and values, and writes through symlinks keeping their mode.
- **`30-herdr-integrations`** installs herdr's integrations for the agent CLIs that are installed
  (Claude Code, Codex, OpenCode and agy). It exits 75 until herdr is installed; a tool that is not
  installed yet is skipped, and agy is skipped silently until `~/.gemini/config` exists.
- **`31-codex-plugin`** installs OpenAI's Codex plugin for Claude Code from
  `https://github.com/openai/codex-plugin-cc.git`, pinned to `v1.0.6`. It exits 75 until Claude
  Code is installed or when a change needs the network and `nm-online` reports offline; when
  nothing is missing it leaves the network alone. With no `openai-codex` marketplace in
  `settings.json` it adds the marketplace at the pin. A stamp in
  `~/.local/state/case-os/user-setup/codex-plugin-ref` records the ref this step last set: a ref
  that equals the stamp but not the current pin is the image's to move, so a pin bump edits
  `.source.ref` in place, updates the marketplace and rewrites the stamp. Any other ref is the
  user's and is left alone, and an image bump never changes a marketplace ref the user chose. Once
  the marketplace exists it installs `codex@openai-codex` if missing, and updates it only when
  the stamp logic just moved the ref.
- **`40-zen-prefs`** runs `/usr/libexec/case-os/zen-prefs`: pins the Zen prefs case-os owns in the active profile's `user.js`, printing nothing when there is no profile or the prefs are current.
- **`41-brotab-mediator`** runs `/usr/libexec/case-os/brotab-mediator`: vendors brotab's native-messaging mediator into Zen's Flatpak sandbox, exiting 0 silently when Zen is not installed, printing the missing prerequisite and exiting 75 when the override, mise, mise's `pipx:brotab` or uv is missing, and printing nothing when already current.
- **`42-webapp-fix`** runs `/usr/libexec/case-os/webapp fix`: repairs Zen web app launcher entries written while `case-os-webapp-fix.path` was not running, where a web app added before an image update would otherwise keep its broken `Exec=`; it prints one line per repaired file and nothing when nothing needs fixing.

## SELinux alerts and disk health

`setroubleshoot-server` and `smartmontools` are installed; the `setroubleshoot` package (the
`seapplet` GTK tray applet) is not. `setroubleshoot-server` adds 5 MiB (`setroubleshoot-server`,
`setroubleshoot-plugins`, `python3-rpm`, `python3-systemd`; Fedora 45 lists no weak dependencies
for it), and the combined install with `smartmontools` adds 7 MiB including
`smartmontools-selinux`. Fedora's `sedispatch` audit plugin is already active in
`/etc/audit/plugins.d/sedispatch.conf` and `auditd` is enabled in the base image;
`setroubleshootd.service` is D-Bus activated as `org.fedoraproject.Setroubleshootd`.

An ordinary user may receive `org.fedoraproject.SetroubleshootdIface.alert` and call
`get_all_alerts`, `get_alert`, `start` and `finish`: the D-Bus policy allows them for the
default context, and `setroubleshoot.conf` sets `client_users = *`. `sealert -l <id>` also works
as a normal user: `/run/setroubleshoot` is 0711, the server socket is 0666, and `sealert` only
calls the allowed D-Bus `start`/`finish` methods before querying that socket.

`case-os-selinux-alerts.service` is a user unit started with `graphical-session.target`. It
subscribes to the `alert(level, local_id)` signal on the system bus, reads setroubleshoot's own
one-line summary with `get_all_alerts` (falling back to `sealert -l`), and runs `notify-send -a
SELinux` with the summary and `sealert -l <local_id>` as the body; urgency is `critical` for
level `red` and `normal` otherwise. The same local id is skipped for 60 s. If
setroubleshoot-server is absent or its bus name never appears, the listener only waits. It runs
as the user in `unconfined_t`, so it causes no AVCs.

`smartd` monitors every device's health with `DEVICESCAN -H` in
`/etc/smartmontools/smartd.conf` (for NVMe, `-H` checks all Critical Warning bits in its
SMART/Health log), with `-m <nomailer> -M exec /usr/libexec/case-os/smartd-alert-hook` so every
warning, including `-M test`, invokes the hook without sending mail.
`/etc/sysconfig/smartmontools` sets `-q nodev0`, so smartd exits 0 (not a failed unit) when no
SMART-capable device exists, such as the test VM's virtio-blk disk, and `-w
/usr/libexec/case-os/smartd-alert-hook` so smartd runs the hook directly. smartd may run
confined in `fsdaemon_t`, where programs it starts stay in that domain and may not reach a
desktop session, or, as on this image, as `unconfined_service_t`; the hook therefore only runs
`logger -t smartd-alert` to write the warning to the journal, which works in either case.
Calling `loginctl`, `runuser` or `notify-send` from the hook would be denied under `fsdaemon_t`,
and going through Fedora's `smartd_warning.sh` would run it in `smartdwarn_t`, which cannot
write to `/dev/log`. A drop-in clears Fedora's `ConditionVirtualization=no` so smartd also runs
in VMs with a passed-through
NVMe device. `case-os-smartd-notify.service` follows `SYSLOG_IDENTIFIER=smartd-alert` with
`python3-systemd` and calls `notify-session -u critical -a smartd`; with no devices and no
warnings it does nothing.

ModemManager is installed because NetworkManager's ModemManager plugin depends on it, but
case-os machines have no WWAN modem: the unit is disabled and its
`dbus-org.freedesktop.ModemManager1.service` activation alias removed, so nothing starts it.

## Backup

`case-os backup setup` configures restic to back up the home directory to a USB drive. Before it
runs, the drive needs a filesystem (ext4 or exFAT) with a label; `setup` never formats anything.
To prepare an empty drive (this ERASES the drive; check the device name first with `lsblk`):

```sh
printf 'label: gpt\ntype=linux\n' | sudo sfdisk /dev/sdX
sudo mkfs.ext4 -L backup -E root_owner=$(id -u):$(id -g) /dev/sdX1
```

For exFAT use `sudo mkfs.exfat -L backup /dev/sdX1` instead. If the drive's top folder belongs to
root, `setup` stops and prints the `sudo chown "$USER": <mount>` command to run first. It
lists removable USB filesystems, mounts the chosen drive with `udisksctl`, generates a repository
password (or asks for the existing repository's password), initialises the repository at
`<mount>/case-os-backup/<hostname>`, saves the password in the Secret Service (oo7-daemon) as the
`case-os-backup` / `fs-uuid <uuid>` entry, writes `~/.config/case-os/backup.conf` (0600), links
`case-os-backup-plug.service` under the drive's systemd device unit so plugging it in starts a
backup, and runs the first backup in the foreground.

Backups use `restic backup "$HOME" --one-file-system --exclude-caches` with the generic excludes in
`/usr/share/case-os/backup/excludes` (caches, Trash, mise/containers/docker data, package caches,
`~/Backups`, `node_modules`, `.venv`, `__pycache__`) and the user's optional
`~/.config/case-os/backup-excludes`. Retention is `--keep-daily 7 --keep-weekly 4 --keep-monthly 12`;
a `restic forget --prune` runs when the last prune is over 7 days old, and
`restic check --read-data-subset=1/12` when the last check is over 30 days old.

Triggers are the plug-in device unit (runs if the last success is more than 6 hours ago), the
hourly `case-os-backup.timer` (runs only when the drive is present and the last success is more
than 24 hours ago), and `case-os backup now`. A run is skipped while a battery below 20 % is
discharging (no Mains/USB supply online); runs hold a lock, write a `running` PID file and remove
the drive themselves only if they mounted it.

The password lives only in the Secret Service; `setup` can optionally save a copy to 1Password
(titled `case-os backup (<hostname>)`) when `op` is signed in. If both copies are lost the backup
is unreadable. The password is never written to a file or the repository.

Commands:

```sh
case-os backup setup    # pick and initialise a drive, save the password, enable plug-in trigger
case-os backup now      # back up now (mounts the drive and unmounts it afterwards if it did)
case-os backup status   # configured/drive state, last success and error, snapshot count and size
case-os backup browse   # mount snapshots read-only in yazi (~/Backups/snapshots/latest)
```

The bar shows a Nerd Font backup icon once configured: ok, stale after 7 days without a success,
error when the last error is newer than the last success, and running while a backup is in
progress. Click it for `case-os backup status`.

### Restore

- **Browse and copy files:** attach the drive and run `case-os backup browse`. yazi opens at
  `~/Backups/snapshots/latest` (a read-only restic mount); copy files with yazi (`y`) and paste
  them into your home directory (`p`). Leaving yazi unmounts the restic mount and, if browse mounted
  the drive, the drive.
- **Restore a directory:** mount the drive, then for example (the UUID is in
  `~/.config/case-os/backup.conf`):

  ```sh
  drive=$(lsblk -n -o MOUNTPOINT /dev/disk/by-uuid/<uuid>)
  RESTIC_PASSWORD_COMMAND="secret-tool lookup service case-os-backup fs-uuid <uuid>" \
    restic -r "$drive/case-os-backup/$(hostname)" restore latest --target ~/restore --include ~/Documents
  ```

- **On a new machine:** `setup` looks for the repository at `case-os-backup/<this machine's
  hostname>`, so with the same hostname it offers to reuse it (answer Y and enter the password
  from 1Password or your saved copy). With a different hostname, restore directly with

  ```sh
  restic -r <mount>/case-os-backup/<old hostname> restore latest --target ~/restore
  ```

  (restic asks for the password), then run `case-os backup setup` to start a new repository for
  the new machine.

## Power

Wi-Fi power save is never enabled: 802.11 power save made Wi-Fi unusable on an RTL8852CE
(rtw89). NetworkManager's `/usr/lib/NetworkManager/conf.d/50-case-os-wifi-powersave-off.conf`
sets `[connection]` `wifi.powersave = 2` (disable), turning off mac80211's power save on its
connections. Fedora's tuned `powersave` profile, which PPD's "power-saver" would select, runs a
script that calls tuned's `enable_wifi_powersave`; the image points
`/etc/tuned/ppd.conf`'s `[profiles]` `power-saver` line at
`/usr/lib/tuned/profiles/case-os-powersave` instead. That profile includes `powersave` and sets
`[script] enabled=false`: tuned merges the child's `enabled=false` over the parent's `[script]`
section, so powersave's CPU/disk/audio tuning stays and only its Wi-Fi script is dropped.
`balanced-battery` and the other profiles leave Wi-Fi power save off. All three PPD
profiles map to `case-os-*` wrappers: `power-saver` to `case-os-powersave`, `balanced` to
`case-os-balanced`, `performance` to `case-os-performance`, and `[battery]` `balanced` to
`case-os-balanced-battery`, each including its stock profile. Every case-os profile also sets
`[bootloader] enabled=false`, because tuned 2.29 otherwise injects a bootloader unit and runs
`bootc loader-entries set-options-for-source` on every profile apply (boot and every PPD
switch). From `tuned_t` bootc does not transition to `install_t`, so its SELinux self-test (an
invalid chcon label, denied `capability2 mac_admin`) logs an AVC, then it logs `No changes needed
for source 'tuned'`. The call is a no-op, but each apply spawns `rpm-ostree` and `bootc` for
nothing and logs the denial. Kernel arguments on case-os come from the image, never from tuned.
`/usr/lib/tuned/recommend.d/10-case-os.conf` recommends `case-os-balanced` for tuned's startup
before tuned-ppd switches it, so an empty `/etc/tuned/active_profile` on a fresh install does not
start on stock `virtual-guest` (VM) or `balanced` (laptop) without the disabled unit.

SELinux stays enforcing, and the image carries two local policy modules, `case-os-loadkeys` and
`case-os-getty-generator`. For the first: on the first console output, udev restarts `systemd-vconsole-setup.service`, which picks tty1 and runs
`loadkeys -q -C /dev/tty1 -u us`; greetd already owns `/dev/tty1` with mode 0600, so loadkeys'
write probe is denied and it falls back to opening the tty read-only, which succeeds and loads the
keymap. The module `dontaudit`s that probe rather than allowing it: loading a keymap needs no write
access, and granting `dac_override` would let root's loadkeys write a tty another user owns.

Every `systemctl daemon-reload` reruns systemd-getty-generator, which opens each serial console
read-write to check it is a working tty. While a user is logged in on it (the test VM's `ttyS0`),
login has made it theirs with mode 0620, the open is denied, and the generator skips it for that
run, leaving the running getty alone. `case-os-getty-generator` `dontaudit`s that probe rather
than allowing `dac_override`, which would let the generator open a tty another user owns.

`case-os-runtime-pm.service` runs `/usr/libexec/case-os/runtime-pm` on machines with a battery
(`ConditionPathExistsGlob=/sys/class/power_supply/BAT*`, leaving desktops and remote hosts alone).
It sets PCI runtime PM to `auto` on everything except network controllers and the bridges/root
ports above them, which stay `on`: on some laptops (an RTL8852CE Wi-Fi card in particular) runtime
PM suspends the card to D3cold until a full power-off. NVMe, card readers and SoC devices get
`auto` so the package can reach deeper idle states on battery.

The battery charge limit stops a laptop charging at about 80% when it is on. It is off by default:
no knob is written until the user turns it on, and a machine that never did has no state file.
`case-os battery-limit status` shows the knob, the live value and the stored setting; `on`, `off`
and `toggle` write the knob, verify the read-back and store `on` or `off` atomically in
`/var/lib/case-os/battery-limit`. The helper picks the first knob the machine has: `charge_types`
offering `Long_Life` (writes `Long_Life` or `Standard`), then `charge_control_end_threshold` (80
on, 100 off, with `charge_control_start_threshold` at 75 or the lowest the driver accepts, written
so start stays below end), then ideapad_acpi's `conservation_mode` (1 or 0). The bar's charge-limit
icon shows the live state and toggles it on click; the polkit action lets an active local session
do that without a password.

`case-os-battery-limit.service` applies a stored `on` setting again at boot, and a udev rule starts
it when a battery or the ideapad platform device appears, because ideapad_acpi loads from udev
after early boot. The unit runs only when `/var/lib/case-os/battery-limit` exists. Machines without
a knob show no bar indicator and `case-os battery-limit status` says there is none.

## Build


The `Justfile` is the template's and expects podman. On a machine with only docker:

```sh
docker build --network=host -f Containerfile -t case-os:latest .
```

The builder stages share a libdnf5 cache mount (`/var/cache/libdnf5`), so Fedora's repository
metadata is downloaded once per build instead of again in every stage and every local build.
Each stage and `build.sh` also write a temporary dnf5 drop-in (`minrate=200k`, `timeout=20`,
`max_parallel_downloads=10`) so a mirror crawling below 200 KiB/s is abandoned after 20 seconds
and the next mirror is tried; the final image removes it again. This came from a CI run where
the `yazi-fetch` stage spent ten minutes downloading Fedora 45 Updates metadata at 14.4 KiB/s,
then `gtklock-modules-builder` spent five more on the same metadata.

### PII guard

`.github/workflows/pii-guard.yml` runs gitleaks 8.30.1 (pinned by checksum) with `.gitleaks.toml` over the full history and the tree on every push to main and every PR; run it locally with `mise x gitleaks@8.30.1 -- gitleaks git --config .gitleaks.toml --redact --log-opts=--all .` and `mise x gitleaks@8.30.1 -- gitleaks dir --config .gitleaks.toml --redact .`. Names specific to the owner are checked by a local pre-push hook kept outside this repository.

### Bumping pinned releases

Zed releases weekly; bump it by hand about monthly or when a fix is wanted: pick the tag, read
the digest with

```sh
gh release view vX.Y.Z -R zed-industries/zed --json assets --jq '.assets[] | select(.name=="zed-linux-x86_64.tar.gz") | .digest'
```

change the URL and the sha256 in the `zed-fetch` stage, rebuild; the build's `zed --version` check
catches a wrong tag. Dependabot and Renovate cannot see a URL in a `RUN` line, so nothing bumps it
automatically. The same procedure applies to the other pinned stages (starship, yazi, calinator,
bluetui, wlr-which-key, lswt, uosc — its zip and `LICENSE.LGPL` are separate SHA-256 checks) with
their own repos.

## Installer ISO

The ISO is made by `bootc-image-builder`, which has to run as root with full device access.

- **Inside the test VM (recommended on a docker-only host):** `vm/build-iso` copies
  `disk_config/iso.toml` and a build script into `.build/vm/share` (`/mnt/share` in the guest),
  copies them to `/var/tmp` inside the guest (SELinux refuses systemd exec from the 9p share),
  runs `bootc-image-builder` via `podman` inside a `systemd-run` unit against
  `10.0.2.2:5000/case-os:latest`, copies the resulting ISO back to `/mnt/share`, and writes
  `output/case-os.iso` and `output/case-os.iso.sha256`. Takes 10–15 minutes. It fails with a
  message if the build has not succeeded after about an hour of polling.
- **On a machine with podman and sudo:** `just build-iso`; the result is
  `output/bootiso/install.iso`.
- **On GitHub:** run the *Build disk images* workflow (`.github/workflows/build-disk.yml`). It
  builds from the published `ghcr.io/<owner>/case-os:latest` and attaches the ISO to the run.

Docker on the Tumbleweed host cannot run `bootc-image-builder` directly (`docker run --privileged`
fails opening `/dev/accel`), which is why `vm/build-iso` builds it inside the VM instead.

## Test VM

`vm/vm` runs a case-os VM on a host that has docker and KVM but no virtualisation packages: QEMU,
Secure Boot firmware and a virtual TPM all run inside a container, and the VM's disk and state
are under `.build/vm/`.

```sh
docker build --network=host -t case-os-vm-runner:latest -f vm/Containerfile vm    # once
docker run -d --name case-os-registry --network host \
    -e REGISTRY_HTTP_ADDR=127.0.0.1:5000 -v case-os-registry-data:/var/lib/registry registry:2
docker tag case-os:latest localhost:5000/case-os:latest && docker push localhost:5000/case-os:latest

vm/vm install     # Fedora's network installer + vm/ks.cfg; wipes the VM disk; about 3 minutes
vm/vm start       # the VM opens in a window of its own, drawn with the host GPU
vm/vm start vnc   # or headless, viewed at vnc://127.0.0.1:5901
```

`VM_RES=3840x2160 vm/vm start vnc` gives the guest a 4K preferred mode, for checking HiDPI screens such as the greeter.
`vm/vm usb-plug [SIZE]` attaches a raw, sparse USB stick (default 4G) from `.build/vm/usb.img` to the running VM and `vm/vm usb-unplug` removes it. The stick is unformatted on first use, so format it in the guest with `printf 'label: gpt\ntype=linux\n' | sudo sfdisk /dev/sdX` then `sudo mkfs.ext4 -L backup -E root_owner=$(id -u):$(id -g) /dev/sdX1` (or `sudo mkfs.exfat -L backup /dev/sdX1`; check the device name with `lsblk`) to test backups.

`VM_NVME=1 vm/vm start` creates `.build/vm/nvme.qcow2` (1 GiB) if missing and attaches it as
`/dev/nvme0` (QEMU serial `case-os-vm-nvme`) in the run phase only, for testing smartd. To
trigger a test warning through the real smartd path in the VM:

```sh
printf '/dev/nvme0 -H -m <nomailer> -M exec /usr/libexec/case-os/smartd-alert-hook -M test\n' |
    sudo tee /tmp/smartd-test.conf
sudo systemctl stop smartd
sudo smartd -q onecheck -w /usr/libexec/case-os/smartd-alert-hook -c /tmp/smartd-test.conf
sudo systemctl start smartd
```

The hook records `EmailTest: TEST EMAIL from smartd for device: /dev/nvme0` in the journal,
`case-os-smartd-notify` forwards it, and every active desktop session gets a critical `smartd
test warning` notification with that message as its body. `-w` is needed when running smartd by
hand because it does not read `/etc/sysconfig/smartmontools`.

In the window, `Ctrl+Alt+G` grabs and releases the keyboard. The window needs this session's
Wayland socket and the GPU's render node, which SELinux denies a confined container, so that one
container runs with labelling off (still as the ordinary user, with no added capabilities).

The VM's user is `case`; its password and its disk passphrase are both `case-os-vm`. In the VM
the window-manager keys are on `Alt`, not `Super` (`/etc/mango/local.conf` sets `var=mod,ALT`):
the desktop the viewer runs on keeps `Super` for itself. The window switcher is the exception: it is
on `Super+Tab` there (`var=switcher_mod,SUPER`), since `Alt+Tab` is the last-used tag, though the key
list still shows it as `Alt+Tab`. Press it with the keyboard grabbed. A VM installed before that line
existed needs it once: `echo 'var=switcher_mod,SUPER' | sudo tee -a /etc/mango/local.conf`. The VM
also never idle-locks. After a
rebuild, push the image again and run `sudo bootc upgrade` inside the VM.

The splash needs `rhgb quiet plymouth.ignore-serial-consoles` on the command line; `vm/ks.cfg`
adds them at install. A VM installed before gets `rhgb quiet` from kargs.d with its next
`sudo bootc upgrade`, and `plymouth.ignore-serial-consoles` from
`sudo rpm-ostree kargs --append=plymouth.ignore-serial-consoles` once that upgrade is booted. To
see the passphrase prompt instead of the TPM unlock: in the guest `sudo touch
/etc/case-os/no-tpm-unlock` (so that boot does not re-seal to the new TPM), `vm/vm stop`,
`mv .build/vm/tpm .build/vm/tpm.sealed`, `vm/vm start`, type the passphrase (`vm/vm type
case-os-vm`); afterwards `vm/vm stop`, `rm -rf .build/vm/tpm && mv .build/vm/tpm.sealed
.build/vm/tpm`, start, and remove the file again.

What it has shown, on 2026-12-18, with Secure Boot on and SELinux enforcing throughout:

- The image installs onto an encrypted btrfs disk and boots through Fedora's signed chain with no
  key enrolment.
- greetd and tuigreet come up, MangoWC starts with the bar, Ghostty and foot open and tile, and
  there were no SELinux denials.
- `luks-enable-tpm2-autounlock.sh` enrols TPM + PIN against PCRs 7 and 14, and the next boot
  unlocks with the PIN alone. With the TPM replaced, the PIN is refused and the boot asks for the
  passphrase instead.
- `bootc upgrade` takes a rebuilt image and keeps the previous one as the rollback.

What it has not shown: the ISO (the VM installs by kickstart instead), real graphics (the VM
renders in software, which `vm/ks.cfg` has to allow), suspend, brightness over DDC/CI on a real
monitor, or anything about the laptop's hardware. `systemd-remount-fs.service` previously failed
on every boot because Anaconda writes a `btrfs` `/` line into `/etc/fstab` while composefs mounts `/` as a read-only overlay; the
`10-composefs.conf` drop-in (`ConditionPathIsReadWrite=/`) skips it cleanly while
`ostree-remount.service` handles `/sysroot`, `/etc` and `/var`.

## Install

1. Write `output/case-os.iso` to a USB stick and boot it. Secure Boot can stay on.
2. On the installer's storage screen pick the disk and tick **Encrypt my data**. Create the user.
3. On the first boot, type the disk passphrase once.

That is all. During that first boot `case-os-tpm-enroll.service` seals the disk's key to the TPM,
so every later boot unlocks with no prompt, which is what a machine reached only remotely needs.
It reads the passphrase systemd-cryptsetup leaves in root's kernel keyring for about two and a
half minutes after an unlock, so it acts only on a boot where the passphrase was typed. The seal
is PCRs 7 and 14, the Secure Boot state and the shim's key list, which image updates do not move.
If Secure Boot keys or settings change, the TPM refuses, the boot asks for the passphrase, and the
same service re-seals: nothing is ever run by hand. The passphrase stays valid throughout.

The trade: anyone holding the whole machine boots it to the login screen without a prompt. The
disk taken out and read elsewhere, or booted with a different Secure Boot setup, stays locked.

It does nothing with Secure Boot off (the seal would break the day it is turned on), on a disk
with a TPM + PIN unlock enrolled by hand, or on a machine with `/etc/case-os/no-tpm-unlock`. A
machine that should ask for a PIN at every boot, like a laptop, creates that file and runs
`sudo /usr/libexec/luks-enable-tpm2-autounlock.sh` (secureblue's script) once.

## Health check

`case-os doctor [--quiet]` (in `/usr/libexec/case-os/doctor`) prints a read-only health report. It
never changes the system, refreshes metadata or prompts, and every command it runs has a timeout.
Sections, in order: failed system and user units; SELinux mode and AVC denials this boot; the
booted, staged and rollback images (via `rpm-ostree status --json`, falling back to `bootc status
--json`), the update timer and the last update-staging result; firmware updates from `fwupdmgr
get-updates --json`; NVMe health from udisks2 over D-Bus (and `smartctl -H -j` as root when
installed); disk space on `/sysroot`, `/var`, `/var/home`, `/boot` and `/boot/efi`; the TPM seal
(Secure Boot, the `/etc/case-os/no-tpm-unlock` marker, `case-os-tpm-enroll.service` and root-only
LUKS token inspection); CPU microcode; the app-update stamps for Flatpak, Homebrew and mise;
portals; mpv and uosc versions; the firewall zone for LocalSend; the night-light unit and config;
the TickTick sign-in and queue; and the remote-host checks when `/etc/case-os/remote-host` exists.

Lines start `OK:`, `INFO:`, `WARN:` (a problem), `SKIP:` or `ERROR:` (a check could not run). A
check that needs root prints `SKIP: ... (needs root: sudo case-os doctor)` and does not change the
exit status; the summary line gives the number skipped. Exit status is 2 if any problem was found,
otherwise 1 if a check could not run, otherwise 0. `--quiet` prints only `WARN:` and `ERROR:` lines
and the summary. SELinux AVC denials come from `ausearch` as root and from `_TRANSPORT=audit` in
the journal as a user (wheel can read the system journal; otherwise the check is skipped), so the
two agree.

`case-os-after-update.service` and its timer run `/usr/libexec/case-os/after-update` 90 s after the
user manager starts at login. The script stores the booted image's digest (falling back to the
ostree deployment checksum) in `${XDG_STATE_HOME:-$HOME/.local/state}/case-os/booted-image`. On
the first login there is no stored signature, so it stores one and exits; when the signature
matches it exits. A different signature means the booted deployment changed (an update or a
rollback): the script checks failed system and user units, AVC denials and failed
`case-os-user-setup` steps for this boot (step exit 75 is a notice, not a failure), then stores the
new signature. If something broke it logs one notification to the journal and sends one
`notify-send` notification (critical, app `case-os`) listing up to 5 items, the rollback command
and `case-os doctor`. `--force` runs the checks regardless of the signature and `--dry-run` prints
the notification without sending it or storing the signature. The doctor and the after-update
script source `/usr/libexec/case-os/health-lib.sh` for the failed-unit, AVC and image checks so they
agree.

## Update and roll back

```sh
case-os update          # stage the newest image and update system + your apps now (never reboots)
case-os update --status # last run, result and next run of each update part, and staged image
case-os rollback        # queue the previous image for next boot
case-os status          # booted/staged image, kernel, Secure Boot, SELinux, timer
case-os keys [filter]   # print generated keybindings
case-os tpm             # read-only LUKS + TPM seal state
case-os battery-limit on|off|toggle|status  # battery charge limit at about 80% (off by default)
case-os nightlight on|off|toggle|status|config  # night light (off by default)
case-os tailscale-operator  # let your user run tailscale without sudo (per tailscale account)
case-os remote-host enable <user> | disable | status   # make this machine a Sunshine host (off by default)
case-os doctor          # read-only health check: units, SELinux, image, firmware, NVMe, disks, TPM, microcode, apps, portals, media, night light, firewall, TickTick
case-os webapp [list|fix|remove|autostart|start|toggle]  # list, repair, manage or show/hide Zen's taskbar-tab web apps
case-os ticktick add|login|logout|status|retry  # quick-add TickTick tasks (see Reminders (TickTick))
```
`case-os-stage-updates.timer` stages updates daily with `bootc upgrade --quiet` without ever
rebooting (both `bootc-fetch-apply-updates.timer` and `rpm-ostreed-automatic.timer` stay disabled).
It first waits up to two minutes for the network (`update-conditions --network-only`), because a
timer that came due during suspend fires before the network is back. Still offline skips the run;
a failed run is retried twice, five minutes apart.

### Old images on ghcr.io

`.github/workflows/prune-images.yml` deletes old image versions every Sunday. It keeps the
images of the ten newest builds, `latest`, anything less than a day old, and the cosign signatures of those.
Run by hand it only lists what would go unless `delete` is ticked. A deleted image can no longer be
pulled by date or commit tag; the booted, staged and rollback images on a machine are local copies
and are not affected.

### Flatpak, Homebrew and mise

`case-os-update-flatpaks.timer` runs daily (up to one hour late, persistent across downtime) and
updates installed system Flatpaks with `flatpak update --system`. `case-os-update-user.timer` runs
in each real user's manager on the same schedule and runs three parts in turn, each independent of
the others: user Flatpaks (`flatpak update --user`, skipped with "no user Flatpaks" when the user
has none), Homebrew (`brew update` then `brew upgrade`, only when
`/home/linuxbrew/.linuxbrew/bin/brew` exists and `/home/linuxbrew/.linuxbrew` is owned by that
user), and mise tools. ublue's `brew-update.timer` and `brew-upgrade.timer` are
disabled: they ran as uid 1000 with no AC or metered check, and `brew-setup.service` stays.

The mise part lists the current tools with `mise ls --current --json` from `$HOME`, skips with
"no mise tools" when the list is an empty object, and runs `mise -C "$HOME" --yes upgrade` once
under a timeout, covering the image's tools and the user's, never `--bump` and never editing
config, so pinned tools keep their pins. `/etc/mise/config.toml` sets `upgrade.prune_after = "14d"`
because mise's default deletes a replaced version after 24 h while a long-running agent or herdr
may still be running from it.

Both services have `ExecCondition=/usr/libexec/case-os/update-conditions`, which allows the run
only on AC power and on an unmetered connection with network connectivity. It reproduces systemd's
`ConditionACPower` over `/sys/class/power_supply` (Mains or a USB charger online; machines with
neither AC nor a battery count as AC); a battery with no online AC supply skips. It skips when
NetworkManager reports `Metered` yes or guess-yes, or `Connectivity` none, portal or limited
(1–3; unknown 0 proceeds), and does not skip when NetworkManager is not running. A skipped run is
not a failed unit. Power and network get two minutes to appear, for a run that came due during
suspend. `CASE_OS_SYSFS` overrides `/sys` for the fake power-supply self-test in
`build.sh`; `CASE_OS_UPDATE_IGNORE_NM=1` skips the NetworkManager checks in that test only.

Each part writes a stamp atomically (temporary file, then rename):
`/var/lib/case-os/updates/flatpak-system` for system Flatpaks, and
`${XDG_STATE_HOME:-$HOME/.local/state}/case-os/updates/{flatpak-user,brew,mise}` for the user parts.
Each holds `key=value` lines: `time` (Unix seconds the run finished), `result` (`ok`, `failed` or
`skipped`) and `detail` (one line, empty or the reason). `case-os update --status` prints each
part's age, result and detail, the next run of each timer, and whether an image update is staged;
`case-os doctor` reads the stamps too. Success and skips are silent; a system Flatpak failure
notifies active graphical sessions through `/usr/libexec/case-os/notify-session` when it is
present, and otherwise only logs. Any failed user part sends one critical `notify-send` naming the
failed parts and pointing at `case-os update --status`.

`case-os update` runs all of it now regardless of power or metering (it warns when metered): it
stages the image with `bootc upgrade`, updates system Flatpaks as root, runs the user parts as the
invoking user, and prints the booted and staged images. Run as root or with sudo, it skips the user
parts and says to run `case-os update` without sudo. `case-os update --check` only asks `bootc
upgrade --check`. `case-os update --status` is read-only and never uses sudo.

## Remote desktop

### How it works

A host runs Sunshine on its own MangoWC session. `stream-output ensure` creates a virtual output
`HEADLESS-1` and, before each stream (Sunshine's prep-cmd), `stream-output fit` resizes it to the
client's resolution and refresh rate at a scale of the client height / 1080, rounded to 0.25 and
clamped to 1–2 (1200 lines → 1, 1440 → 1.25, 1600 → 1.5). A line `WxH scale` in
`~/.config/case-os/stream-scale` on the host overrides it per client resolution. Ending a stream
locks the host's session (`loginctl lock-session`, so the lock screen runs in the compositor's
process tree, not Sunshine's). A host logs in by itself on boot and locks at once; it never dims or
switches outputs off, and it locks after 5 minutes idle, which covers a client that disconnects
without quitting. Sunshine's ports (TCP 47984, 47989, 48010; UDP 47998–48000, 48002, 48010) are open
only in the firewalld zone `tailscale` (interface `tailscale0`, with ssh); the LAN stays in `public`
and never sees them. The web UI (47990) answers localhost only and UPnP is off.

### Enable a host

1. Install case-os.
2. `sudo tailscale up` on the same tailnet as your clients, then `case-os tailscale-operator`.
3. Put your public key in `~/.ssh/authorized_keys` (enable refuses without one).
4. `sudo case-os remote-host enable <user>`: writes `/etc/case-os/remote-host`, makes greetd log
   `<user>` in on boot (`/etc/greetd/remote-host.toml` and a `greetd.service` drop-in), masks sleep,
   enables key-only sshd, and enables Sunshine's user unit.
5. Reboot.
6. As `<user>`, once: `sunshine --creds <name> <password>` (the web UI login).

Autologin is opt-in this way and never happens on a machine that has not run the command; a laptop
should not. `case-os remote-host disable` undoes all of it except sshd, which it leaves running so
an ssh session is not cut off. `case-os remote-host status` and `case-os doctor` (host checks:
zone, sshd, `vainfo` H.264 encode, and inside the session Sunshine active, `HEADLESS-1`, and `vaapi`
in Sunshine's log) show the state.

### Pair a client

`ssh -L 47990:localhost:47990 <host>`, open `https://localhost:47990/pin`, type the PIN Moonlight
shows. An unpaired client cannot start a stream.

### From a case-os laptop

Moonlight is already installed (Flathub, first boot). Add the host by its tailnet IP (mDNS
discovery does not cross the tailnet). `Super+d a r` opens Moonlight; with
`env=CASE_OS_REMOTE,<host tailnet IP>` in `/etc/mango/local.conf` it streams the host's Desktop
straight away. Settings: native resolution and 60 fps, codec automatic (the Flathub build decodes
H.264, HEVC and AV1 with VA-API), fullscreen, "Capture system keyboard shortcuts" in fullscreen,
"Optimize mouse for remote desktop" on. In fullscreen Moonlight holds MangoWC's keyboard-shortcuts
inhibitor, so `Super` and the leader go to the host; the laptop's keys come back when the stream
loses focus. Moonlight's own chords: `Ctrl+Alt+Shift+Z` release/recapture keyboard, `+X`
fullscreen, `+Q` quit the stream (locks the host), `+V` types the laptop's clipboard into the host.
Clipboard is one way, client to host.

### From Android

Install Tailscale and join the same tailnet as the host. Install Moonlight (Play Store or F-Droid),
add the host by tailnet IP, and pair through the web UI from a machine with ssh as above. Settings:
native resolution and the panel's refresh rate, codec automatic, "Use touchscreen as trackpad" off
for direct touch (touch on windows without touch support becomes clicks,
`touch_enable_mouse_emulation=1`) or on for a pointer, on-screen controls off. Three-finger tap
opens the soft keyboard. A hardware keyboard passes through, but Android may keep `Meta`
combinations; if `Super` does not reach the host, bind the leader to a second key in the host's
`/etc/mango/local.conf`.

### Limits

Audio comes from the host; there is no microphone path back. The session is the single point of
failure: after a log out or a compositor crash, recover with
`ssh <host> sudo systemctl restart greetd` (log out from the power menu is a foot-gun on a host).
MangoWC with no monitor attached at all, VA-API encode on real hardware, and a real Moonlight
session have not been verified yet.

What the test VM has shown, on 2026-12-19:

- **Role off:** Sunshine stays disabled and the greeter comes up.
- **After `case-os remote-host enable case` and a reboot:**
  - greetd logs the user in with no greeter, and gtklock locks the session from the start.
  - `HEADLESS-1` sits beside the VM's own output.
  - Sunshine is active, and its log says `[wlgrab] Selected monitor [Headless output 1]`. The
    encoder is software H.264 there, because the VM has no Intel GPU.
  - `grim -o HEADLESS-1` shows the lock card.
  - `stream-output fit` gives 2560x1600@60 at scale 1.5.
  - `stream-output lock` brings gtklock back in the session's own scope.
  - `tailscale0` is in the `tailscale` zone.
  - There were no failed units and no SELinux denials from these changes.
- **After `disable` and a reboot:** the greeter is back.
- **Headless MangoWC with no output at all:** `ensure` created `HEADLESS-1`, and two `ensure`s
  run at once still made only one.

## Not in the image yet

- The user's own keymap, theme and tools. Those are dotfiles, applied with chezmoi; the image only
  carries defaults good enough for a first login.

- Automatic rollback (greenboot). Fedora 45's greenboot 0.16 counts boot attempts in GRUB through
  `/usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg`, but bootupd writes that directory
  into `/boot/grub2/grub.cfg` only when a machine is installed, never on `bootc upgrade` or
  `bootupctl update`. A machine installed before greenboot was in the image would never count
  down, and a failing health check would reboot it forever instead of rolling back, so greenboot
  is left out until bootupd can refresh its static config. A boot that never reaches userspace is
  not covered by greenboot in any case; `case-os-after-update` reports a bad update and
  `sudo bootc rollback` is the way back.
