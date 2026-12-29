#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cp grub.cfg "$tmp/"
cd "$tmp"
echo 'Test only, not a license' > 'test file.key'
# Test packaging after a Dr.Web build without sending a fake key to the updater.
mkdir out
podman run --rm -i --network none --arch 386 -v retront-clamav:/db:ro \
    -v "$PWD/out:/out:Z" localhost/retront bash /pack.sh licensed 2048 2 < 'test file.key'
image=out/retro.img
[[ $(stat -c %s "$image") == $(( (6144 + 4096) * 1024 * 1024 )) ]]
[[ $(stat -c %a "$image") == 600 ]]
dd if="$image" of=root.ext4 bs=1M skip=1 count=6143 conv=sparse status=none
debugfs -R "cat /boot/grub/grub.cfg" root.ext4 | cmp - grub.cfg
debugfs -R "stat /boot/memtest86+ia32.bin" root.ext4 | grep -q "Type: regular"
for name in main daily bytecode; do
    debugfs -R 'ls -p /var/lib/clamav' root.ext4 | grep -E "/$name\.c[vl]d/[1-9]"
done
key=/etc/opt/drweb.com/drweb32.key
debugfs -R "stat $key" root.ext4 | grep 'Mode:  0600'
debugfs -R "cat $key" root.ext4 | cmp - 'test file.key'
