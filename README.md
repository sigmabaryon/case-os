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
| Login | `greetd` running `gtkgreet` inside `cage`, all Fedora packages | A styled graphical login over the wallpaper matching the lock screen's card. `ReGreet` was declined (not packaged in Fedora; heavy Rust/GTK4/Relm4 build for a single-session system). Unused `tuigreet` and `sddm` are removed. |
| Lock and idle | `gtklock`, `gtklock-{userinfo,playerctl,battery}-module` (built in a Containerfile stage for gtklock 4.0), `swayidle`, `wlopm` | Clock, date, user/avatar line, media controls (when playing) and battery pill (when present) over the wallpaper; after 15 s without input only the clock stays (screensaver). Unused `swaylock` is removed. Dims at 4 min, locks at 5, screens off at 6, and always locks before sleep. Not in a VM. |
| Bar, notifications, menus | `waybar` (in `/etc/xdg/waybar`), `swaync`, `swayosd` (`erikreider/swayosd` COPR), `fuzzel`, `wlr-which-key` (v1.3.0, built in a Containerfile stage) | Pill-shaped modules with Nerd Font icons; a notification centre with do-not-disturb and media controls; `swayosd` (replacing `wob`) for volume, brightness and caps-lock OSD, with SwayOSD's own keycap icons for the lock keys and its volume and microphone names linked to Adwaita's symbolic icons, which its GResource lacks; `fuzzel` (replacing `rofi` and `wlogout`) as one Wayland-native tool for apps, clipboard, window list, power menu, Wi-Fi and keybind search; a layer-shell which-key popup (`$mod+d`). All Dark Modern HC, the dotfiles' palette. |
| Displays | `ddcutil` (Fedora), `wlr-randr` (in the base), `/usr/libexec/case-os/brightness`, `/usr/libexec/case-os/display` | Brightness keys and `$mod+d d b`/`B` act on the focused monitor: the laptop panel through its backlight, any other monitor over DDC/CI with `ddcutil` (its I2C bus found once with `ddcutil detect` and cached in `$XDG_RUNTIME_DIR`; a held key is coalesced into writes of the newest value only). Fedora's package loads `i2c-dev` and tags the buses `uaccess`, so there is no `i2c` group and no out-of-tree `ddcci` driver, which Secure Boot would refuse to load. `$mod+d d s` sets the focused monitor's scale (with a suggestion from its EDID size, about 110 logical PPI) and its place left of, right of or above the other monitor, by writing one `monitor_rule` per monitor, matched by make, model and serial, into `~/.config/mango/monitors.conf`, which MangoWC re-applies on hotplug and reloads on change. `kanshi` and `wdisplays` were declined: that file is the setting. |
| Audio, network and Bluetooth | `wiremix`, `bluetui` (v0.8.3, pinned musl binary in a Containerfile stage), `nmtui`, `nm-applet`, `nm-connection-editor` | Keyboard TUIs in a floating Ghostty popup (`org.case_os.popup`) opened from the leader menu or bar icons. `pavucontrol` and `blueman` were removed (Waybar's native Bluetooth module replaces `blueman-applet`). |
| Screenshots | `grim`, `slurp`, `swappy`, `/usr/libexec/case-os/color-picker` | Region, focused-window (via MangoWC IPC) and full-screen captures annotated in `swappy`, plus a zero-dependency colour picker (`slurp -p` + `grim` PPM + `wl-copy` + swatch notification) instead of `hyprpicker` so the Hyprland stack stays out of the image. |
| Theme | `adw-gtk3-dark`, Adwaita icons and cursor, libadwaita `blue` accent, IBM Plex, BlexMono Nerd Font | Generated from one palette (`theme/dark-modern-hc.toml`) by `build_files/gen-theme.py` and checked at build time, so Ghostty, MangoWC, waybar, swaync, gtklock and gtkgreet share the dotfiles' Dark Modern HC colours. The palette in `theme/dark-modern-hc.toml` is a copy of `~/Projects/case-osuse/theme/dark-modern-hc.toml`, so change both together. `papirus-icon-theme` was declined in favour of keeping the base Adwaita icons. Default wallpaper generated with ImageMagick (`build_files/gen-wallpaper.sh`). |
| File managers | `yazi` & `ya` (v26.9.1 musl zip in a Containerfile stage), `Thunar`, plus preview deps (`file`, `ffmpeg-free`, `7zip`, `jq`, `poppler-utils`, `fd-find`, `ripgrep`, `fzf`, `zoxide`, `ImageMagick`, `wl-clipboard`) | `yazi` in a floating Ghostty popup (`$mod+e`) is the primary keyboard file manager with image/video/PDF/archive previews; its config lives in the dotfiles, not the image. `Thunar` stays as the graphical fallback (`$mod+Shift+e`). |
| Command-line tools | `bat`, `btop`, `eza`, `fd-find`, `fzf`, `gh`, `jq`, `lazygit`, `ripgrep`, `zoxide` from Fedora; `starship` v1.28.0 as a pinned musl release in a Containerfile stage | The default tool set updates with the image. Their configs, the agent CLIs, language toolchains and servers come from the dotfiles and mise, and the dotfiles switch these tools (and `yazi`) off in mise on case-os. `starship` is not packaged in Fedora and the `atim/starship` COPR has failed every Fedora build since 1.19. `git-delta` was not added because nothing uses it. |
| Homebrew | `ublue-os/brew`'s OCI image, pinned by digest (`latest.20261213`, Homebrew 5.0.8) | The tarball, `brew-setup.service` unpacking it to `/var/home/linuxbrew` owned by the first user on the first boot, `brew-update`/`brew-upgrade` timers, `/etc/profile.d/brew.sh` (which puts brew after the system's directories in PATH). The dotfiles' Brewfile needs a Homebrew, and only root can create `/home/linuxbrew` on this system. |
| Apps | 1Password, Zen, `chezmoi`, Flathub | 1Password is installed with BlueBuild's script, into an `/opt` that is part of the image so updates reach it. Zen is installed from Flathub by `case-os-flatpaks.service` on the first boot with a network, and is the default browser. Firefox is removed. `foot`, Print Settings, Thunar's Bulk Rename and Preferences, Xfce's "Panel" and `btop` are hidden from the launcher with `NoDisplay` (`foot` stays as the `$mod+Shift+Return` fallback terminal; `xfce4-panel` stays because Thunar links its library). |
| Tooling and updates | `/usr/bin/case-os`, `case-os-groups.service`, `case-os-stage-updates.timer`, `xdg-desktop-portal-{wlr,gtk}`, `10-composefs.conf`, `mango-session.target.d/10-xdg-autostart.conf` | `case-os` CLI (`update`, `rollback`, `status`, `keys`, read-only `tpm`, `tailscale-operator`, `doctor`); `case-os-groups.service` adds wheel users to `docker` (adapted from Bluefin's `bluefin-dx-groups`); daily update staging (`bootc upgrade --quiet`, never `--apply`/auto-reboot); `xdg-desktop-portal-wlr` configured with `fuzzel --dmenu` for screen sharing in Zen; `systemd-remount-fs.service` drop-in (`ConditionPathIsReadWrite=/`) skipping remount on read-only composefs roots; XDG autostart works through a `mango-session.target` drop-in (mango starts that target itself), which is what starts 1Password `--silent`. |
| Network and containers | `tailscale`, `moby-engine`, `docker-compose` | All from Fedora's repositories. |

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

`/usr/lib/os-release` keeps `ID=fedora` and gets `VARIANT_ID=case-os`, `VARIANT="case-os"`,
`IMAGE_ID="case-os"`, and `(case-os)` in place of `(Sway Atomic)` in `VERSION`/`PRETTY_NAME`.
`/usr/share/case-os/image-info.json` holds image-name, vendor, ref, tag, base image and Fedora
version, Bluefin's format. The dotfiles detect the machine by `VARIANT_ID`.

## Layout

| Path | What it holds | Origin |
| --- | --- | --- |
| `Containerfile`, `Justfile`, `.github/workflows/`, `disk_config/disk.toml`, `image-template.env` | build, sign, and disk-image scaffolding | Universal Blue `image-template`, commit `43906e4` |
| `build_files/build.sh` | every package and service change | ours |
| `theme/dark-modern-hc.toml`, `build_files/gen-theme.py`, `build_files/gen-wallpaper.sh` | single palette source of truth, stdlib theme generator (`--check` in `build.sh`), and ImageMagick wallpaper script | ours (palette shared with dotfiles) |
| `build_files/keys.toml`, `build_files/gen-keys.py`, `build_files/mango-keys.conf` | single source of truth for keys; generates `mango-keys.conf`, `wlr-which-key/config.yaml`, and `keys.tsv` (`--check` in `build.sh`) | ours |
| `build_files/1password.sh` | 1Password install for an image-based system | BlueBuild `modules`, commit `15f6d53`, unmodified, Apache-2.0 |
| `system_files/etc/mango/`, `system_files/etc/greetd/` | session autostart, bar, login screen | ours; bar modules as MangoWC documents them |
| `system_files/usr/libexec/case-os/tpm-enroll`, `case-os-tpm-enroll.service` | automatic TPM sealing at boot | ours |
| `system_files/usr/libexec/case-os/groups`, `case-os-groups.service` | adds wheel users to the `docker` group at boot | Universal Blue `bluefin-dx-groups`, commit `86422ce`, Apache-2.0, adapted |
| `/usr/share/case-os/` | `flatpaks.txt`, `keys.tsv`, `image-info.json` | image data; the directory and `VARIANT_ID=case-os` in `/usr/lib/os-release` mark a case-os machine |
| `system_files/usr/libexec/luks-*-tpm2-autounlock.sh` | optional TPM + PIN enrolment and removal | secureblue, unmodified, Apache-2.0 header kept |
| `disk_config/iso.toml` | installer settings | shape from the template's KDE variant |

## Keys

Everything the window manager takes is on `Super`; `Alt` and `Ctrl` are left to applications.
The modifier is one variable, `mod`; a machine can change it in `/etc/mango/local.conf`.

| Key | Does |
| --- | --- |
| `Super+Return`, `Super+Shift+Return`, `Super+s` | Ghostty, foot, floating scratchpad terminal |
| `Super+e`, `Super+Shift+e` | file manager: `yazi` (floating Ghostty popup), `Thunar` (graphical fallback) |
| `Super+Space` | launcher (`fuzzel`) |
| `Super+q` | close the window |
| `Super+h/j/k/l` or arrows | focus; with `Shift`, swap with the neighbour |
| `Super+Tab`, `Super+Shift+Tab`, `Super+u` | last-used tag, last-focused window, focus urgent window |
| `Super+1..9` | show a tag; with `Shift`, send the window there |
| `Super+,` `Super+.` | focus the other monitor; with `Shift`, send the window there |
| `Super+f`, `Super+m`, `Super+Shift+Space` | fullscreen, maximise, float |
| `Super+n`, `Super+r`, `Super+-`, `Super+=` | next layout, resize mode (`h/j/k/l`, `Esc`), narrower or wider main area |
| `Super+b`, `Super+g`, `Super+Shift+r` | toggle status bar, toggle gaps, reload config |
| `Super+v`, `Print`, `Super+Print`, `Super+Ctrl+Print`, `Super+Shift+Print`, `Super+Shift+c` | clipboard history, region screenshot to clipboard, region/window/full-screen to swappy, colour picker |
| `Super+Escape` | lock |
| `Super+d` | leader popup (`wlr-which-key`) |
| `Super+/` | searchable list of every binding (generated from `keys.toml`) |

`Super+x` opens the notification centre. The bar's icons are clickable: Bluetooth, network, volume,
the bell and the power button each open their tool.

`Super+d` opens `wlr-which-key` with `a` apps (terminal, Zen, `yazi`, `Thunar`, 1Password), `v` audio, `b` Bluetooth,
`n` network, `x` notifications, `w` window list, `c` clipboard, `d` display (`b`/`B` brightness
on the focused monitor, held to repeat; `s` scale and position), `Space` launcher, `p` power (lock,
suspend, reboot, power off, log out, `m` power menu), `r` reload the config, and `Escape` to close.
`Super+/` opens a searchable list of every direct and leader binding generated from `build_files/keys.toml`.

## Build

The `Justfile` is the template's and expects podman. On a machine with only docker:

```sh
docker build --network=host -f Containerfile -t case-os:latest .
```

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

In the window, `Ctrl+Alt+G` grabs and releases the keyboard. The window needs this session's
Wayland socket and the GPU's render node, which SELinux denies a confined container, so that one
container runs with labelling off (still as the ordinary user, with no added capabilities).

The VM's user is `case`; its password and its disk passphrase are both `case-os-vm`. In the VM
the window-manager keys are on `Alt`, not `Super` (`/etc/mango/local.conf` sets `var=mod,ALT`):
the desktop the viewer runs on keeps `Super` for itself. The VM also never idle-locks. After a
rebuild, push the image again and run `sudo bootc upgrade` inside the VM.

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

## Update and roll back

```sh
case-os update          # stage the newest build (never reboots); or: sudo bootc upgrade
case-os rollback        # queue the previous image for next boot
case-os status          # booted/staged image, kernel, Secure Boot, SELinux, timer
case-os keys [filter]   # print generated keybindings
case-os tpm             # read-only LUKS + TPM seal state
case-os tailscale-operator  # let your user run tailscale without sudo (per tailscale account)
case-os doctor          # failed units, AVC denials since boot, portals, update timer
```
`case-os-stage-updates.timer` stages updates daily with `bootc upgrade --quiet` without ever
rebooting (both `bootc-fetch-apply-updates.timer` and `rpm-ostreed-automatic.timer` stay disabled).

## Not in the image yet

- Zed and the per-user tools from mise (agent CLIs, language toolchains, language servers). Those
  install per user, so they belong to the dotfiles.
- A published build. `disk_config/iso.toml` points installed machines at
  `ghcr.io/sigmabaryon/case-os:latest`; until the repository is on GitHub with the signing secret
  set, nothing is there and `bootc upgrade` has nothing to fetch.
- The user's own keymap, theme and tools. Those are dotfiles, applied with chezmoi; the image only
  carries defaults good enough for a first login.
