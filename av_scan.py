#!/usr/bin/python3
import argparse
import contextlib
import pathlib
import shlex
import shutil
import subprocess
import sys
import tempfile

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


def run(command, log):
    header = "+ " + shlex.join(command)
    print(header, flush=True)
    try:
        if log is None:
            return subprocess.run(command).returncode
        log.write((header + "\n").encode())
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            while chunk := proc.stdout.read1(65536):
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
                log.write(chunk)
            code = proc.wait()
        log.write(f"\nExit code: {code}\n".encode())
        return code
    except OSError as error:
        print(error, file=sys.stderr)
        return 127


def main():
    parser = argparse.ArgumentParser(description="Scan files or boot records without curing or deleting data")
    parser.add_argument("path", help="File, directory or boot scan target")
    parser.add_argument(
        "--engine", choices=["auto", "clamav", "drweb", "both"], default="auto",
        help="Run installed scanners one at a time by default",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--profile", choices=CLAMAV, help="File scan profile (default: standard)")
    mode.add_argument("--boot", action="store_true", help="Scan boot records with Dr.Web on /dev/DEVICE or ALL")
    parser.add_argument("--update", action="store_true", help="Update databases before scanning")
    parser.add_argument("--no-log", action="store_true", help="Do not save logs in /tmp")
    args = parser.parse_args()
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
            "clamav": ["clamscan", "-ri", *CLAMAV[profile], path],
            "drweb": ["drweb-ctl", "scan", path],
        }
        if profile != "standard":
            depth = "1" if profile == "quick" else "16"
            for kind in ("Archive", "Mail", "Container", "Packer"):
                jobs["drweb"].extend([f"--{kind}MaxLevel", depth])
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

    results = {}
    update_failed = False
    for name in selected:
        scan = jobs[name]
        output = contextlib.nullcontext() if args.no_log else tempfile.NamedTemporaryFile(
            dir="/tmp", prefix=f"av-scan-{name}-", suffix=".log", delete=False, buffering=0
        )
        with output as log:
            if log:
                print(f"{name}: {log.name}", flush=True)
            if args.update:
                update = ["freshclam"] if name == "clamav" else ["drweb-ctl", "update"]
                code = run(update, log)
                if code:
                    update_failed = True
                    results[name] = ("update failed, scan skipped", code)
                    continue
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
