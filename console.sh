set -eu
if ! [[ $SECOND_LAYOUT =~ ^[a-z]{2,3}$ && $SECOND_LAYOUT != us ]] ||
   ! grep -qE "^[[:space:]]+$SECOND_LAYOUT[[:space:]]" <(sed -n '/^! layout$/,/^! variant$/p' /usr/share/X11/xkb/rules/base.lst); then
    echo "Неизвестная вторая раскладка XKB: $SECOND_LAYOUT" >&2
    exit 1
fi
sed -i 's/^CODESET=.*/CODESET="Uni2"/;s/^FONTFACE=.*/FONTFACE="TerminusBold"/;s/^FONTSIZE=.*/FONTSIZE="10x20"/' /etc/default/console-setup
sed -i "s/^XKBLAYOUT=.*/XKBLAYOUT=\"us,$SECOND_LAYOUT\"/;s/^XKBOPTIONS=.*/XKBOPTIONS=\"grp:alt_shift_toggle\"/" /etc/default/keyboard
rm -f /etc/console-setup/cached_*
setupcon --save-only
zgrep -q ShiftL_Lock /etc/console-setup/cached_UTF-8_del.kmap.gz
update-initramfs -u

cat >> /root/.bashrc <<'END'
[[ $- == *i* ]] || return
shopt -s histappend checkwinsize
HISTCONTROL=ignoreboth
bind 'set completion-ignore-case on'
bind '"\e[A": history-search-backward'
bind '"\e[B": history-search-forward'
alias ll='ls -lh'
alias la='ls -A'
alias ..='cd ..'
if [[ $TERM == linux && -t 1 ]]; then
    printf '\e]P1ff6868\e]P280eb80\e]P3ffda70\e]P477baff\e]P5ef99ff\e]P677eeee\e]P7eeeeee'
fi
if [[ $TERM != dumb ]]; then
    PS1='\[\e[1;32m\]\u@\h\[\e[0m\] \[\e[1;36m\]\w\[\e[0m\] \$ '
    export LS_COLORS='di=01;36:ln=01;35:ex=01;32'
    alias ls='ls --color=auto'
    alias grep='grep --color=auto'
    alias diff='diff --color=auto'
    alias ip='ip -color=auto'
    export LESS=-R
fi
END
