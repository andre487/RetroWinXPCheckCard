#!/usr/bin/python3
import argparse
import collections
import contextlib
import json
import os
import pathlib
import select
import shlex
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata

ARCHIVES = tuple(
    b".zip .zipx .7z .rar .cab .arj .ace .lha .lzh .tar .gz .tgz .bz2 .tbz .tbz2 "
    b".xz .txz .zst .tzst .lz .lzma .lz4 .z .jar .war .ear .apk .rpm .deb .cpio .iso .wim".split()
)
DEPTH = {"quick": 1, "standard": 2, "full": 3}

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


def display_text(line, width):
    # A filename can contain terminal controls or double-width characters.
    text = line.decode(errors="replace")
    result = []
    for char in text:
        if not char.isprintable():
            char = "?"
        width -= 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        if width < 0:
            break
        result.append(char)
    return "".join(result)


def draw(rows, status, previous):
    columns, height = shutil.get_terminal_size()
    count = min(8, max(0, height - 3))
    lines = [status.encode(), *list(rows)[-count:]] if count else [status.encode()]
    if previous:
        sys.stdout.write(f"\033[{min(previous, max(1, height - 1))}A")
    for line in lines:
        print("\r\033[2K" + display_text(line, columns - 1))
    sys.stdout.flush()
    return len(lines)


def scan_output(stream, engine, log, tail, remember=None, total=0):
    live = sys.stdout.isatty() and os.environ.get("TERM", "dumb") != "dumb"
    suffix = b": OK" if engine == "clamav" else b" - Ok"
    start = next_report = time.monotonic()
    clean = previous = done = 0
    last = ""
    pending = b""
    finished = False
    while not finished:
        if select.select([stream], [], [], max(0, next_report - time.monotonic()))[0]:
            chunk = stream.read1(65536)
            if chunk and log:
                log.write(chunk)
            data = pending + chunk
            finished = not chunk
            end = len(data) if finished else data.rfind(b"\n") + 1
            complete, pending = data[:end], data[end:]
            if complete and not live:
                emit(complete if complete.endswith(b"\n") else complete + b"\n", None)
            lines = complete.splitlines()
            for line in lines:
                tail.append(line)
                if not line.startswith(b"/"):
                    continue
                ok = line.endswith(suffix)
                if ok:
                    raw = line[:-len(suffix)]
                    clean += 1
                    last = raw.decode(errors="replace")
                elif engine == "clamav" and line.endswith(b": Empty file"):
                    raw = line.removesuffix(b": Empty file")
                    ok = True
                elif engine == "clamav" and line.endswith(b" FOUND"):
                    raw = line.rpartition(b": ")[0]
                elif engine == "drweb" and b" - " in line:
                    raw = line.rpartition(b" - ")[0]
                else:
                    continue
                if remember and remember(raw, ok):
                    done += 1
        now = time.monotonic()
        if now >= next_report or finished:
            progress = f"{done}/{total} ({100 * done // total}%) " if total else ""
            status = f"[{engine} {int(now - start)}s] {progress}OK: {clean}"
            if live:
                previous = draw(tail, status, previous)
            else:
                if last:
                    status += f" | Last OK: {last!r}"
                emit((status + "\n").encode(), None)
            next_report = now + (0.25 if live else 5)


def print_report(name, tail):
    lines = list(tail)
    for index in range(len(lines) - 1, -1, -1):
        line = lines[index].strip()
        if (name == "clamav" and line.strip(b"- ") == b"SCAN SUMMARY") or (
            name == "drweb" and line.startswith(b"Scanned objects:")
        ):
            lines = lines[index:]
            break
    else:
        print("No standard summary received. Last output:")
        lines = lines[-3:]
    for line in lines:
        if line.strip():
            print(display_text(line, len(line) * 2))


