#!/usr/bin/python3
import argparse
import json
import os
import subprocess
import sys

target = "/mnt/nt"
parser = argparse.ArgumentParser(allow_abbrev=False, description="Подключить внутренние разделы NTFS в /mnt/nt")
parser.add_argument("device", nargs="?", help="Только один раздел, например /dev/sda1")
parser.add_argument("--rw", action="store_true", help="Разрешить запись")
args = parser.parse_args()

if os.path.ismount(target) or os.path.islink(target):
    parser.error(f"{target} уже используется")

columns = "NAME,PATH,TYPE,TRAN,RM,FSTYPE,MOUNTPOINTS"
data = subprocess.check_output(["lsblk", "--json", "--output", columns])
partitions = {}
for disk in json.loads(data)["blockdevices"]:
    if disk["type"] != "disk" or disk["rm"] or disk["tran"] == "usb":
        continue
    children = disk.get("children", [])
    if any("/" in part["mountpoints"] for part in children):
        continue
    for part in children:
        if part["type"] == "part" and part["fstype"] == "ntfs":
            partitions[part["path"]] = part

if not partitions:
    parser.error("Внутренние разделы NTFS не найдены. Проверьте lsblk -f")
if args.device is not None and args.device not in partitions:
    parser.error("Доступные разделы: " + ", ".join(partitions))

mode = "rw" if args.rw else "ro"
options = f"{mode},norecover,nodev,nosuid,noexec"
failed = False
for device, part in partitions.items():
    if args.device and device != args.device:
        continue
    path = os.path.join(target, os.path.basename(device))
    try:
        if any(part["mountpoints"]):
            raise OSError("раздел уже подключён")
        os.makedirs(path, exist_ok=True)
        if os.path.islink(path) or os.path.ismount(path) or os.listdir(path):
            raise OSError(f"{path} уже используется")
        subprocess.run(["mount", "-t", "ntfs-3g", "-o", options, device, path], check=True)
        print(f"{device} → {path}")
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"{device}: {error}", file=sys.stderr)
        failed = True

sys.exit(int(failed))
