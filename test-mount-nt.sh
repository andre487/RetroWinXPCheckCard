#!/bin/bash
if [[ ! -f /pack.sh || ! -d /rootfs/etc ]]; then
    exec podman run --rm --network none -v retront-clamav:/db:ro -i --arch 386 localhost/retront bash -s < "$0"
fi
# Run inside the packaging container with a disposable IDE drive.
set -eu
truncate -s 129M /tmp/hdd
printf "start=2048,size=131072,type=7\nstart=133120,type=7\n" | sfdisk --no-tell-kernel /tmp/hdd
truncate -s 64M /rootfs/test.ntfs
chroot /rootfs mkntfs -F -Q /test.ntfs
dd if=/rootfs/test.ntfs of=/tmp/hdd bs=1M seek=1 conv=notrunc status=none
dd if=/rootfs/test.ntfs of=/tmp/hdd bs=1M seek=65 conv=notrunc status=none
rm /rootfs/test.ntfs

cat > /rootfs/etc/rc.local <<'END'
#!/bin/bash
exec >/dev/ttyS0 2>&1
set -ex
trap 'echo TEST-FAILED' ERR
export PATH=/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export TERM=linux
for tool in install-drweb av-scan smart-check hdsentinel man vim less nano tmux htop file fdisk dmidecode lshw sensors lsscsi curl dig traceroute mtr tcpdump iperf3; do
    command -v "$tool" >/dev/null
done
hdsentinel -h | grep 'Hard Disk Sentinel'
tmux new-session -d -s test
tmux kill-session -t test
if command -v drweb-ctl; then
    systemctl is-enabled drweb-configd
    for action in auto start; do
        if [[ $action == start ]]; then systemctl start drweb-configd; fi
        timeout 45 bash -c 'until test -S /var/run/.com.drweb.public; do sleep 1; done'
        drweb-ctl appinfo >/dev/null
        systemctl stop drweb-configd
        systemctl is-active --quiet drweb-configd && exit 1
    done
fi
# Capture cure requests without changing files or requiring a license.
printf '%s\n' '#!/bin/sh' 'echo "$@" > /tmp/drweb-args' > /tmp/drweb-ctl
chmod +x /tmp/drweb-ctl
mount-nt
for p in sda1 sda2; do
    mountpoint "/mnt/nt/$p"
    if touch "/mnt/nt/$p/test"; then exit 1; fi
done
if PATH="/tmp:$PATH" av-scan /mnt/nt/sda2 --cure --no-log; then exit 1; fi
test ! -e /tmp/drweb-args
umount /mnt/nt/sda1 /mnt/nt/sda2
mount-nt --rw /dev/sda2
if mountpoint -q /mnt/nt/sda1; then exit 1; fi
mountpoint /mnt/nt/sda2
touch /mnt/nt/sda2/test
PATH="/tmp:$PATH" av-scan /mnt/nt/sda2/test --cure --no-log
grep -Fx 'scan /mnt/nt/sda2/test --OnKnownVirus CURE --OnIncurable REPORT' /tmp/drweb-args
umount /mnt/nt/sda2
for i in {1..30}; do
    if ip -4 addr | grep 'inet 10.0.2.'; then
        echo TEST-PASSED
        exit 0
    fi
    sleep 1
done
exit 1
END
chmod +x /rootfs/etc/rc.local
sed -i 's|-nic none|-netdev user,id=n,restrict=on -device e1000,netdev=n,romfile= -drive file=hdd,format=raw,if=ide|;s/retront login:/^TEST-PASSED/;s|mv disk /out/retro.img|tail -40 serial.log|' /pack.sh
sed -i '/for i in {1..475}; do/a\    if grep -q "^TEST-FAILED" serial.log; then break; fi' /pack.sh
bash /pack.sh
