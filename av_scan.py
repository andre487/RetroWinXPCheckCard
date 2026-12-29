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
    parser = argparse.ArgumentParser(description="Проверка файлов без лечения и удаления")
    parser.add_argument("path", help="Файл или каталог")
    parser.add_argument(
        "--engine", choices=["auto", "clamav", "drweb", "both"], default="auto",
        help="По умолчанию все установленные по очереди",
    )
    parser.add_argument("--profile", choices=CLAMAV, default="standard")
    parser.add_argument("--update", action="store_true", help="Сначала обновить базы")
    parser.add_argument("--no-log", action="store_true", help="Не создавать отчёты в /tmp")
    args = parser.parse_args()
    target = pathlib.Path(args.path)
    if not args.path or not (target.is_file() or target.is_dir()):
        parser.error("Укажите существующий файл или каталог")
    path = str(target.resolve())
    if path == "/mnt/nt" and not any(p.is_mount() for p in target.iterdir()):
        parser.error("Нет подключённых разделов. Выполните mount-nt")

    # Run ClamAV first because the Dr.Web engine stays resident after scanning.
    jobs = {
        "clamav": (["freshclam"], ["clamscan", "-ri", *CLAMAV[args.profile], path]),
        "drweb": (["drweb-ctl", "update"], ["drweb-scan", path, args.profile]),
    }
    selected = []
    for name, (_, scan) in jobs.items():
        if args.engine not in ("auto", "both", name):
            continue
        if shutil.which(scan[0]):
            selected.append(name)
        elif args.engine != "auto":
            parser.error(f"Не установлен {name}")
    if not selected:
        parser.error("Нет доступных антивирусов")

    results = {}
    update_failed = False
    for name in selected:
        update, scan = jobs[name]
        output = contextlib.nullcontext() if args.no_log else tempfile.NamedTemporaryFile(
            dir="/tmp", prefix=f"av-scan-{name}-", suffix=".log", delete=False, buffering=0
        )
        with output as log:
            if log:
                print(f"{name}: {log.name}", flush=True)
            if args.update:
                code = run(update, log)
                if code:
                    update_failed = True
                    results[name] = ("обновление не удалось, проверка пропущена", code)
                    continue
            results[name] = ("сканирование", run(scan, log))

    for name, (step, code) in results.items():
        print(f"{name}: {step}, код {code}")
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
