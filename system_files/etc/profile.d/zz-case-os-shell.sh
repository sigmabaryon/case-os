# Named zz- so it sorts after Fedora's colorls.sh, which otherwise redefines ls and ll unconditionally.
# Top block: environment-variable defaults for bat, eza, lazygit, ripgrep, yazi and readline in every
# POSIX shell, interactive or not. Interactive bash part below: colour variables (sourced from
# /usr/share/case-os/theme/env.sh), mise when present, history, fzf with previews, zoxide, starship
# prompt, eza aliases, lazygit/chezmoi aliases, y (yazi), man page pager (bat), and EDITOR (Zed) in
# a graphical session. The tools' init text is cached under ~/.cache/case-os/bash/. Fedora's
# /etc/profile sources this for login shells and /etc/bashrc for interactive non-login shells.
# CASE_OS_SHELL=off skips the interactive part only; the config-file defaults at the top still
# apply, because they are what keep a user's own file in charge. Anything a user's ~/.bashrc sets
# after /etc/bashrc wins, as does their own ~/.config/starship.toml (or STARSHIP_CONFIG).

# Environment defaults for CLI tools (bat, eza, lazygit, ripgrep, yazi and readline), re-decided in every POSIX shell (interactive or not):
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
_case_os_default YAZI_CONFIG_HOME /usr/share/case-os/yazi "$_case_os_cfg/yazi"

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

