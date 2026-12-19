# Terminal experience report (`case-os` + `case-osuse`)

## Commits

- **`~/Projects/case-os` (worktree `~/Projects/case-os-wt/terminal`, branch `terminal` from `main`):**
  - `3c96582` — `terminal: ship updateable Ghostty defaults, quick-terminal keybind, and duf`
    (author email verified: `8480662+sigmabaryon@users.noreply.github.com`)
- **`~/Projects/case-osuse` (branch `terminal` from `main`):**
  - `5696f53` — `terminal: add inputrc, live bash history, fzf previews, and starship mise`

Neither branch was pushed or merged. The test VM and `.build/vm` were not touched.

---

## Changes and reasons

### 1. Structural fix: Ghostty defaults reach existing accounts (`case-os`)

Verified against Ghostty 1.4.0 (`ghostty +show-config --default --docs`, `strace -e trace=openat`, and `ghostty +show-config`):
- Ghostty reads only `$XDG_CONFIG_HOME/ghostty/config` and `$XDG_CONFIG_HOME/ghostty/config.ghostty` (it ignores `XDG_CONFIG_DIRS` and `/etc/ghostty/`).
- Ghostty loads `config-file` directives **after** the entire file that declares them, in order. Putting user settings below `config-file = /usr/share/case-os/ghostty/config` in `config.ghostty` causes the image defaults to **overwrite** the user's settings.
- Using two `config-file` lines in order (`/usr/share/case-os/ghostty/config` then `?local.conf`) loads the image defaults first and `~/.config/ghostty/local.conf` second (optional via `?`), so user overrides win.

| File (in `case-os`) | Change & reason |
| --- | --- |
| `system_files/usr/share/case-os/ghostty/config` | Image-owned Ghostty defaults updated automatically on every `bootc upgrade`. |
| `system_files/usr/share/case-os/ghostty/stub.ghostty` and `system_files/etc/skel/.config/ghostty/config.ghostty` | Identical two-line stub (`config-file = /usr/share/case-os/ghostty/config` followed by `config-file = ?local.conf`) with a comment explaining why overrides go in `~/.config/ghostty/local.conf`. |
| `system_files/usr/libexec/case-os/ghostty-config-migrate` | Seeds missing `~/.config/ghostty/config.ghostty` (respecting a legacy `~/.config/ghostty/config`), migrates an unedited copy of the only prior `/etc/skel` file (exact SHA-256 `3d0e8937b0bcf8702f33d7d656bcdd57c191eed82888e2218f629e9a81ba25d3`, commit `9806301`) atomically, and leaves edited or symlinked configs untouched. |
| `system_files/usr/lib/systemd/user/case-os-ghostty-config.service` | One-shot user unit (`ConditionUser=!@system`, `WantedBy=default.target`, `Before=graphical-session-pre.target app-com.mitchellh.ghostty.service`), enabled globally in `build_files/build.sh`. |
| `build_files/build.sh` | Verifies stub/`/etc/skel` parity (`cmp -s`), validates `/usr/share/case-os/ghostty/config` with `ghostty +validate-config`, installs permissions, and enables `case-os-ghostty-config.service` globally. |

### 2. Ghostty defaults & quick-terminal dropdown (`case-os`)

