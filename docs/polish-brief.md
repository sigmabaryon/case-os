# case-os polish brief

You are polishing **case-os**, the repo you are in (`~/Projects/case-os`). It is a bootc image built `FROM quay.io/fedora/fedora-sway-atomic:45`. It runs MangoWC behind greetd, and it is installed and working on one LXD node. `README.md` explains every layer and why it is there, so read it first. Then read `build_files/build.sh`, `build_files/mango-keys.conf` and `system_files/`.

The goal is the same system, but nicer to look at and faster to drive from the keyboard. Specifically: better aesthetics, theming, keystrokes, keybind helpers, application choices and tooling. The owner works almost entirely from the keyboard. They want things lightweight and modern, and they want fewer moving parts.

## Decided: do not reopen

- **Base and session:** Fedora Sway Atomic 45 stays the base, with no secureblue fork and no hardened_malloc. MangoWC is the only session.
- **Ruled out:** Noctalia, and anything shaped like it (no quickshell, DankMaterialShell or AGS desktop shells). Firefox: the browser is Zen (flatpak). Neovim: the editor is Zed, a per-user install that stays out of the image.
- **Security:** SELinux stays enforcing, with no permissive domains and no `setenforce 0`. Secure Boot stays on.
- **TPM unlock:** TPM-only unlock through `case-os-tpm-enroll`, sealed to PCR 7+14 and set up automatically on the first boot with a passphrase. Leave that unit, its script and the PCR choice alone unless you find a bug, and if you do, report it before changing anything.
- **Image vs dotfiles:** the image holds the system and system-wide defaults. Personal CLI tooling (shell prompt, eza, bat, atuin and the like) belongs in the dotfiles, which are not this repo. Do not add it to the image.

## Starting points (recommendations; deviate only with a stated reason)

Fedora 45 packages: fuzzel, wiremix, swappy, kanshi, wdisplays, papirus-icon-theme, wl-mirror and xdg-desktop-portal-wlr 0.9. It does **not** package: wlr-which-key, SwayOSD, ReGreet, bluetui, satty, yazi, the gtklock modules or hyprpicker.

1. **Keybind helper.** The leader legend is currently printed in waybar from mango `key_mode`s, and it is cramped.
   - Replace it with a which-key popup: **wlr-which-key** (layer-shell, menus in YAML).
   - `$mod+d` opens the menu; every chord that hangs off the leader moves into it.
   - Also add `$mod+/`: a searchable list of *every* binding, generated from the key config and not hand-copied.
   - Keep a single source of truth for keys, and make anything derived from it generated and checked.
2. **Launcher and pickers.** Replace rofi with **fuzzel**, one tool for apps, the clipboard (cliphist), the window list, the power menu if it reads better than wlogout, and Wi-Fi.
3. **Settings as keyboard TUIs in a floating Ghostty popup** (the `org.case_os.popup` window rule already exists):
   - Audio: **wiremix**. Drop pavucontrol.
   - Bluetooth: **bluetui**. Drop blueman-manager, but keep a tray indicator only if it costs nothing.
   - Network: keep nmtui unless a fuzzel Wi-Fi picker is clearly better.
4. **OSD.** wob shows a bare bar. Either theme it properly or move to **SwayOSD**, which also gives icons and caps-lock feedback. Pick one.
5. **Login and lock.**
   - Login: make gtkgreet look deliberate, or move to **ReGreet** if it builds cleanly.
   - Lock: give the gtklock lock screen a clock and date and a user/avatar line, and a battery and media line when present.
   - Screensaver: keep the idle-hide clock.
6. **Screenshots.** grim + slurp, then **swappy** for annotation. Bind region, window and full-screen captures. Add a colour picker if one can be had without the Hyprland stack.
7. **Theming from one palette.** Today every component carries hand-picked hex values from "Dark Modern HC".
   - Build a palette file plus a small Python generator (stdlib only), run in `build.sh`. It renders the colours for waybar, swaync, gtklock, the greeter, fuzzel, the OSD, mango borders, Ghostty, wlr-which-key and wlogout.
   - Give it a `--check`, and mark every generated file as generated in its header. The owner's dotfiles already work this way (`theme/dark-modern-hc.toml` and `bin/gen-theme` in `~/Projects/case-osuse`; read them, do not edit them). Reuse that palette so the desktop and the terminal agree.
   - Consider the Papirus-Dark icons, a libadwaita accent colour in dconf, and a better default wallpaper made with ImageMagick (no stock art).
8. **Waybar.** Tighten it: consistent pills, sensible click actions that open the TUIs above, and nothing that duplicates the which-key popup.
9. **Keystrokes.** Review `mango-keys.conf` against what MangoWC 0.19 offers. Likely gaps:
   - a scratchpad terminal
   - focus the last-used tag (`$mod+Tab`)
   - a resize mode
   - focus the urgent window
   - toggle the bar
   - toggle gaps
   - the screenshot set

   Keep the vim-style directions and the `$mod` variable. The VM runs with `$mod` = Alt.