# Cache a tool's eval text under ~/.cache/case-os/bash/NAME.sh and source it. The warm path uses
# only builtins; the header carries the binary path, its arguments and the build-time stamp for
# /usr binaries (whose ostree mtimes are all 0).
_case_os_cached_init() {
    local name=$1 cmd=$2
    shift 2
    local bin='' d='' arg='' stamp='' expected='' header='' stale='' out=''
    local dir=${XDG_CACHE_HOME:-$HOME/.cache}/case-os/bash
    local cache=$dir/$name.sh
    if [[ $cmd == */* ]]; then
        [[ -x $cmd ]] || return 0
        bin=$cmd
    else
        command -v -- "$cmd" >/dev/null 2>&1 || return 0
        local oldifs=$IFS
        IFS=:
        for d in ${PATH:-/usr/bin:/bin}; do
            [[ -n $d ]] || d=.
            if [[ -x $d/$cmd && ! -d $d/$cmd ]]; then
                bin=$d/$cmd
                break
            fi
        done
        IFS=$oldifs
        [[ -n $bin ]] || return 0
    fi
    if [[ $bin == /usr/* ]]; then
        [[ -r /usr/share/case-os/shell-init.stamp ]] &&
            read -r stamp < /usr/share/case-os/shell-init.stamp
    fi
    expected="# $bin"
    for arg in "$@"; do
        expected+=" $arg"
    done
    [[ -n $stamp ]] && expected+=" $stamp"
    [[ -s $cache ]] || stale=1
    if [[ -z $stale ]]; then
        IFS= read -r header < "$cache" || header=
        [[ $header == "$expected" ]] || stale=1
    fi
    if [[ -z $stale && $bin != /usr/* && $bin -nt $cache ]]; then
        stale=1
    fi
    if [[ -z $stale ]]; then
        # shellcheck disable=SC1090
        . "$cache"
        return 0
    fi
    local tmp="$cache.$$"
    if ! out=$("$cmd" "$@"); then
        rm -f -- "$tmp" 2>/dev/null
        return 0
    fi
    if ! mkdir -p -- "$dir" 2>/dev/null; then
        eval "$out"
        return 0
    fi
    if printf '%s\n%s\n' "$expected" "$out" > "$tmp" 2>/dev/null &&
        mv -f -- "$tmp" "$cache" 2>/dev/null; then
        # shellcheck disable=SC1090
        . "$cache"
    else
        rm -f -- "$tmp" 2>/dev/null
        eval "$out"
    fi
}

_case_os_mise=
if command -v mise >/dev/null 2>&1; then
    _case_os_mise=mise
elif [[ -x $HOME/.local/bin/mise ]]; then
    _case_os_mise=$HOME/.local/bin/mise
fi
if [[ -n $_case_os_mise ]]; then
    _case_os_cached_init mise "$_case_os_mise" activate bash
    _case_os_cached_init mise-completion "$_case_os_mise" completion bash --include-bash-completion-lib
fi
unset _case_os_mise

HISTSIZE=100000
HISTFILESIZE=200000
HISTCONTROL=ignoreboth:erasedups
HISTTIMEFORMAT='%F %T  '
shopt -s histappend cmdhist lithist checkwinsize

if [[ "${PROMPT_COMMAND[*]:-}" != *"history -a"* ]]; then
    if [[ ${PROMPT_COMMAND@a} == *a* ]]; then
        PROMPT_COMMAND+=("history -a")
    else
        # shellcheck disable=SC2178
        PROMPT_COMMAND="${PROMPT_COMMAND:+${PROMPT_COMMAND%;}; }history -a"
    fi
fi

if command -v fzf >/dev/null 2>&1; then
    _case_os_cached_init fzf fzf --bash
    if command -v fd >/dev/null 2>&1; then
        export FZF_DEFAULT_COMMAND='fd --type f --hidden --exclude .git'
        export FZF_CTRL_T_COMMAND='fd --type f --hidden --exclude .git'
        export FZF_ALT_C_COMMAND='fd --type d --hidden --exclude .git'
    fi
fi

if command -v zoxide >/dev/null 2>&1; then
    _case_os_cached_init zoxide zoxide init bash
fi

if command -v starship >/dev/null 2>&1; then
    if [ -z "${STARSHIP_CONFIG:-}" ] && [ ! -e ~/.config/starship.toml ]; then
        export STARSHIP_CONFIG=/usr/share/case-os/starship.toml
    fi
    _case_os_cached_init starship starship init bash --print-full-init
fi

if command -v bat >/dev/null 2>&1 && command -v eza >/dev/null 2>&1; then
    [ -n "${FZF_CTRL_T_OPTS+x}" ] || export FZF_CTRL_T_OPTS="--preview 'if [ -d {} ]; then eza --tree --level=2 --color=always --icons=never -- {}; else bat --style=numbers --color=always --line-range=:200 -- {}; fi' --preview-window='right,55%,border-left'"
elif command -v bat >/dev/null 2>&1; then
    [ -n "${FZF_CTRL_T_OPTS+x}" ] || export FZF_CTRL_T_OPTS="--preview 'bat --style=numbers --color=always --line-range=:200 -- {}' --preview-window='right,55%,border-left'"
elif command -v eza >/dev/null 2>&1; then
    [ -n "${FZF_CTRL_T_OPTS+x}" ] || export FZF_CTRL_T_OPTS="--preview 'eza --tree --level=2 --color=always --icons=never -- {}' --preview-window='right,55%,border-left'"
fi
if command -v eza >/dev/null 2>&1; then
    [ -n "${FZF_ALT_C_OPTS+x}" ] || export FZF_ALT_C_OPTS="--preview 'eza --tree --level=2 --color=always --icons=never -- {}' --preview-window='right,55%,border-left'"
fi
if [ -z "${FZF_CTRL_R_OPTS+x}" ]; then
    if [ -n "${WAYLAND_DISPLAY:-}" ] && command -v wl-copy >/dev/null 2>&1; then
        export FZF_CTRL_R_OPTS='--preview '\''printf "%s\n" {2..}'\'' --preview-window=down,3,wrap,border-top --bind='\''ctrl-y:execute-silent(printf %s {2..} | wl-copy)+abort'\'' --header="ctrl-r: sort | ctrl-/: preview | ctrl-y: copy"'
    else
        export FZF_CTRL_R_OPTS='--preview '\''printf "%s\n" {2..}'\'' --preview-window=down,3,wrap,border-top --header="ctrl-r: sort | ctrl-/: preview"'
    fi
fi

if command -v eza >/dev/null 2>&1; then
    alias ls='eza --group-directories-first'
    alias ll='eza -l --git --group-directories-first'
    alias la='eza -la --git --group-directories-first'
    alias lt='eza --tree --level=2 --group-directories-first'
fi
if command -v lazygit >/dev/null 2>&1; then
    alias lg=lazygit
fi
if command -v chezmoi >/dev/null 2>&1; then
    alias cm=chezmoi
fi

if command -v yazi >/dev/null 2>&1; then
    y() {
        local tmp cwd
        tmp=$(mktemp -t yazi-cwd.XXXXXX)
        yazi "$@" --cwd-file="$tmp"
        IFS= read -r -d '' cwd < "$tmp"
        # shellcheck disable=SC2164
        [[ -n $cwd && $cwd != "$PWD" ]] && builtin cd -- "$cwd"
        rm -f -- "$tmp"
    }
fi

if command -v bat >/dev/null 2>&1; then
    if [ -z "${MANPAGER+x}" ]; then
        export MANPAGER="sh -c 'col -bx | bat -l man -p'"
        export MANROFFOPT=-c
    fi
fi

# Fedora's nano-default-editor.sh exports EDITOR=/usr/bin/nano as a default; treat it as unset so
# a graphical session with Zed gets Zed.
if [ -n "${WAYLAND_DISPLAY:-}" ]; then
    _case_os_zed=
    if command -v zed >/dev/null 2>&1; then
        _case_os_zed=$(command -v zed)
    elif [[ -x $HOME/.local/bin/zed ]]; then
        _case_os_zed=$HOME/.local/bin/zed
    fi
    if [[ -n $_case_os_zed ]]; then
        if { [[ -z ${EDITOR+x} ]] || [[ $EDITOR == /usr/bin/nano ]]; } &&
            { [[ -z ${VISUAL+x} ]] || [[ $VISUAL == "${EDITOR-}" ]]; }; then
            EDITOR="$_case_os_zed --wait"
            VISUAL=$EDITOR
            export EDITOR VISUAL
        fi
    fi
    unset _case_os_zed
fi

unset -f _case_os_cached_init