def run(command, log, tail=None, batch=None, remember=None, total=0):
    header = "+ " + shlex.join(command)
    print(header, flush=True)
    try:
        if log is None and tail is None:
            return subprocess.run(command).returncode
        if log:
            log.write((header + "\n").encode())
        with subprocess.Popen(command, stdin=batch, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            if tail is not None:
                engine = "clamav" if command[0] == "clamscan" else "drweb"
                scan_output(proc.stdout, engine, log, tail, remember, total)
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


def files(target, file_list, state):
    if file_list:
        with open(file_list, "rb") as source:
            for number, raw in enumerate(source, 1):
                name = os.fsdecode(raw.rstrip(b"\r\n"))
                if not name:
                    continue
                path = (target or pathlib.Path.cwd()) / name
                if (path.resolve() != path or not path.is_file()
                        or (target and not path.is_relative_to(target))):
                    raise ValueError(f"Invalid file at line {number}: {name!r}")
                yield path
    elif target.is_file():
        yield target
    else:
        def fail(error):
            raise error

        for root, dirs, names in os.walk(target, onerror=fail):
            if pathlib.Path(root) == state:
                dirs.clear()
                continue
            for name in names:
                path = pathlib.Path(root, name)
                yield path


def volume_id(path, device):
    if shutil.which("findmnt"):
        uuid = subprocess.check_output(
            ["findmnt", "-nro", "UUID", "-T", str(path)]
        ).strip()
        if uuid:
            return uuid
    # Device numbers alone can be reused after a reboot.
    return pathlib.Path("/proc/sys/kernel/random/boot_id").read_bytes().strip() + b":" + str(device).encode()


def metadata(info):
    return f"{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}"


def inventory(db, target, file_list, state):
    db.execute("""CREATE TABLE IF NOT EXISTS clean (
        path BLOB, volume BLOB, engine TEXT, profile TEXT, stamp TEXT,
        PRIMARY KEY(path, volume, engine, profile)) WITHOUT ROWID""")
    db.execute("CREATE TEMP TABLE files (path BLOB PRIMARY KEY, volume BLOB, stamp TEXT, queued TEXT) WITHOUT ROWID")
    volumes = {}
    print("Indexing files...", flush=True)
    for path in files(target, file_list, state):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            continue
        raw = os.fsencode(path)
        if b"\n" in raw or b"\r" in raw:
            raise ValueError(f"Unsupported line break in path: {path!r}")
        if info.st_dev not in volumes:
            volumes[info.st_dev] = volume_id(path, info.st_dev)
        db.execute("INSERT OR IGNORE INTO files VALUES (?, ?, ?, NULL)",
                   (raw, volumes[info.st_dev], metadata(info)))
    total = db.execute("SELECT count(*) FROM files").fetchone()[0]
    if file_list and not total:
        raise ValueError("Empty file list")
    db.commit()
    return total


def drweb_path(db, reported):
    # Labels vary by engine version. Match the longest known path, including
    # completed files so duplicate reports cannot spill over to a shorter name.
    while reported:
        if db.execute("SELECT 1 FROM files WHERE path=?", (reported,)).fetchone():
            return reported
        parts = reported.rsplit(None, 1)
        if len(parts) != 2 or b"/" in parts[1]:
            return None
        reported = parts[0]


def scan_files(db, total, name, profile, command, log, tail):
    scope = (name, profile)
    separator = b"\n" if name == "clamav" else b"\0"
    reasons = collections.Counter()
    with tempfile.TemporaryFile() as batch:
        for path, volume, depth in db.execute("""
            SELECT f.path, f.volume, (
                SELECT max(CASE WHEN c.stamp != f.stamp THEN 0
                    WHEN c.profile='full' THEN 3 WHEN c.profile='standard' THEN 2 ELSE 1 END)
                FROM clean AS c WHERE c.path=f.path AND c.volume=f.volume AND c.engine=?
            ) FROM files AS f
        """, (name,)):
            if depth is None:
                reasons["no record"] += 1
            elif depth == 0:
                reasons["metadata changed"] += 1
            elif depth < DEPTH[profile] and path.lower().endswith(ARCHIVES):
                reasons["deeper archive check"] += 1
            else:
                continue
            if depth is not None:
                db.execute("DELETE FROM clean WHERE path=? AND volume=? AND engine=?",
                           (path, volume, name))
            db.execute("UPDATE files SET queued=? WHERE path=?", (name, path))
            batch.write(path + separator)
        db.commit()
        count = sum(reasons.values())
        details = ", ".join(f"{key}: {value}" for key, value in reasons.items())
        message = f"{name}: selected {count}, cached {total - count} (profile: {profile}) {details}"
        emit((message.rstrip() + "\n").encode(), log)
        if not count:
            return "no files selected", 0

        saved = 0

        def remember(path, ok=True):
            nonlocal saved
            if name == "drweb":
                path = drweb_path(db, path)
                if path is None:
                    return False
            row = db.execute(
                "UPDATE files SET queued=NULL WHERE path=? AND queued=? RETURNING volume, stamp",
                (path, name),
            ).fetchone()
            if not row or not ok:
                return bool(row)
            volume, stamp = row
            try:
                info = os.lstat(path)
            except OSError:
                return True
            if metadata(info) == stamp:
                db.execute("INSERT OR REPLACE INTO clean VALUES (?, ?, ?, ?, ?)",
                           (path, volume, *scope, stamp))
                saved += 1
                if saved % 1000 == 0:
                    db.commit()
            return True

        batch.seek(0)
        try:
            code = run(command, log, tail, batch, remember, count)
        except KeyboardInterrupt:
            db.commit()
            print(f"\nInterrupted. Saved {saved} confirmed results for {name}.", file=sys.stderr)
            raise
        db.commit()
        emit(f"{name}: saved {saved}/{count} clean results\n".encode(), log)
        return "scan", code


def main():
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Scan files or boot records. Skip unchanged files indefinitely by default. "
                    "Only known archive extensions are revisited on profile upgrades. "
                    "Use --strict after signature updates.",
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--strict", action="store_true", help="Rescan all files and refresh cached results")
    selection.add_argument("--file-list", metavar="FILE", help="Force a rescan of listed files, one per line")
    parser.add_argument("path", nargs="?", help="File, directory or boot scan target")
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
    if args.boot and (args.strict or args.file_list is not None):
        parser.error("File selection options cannot be used with --boot")
    if args.file_list == "":
        parser.error("Specify a file list")
    if args.path == "" or (not args.path and (not args.file_list or args.cure)):
        parser.error("Specify a target")
    if args.cure:
        if args.boot or args.engine == "clamav":
            parser.error("--cure requires a Dr.Web file scan")
        if args.engine == "auto":
            args.engine = "drweb"
    target = pathlib.Path(args.path) if args.path else None
    if args.boot:
        if args.engine not in ("auto", "drweb"):
            parser.error("Boot scans require Dr.Web")
        if args.path != "ALL" and not (args.path.startswith("/dev/") and target.is_block_device()):
            parser.error("Specify a block device under /dev/ or ALL")
        args.engine = "drweb"
        jobs = {"drweb": ["drweb-ctl", "bootscan", args.path, "--Cure", "No"]}
    else:
        if target and not (target.is_file() or target.is_dir()):
            parser.error("Specify an existing file or directory")
        target = target.resolve() if target else None
        if target == pathlib.Path("/mnt/nt") and not any(p.is_mount() for p in target.iterdir()):
            parser.error("No mounted partitions. Run mount-nt first")
        if args.file_list and target and not target.is_dir():
            parser.error("A file list requires a directory as its root")
        profile = args.profile or "standard"
        # Run ClamAV first because the Dr.Web engine stays resident after scanning.
        jobs = {
            "clamav": ["clamscan", "--file-list=/dev/stdin", *CLAMAV[profile]],
            "drweb": ["drweb-ctl", "scan", "--Stdin0"],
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
    if args.cure and not writable_ntfs(str(target)):
        parser.error("--cure requires one writable NTFS partition under /mnt/nt. Check mount-nt --rw")

    if args.boot:
        return execute(args, selected, jobs, parser, None, 0, target)
    state = pathlib.Path.home() / ".local/state/av-scan"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(state / "files.sqlite3")) as db:
        try:
            total = inventory(db, target, args.file_list, state)
            if args.strict or args.file_list or args.cure:
                flag = "--strict" if args.strict else "--file-list" if args.file_list else "--cure"
                print(f"Forced scan ({flag}): ignoring cached results.", flush=True)
                db.executemany("""
                    DELETE FROM clean WHERE engine=?
                    AND (path, volume) IN (SELECT path, volume FROM files)
                """, [(name,) for name in selected])
                db.commit()
        except ValueError as error:
            parser.error(str(error))
        return execute(args, selected, jobs, parser, db, total, target)


def execute(args, selected, jobs, parser, db, total, target):
    results = {}
    reports = {}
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
                if not writable_ntfs(str(target)):
                    parser.error("Cannot confirm writable NTFS mount. Cure cancelled")
                print(f"Dr.Web may modify infected files under {target}", flush=True)
            reports[name] = collections.deque(maxlen=20)
            if args.boot:
                results[name] = ("scan", run(scan, log, reports[name]))
            else:
                results[name] = scan_files(
                    db, total, name, args.profile or "standard",
                    scan, log, reports[name],
                )
                if results[name][0] != "scan":
                    del reports[name]

    print("\n=== Scan results ===")
    for name, (step, code) in results.items():
        print(f"{name}: {step}, exit code {code}")
        if name in reports:
            print_report(name, reports[name])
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
    except (OSError, sqlite3.Error, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