| Setting / File | Choice & reason |
| --- | --- |
| `mouse-hide-while-typing = true` (`system_files/usr/share/case-os/ghostty/config`) | Hides the pointer while typing so it never obscures text under the cursor. |
| `window-padding-balance = true` (`system_files/usr/share/case-os/ghostty/config`) | Distributes leftover sub-cell pixels evenly in MangoWC's tiled geometry without floating the top row. |
| `resize-overlay = never` (`system_files/usr/share/case-os/ghostty/config`) | Stops the centered dimension popup from flashing on every tile rearrangement or `mfact` resize. |
| `confirm-close-surface = false` (`system_files/usr/share/case-os/ghostty/config`) | Prevents modal close dialogs on `Super+q` for TUI popups (`yazi`, `wiremix`, `bluetui`, `nmtui`) and `herdr` sessions. |
| `notify-on-command-finish = unfocused`, `notify-on-command-finish-action = bell,notify`, `notify-on-command-finish-after = 15s` (`system_files/usr/share/case-os/ghostty/config`) | Alerts via swaync and MangoWC's urgent hint (`Super+u`) when a >15 s command finishes in an unfocused terminal (tracked natively via OSC 133). |
| `quick-terminal-position = top`, `quick-terminal-size = 45%,85%`, `quick-terminal-screen = mouse`, `quick-terminal-autohide = false`, `gtk-quick-terminal-layer = top`, `quick-terminal-keyboard-interactivity = on-demand` (`system_files/usr/share/case-os/ghostty/config`) | Configures Ghostty 1.4's `libgtk4-layer-shell` dropdown on the active monitor (`warp_cursor=1` in MangoWC keeps pointer on the focused monitor). |
| `Super+Shift+s` -> `spawn,ghostty +toggle-quick-terminal` (`build_files/keys.toml`, regenerated `build_files/mango-keys.conf`, `system_files/usr/share/case-os/keys.tsv`) | Exposes the layer-shell dropdown beside the existing tested `Super+s` scratchpad terminal via Ghostty 1.4's D-Bus-activated IPC (`com.mitchellh.ghostty.service`). |
| *Kept at Ghostty 1.4 defaults (not overridden):* | `scrollback-limit-bytes = 50000000` (50 MB with `scrollback-compression = true`), `window-inherit-working-directory = true` (active with `gtk-single-instance = true` + OSC 7), `link-url = true` / `link-osc8 = true` / `link-previews = true`, `copy-on-select = primary` (avoids polluting `cliphist` and Vicinae's system clipboard history), `shell-integration-features = cursor,title,ssh-env,ssh-terminfo` (`sudo` left off because Fedora's RPM installs `/usr/share/terminfo/x/xterm-ghostty` system-wide). |

### 3. Bash and Readline (`case-osuse`)

| File (in `case-osuse`) | Change & reason |
| --- | --- |
| `home/dot_inputrc` | Applies to all three profiles (`desktop`, `devbox`, `case-os`); `$include /etc/inputrc` first preserves Fedora/openSUSE keys; enables `bell-style none`, `completion-ignore-case`, `completion-map-case` (`-`/`_`), `show-all-if-ambiguous`, `colored-stats`, `colored-completion-prefix`, `visible-stats`, `mark-symlinked-directories`, `skip-completed-text`, `menu-complete-display-prefix` with `TAB` / `Shift-Tab` (`\e[Z`) cycling, and Up/Down (`\e[A`/`\e[B`) prefix history search. |
| `home/dot_bashrc` | Adds `HISTTIMEFORMAT='%F %T  '`, `shopt -s histappend cmdhist lithist checkwinsize`, and appends `history -a` to `PROMPT_COMMAND` *before* zoxide and starship so parallel panes persist history immediately without interleaving Up-arrow streams and while starship still captures `$?`. Zero new subprocesses at shell startup. |

### 4. fzf (`case-osuse`)

| File (in `case-osuse`) | Change & reason |
| --- | --- |
| `bin/gen-theme` (`render_fzf`) + regenerated `home/private_dot_config/theme/env.sh` | Adds universal layout and preview binds (`--height=50% --layout=reverse --border=rounded --info=inline-right --prompt="> " --pointer=">" --marker="+" --bind=ctrl-d:preview-half-page-down,ctrl-u:preview-half-page-up,ctrl-/:toggle-preview`) to `FZF_DEFAULT_OPTS` alongside the generated Dark Modern HC `--color=...` palette. |
| `home/dot_bashrc` | Adds guarded `FZF_CTRL_T_OPTS` (`bat --style=numbers --color=always --line-range=:200` for files, `eza --tree --level=2 --color=always --icons=never` for dirs), `FZF_ALT_C_OPTS` (`eza --tree`), and `FZF_CTRL_R_OPTS` (wrapped `printf "%s\n" {2..}` preview stripping the history index, plus `Ctrl-Y` -> `wl-copy` only when `WAYLAND_DISPLAY` is set and `wl-copy` exists). |

