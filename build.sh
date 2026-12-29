#!/bin/bash
set -euo pipefail
out=out
drweb=0
ipw=0
key=/dev/null
mode=standard
swap=0
count=1
mirror=database.clamav.net
layout=ru
usage() {
    echo "Usage: $0 [--second-layout CODE] [--clamav-mirror HOST] [--accept-ipw-license] [--drweb [--drweb-key FILE]] [--swap-mib 0..2048 [--swap-count 1..8]]" >&2
    exit 1
}
while (( $# )); do
    case $1 in
        --second-layout)
            [[ ${2:-} =~ ^[a-z]{2,3}$ && $2 != us ]] || usage
            layout=$2
            shift ;;
        --clamav-mirror)
            label='[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?'
            [[ ${2:-} =~ ^$label(\.$label)*$ && ${#2} -le 253 ]] || usage
            mirror=$2
            shift ;;
        --accept-ipw-license) ipw=1 ;;
        --drweb) drweb=1 ;;
        --drweb-key)
            [[ -f ${2:-} && -s $2 && -r $2 ]] || usage
            key=$(realpath -- "$2")
            mode=licensed
            shift ;;
        --swap-mib)
            [[ ${2:-} =~ ^(0|[1-9][0-9]{0,3})$ && $2 -le 2048 ]] || usage
            swap=$2
            shift ;;
        --swap-count)
            [[ ${2:-} =~ ^[1-8]$ ]] || usage
            count=$2
            shift ;;
        *) usage ;;
    esac
    shift
done
(( swap || count == 1 )) || usage
if [[ $mode == licensed ]]; then
    (( drweb )) || usage
    out=out/drweb-licensed
elif (( drweb )); then
    out=out/drweb
fi
cd "$(dirname "$0")"
[[ ! -e $out/retro.img ]] || { echo "Move existing $out/retro.img first." >&2; exit 1; }
cp --remove-destination /etc/ssl/certs/ca-certificates.crt host-ca
build=(podman build --layers --arch 386 --build-arg IPW2100="$ipw" --build-arg DRWEB="$drweb" --build-arg CLAMAV_MIRROR="$mirror" --build-arg SECOND_LAYOUT="$layout")
"${build[@]}" -t localhost/retront .
podman run --rm --arch 386 -v retront-clamav:/rootfs/var/lib/clamav localhost/retront bash -ec '
    cp --remove-destination /etc/resolv.conf /rootfs/etc/resolv.conf
    cp /host-ca /rootfs/etc/ssl/certs/ca-certificates.crt
    chroot /rootfs freshclam --stdout
'
volumes=(-v retront-clamav:/db:ro)
if [[ $mode == licensed ]]; then
    "${build[@]}" --target system -t localhost/retront-system .
    volume=$(podman volume create "retront-drweb-$$")
    trap 'podman volume rm "$volume" >/dev/null' EXIT
    podman run --rm -i --arch 386 -v "$volume:/export" localhost/retront-system bash -ec '
        (umask 077; cat > /etc/opt/drweb.com/drweb32.key)
        /opt/drweb.com/bin/drweb-configd -d
        # The service starts its own update when a key is present.
        for i in {1..180}; do
            if test -s /var/opt/drweb.com/version/timestamp &&
               LC_ALL=C drweb-ctl baseinfo 2>/dev/null | grep "^Last successful update: [0-9]"; then
                cd /var/opt/drweb.com
                cp -a --no-preserve=context,xattr bases drl lib version /export/
                exit 0
            fi
            sleep 1
        done
        echo "Dr.Web database update not confirmed. Check the license and network." >&2
        exit 1
    ' < "$key"
    volumes+=(-v "$volume:/updated:ro,nocopy,Z")
fi
mkdir -p "$out"
podman run --rm -i --network none --arch 386 "${volumes[@]}" \
    -v "$PWD/$out:/out:Z" localhost/retront bash /pack.sh "$mode" "$swap" "$count" < "$key"
ln -fT "$out/retro.img" out/latest.img
echo "Image ready: $PWD/out/latest.img ($out/retro.img)"
