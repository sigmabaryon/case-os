# Named zz- so it sorts after Fedora's colorls.sh, which otherwise redefines ls and ll unconditionally.
# Top block: environment-variable defaults for bat, eza, lazygit, ripgrep and readline in every
# POSIX shell, interactive or not. Interactive bash part below: colour variables (sourced from
# /usr/share/case-os/theme/env.sh), prompt (starship), directory jumping (zoxide), search (fzf),
# listing aliases (eza) and man page pager (bat). Fedora's /etc/profile sources this for login
# shells and /etc/bashrc for interactive non-login shells. Set CASE_OS_SHELL=off to skip the
# interactive part (the owner's dotfiles do, since they configure all of this themselves); a
# user's own file or variable value always wins over an image default, as does their own
# ~/.bashrc or ~/.config/starship.toml (or STARSHIP_CONFIG).

# Environment defaults for CLI tools, re-decided in every POSIX shell (interactive or not):
# each variable points into /usr/share/case-os/ only while the account has no file of its own
# (rule 1), and only a value that is the image's own is changed — any other value is the user's
# and is left alone (rule 2). Nothing is written to a user's files (rule 3), and the tests are
# only [ -e ] and assignments, with no subprocesses (rule 4).
_case_os_cfg=${XDG_CONFIG_HOME:-$HOME/.config}
_case_os_default() {    # $1 variable, $2 image value, remaining: user files that turn it off
    _case_os_n=$1 _case_os_v=$2
    shift 2
    _case_os_off=
    for _case_os_f in "$@"; do [ -e "$_case_os_f" ] && _case_os_off=1; done
    _case_os_set=
    _case_os_cur=
    eval "_case_os_set=\${$_case_os_n+x} _case_os_cur=\${$_case_os_n-}"
    if [ -n "$_case_os_off" ]; then
        [ -n "$_case_os_set" ] && [ "$_case_os_cur" = "$_case_os_v" ] && eval "unset $_case_os_n"
    elif [ -z "$_case_os_set" ] || [ "$_case_os_cur" = "$_case_os_v" ]; then
        eval "$_case_os_n=\$_case_os_v; export $_case_os_n"
    fi
}
_case_os_default BAT_CONFIG_PATH /usr/share/case-os/bat/config "$_case_os_cfg/bat/config"
_case_os_default BAT_CACHE_PATH /usr/share/case-os/bat/cache "$_case_os_cfg/bat/themes" "$_case_os_cfg/bat/syntaxes"
_case_os_default EZA_CONFIG_DIR /usr/share/case-os/eza "$_case_os_cfg/eza/theme.yml"
_case_os_default INPUTRC /usr/share/case-os/inputrc "$HOME/.inputrc"

_case_os_rg=$_case_os_cfg/ripgrep/config
[ -e "$_case_os_rg" ] || _case_os_rg=/usr/share/case-os/ripgrep/config
if [ -z "${RIPGREP_CONFIG_PATH+x}" ] || [ "$RIPGREP_CONFIG_PATH" = /usr/share/case-os/ripgrep/config ] \
    || [ "$RIPGREP_CONFIG_PATH" = "$_case_os_cfg/ripgrep/config" ]; then
    RIPGREP_CONFIG_PATH=$_case_os_rg
    export RIPGREP_CONFIG_PATH
fi

if [ -e "$_case_os_cfg/lazygit/config.yml" ]; then
    _case_os_lg="/usr/share/case-os/lazygit/config.yml,$_case_os_cfg/lazygit/config.yml"
else
    _case_os_lg=/usr/share/case-os/lazygit/config.yml
fi
if [ -z "${LG_CONFIG_FILE+x}" ] || [ "$LG_CONFIG_FILE" = /usr/share/case-os/lazygit/config.yml ] \
    || [ "$LG_CONFIG_FILE" = "/usr/share/case-os/lazygit/config.yml,$_case_os_cfg/lazygit/config.yml" ]; then
    LG_CONFIG_FILE=$_case_os_lg
    export LG_CONFIG_FILE
fi

unset _case_os_cfg _case_os_n _case_os_v _case_os_off _case_os_f _case_os_set _case_os_cur _case_os_rg _case_os_lg
unset -f _case_os_default

[ -n "${BASH_VERSION:-}" ] || return 0
case $- in
    *i*) ;;
    *) return 0 ;;
esac
[ "${CASE_OS_SHELL:-}" = off ] && return 0
[ -n "${_CASE_OS_SHELL_LOADED:-}" ] && return 0
_CASE_OS_SHELL_LOADED=1

[ -r /usr/share/case-os/theme/env.sh ] && . /usr/share/case-os/theme/env.sh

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