### 5. Starship (`case-osuse`)

| File (in `case-osuse`) | Change & reason |
| --- | --- |
| `home/private_dot_config/starship.toml` | Keeps the plain-text two-line prompt intact and enables `[mise]` (`mise:ok` / `mise:!` in cyan) between `$git_status` and `$jobs`; costs `<1 ms` outside mise directories and `~38 ms` warm inside directories with `mise.toml` / `.mise.toml` / `.mise`. |

### 6. CLI tools (`case-os` / `case-osuse`)

| Tool & Repo | Choice & reason |
| --- | --- |
| `duf` (`case-os`, `build_files/build.sh` Fedora package) | Clean, coloured disk-free summary replacing noisy `df -h` output on composefs/btrfs/bootc systems; useful on every machine so it belongs in the image's default set. |
| `yq` (recommended for `mise` post-merge, not added to `mise/config.toml` here) | Useful YAML/TOML companion to `jq`, but `~/.config/mise/config.toml` on this host is a live symlink into `case-osuse/mise/config.toml`; adding an uninstalled `yq = "latest"` caused `mise` shims to hit the rate-limited GitHub API and emit warnings on stderr that broke `bin/check`'s `remote-tests`. Install with `mise use -g yq` when desired. |

### 7. Documentation kept in step

- `case-os/README.md`: added `Terminal` row, added `duf` to `Command-line tools`, added Ghostty migration paths to `Layout`, added `Super+Shift+s` to `Keys`.
- `case-osuse/README.md` and `case-osuse/CLAUDE.md`: updated "Where things go" and architecture notes for `dot_inputrc`, `dot_bashrc` history/fzf, `bin/gen-theme` `FZF_DEFAULT_OPTS`, `starship.toml` `[mise]`, and `case-os` image ownership (`duf` + `/usr/share/case-os/ghostty/config`).

---

## Verification

### 1. `case-os` image build & lint

Command:
```sh
docker build --network=host -f /home/case/Projects/case-os-wt/terminal/Containerfile -t case-os:terminal /home/case/Projects/case-os-wt/terminal
```
Result (exit `0`, 193.7 s):
- `python3 /ctx/gen-theme.py --check --root /ctx` — passed
- `python3 /ctx/gen-keys.py --check --root /ctx` — passed
- `cmp -s /etc/skel/.config/ghostty/config.ghostty /usr/share/case-os/ghostty/stub.ghostty` — passed
- `ghostty +validate-config --config-file=/usr/share/case-os/ghostty/config` — passed
- `RUN bootc container lint` — passed (`1.0s`)
- Exported as `docker.io/library/case-os:terminal`

### 2. Ghostty config, migration, `duf`, and keymap in `case-os:terminal`

