# RetroWinNTCheckCard

English · [Русский](README.ru.md)

A bootable USB toolkit for diagnosing older Windows NT family PCs. It runs
Debian 12 i386 with a non-PAE 686 kernel, legacy BIOS, MBR and GRUB 2
for i386-pc. The ext4 system runs directly from USB and saves changes.
Run `mount-nt` to mount NTFS partitions on demand. It skips FAT and BitLocker.

**Local consoles tty1–tty6 log in as root automatically.** Anyone with the USB
drive can read its files, including the Dr.Web key if present.

## Prebuilt image

If a suitable [release](https://github.com/andre487/RetroWinXPCheckCard/releases)
is available, download `retront.img.xz` and `SHA256SUMS` into an empty directory.
Otherwise, skip to Build. Verify and decompress the archive before writing.

```sh
sha256sum -c SHA256SUMS && xz -dk retront.img.xz
```

Replace `out/latest.img` with `retront.img` in the write command. The
10 GiB image includes ClamAV, two 2 GiB swap partitions and US/RU layouts.
Dr.Web and Intel IPW2100 firmware are omitted. Run `install-drweb` to add
Dr.Web. For Intel firmware, build locally after accepting Intel's terms.

## Build

Use x86 Linux with 32-bit executable support, Bash, rootless Podman,
a CA bundle at `/etc/ssl/certs/ca-certificates.crt`, internet access and
roughly 15 GiB of free space. Run commands from the project root.

To build the latest version from a clean checkout, update your local
`main` and check the commit. The script builds from the working tree,
including local edits. It does not update Git.

```sh
git switch main
git pull --ff-only
git status -sb
git log -1 --oneline
```

- For Intel PRO/Wireless 2100 firmware, add `--accept-ipw-license` after
  accepting [Intel's terms](https://packages.debian.org/bookworm/firmware-ipw2x00).
  The flag installs firmware. Wi-Fi is unconfigured and the image omits
  `iw` and `wpa_supplicant`. Use Ethernet for updates. Radeon firmware and
  wireless-regdb are included by default.
- The keyboard starts in US English (`us`). The second layout defaults to Russian
  (`ru`). Use `--second-layout ua` for Ukrainian or `--second-layout de` for German.
  Choose a two- or three-letter lowercase XKB code other than `us` from the
  `! layout` section of `/usr/share/X11/xkb/rules/base.lst` on Debian 12.
  Variants are unsupported. The Uni2 font covers Latin, Cyrillic and Greek.
  Other scripts may lack glyphs.

Each build runs `freshclam` against the `retront-clamav` Podman volume.
The first build downloads the databases from the selected mirror. Later builds check for updates
and reuse cached files. Update failures stop the build. The image includes
`main`, `daily` and `bytecode` for offline scans.

The default `freshclam` mirror is `database.clamav.net`. Use `--clamav-mirror HOST`
to select an HTTPS mirror for both builds and future updates on the USB.
Supply only the hostname, without a scheme, port or path.

### Build examples

Choose one build.

ThinkPad with Intel firmware (after accepting the terms), two swap
partitions and a Dr.Web license

```sh
./build.sh --clamav-mirror clamav.jethelix.ru --accept-ipw-license \
    --drweb --drweb-key secrets/drweb32.key --swap-mib 2048 --swap-count 2
```

Minimal build with the default mirror

```sh
./build.sh
```

Use `--drweb` alone for the CLI and databases shipped in the vendor's Debian package.
The image goes to `out/drweb/retro.img`.

```sh
./build.sh --drweb
```

To update Dr.Web during the build, supply a Dr.Web for Linux key.
Git and the container build context exclude `secrets/`.

```sh
./build.sh --drweb --drweb-key secrets/drweb32.key
```

**Keep `out/drweb-licensed/retro.img` private. It contains the unencrypted
license.** The script passes the key over stdin after building the container.
The image and its `/etc/opt/drweb.com/drweb32.key` both have mode `0600`.
A temporary container uses the license to update Dr.Web online. The script
checks for an update timestamp and confirmation from `drweb-ctl baseinfo`
up to 180 times with one-second pauses. Failure stops the build.
Image packaging runs offline.

QEMU boots the USB image with 768 MiB of RAM and checks for a login prompt.
`out/latest.img` is a hard link to the last successful build. It uses no
extra image space, survives a rename of the original and retains the original data.
A licensed image exposes the same key through `out/latest.img`. Move the previous image for your chosen variant before
rebuilding. To refresh packages, add `--no-cache` after `podman build` in
the `build` array in `build.sh`. The script itself does not accept that flag.

A build without Dr.Web writes `out/retro.img`. Updating the checkout leaves
`out/latest.img` unchanged until another build succeeds.

### Swap

Swap is off by default. `--swap-mib` sets the size of each partition
(0–2048 MiB). For a positive size, `--swap-count` selects 1–8 partitions
(default 1). Use two 2 GiB partitions for 4 GiB of swap.

```sh
./build.sh --drweb --swap-mib 2048 --swap-count 2
```

This produces a 10 GiB image suitable for a 16 GB drive. Add the total swap
size to the 6 GiB base image. With three or more swap partitions, allow
another 1 MiB per logical partition. The system activates swap by UUID via
`/etc/fstab`. QEMU checks the total active size. Run `swapon --show` on the PC.

## Write and boot

The 6 GiB base image fits an 8 GB drive. **Writing destroys the target's
partition table and data.** Check the model and size, unmount its partitions
and replace `/dev/sdX` with the whole USB device. Avoid the Windows disk.

```sh
lsblk -o NAME,SIZE,MODEL,TRAN,MOUNTPOINTS
sudo dd if=out/latest.img of=/dev/sdX bs=4M conv=fsync status=progress
```

### GRUB menu

On a ThinkPad, press F12 and select USB HDD. GRUB starts Linux after seven
seconds. Use the arrow keys and Enter to choose another entry.

| Entry | When to use it |
|---|---|
| Retro NT - Linux | Normal startup |
| Linux - disable ACPI (acpi=off) | If ACPI initialization hangs, `acpi=off` disables ACPI power management |
| Linux - disable I/O APIC (noapic) | For interrupt problems, `noapic` disables the I/O APIC |
| Linux - basic video (nomodeset) | If the screen goes black, `nomodeset` disables kernel mode setting |
| Memtest86+ - RAM test | Test memory without starting Linux. Press Esc to exit |

For a one-time change, select Linux, press `e`, edit the `linux` line and
press Ctrl+X to boot. Esc cancels. Use `poweroff` to shut down Linux.

GRUB occupies the MBR and the gap before the first partition. GRUB reads
`/boot/grub/grub.cfg`, the kernel and initrd from the first ext4 partition.
For permanent changes, edit `grub.cfg` before building.

## Check the installed tools after boot

Current builds include ClamAV, Hard Disk Sentinel and four project commands.
Verify them on the USB system, especially if it was written earlier.

```sh
command -v hdsentinel smart-check mount-nt av-scan install-drweb clamscan freshclam
av-scan --help
smart-check --help
command -v drweb-ctl
swapon --show
```

Without Dr.Web, `command -v drweb-ctl` prints nothing. If `hdsentinel`
is missing or `av-scan` lacks progress reports, check the build version.
`install-drweb` installs only Dr.Web.

## Console and Bash

The keyboard starts in US English. Press **Alt+Shift** to switch between US English and the second layout.
The framebuffer console uses Terminus Bold 10×20. VGA text mode may retain
the standard font size.

Interactive Bash enables automatic terminal colors for `ls`, `grep`, `diff`
and `ip`. Use `ll` for a long listing, `la` to include hidden files and
`..` to go up one directory. Tab completes names regardless of case.
Type a prefix and press ↑ or ↓ to search history. A leading space keeps
a command out of history.

## Mount NTFS partitions

`mount-nt` mounts all internal NTFS partitions read-only, excluding USB,
removable drives and the system drive. Each partition gets its own directory,
such as `/mnt/nt/sda1`. The helper refuses a busy or symlinked base directory.
It skips already mounted partitions and unsafe or nonempty mount points,
continues after individual mount failures and returns a nonzero status
if any selected partition failed or no eligible partitions were found.

```sh
mount-nt
findmnt -rn -o SOURCE,TARGET,OPTIONS | grep ' /mnt/nt/'
```

When finished, unmount the partitions separately.

```sh
for p in /mnt/nt/*; do mountpoint -q "$p" && umount "$p"; done
```

Use `mount-nt /dev/sda1` for one partition. **Without a device name,
`--rw` enables writes on all selected partitions.** Check `lsblk -f` and
shut Windows down fully before enabling writes. Keep disks read-only for
report-only scans. Both modes disable automatic NTFS journal recovery.

```sh
mount-nt --rw /dev/sda1
umount /mnt/nt/sda1
```

## Diagnostics

Identify devices first. The examples use `/dev/sda` for the internal disk
and `/dev/sda1` for its NTFS partition.

```sh
lsblk -f
lspci
lsusb
memtester 256M 1
stress-ng --cpu 1 --timeout 60s --verify
```

Append `| less` to page through long output. Press `/` to search and `q` to quit.
Use `vim` or `nano` to edit files and `file` to identify file types. Read offline
manuals with `man smartctl`, `man ip` or `man less`.
Some tools preinstalled in Debian slim lack manual pages. Try `lsblk --help`
if `man lsblk` finds no entry.

| Check | Command |
|---|---|
| Model, BIOS and RAM | `dmidecode -t system -t bios -t memory \| less` |
| Hardware and CPU | `lshw -short`, `lscpu` |
| Sensor temperatures | `sensors` |
| Disks and partition tables | `lsscsi`, `fdisk -l` |
| Load, RAM and swap | `htop`, `free -h`, `swapon --show` |
| Ethernet driver and link | `ethtool -i enp2s1`, `ethtool enp2s1` |
| DNS and HTTPS | `dig deb.debian.org`, `curl -I https://deb.debian.org` |
| Route and packet loss | `traceroute deb.debian.org`, `mtr -rw -c 5 deb.debian.org` |
| Listening sockets | `ss -lntup` |
| Wired DHCP traffic | `tcpdump -ni enp2s1 -c 10 'udp port 67 or 68'` |
| LAN throughput | `iperf3 -c 192.168.1.10`, on the other host run `iperf3 -s` |

### Investigating slowdowns

Run `vmstat 2` in a second console. From the second data row onwards,
`si` and `so` show swap activity and `wa` shows time waiting for I/O.
If swapping persists, use one scanner at a time.

Run `hdparm -I /dev/sda | less` to inspect ATA capabilities. The read-only
surface scan `badblocks -sv /dev/sda` can take hours. Back up first,
unmount partitions and verify the device name. Skip this test if the drive
already reports read errors. Do not add `-w` or `-n`.

### Midnight Commander and the mouse

Run `mc` directly on the Linux console. Press Tab to switch panels and F10
to quit. GPM starts automatically and uses `/dev/input/mice`. Check
`systemctl status gpm` if the mouse or TrackPoint does not respond.
Use `mc -d` to disable mouse handling for that session.

Leave a scan running in tmux on tty1. Press `Alt+F2` and run `mc` directly
on tty2 for mouse support. Return with `Alt+F1`. Use `Alt+F1` through
`Alt+F6` to switch consoles without interrupting the scan.

On the Linux console, clicks inside tmux may select text instead of
activating MC controls. Setting `mouse on` alone does not connect tmux
to GPM. Exit MC and run `tty` to check for a local console (`/dev/tty2`)
or a pseudo-terminal (`/dev/pts/…`). If clicks fail on a local console,
try `systemctl restart gpm && mc` and check the mouse handlers with
`grep -E 'Name=|Handlers=' /proc/bus/input/devices`.

### Long scans in tmux

Run `tmux new -s scan` and start the scan inside the session. Press `Ctrl+B`,
release both keys, then press `D` to detach. The scan keeps running.
Use `tmux attach -t scan` to return and `tmux ls` to list sessions.
Sessions end on reboot.

## SMART for ATA hard drives

**If the drive clicks, disappears or reports read errors, prioritize recovering the data.**
Avoid extended tests and antivirus scans until important files are safe.
Use the whole disk. No filesystem mount is needed.

### Quick health overview

Start with an overview of all drives.

```sh
hdsentinel
```

For a compact table, run `hdsentinel -solid`. Check the drive model and size.
The health percentage is an estimate. Even 100% cannot guarantee a healthy drive.

For a single drive, replace `/dev/sda` with its device name. This command
reads the current status without starting a self-test.

```sh
smart-check /dev/sda
```

The summary shows SMART health, temperature, power-on hours, key counters
and the last test. A `!` marks nonzero counters. Consider the drive model
and changes over time.

Read the assessment and suggested action at the end of the summary.

| Result | What to do |
|---|---|
| OK | No warning signs found in the available data |
| WARNING | Check the reason. Back up first for sector problems. Check cabling for rising CRC counts |
| CRITICAL | Postpone stress tests and prioritize data recovery |
| UNKNOWN | Data is incomplete or the test was interrupted. Check the log |
| TESTING | Wait for the running self-test to finish |

### Advanced diagnostics

#### Self-tests with automatic monitoring

Connect AC power and avoid suspend. Start with the short test.
The extended test can take hours.

```sh
smart-check /dev/sda short
```

Once the short test finishes, run the extended test if needed.

```sh
smart-check /dev/sda long
```

The helper polls every 10 seconds. It refuses to overlap an active test and
waits for a changed log with a matching test type. If the drive stops reporting a remaining percentage
and six consecutive polls find no matching result, the result is unconfirmed. The total
timeout is twice the drive estimate plus 10 minutes (24 h 10 min without
an estimate). Ctrl+C stops polling. The drive may continue testing.
Only `OK` returns zero for a status check. The helper refuses to start
a test if SMART reports failure or ATA test status or the standard log
is unavailable.

#### smartctl attributes and logs

```sh
lsblk -d -o NAME,SIZE,MODEL,TRAN
smartctl --scan-open
smartctl -i /dev/sda
```

Compare the model and size with the internal drive. If `--scan-open` reports
a device type such as `-d sat`, include it in subsequent commands. Some USB
bridges cannot pass SMART commands. If SMART is supported but disabled,
`smartctl -s on /dev/sda` enables it and changes the drive setting.

```sh
smartctl -H -A -l error -l selftest /dev/sda
smartctl -a /dev/sda | less
```

`FAILED` calls for immediate attention. `PASSED` only describes the drive’s
health assessment. Check the error log and attributes too. Compare `VALUE`
with `THRESH` and check `WHEN_FAILED`. The meaning of `RAW_VALUE` varies
by vendor. Track changes on the same drive.

| Typical ATA attribute | What to check |
|---|---|
| 5 `Reallocated_Sector_Ct` | Remapped sectors. Watch for increases. |
| 187 `Reported_Uncorrect` | The disk reported uncorrectable errors. Back up your data. |
| 197 `Current_Pending_Sector` | Unstable sectors awaiting another read or remapping. Back up data first. |
| 198 `Offline_Uncorrectable` | Uncorrectable sectors found during offline checks. Review the test log. |
| 199 `UDMA_CRC_Error_Count` | Interface errors. If increasing, inspect the connector and cable. |

#### Manual self-tests with smartctl

```sh
smartctl -t short /dev/sda
```

The command returns before the test finishes. Note the estimated finish time.
Check progress and then read the newest log entry.

```sh
smartctl -c /dev/sda
smartctl -l selftest /dev/sda
```

`Self-test routine in progress` means the test is still running. Match the
latest entry (`# 1`) to the test type and drive hours. `Completed without error`
means this test passed. `Completed: read failure` indicates a read error.
Record `LBA_of_first_error` if available. Interrupted tests are inconclusive.

After the short test finishes and your data is safe, use `smartctl -t long /dev/sda`
for an extended test. It can take hours. Check the same log afterwards.
Use `smartctl -X /dev/sda` to abort a running background test.

For details, run `man smartctl` or read [smartctl(8)](https://manpages.debian.org/bookworm/smartmontools/smartctl.8.en.html).

The image includes [Hard Disk Sentinel for Linux](https://www.hdsentinel.com/hard_disk_sentinel_linux.php)
0.19b for x86. The build verifies the vendor archive against a pinned SHA-256.

## Ethernet

When you connect the cable, systemd-networkd and systemd-resolved configure
IPv4 and DNS via DHCP on Ethernet interfaces named `en*` or `eth*`. Substitute your interface name in the examples.
If `ip -br link` shows no Ethernet interface, check PCI and the kernel log.

```sh
ip -br link
lspci -nnk | grep -A3 -Ei 'Ethernet|Network'
dmesg | grep -Ei 'e100|tg3|r8169|firmware|eth[0-9]|enp|eno[0-9]'
```

If PCI lists no Ethernet controller, check whether the BIOS enables it.
Otherwise note the PCI ID, `Kernel driver in use` (bound driver) and
`Kernel modules` (candidate modules). If no driver is bound, try
`modprobe MODULE_NAME` with a candidate and check `dmesg | tail -40`.
Match firmware errors to the driver and PCI address of the wired adapter.

## Antivirus

Run one scanner at a time. For an initial scan, run `mount-nt` without `--rw` and
confirm the mount. Set `DIR` in the current shell to the directory to scan.

```sh
mount-nt
findmnt /mnt/nt/sda1
DIR=/mnt/nt/sda1
```

Set `DIR=/mnt/nt` to scan all mounts under `/mnt/nt`. Boot record scans need
no mounts. For updates, connect Ethernet and check connectivity and time.

```sh
ip -br addr
ethtool enp2s1
ip route
resolvectl status
ping -c 3 deb.debian.org
date
df -h /
```

[ClamAV](https://docs.clamav.net/Introduction.html) recommends at least 3 GiB with the
standard databases. With 768 MiB, even updates may exhaust memory.
Adding swap with `--swap-mib` slows scans and wears the USB drive.
The i386 address space limit still applies.

```sh
swapon --show
free -h
```

### Scan with av-scan

Use `av-scan --help` for all options. Both engines use `av-scan`.

Pass a file or directory. The defaults `--profile standard` and `--engine auto`
run available scanners in sequence, ClamAV first and then Dr.Web.
Pre-scan updates are opt-in. Detection checks for executables, without
checking licenses or service status. An already loaded Dr.Web engine can
still consume memory. The helper leaves services alone. If you stopped
Dr.Web, run `systemctl start drweb-configd` before using it.

Choose one command. The first scans `/mnt/nt` and requires at least one mounted subdirectory.
The others use the `DIR` variable set above.

```sh
av-scan /mnt/nt
av-scan "$DIR" --engine both --profile standard --update
av-scan "$DIR" --engine clamav --profile quick
av-scan "$DIR" --engine drweb --profile full --update
av-scan "$DIR" --no-log
```

#### Incremental scans and forced rescans

By default, `av-scan` walks the directory tree and sends each scanner only
new or changed regular files and files without a confirmed clean result.
It compares the volume UUID, absolute path, inode, size, mtime and ctime.
Without a UUID it uses the device number for the current boot only.
The private SQLite database in `~/.local/state/av-scan/files.sqlite3`
stores paths and metadata separately by scanner and profile, even with
`--no-log`. Entries never expire. Boot scans bypass the database.

Both engines reuse results across profiles. When increasing depth
(`quick` → `standard` → `full`), only unchanged files with recognized
archive extensions such as `.zip`, `.rar`, `.7z`, `.cab` or `.tar.gz`
are rechecked, ignoring case. New and changed files are always selected.
Engines never share results. Forced scans reset all depths for the selected
files and engines.

**This shortcut can miss threats.** Renamed archives, self-extracting
executables, embedded content and files subject to lower profile limits
can be skipped. Use `--strict --profile full` for a fresh full-profile check.

**Metadata can be forged. Updating signatures does not invalidate cached
results.** Use `--strict` to recheck everything under the target and refresh
the cache. Profile limits still apply. Repair also forces a rescan.

```sh
av-scan "$DIR" --strict --update
printf '%s\n' 'WINDOWS/explorer.exe' 'Program Files/Example/app.exe' > /tmp/recheck.txt
av-scan "$DIR" --file-list /tmp/recheck.txt
```

Edit the list to match existing files. Use one unquoted UTF-8 path per
line (LF or CRLF). Blank lines and duplicates are ignored. With a directory
argument all paths must be inside it. Without one, relative paths start
in the current directory. Repair requires an explicit target. Lists force
a rescan of just those files and refresh their entries. Do not combine
`--file-list` and `--strict`. Directory walks skip symlinks. Lists reject
symlinks, directories and missing files. Paths containing CR or LF are unsupported.

Press Ctrl+C to save confirmed results and exit with code 130. Results are
also committed every 1,000 confirmations. Resume with the same target,
engines and profile **without** `--strict`, `--file-list` or `--cure`.
This checks all outstanding files in that scope. A repeated list forces
every listed file again. An interrupted file or a finding is retried.
If everything is cached, the engine is skipped and its status is zero.

#### Transfer the cache to a rebuilt USB drive

Before rewriting the USB drive, exit all `av-scan` processes normally or
with Ctrl+C. Mount a **different trusted drive** at `/mnt/backup` and export
the database. It contains filenames and cached verdicts. Keep it private.
Use the same account for scanning and copying (normally root).

```sh
db="$HOME/.local/state/av-scan/files.sqlite3"
mountpoint -q /mnt/backup && cp -i "$db" /mnt/backup/av-scan.sqlite3 &&
    cmp "$db" /mnt/backup/av-scan.sqlite3 && sync
```

Wait for the command to succeed and unmount the backup drive before
rewriting the rescue USB. Boot the new image, mount the backup drive at
`/mnt/backup` again and restore **before the first file scan**.

```sh
db="$HOME/.local/state/av-scan/files.sqlite3"
mountpoint -q /mnt/backup && test ! -e "$db" &&
    install -D -m 600 /mnt/backup/av-scan.sqlite3 "$db" &&
    cmp /mnt/backup/av-scan.sqlite3 "$db" && sync
```

The restore skips an existing database and does not merge entries.
Use only your own trusted backup. Reuse the same mount paths, engines and
profiles for cache hits. If in doubt, run `av-scan "$DIR" --strict --update`.

#### Scanner output and logs

From the repository root, run `./demo-av-scan.sh` to preview both scanners' output in about ten seconds using simulated data. No antivirus is required.

In an interactive terminal, `av-scan` refreshes up to eight lines of scanner
output below the elapsed time, progress (e.g. `12/48 (25%)`) and `OK` count.
The denominator is the current engine's queue, excluding cache hits.
`selected` and `cached` show the split and the reasons for selection.
Only distinct queued paths with recognizable reports advance progress.
Missing reports may leave it below 100%. The saved count covers clean
results only. Dr.Web labels are matched against known paths regardless
of extension or label text. Long lines are clipped.
The count can stay at zero while databases load. With redirected output
or `TERM=dumb`, the full stream scrolls with progress every five seconds.
Both scanners now log clean paths too.

At the end, `av-scan` prints each exit code and native summary, even with
`--no-log`. It keeps the last 20 lines per scanner in memory. If it cannot
find the summary there, it shows the last three lines and a warning.

Each run prints a separate log path per engine, such as
`/tmp/av-scan-clamav-*.log` or `/tmp/av-scan-drweb-*.log`. The logs contain
commands, update and scan output, errors and exit codes. They are created
with mode `0600` and may reveal private filenames. Use `--no-log` for
terminal output only. Copy important logs before rebooting. Large scans
can fill `/tmp`. These settings apply only to `av-scan`.

Use `--engine both` to require both scanners. The `quick`, `standard` and
`full` profiles use the recursive scan options below. By default the helper
requests no curing or deletion. Use `av-scan --boot` for boot records.

With `--update`, each scan is preceded by `freshclam` or `drweb-ctl update`.
An update failure skips that engine and lets the next one run. Dr.Web
requires a license. The summary shows the scan exit code per engine, or the failed update code.
An update failure returns 2. Otherwise one scanner retains its exit code.
With two scanners, both must return 0 for success, or the helper returns 1.
Read each report and check object counts to distinguish detections from errors.

### File repair with Dr.Web

Scan read-only first and back up important data. **Repair can change files,
including system files.** Shut Windows down fully and check `lsblk -f`.
If the partition is mounted read-only, run `umount /mnt/nt/sda1` first.
Replace `sda1` with the intended partition.

```sh
mount-nt --rw /dev/sda1 && av-scan /mnt/nt/sda1 --cure
umount /mnt/nt/sda1
```

`--rw` only grants write access. Repair requires the separate `--cure` flag.
Target a single writable NTFS mount directly under `/mnt/nt`, or a file
or directory on it. The helper checks the mount again just before repair. The parent
`/mnt/nt`, nested mounts and `--boot` are unsupported.

With `--cure`, only Dr.Web runs by default. It attempts to cure known viruses
and reports incurable files without removing or quarantining them. Use
`--engine both` to run a report-only ClamAV scan first. Review the report
and rescan read-only afterwards.

### When to stop Dr.Web

Leave automatic startup enabled. After the last Dr.Web scan, wait for all
scans and updates to finish. Stop the service before running ClamAV alone or
`memtester` to release the engine's memory.

```sh
systemctl stop drweb-configd
free -h
```

Run `systemctl start drweb-configd` to use it again before the next reboot.
It starts automatically at boot.

### Antivirus memory usage

Measured in QEMU on Debian 12 i386 with 768 MiB RAM and 4 GiB swap.
Each scanner ran separately on `/usr/bin/bash` with default settings and
no network. Dr.Web was stopped during the ClamAV test.

| Stage | Process RAM, MiB | Available RAM, MiB | Swap used, MiB |
|---|---:|---:|---:|
| Dr.Web before first scan | 27 | 602 | 0 |
| Dr.Web scanning | 435 | 134 | 95 |
| Dr.Web 25 s after scan | 435 | 135 | 94 |
| 3 s after stopping Dr.Web | 0 | 568 | < 1 |
| Before starting ClamAV | 0 | 590 | 0 |
| ClamAV scanning | 531 | 1 | 156 |
| 25 s after ClamAV exited | 0 | 641 | 6 |

Before scanning, `drweb-configd` itself used about 10 MiB. Two `drweb-se`
engine processes accounted for most of the memory and stayed resident.
Stopping the service freed about 433 MiB. ClamAV 1.4.6 finished successfully.
In a separate run available RAM fell below 1 MiB and swap peaked at 164 MiB.

Process RAM is the sum of proportional set sizes (PSS) for the Dr.Web
service or the PSS of `clamscan`. PSS divides shared pages among processes.
Available RAM (`MemAvailable`) and swap use are system-wide. Scanning rows
show the highest PSS sampled at roughly two-second intervals. Brief spikes
may be missing. Hardware, databases and archive contents affect memory use.

### ClamAV

`clamscan` returns 0 for no detections, 1 for detections and 2 for errors.
Check the file count. Background updates are disabled. Run `freshclam`
before scanning when online.

### Dr.Web

On an image without Dr.Web, connect Ethernet, check the clock and free
space (`df -h /`), then run the installer as root on the booted USB system.

```sh
install-drweb
systemctl status drweb-configd --no-pager
```

The installer adds the repository, installs Dr.Web, enables the service
and starts it on the running system. Changes persist on the USB drive.
Activate a license separately as described below. If the repository is
unreachable, check the network and run `install-drweb` again.

Both `--drweb` and `install-drweb` use APT to install `drweb-ctl`, `drweb-bases` and `drweb-update`
from the signed Dr.Web 11.1 i386 repository. No GUI is required. The script
checks the SHA-256 digest of a temporary [DEB](https://repo.drweb.com/drweb/drweb-repo11.1.deb)
before extracting the signing key. A changed file stops the build.
Verify the new key's origin before changing the digest in `install-drweb`.
The image excludes package archives. Podman may reuse a cached layer.

Once installed, `drweb-configd` starts at boot and creates
`/var/run/.com.drweb.public`. If `drweb-ctl` reports a missing socket
on an existing USB drive, enable and start the service.

```sh
systemctl enable --now drweb-configd
systemctl status drweb-configd --no-pager
drweb-ctl appinfo
```

Choose one command below for manual control. Wait for scans and updates
to finish before stopping. A stopped service stays down until started
again or the system reboots.

```sh
systemctl start drweb-configd
systemctl stop drweb-configd
systemctl restart drweb-configd
```

If startup fails, check `journalctl -b -u drweb-configd -n 50` and `free -h`.
Do not create the socket manually. If an update is running, wait for it to
finish and check the database date with `drweb-ctl baseinfo`.

If you built without a key, connect to the network after boot. For a
registered Dr.Web for Linux license, use `read` to keep the serial number
out of Bash history. It briefly appears in process arguments. Keep the
activated USB drive private.

```sh
read -rsp 'Dr.Web serial number: ' serial
echo
drweb-ctl license --GetRegistered "$serial"
unset serial
```

For a trial, run `drweb-ctl license --GetDemo` instead. Check the license
and database date. Run `drweb-ctl update` when online. Confirm that NTFS
mounts are read-only for the initial scan.

```sh
drweb-ctl license
drweb-ctl baseinfo
```

### Boot records

Check `lsblk -o NAME,TYPE,SIZE,MODEL,TRAN,FSTYPE,MOUNTPOINTS`. Here
`/dev/sda` is the internal MBR disk and `/dev/sda1` its NTFS partition.
Confirm the device is the intended disk before scanning.

The `--boot` mode requires Dr.Web and disables curing. It accepts `--update`
and `--no-log`. It rejects `--profile`, `--cure`, `--engine clamav` and `--engine both`.
Use `av-scan --boot ALL` for all disks including the USB drive.

```sh
av-scan --boot /dev/sda
av-scan --boot /dev/sda1
```

ClamAV 1.4.6 has no dedicated `bootscan` command. On disks with 512-byte sectors,
pipe a copy of the first disk sector (MBR) and partition sector (VBR) to
the signature scanner. These commands only read the disk. Verify that
each `dd` read 512 bytes and ClamAV processed the input. This omits the
rest of the boot area and cannot rule out a bootkit.

```sh
set -o pipefail
dd if=/dev/sda bs=512 count=1 | clamscan -
dd if=/dev/sda1 bs=512 count=1 | clamscan -
```

### Recursive directory scans

These direct commands use the same profile options and bypass the cache. These commands report findings without
deleting or curing files. Quick scans reduce coverage. Full scans raise
limits and may take considerable time and swap. Some files may still
remain unpacked or unexamined.

#### Dr.Web

`scan` descends into subdirectories automatically. Depth limits apply to
nested archives, mail, containers and packers. Each defaults to 8.
To check coverage, run `findmnt -R /mnt/nt/sda1` for the target mount,
then `drweb-ctl scan "$DIR" --Report DEBUG | less`. Search for a known
nested path with `/`. Check `Scanned objects` and `scan errors` in the
standard report. Symbolic links require `--FollowSymlinks`, which can
take the scan outside the chosen directory.

```sh
# Quick
drweb-ctl scan "$DIR" --ArchiveMaxLevel 1 --MailMaxLevel 1 --ContainerMaxLevel 1 --PackerMaxLevel 1

# Standard
drweb-ctl scan "$DIR"

# Full
drweb-ctl scan "$DIR" --ArchiveMaxLevel 16 --MailMaxLevel 16 --ContainerMaxLevel 16 --PackerMaxLevel 16
```

#### ClamAV

`-r` enables recursion. Direct `clamscan` calls also print clean files.
Quick mode disables archive extraction and skips files larger than 16 MiB.
Full mode raises limits and reports overruns. A `Heuristics.Limits.Exceeded`
warning alone does not confirm infection.

```sh
# Quick
clamscan -r --scan-archive=no --max-filesize=16M "$DIR"

# Standard
clamscan -r "$DIR"

# Full
clamscan -r --max-filesize=200M --max-scansize=800M --max-files=20000 \
    --max-recursion=24 --max-dir-recursion=50 --max-scantime=240000 \
    --alert-exceeds-max=yes "$DIR"
```

Check installed options with `drweb-ctl scan --help`, `drweb-ctl bootscan --help`
and `clamscan --help`. See the [Dr.Web manual](https://cdn-download.drweb.com/pub/drweb/unix/workstation/11.1/documentation/drweb-11.1-av-linux-en.pdf)
and [Debian 12 clamscan manual](https://manpages.debian.org/bookworm/clamav/clamscan.1.en.html).

## Tests and releases

Run `./test.sh` for offline Bash and Python tests and syntax checks of
the shell examples in both guides. The examples are not executed.
GitHub Actions runs these checks on pull requests and pushes to `main`.

After building, `./test-mount-nt.sh` checks NTFS, DHCP, Hard Disk Sentinel
startup and repair permissions with a simulated scanner in QEMU.
The optional `./test-drweb-key.sh` requires a Dr.Web build and uses a dummy key.

To prepare a draft, open **Actions → CI → Run workflow**, select `main`
and supply a new tag such as `v1.2.3`. After tests, the workflow builds
using `clamav.jethelix.ru` without Dr.Web or Intel firmware. It checks USB
boot and swap in QEMU, then runs `./test-mount-nt.sh`.

The `./package-release.sh` script checks the contents of `out/retro.img`,
including the absence of Dr.Web packages and the license key, and creates
`out/retront.img.xz` and `out/SHA256SUMS`. The workflow attaches these
two files to a draft GitHub Release. Review the draft before publishing
it manually.
