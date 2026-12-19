# Named zz- so it sorts after Fedora's colorls.sh, which otherwise redefines ls and ll unconditionally.
# case-os's default interactive shell setup: prompt (starship), directory jumping (zoxide),
# search (fzf), listing aliases (eza) and man page pager (bat). Fedora's /etc/profile sources
# this for login shells and /etc/bashrc for interactive non-login shells.
# Set CASE_OS_SHELL=off to skip it (the owner's dotfiles do, since they configure all of this
# themselves); an account's own ~/.bashrc or ~/.config/starship.toml (or STARSHIP_CONFIG) wins.

[ -n "${BASH_VERSION:-}" ] || return 0
case $- in
    *i*) ;;
    *) return 0 ;;
esac
[ "${CASE_OS_SHELL:-}" = off ] && return 0
[ -n "${_CASE_OS_SHELL_LOADED:-}" ] && return 0
_CASE_OS_SHELL_LOADED=1

if command -v starship >/dev/null 2>&1; then
    if [ -z "${STARSHIP_CONFIG:-}" ] && [ ! -e ~/.config/starship.toml ]; then
        export STARSHIP_CONFIG=/usr/share/case-os/starship.toml
    fi
    eval "$(starship init bash --print-full-init)"
fi

if command -v zoxide >/dev/null 2>&1; then
    eval "$(zoxide init bash)"
fi

if command -v fzf >/dev/null 2>&1; then
    eval "$(fzf --bash)"
    if command -v fd >/dev/null 2>&1; then
        export FZF_DEFAULT_COMMAND='fd --type f --hidden --exclude .git'
        export FZF_CTRL_T_COMMAND='fd --type f --hidden --exclude .git'
        export FZF_ALT_C_COMMAND='fd --type d --hidden --exclude .git'
    fi
fi

if command -v eza >/dev/null 2>&1; then
    alias ls='eza --group-directories-first'
    alias ll='eza -l --git --group-directories-first'
    alias la='eza -la --git --group-directories-first'
    alias lt='eza --tree --level=2 --group-directories-first'
fi

if command -v bat >/dev/null 2>&1; then
    if [ -z "${MANPAGER+x}" ]; then
        export MANPAGER="sh -c 'col -bx | bat -l man -p'"
        export MANROFFOPT=-c
    fi
fi
