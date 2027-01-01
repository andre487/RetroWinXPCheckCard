set -eu
if [[ $IPW2100 == 1 ]]; then
    echo 'firmware-ipw2x00 firmware-ipw2x00/license/accepted boolean true' | debconf-set-selections
    DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::https::CaInfo=/host-ca install -y --no-install-recommends firmware-ipw2x00
    test -s /lib/firmware/ipw2100-1.3.fw
fi
if [[ $DRWEB == 1 ]]; then
    install-drweb
fi
rm /host-ca
apt-get clean
rm -rf /var/lib/apt/lists/*
cat > /etc/systemd/network/20-wired.network <<'END'
[Match]
Name=en* eth*
Type=ether

[Network]
DHCP=ipv4
END
systemctl enable systemd-networkd systemd-resolved
systemctl disable systemd-networkd-wait-online.service
echo 'LABEL=NTRESCUE / ext4 defaults,noatime 0 1' > /etc/fstab
truncate -s0 /etc/machine-id
echo 'LANG=C.UTF-8' > /etc/default/locale
mkdir /mnt/nt
for tty in tty{1..6}; do
    dir="/etc/systemd/system/getty@$tty.service.d"
    mkdir -p "$dir"
    cat > "$dir/login.conf" <<'END'
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin root --noclear %I linux
END
done