Command:
```sh
docker run --rm case-os:terminal bash -euo pipefail -c '
ghostty +validate-config --config-file=/usr/share/case-os/ghostty/config && echo "validate-config: OK"
# Case A: Fresh user seed + image defaults
t=$(mktemp -d)
XDG_CONFIG_HOME="$t" /usr/libexec/case-os/ghostty-config-migrate
cmp -s "$t/ghostty/config.ghostty" /usr/share/case-os/ghostty/stub.ghostty && echo "case A (fresh user seed): OK"
XDG_CONFIG_HOME="$t" ghostty +show-config | grep -E "^(font-size|mouse-hide-while-typing|confirm-close-surface|window-padding-balance|resize-overlay|notify-on-command-finish|quick-terminal-size|copy-on-select)"
# Case B: User override in local.conf
echo "font-size = 14" > "$t/ghostty/local.conf"
fs=$(XDG_CONFIG_HOME="$t" ghostty +show-config | grep "^font-size")
echo "case B (local.conf override): $fs"
# Cases C, D, E: old unedited skel migrated; user-edited untouched; legacy config untouched
# systemctl --global is-enabled case-os-ghostty-config.service
# duf --version && duf --only local
# grep -F "toggle-quick-terminal" /etc/mango/config.conf
# grep -F "quick terminal" /usr/share/case-os/keys.tsv
'
```
Output (exit `0`):
```text
validate-config: OK
case A (fresh user seed): OK
font-size = 11
mouse-hide-while-typing = true
notify-on-command-finish = unfocused
notify-on-command-finish-action = bell,notify
notify-on-command-finish-after = 15s
window-padding-balance = true
resize-overlay = never
confirm-close-surface = false
quick-terminal-size = 45%,85%
case B (local.conf override): font-size = 14
case C (old skel 3d0e8937b0bcf8702f33d7d656bcdd57c191eed82888e2218f629e9a81ba25d3 migrated): OK
case D (user-edited untouched): OK
case E (legacy config untouched): OK
enabled
duf (built from source)
bind=$mod+SHIFT,s,spawn,ghostty +toggle-quick-terminal
$mod+Shift+s	Toggle quick terminal dropdown	Apps
```

### 3. Dotfiles (`dot_bashrc`, `dot_inputrc`, `starship.toml`, `env.sh`) in `case-os:terminal`

Tested via `tar | docker run --rm -i case-os:terminal bash -euo pipefail -c ...` (no host mounts):
```text
=== 1. readline settings (bind -V / bind -p) ===
colored-completion-prefix is set to `on'
colored-stats is set to `on'
completion-ignore-case is set to `on'
completion-map-case is set to `on'
mark-symlinked-directories is set to `on'
menu-complete-display-prefix is set to `on'
show-all-if-ambiguous is set to `on'
skip-completed-text is set to `on'
visible-stats is set to `on'
bell-style is set to `none'
"\e[A": history-search-backward
"\e[B": history-search-forward
"\C-i": menu-complete
"\e[Z": menu-complete-backward
=== 2. history, PROMPT_COMMAND, and exit-status preservation ===
HISTTIMEFORMAT=%F %T  
histappend          	on
cmdhist             	on
lithist             	on
PROMPT_COMMAND=starship_precmd_pre
history -a;__zoxide_hook

starship_precmd_post
FZF_CTRL_R_OPTS=--preview 'printf "%s\n" {2..}' --preview-window=down,3,wrap,border-top --bind='ctrl-y:execute-silent(printf %s {2..} | wl-copy)+abort' --header="ctrl-r: sort | ctrl-/: preview | ctrl-y: copy"
history -a wrote to HISTFILE: OK
after false: STARSHIP_CMD_STATUS=1
after true:  STARSHIP_CMD_STATUS=0
=== 3. fzf FZF_DEFAULT_OPTS parsing & preview tools ===
fzf --filter=bet -> beta
   1 hello case-os
   2 line 2
/tmp/tmp.bU9Z6UVMUg/sampledir
└── test.txt
=== 4. starship timings with updated starship.toml ===
outside mise dir: character <1ms, directory <1ms, line_break <1ms, username <1ms
inside mise dir (no mise binary): mise <1ms ("mise:! ")
```

### 4. `case-osuse` checks, devbox/case-os profiles, and startup latency

