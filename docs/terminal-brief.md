# Brief: a better terminal on case-os

You are improving the terminal experience on case-os machines. The terminal is Ghostty, running bash
with starship, the CLI tools, yazi and herdr. Two repos share this work, and which one owns a
setting matters more than anything else here:

| Repo | Owns | Reaches the machine by |
|---|---|---|
| `~/Projects/case-os`, the bootc image (read its `README.md` first) | Ghostty's config in `/etc/skel/.config/ghostty/config.ghostty` and its theme in `/usr/share/ghostty/themes`; the default CLI tools as Fedora packages, plus starship and yazi as pinned releases (`build_files/build.sh`, `Containerfile`); `/etc/xdg` desktop config | an image build, then `bootc upgrade` |
| `~/Projects/case-osuse`, the chezmoi dotfiles (read its `CLAUDE.md` first) | `home/dot_bashrc`, `home/private_dot_config/starship.toml`, the generated palette files (`bin/gen-theme`, `theme/dark-modern-hc.toml`), yazi (`yazi/`), herdr (`herdr/`), mise tools | `chezmoi apply` |

The dotfiles serve three profiles: desktop (openSUSE with GNOME), devbox (LXC containers, no GUI)
and case-os. Anything in `dot_bashrc` or `starship.toml` has to work on all three. `CLAUDE.md`
describes "Portability" and how `_cached_init` keeps shell start-up near 0.14 s. Don't slow it down.

## The structural problem to fix first

`/etc/skel` only reaches accounts created after the image that ships it. The machines already
installed got Ghostty's config once, so no later image change to it will ever reach them. Make the
Ghostty defaults live in the image somewhere that every image update reaches. For example:
- the image ships `/usr/share/case-os/ghostty/config`;
- skel's file contains only `config-file = /usr/share/case-os/ghostty/config`, followed by a comment
  saying the user's own settings go below it;
- the image migrates existing users once, for instance through the `case-os` command or a user unit,
  and leaves any file the user has edited alone.

Check how Ghostty resolves `config-file` (relative or absolute, optional with `?`, ordering) against
the installed version (`ghostty +show-config --default --docs`). Don't rely on memory.

## What to improve

The user wants recommendations with reasons, not surveys. Choose, explain each choice in one line,
and build it.

1. **Ghostty.** Go through `ghostty +show-config --default --docs` for the installed version and pick
   what helps a keyboard-driven user on a tiling compositor. The candidates:
   - scrollback size, `mouse-hide-while-typing`, `copy-on-select`, `confirm-close-surface`;
   - inheriting the working directory, link opening, and shell-integration features (`sudo`,
     `ssh-*`);
   - a quick-terminal dropdown, only if it works on wlroots layer-shell, bound in MangoWC's keymap.
     The keymap is `build_files/keys.toml`, rendered by `build_files/gen-keys.py`, with `--check`.

   MangoWC does the tiling and herdr does the panes, so don't add Ghostty splits or tabs.
2. **bash and readline.** Ship an `~/.inputrc` from the dotfiles. Consider:
   - case-insensitive completion, a menu on ambiguous completions, coloured completion stats;
   - history settings: size, `histappend`, `erasedups`, a timestamp format, and history written as
     each command runs.
3. **fzf.** Add previews: `bat` for files, `eza --tree` for directories (`Ctrl-T`, `Alt-C`), and a
   history widget that reads well.

   The palette for fzf and the other tools is generated. `FZF_DEFAULT_OPTS` comes from
   `bin/gen-theme`, so change the generator, not its output, and run `bin/gen-theme --check`.
4. **starship.** Keep the user's plain two-line prompt as it is. Only add something with a clear gain,
   such as showing the mise environment when a project pins tools. Keep it fast.
5. **The tools themselves.** Are there one or two CLI tools that clearly earn a place? A tool everyone
   gets belongs in the image's default set; a personal one goes in mise. Ruled out already:
   - Atuin (declined in an earlier review);
   - nvim (Zed is the editor; nvim is cut on case-os);
   - zsh or fish (the shell is bash).

## Rules

- Branches:
  - In case-os, work in a worktree at `~/Projects/case-os-wt/terminal` on a new branch `terminal`,
    from the current `main`.
  - In case-osuse, use a branch `terminal`, also from `main`.
- Never push. Never merge into `main`. Claude reviews your branches and merges them.
- Commits in case-os use the repo-local noreply email. `git config user.email` must say
  `8480662+sigmabaryon@users.noreply.github.com`; check it in the worktree before the first commit.
  Never put a personal email in a case-os commit.
- No sudo on this host. Do not touch `case-os-tpm-enroll.service` or the TPM scripts.
- **The test VM is in use by another agent.** Do not start, stop or install into it. Never run
  `docker run -v ...:Z` on `.build/vm`: it relabels the running VM's disk.
- Testing:
  - Build the image with `docker build --network=host` (required on this machine) to prove it builds.
  - Test Ghostty and bash settings on this host, which has Ghostty, or in a container started from
    the built image.
  - In case-osuse, `bin/check` must pass, and changes to `dot_bashrc` must render and run on the
    devbox profile too. `CLAUDE.md` explains how to check that.
- Keep each repo's documentation in step: the case-os `README.md` tables, and case-osuse's `README.md`
  "Where things go" table and `CLAUDE.md`. Both repos write down the reason for each choice.
- Don't add anything to Noctalia or sway. The compositor is MangoWC only.

## Report

When you finish, write `docs/terminal-report.md` in the case-os worktree. It should have:
- each change, its reason, and the file it is in;
- the commits on both `terminal` branches;
- how each change was verified, with the commands run and their output;
- what you could not verify without a real session, for Claude's VM pass.
