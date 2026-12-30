#!/usr/bin/python3
import argparse
import contextlib
import json
import pathlib
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

CLAMAV = {
    "quick": ["--scan-archive=no", "--max-filesize=16M"],
    "standard": [],
    "full": [
        "--max-filesize=200M",
        "--max-scansize=800M",
        "--max-files=20000",
        "--max-recursion=24",
        "--max-dir-recursion=50",
        "--max-scantime=240000",
        "--alert-exceeds-max=yes",
    ],
}


def emit(data, log):
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
    if log:
        log.write(data)


def scan_output(stream, engine, log):
    suffix = b": OK" if engine == "clamav" else b" - Ok"
    start = time.monotonic()
    next_report = start + 5
    clean = reported = 0
    last = ""
    pending = b""
    finished = False
    while not finished:
        if select.select([stream], [], [], max(0, next_report - time.monotonic()))[0]:
            chunk = stream.read1(65536)
            *lines, pending = (pending + chunk).split(b"\n")
            for line in lines:
                if line.startswith(b"/") and line.endswith(suffix):
                    clean += 1
                    last = line[:-len(suffix)].decode(errors="replace")
                    if clean == 1:
                        next_report = start
                    if engine == "drweb" and log:
                        log.write(line + b"\n")
                else:
                    emit(line + b"\n", log)
            if not chunk:
                if pending:
                    emit(pending + b"\n", log)
                finished = True
        now = time.monotonic()
        if now >= next_report or (finished and clean != reported):
            status = f"[{engine} {int(now - start)}s] OK: {clean}"
            if last:
                status += f" | Last OK: {last!r}"
            emit((status + "\n").encode(), log)
            reported = clean
            next_report = now + 5


def run(command, log):
    header = "+ " + shlex.join(command)
    print(header, flush=True)
    try:
        scanning = command[0] == "clamscan" or command[:2] == ["drweb-ctl", "scan"]
        if log is None and not scanning:
            return subprocess.run(command).returncode
        if log:
            log.write((header + "\n").encode())
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            if scanning:
                scan_output(proc.stdout, "clamav" if command[0] == "clamscan" else "drweb", log)
            else:
                while chunk := proc.stdout.read1(65536):
                    emit(chunk, log)
            code = proc.wait()
        if log:
            log.write(f"\nExit code: {code}\n".encode())
        return code
    except OSError as error:
        print(error, file=sys.stderr)
        return 127


def writable_ntfs(path):
    # ntfs-3g appears as fuseblk. Verify the underlying filesystem as well.
    try:
        mounts = subprocess.check_output([
            "findmnt", "-J", "-R", "-o", "TARGET,SOURCE,FSTYPE,OPTIONS", "-T", path
        ])
        mount, = json.loads(mounts)["filesystems"]
        root = pathlib.Path(mount["target"])
        if (root.parent != pathlib.Path("/mnt/nt") or not pathlib.Path(path).is_relative_to(root)
                or mount.get("children") or "rw" not in mount["options"].split(",")
                or mount["fstype"] not in ("fuseblk", "ntfs3", "ntfs")):
            return False
        return subprocess.check_output([
            "blkid", "-p", "-s", "TYPE", "-o", "value", "--", mount["source"]
        ]).strip() == b"ntfs"
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError):
        return False


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Scan files or boot records. Report only by default.")
    parser.add_argument("path", help="File, directory or boot scan target")
    parser.add_argument(
        "--engine", choices=["auto", "clamav", "drweb", "both"], default="auto",
        help="Run installed scanners one at a time by default",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--profile", choices=CLAMAV, help="File scan profile (default: standard)")
    mode.add_argument("--boot", action="store_true", help="Scan boot records with Dr.Web on /dev/DEVICE or ALL")
    parser.add_argument("--cure", action="store_true", help="Let Dr.Web repair infected files on one writable NTFS mount")
    parser.add_argument("--update", action="store_true", help="Update databases before scanning")
    parser.add_argument("--no-log", action="store_true", help="Do not save logs in /tmp")
    args = parser.parse_args()
    if args.cure:
        if args.boot or args.engine == "clamav":
            parser.error("--cure requires a Dr.Web file scan")
        if args.engine == "auto":
            args.engine = "drweb"
    target = pathlib.Path(args.path)
    if args.boot:
        if args.engine not in ("auto", "drweb"):
            parser.error("Boot scans require Dr.Web")
        if args.path != "ALL" and not (args.path.startswith("/dev/") and target.is_block_device()):
            parser.error("Specify a block device under /dev/ or ALL")
        args.engine = "drweb"
        jobs = {"drweb": ["drweb-ctl", "bootscan", args.path, "--Cure", "No"]}
    else:
        if not args.path or not (target.is_file() or target.is_dir()):
            parser.error("Specify an existing file or directory")
        path = str(target.resolve())
        if path == "/mnt/nt" and not any(p.is_mount() for p in target.iterdir()):
            parser.error("No mounted partitions. Run mount-nt first")
        profile = args.profile or "standard"
        # Run ClamAV first because the Dr.Web engine stays resident after scanning.
        jobs = {
            "clamav": ["clamscan", "-r", *CLAMAV[profile], path],
            "drweb": ["drweb-ctl", "scan", path],
        }
        if profile != "standard":
            depth = "1" if profile == "quick" else "16"
            for kind in ("Archive", "Mail", "Container", "Packer"):
                jobs["drweb"].extend([f"--{kind}MaxLevel", depth])
        if args.cure:
            jobs["drweb"].extend(["--OnKnownVirus", "CURE", "--OnIncurable", "REPORT"])
    selected = []
    for name, scan in jobs.items():
        if args.engine not in ("auto", "both", name):
            continue
        if shutil.which(scan[0]):
            selected.append(name)
        elif args.engine != "auto":
            parser.error(f"{name} is not installed")
    if not selected:
        parser.error("No antivirus scanners available")
    if args.cure and not writable_ntfs(path):
        parser.error("--cure requires one writable NTFS partition under /mnt/nt. Check mount-nt --rw")

    results = {}
    update_failed = False
    for index, name in enumerate(selected, 1):
        scan = jobs[name]
        output = contextlib.nullcontext() if args.no_log else tempfile.NamedTemporaryFile(
            dir="/tmp", prefix=f"av-scan-{name}-", suffix=".log", delete=False, buffering=0
        )
        with output as log:
            if log:
                print(f"{name}: {log.name}", flush=True)
            print(f"Engine {index}/{len(selected)}: {name}", flush=True)
            if args.update:
                update = ["freshclam"] if name == "clamav" else ["drweb-ctl", "update"]
                code = run(update, log)
                if code:
                    update_failed = True
                    results[name] = ("update failed, scan skipped", code)
                    continue
            if args.cure and name == "drweb":
                if not writable_ntfs(path):
                    parser.error("Cannot confirm writable NTFS mount. Cure cancelled")
                print(f"Dr.Web may modify infected files under {path}", flush=True)
            results[name] = ("scan", run(scan, log))

    for name, (step, code) in results.items():
        print(f"{name}: {step}, exit code {code}")
    if update_failed:
        return 2
    if len(results) == 1:
        _, code = results[selected[0]]
        return code if code >= 0 else 128 - code
    return int(any(status for _, status in results.values()))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except OSError as error:
        sys.exit(str(error))