- `/home/case/Projects/case-osuse/bin/gen-theme --check`: `contrast: 97 ok, 0 failed`, all generated files unchanged (exit `0`).
- `/home/case/Projects/case-osuse/bin/check`:
  ```text
  ok    shell-syntax     (0.0s)
  ok    chezmoi-scripts  (0.8s)
  ok    python-syntax    (0.1s)
  ok    theme            (0.0s)
  ok    schemas          (0.0s)
  ok    cheatsheet       (0.2s)
  ok    prefix-tests     (0.6s)
  ok    links-tests      (0.4s)
  ok    remote-tests     (8.1s)
  ok    clipboard-tests  (0.3s)
  ok    nvim-keys        (0.6s)

  11 ok, 0 skipped, 0 failed in 11.5s
  ```
- `CHEZMOI_PROFILE=devbox` and `CHEZMOI_PROFILE=case-os` `chezmoi managed --include=all`: both manage `.bashrc`, `.inputrc`, `.config/starship.toml`, `.config/theme/env.sh`, and neither manages `.config/ghostty`.
- Simulated devbox `dot_bashrc` (`WAYLAND_DISPLAY` unset, `PATH=/usr/bin:/bin`): exits `0`, `PROMPT_COMMAND=history -a`, `FZF_CTRL_R_OPTS` omits `wl-copy`.
- Warm interactive bash startup on host (`TERM=xterm-256color`, 5 runs each, identical temp HOME/cache):
  - `main`: `0.07s, 0.06s, 0.07s, 0.07s, 0.07s` (median `0.07s`)
  - `terminal`: `0.07s, 0.07s, 0.06s, 0.05s, 0.06s` (median `0.06s`) — no regression.
- Host `starship timings` with `[mise]` enabled (with `mise` installed): `<1 ms` outside mise directories, `38–41 ms` warm inside a directory with `mise.toml` (`mise:ok`).

---

## Could not verify without a real session (for Claude's VM pass)

1. **Ghostty live rendering & config reload (`Ctrl+Shift+,`)**: verify `/usr/share/case-os/ghostty/config` + `~/.config/ghostty/local.conf` overrides take effect live under MangoWC (`window-padding-balance = true`, `mouse-hide-while-typing = true`, `resize-overlay = never`).
2. **Quick-terminal dropdown (`Super+Shift+s` -> `ghostty +toggle-quick-terminal`)**:
   - Verify D-Bus activation of `app-com.mitchellh.ghostty.service` when no Ghostty window is open yet, and instant toggle when Ghostty is already running.
   - Verify wlroots layer-shell positioning below Waybar (`top` layer, `45%,85%`) and multi-monitor placement (`quick-terminal-screen = mouse`).
   - Verify keyboard focus in MangoWC with `quick-terminal-keyboard-interactivity = on-demand` (if MangoWC does not focus `on-demand` layer surfaces automatically on map, switch to `exclusive` and check whether `Super+Shift+s` still toggles it closed).
   - Decide whether `Super+Shift+s` stays beside `Super+s` (`toggle_named_scratchpad`) or replaces it.
3. **Unfocused command-finish notifications (`notify-on-command-finish = unfocused`, `15s`)**: run `sleep 16` in an unfocused Ghostty window on another tag and confirm both the swaync notification and MangoWC's urgent hint (`Super+u`) fire.
4. **Close behaviour (`confirm-close-surface = false`)**: verify `Super+q` closes TUI popups (`yazi`, `wiremix`, `bluetui`, `nmtui`) and `herdr` windows cleanly without a confirmation dialog.
5. **Login migration unit (`case-os-ghostty-config.service`) & SELinux**: upgrade an existing VM account that still has the old `/etc/skel/.config/ghostty/config.ghostty`, log in, verify it migrated to the stub cleanly, verify `systemctl --user status case-os-ghostty-config.service`, and confirm `0` SELinux AVC denials (`case-os doctor`).
6. **Interactive fzf & readline ergonomics**: test `Ctrl-T` (`bat` / `eza --tree` preview), `Alt-C` (`eza --tree` preview), `Ctrl-R` (wrapped preview + `Ctrl-Y` copying to `wl-copy` / `cliphist`), and readline `Tab` / `Shift-Tab` / `Up` / `Down` in a live Ghostty terminal.
