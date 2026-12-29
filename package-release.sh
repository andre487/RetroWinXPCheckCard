#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/out"
# Never package latest.img directly. It can point at a licensed build.
[[ -f retro.img && ! -L retro.img && retro.img -ef latest.img ]]
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
# Match the ext4 offset and length in pack.sh.
dd if=retro.img of="$tmp/root" bs=1M skip=1 count=6143 conv=sparse status=none
debugfs -R 'cat /var/lib/dpkg/status' "$tmp/root" > "$tmp/packages"
grep -qx 'Package: clamav' "$tmp/packages"
if grep -Eq '^Package: (drweb-|firmware-ipw2x00)' "$tmp/packages"; then exit 1; fi
debugfs -R 'stat /usr/local/bin/install-drweb' "$tmp/root" | grep 'Type: regular'
for path in /etc/opt/drweb.com/drweb32.key /etc/apt/sources.list.d/drweb.list; do
    LC_ALL=C debugfs -R "stat $path" "$tmp/root" 2>&1 | grep 'File not found'
done
xz -T2 -3 -c retro.img > retront.img.xz
test "$(stat -c %s retront.img.xz)" -lt 2147483648
xz -t retront.img.xz
sha256sum retront.img.xz > SHA256SUMS