10. **Tooling.**
    - A `case-os` command, in the spirit of Universal Blue's `ujust`, covering `update`, `rollback`, `status`, `keys`, `tpm` (seal state, read-only) and `doctor` (failed units, AVC denials since boot, portals).
    - Updates: `bootc-fetch-apply-updates.timer` and `rpm-ostreed-automatic.timer` are both disabled. Add a timer that *stages* updates without rebooting; the node is a remote desktop and must never reboot itself.
    - Check that the portals are right for MangoWC (wlr for screenshot/screencast, gtk for file chooser), so screen sharing works in Zen.
    - Find out why `systemd-remount-fs.service` fails on every boot.
11. **File managers (decided: yazi + Thunar).**
    - Add **yazi**. Fedora 45 doesn't package it, so install a pinned GitHub release in a build stage and check its sha256.
    - Bind it to `$mod+e`, running in the floating Ghostty popup.
    - Ship a default config in `/etc/skel` or yazi's system config path. Check in the VM that image previews render in Ghostty.
    - Keep Thunar as the graphical fallback on `$mod+Shift+e`.
    - Make sure the which-key menu, the keys cheatsheet and the README all list both.

Prefer, in order: a Fedora package, then an official or long-lived COPR (disable it again after installing, as `build.sh` does for Ghostty), then a pinned upstream release built or fetched in a separate Containerfile stage and verified by checksum. Never `curl | sh`. Every package you add, remove or build must be listed in the README with one line on why.

## Build and test loop (this laptop: docker, not podman; docker's bridge has no route, so always use `--network=host`)

```sh
docker build --network=host -t case-os:latest .
docker tag case-os:latest localhost:5000/case-os:latest && docker push localhost:5000/case-os:latest
vm/vm start vnc          # headless; vm/vm screenshot writes .build/vm/screen.png
vm/vm serial '…'         # root shell lines on the guest's serial console; log in .build/vm/serial-run.log
# in the guest: bootc upgrade && reboot, which pulls from the registry above
vm/vm key …  /  vm/vm type …   # drive the session (type: lower-case, digits, '-')
```

The registry container `case-os-registry` and the VM `case-os-vm` already exist. `vm/vm install` reinstalls from scratch: it wipes the VM disk and takes about 3 minutes. The VM disk passphrase and the user `case`'s password are both `case-os-vm`.

## Rules

- Before changing anything, run `git log`. If there are no commits, commit the current tree as `baseline: installed and working on the LXD node`. Then work on a branch `polish`, one commit per numbered item, each message saying what changed and why. Do not push: there is no remote.
- **On the host:** no `sudo` and no system changes. Do not touch `~/Projects/case-osuse`. Never mount `.build/vm` into a container with `:Z`; the relabel cuts the running VM off from its disk.
- **In the guest:** after each item:
  - `bootc container lint` passes in the build;
  - `ausearch -m avc -ts boot` shows nothing new;
  - `systemctl --failed` shows nothing new;
  - take one screenshot of the thing you changed.
- Verify each thing once in the VM and move on. No measurement campaigns, no rehearsals.
- A fix that needs a reboot of the real node, a firmware change or anything to do with disk unlock: stop and write it down instead.
- Keep the README's style: what each piece is and why it is there, including what was rejected.

## Done means

Every numbered item is landed or explicitly declined with a reason. The image is pushed to `localhost:5000/case-os:latest` and booted in the VM with no new denials or failed units. Finally, rebuild `output/case-os.iso`.

The README's ISO section is out of date. bootc-image-builder cannot run under docker here (`--privileged` fails on `/dev/accel`), so the current ISO was built **inside the test VM**, which has podman and sudo. Turn these steps into a committed `vm/build-iso`, and document it in the README:

1. Copy `disk_config/iso.toml` and a build script into `.build/vm/share`, which the guest sees as `/mnt/share`.
2. In the guest, as root, copy the script to `/var/tmp` first. SELinux refuses exec from the 9p share for a systemd unit.
3. Run it with `systemd-run` so it survives the serial session. It runs `podman pull --tls-verify=false 10.0.2.2:5000/case-os:latest`, then `podman run --rm --privileged --security-opt label=type:unconfined_t -v <work>/config.toml:/config.toml:ro -v <work>/output:/output -v /var/lib/containers/storage:/var/lib/containers/storage quay.io/centos-bootc/bootc-image-builder:latest --type anaconda-iso --rootfs btrfs --use-librepo=True 10.0.2.2:5000/case-os:latest`.
4. Copy the ISO back to `/mnt/share` as `.part`, then rename it.
5. On the host, move it to `output/case-os.iso` and write `case-os.iso.sha256`.

The whole build takes 10–15 minutes.

Last, reply with:
- one line per item;
- the packages added and removed;
- the screenshots;
- what you could not verify in a VM: real Bluetooth, real Wi-Fi, the battery, multiple monitors, the TPM.
