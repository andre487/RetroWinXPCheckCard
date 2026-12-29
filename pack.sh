set -euo pipefail
cd /tmp
for name in main daily bytecode; do
    cp -p /db/"$name".c[vl]d /rootfs/var/lib/clamav/
done
if [[ -d /updated ]]; then
    test -s /updated/version/timestamp
    for dir in bases drl lib version; do
        mv "/rootfs/var/opt/drweb.com/$dir" "/tmp/stock-$dir"
        cp -a "/updated/$dir" /rootfs/var/opt/drweb.com/
    done
fi
echo retront > /rootfs/etc/hostname
ln -sfn /run/systemd/resolve/stub-resolv.conf /rootfs/etc/resolv.conf
if [[ ${1:-} == licensed ]]; then
    umask 077
    key=/rootfs/etc/opt/drweb.com/drweb32.key
    cat > "$key"
    test -s "$key"
fi
truncate -s 6G disk
printf 'start=2048,type=83,bootable\n' | sfdisk --no-tell-kernel disk
cp /boot/memtest86+ia32.bin /rootfs/boot/
grub-script-check /rootfs/boot/grub/grub.cfg
grub-mkimage -O i386-pc -p '(,msdos1)/boot/grub' -o core.img \
    biosdisk part_msdos ext2 normal linux serial terminal gzio ls reboot halt
# GRUB's BIOS boot.img reads core.img from LBA 1. Preserve the MBR disk ID and partition table.
test "$(stat -c %s core.img)" -le $((2047 * 512))
dd if=/usr/lib/grub/i386-pc/boot.img of=disk bs=440 count=1 conv=notrunc status=none
dd if=core.img of=disk bs=512 seek=1 conv=notrunc status=none
swap=${2:-0}
parts=${3:-1}
if (( swap )); then
    # Some Pentium M systems truncate each swap area at 2 GiB.
    offset=6144
    if (( parts > 2 )); then
        echo 'start=12582912,type=5' > partitions
    else
        : > partitions
    fi
    for ((part=0; part<parts; part++)); do
        # Each logical partition needs space for its extended boot record.
        if (( parts > 2 )); then offset=$((offset + 1)); fi
        echo "start=$((offset * 2048)),size=$((swap * 2048)),type=82" >> partitions
        : > swap
        truncate -s "${swap}M" swap
        chmod 600 swap
        mkswap swap
        uuid=$(blkid -s UUID -o value swap)
        echo "UUID=$uuid none swap sw 0 0" >> /rootfs/etc/fstab
        dd if=swap of=disk bs=4096 count=1 seek=$((offset * 256)) conv=notrunc status=none
        offset=$((offset + swap))
    done
    truncate -s "${offset}M" disk
    sfdisk --no-tell-kernel --append --wipe-partitions never disk < partitions
fi
mkfs.ext4 -q -F -L NTRESCUE -d /rootfs -E offset=1048576 disk 6143M
touch serial.log
timeout 480 qemu-system-i386 -cpu pentium3,-pae,+sse2 -m 768 -display none -nic none \
    -serial file:serial.log -device usb-ehci,id=ehci -drive if=none,id=stick,file=disk,format=raw,snapshot=on \
    -device usb-storage,bus=ehci.0,drive=stick,bootindex=1 &
pid=$!
for i in {1..475}; do
    if grep -q 'retront login:' serial.log; then
        if (( swap )); then
            # Each swap header occupies one 4 KiB page.
            expected=$(((swap * 1024 - 4) * parts))
            actual=$(sed -n 's/.*Adding \([0-9]*\)k swap on .*/\1/p' serial.log | awk '{sum += $1} END {print sum+0}')
            if (( actual != expected )); then
                echo "Ожидалось $expected КиБ активной подкачки. Сообщения ядра:" >&2
                grep -i swap serial.log >&2 || true
                break
            fi
        fi
        echo "Проверка загрузки пройдена. Останавливаю QEMU."
        kill "$pid" || true
        wait "$pid" || true
        mv disk /out/retro.img
        exit 0
    fi
    kill -0 "$pid" 2>/dev/null || break
    sleep 1
done
tail -50 serial.log >&2
exit 1
