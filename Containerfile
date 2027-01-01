FROM docker.io/library/debian:bookworm-slim AS system
COPY host-ca /host-ca
RUN sed -i '/^path-exclude \/usr\/share\/man\//d' /etc/dpkg/dpkg.cfg.d/docker
RUN unset http_proxy HTTP_PROXY && sed -i "s|http:|https:|g" /etc/apt/sources.list.d/debian.sources && apt-get -o Acquire::https::CaInfo=/host-ca update --error-on=any && DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::https::CaInfo=/host-ca install -y --no-install-recommends \
    linux-image-686 initramfs-tools systemd-sysv udev kbd console-setup busybox man-db manpages \
    ntfs-3g memtester smartmontools stress-ng pciutils usbutils hdparm \
    clamav clamav-freshclam ca-certificates isc-dhcp-client iproute2 && \
    man -w smartctl && systemctl disable clamav-freshclam && apt-get clean && rm -rf /var/lib/apt/lists/*
RUN sed -i 's/^Components: main$/Components: main non-free-firmware/' /etc/apt/sources.list.d/debian.sources && \
    apt-get -o Acquire::https::CaInfo=/host-ca update --error-on=any && \
    DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::https::CaInfo=/host-ca install -y --no-install-recommends \
    python3 ethtool iputils-ping systemd-resolved firmware-amd-graphics wireless-regdb && \
    apt-get clean
RUN DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::https::CaInfo=/host-ca install -y --no-install-recommends \
    less nano vim tmux mc gpm htop file fdisk dmidecode lshw lm-sensors lsscsi \
    curl bind9-dnsutils traceroute mtr-tiny tcpdump iperf3 && \
    mc --version | grep -q 'mouse support.*Linux console' && systemctl is-enabled gpm && apt-get clean
RUN curl -fsS --cacert /host-ca https://www.hdsentinel.com/hdslin/hdsentinel-019b.gz -o /tmp/hdsentinel.gz && \
    echo '2cf5ed4c407603344370fe50f00cedaa261363688326a1dc960dbed2d77d8634  /tmp/hdsentinel.gz' | sha256sum -c - && \
    gzip -dc /tmp/hdsentinel.gz > /usr/local/bin/hdsentinel && chmod 755 /usr/local/bin/hdsentinel && \
    rm /tmp/hdsentinel.gz
ARG IPW2100=0
ARG DRWEB=0
COPY install-drweb /usr/local/bin/
COPY setup.sh /
RUN bash /setup.sh
ARG SECOND_LAYOUT=ru
COPY console.sh /
RUN bash /console.sh
COPY mount-nt.py /usr/local/bin/mount-nt
COPY av_scan.py /usr/local/bin/av-scan
COPY smart_check.py /usr/local/bin/smart-check
ARG CLAMAV_MIRROR=database.clamav.net
RUN sed -i '/^NotifyClamd /d; /^DatabaseMirror /d' /etc/clamav/freshclam.conf && \
    echo "DatabaseMirror https://$CLAMAV_MIRROR" >> /etc/clamav/freshclam.conf

FROM docker.io/library/debian:bookworm-slim
COPY host-ca /host-ca
RUN sed -i "s|http:|https:|g" /etc/apt/sources.list.d/debian.sources && \
    apt-get -o Acquire::https::CaInfo=/host-ca update --error-on=any && \
    apt-get -o Acquire::https::CaInfo=/host-ca install -y --no-install-recommends \
    fdisk grub-pc-bin grub2-common memtest86+ e2fsprogs qemu-system-x86 seabios
COPY --from=system / /rootfs
COPY grub.cfg /rootfs/boot/grub/grub.cfg
COPY pack.sh /
CMD ["bash", "/pack.sh"]
