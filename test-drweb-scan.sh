#!/bin/bash
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
printf '%s\n' '#!/bin/bash' 'echo "$@"' > "$tmp/drweb-ctl"
chmod +x "$tmp/drweb-ctl"
export PATH="$tmp:$PATH"
[[ $(./drweb-scan .) == "scan $PWD" ]]
for pair in quick:1 full:16; do
    n=${pair#*:}
    [[ $(./drweb-scan . "${pair%:*}") == "scan $PWD --ArchiveMaxLevel $n --MailMaxLevel $n --ContainerMaxLevel $n --PackerMaxLevel $n" ]]
done
[[ $(./drweb-bootscan ALL) == "bootscan ALL --Cure No" ]]
if ./drweb-bootscan /dev/null || ./drweb-scan . bad; then exit 1; fi
