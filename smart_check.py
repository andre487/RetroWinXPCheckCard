#!/usr/bin/python3
import argparse
import json
import os
import stat
import subprocess
import sys
import time

ATTRIBUTES = {
    5: "Переназначенные секторы",
    187: "Неисправимые ошибки",
    197: "Нестабильные секторы",
    198: "Неисправимые секторы",
    199: "Ошибки передачи CRC",
}


def read_disk(device):
    result = subprocess.run(
        ["smartctl", "-j", "-a", device], stdout=subprocess.PIPE, timeout=60
    )
    data = json.loads(result.stdout)
    if result.returncode & 7:
        for message in data.get("smartctl", {}).get("messages", []):
            print(message["string"], file=sys.stderr)
        if result.returncode & 3:
            raise SystemExit(f"Не удалось прочитать SMART. Проверьте smartctl -a {device}")
        print("! Доступна только часть данных SMART", file=sys.stderr)
    return data, result.returncode


def history(data):
    return data.get("ata_smart_self_test_log", {}).get("standard", {}).get("table", [])


def summary(data, code):
    passed = data.get("smart_status", {}).get("passed")
    print("Диск:", data.get("model_name", "?"))
    print("SMART:", {True: "PASSED", False: "FAILED"}.get(passed, "нет оценки"))
    print("Часы работы:", data.get("power_on_time", {}).get("hours", "?"))
    print("Температура, °C:", data.get("temperature", {}).get("current", "?"))
    warning = bool(code) or passed is not True
    for attr in data.get("ata_smart_attributes", {}).get("table", []):
        name = ATTRIBUTES.get(attr["id"])
        if name:
            raw = attr["raw"]["value"]
            print("!" if raw else " ", name, raw)
            warning |= bool(raw)
    if code & 0x30:
        print("! Достигнут порог атрибута сейчас или в прошлом")
    if code & 0xC0:
        print("! В журнале диска или самотестов есть ошибки")
    if history(data):
        entry = history(data)[0]
        warning |= entry["status"]["value"] != 0
        print("Последний тест:", entry["type"]["string"], entry["status"]["string"],
              "наработка, ч:", entry["lifetime_hours"])
        if "lba" in entry:
            print("Первый проблемный LBA:", entry["lba"])
    return int(warning)


def self_test(data):
    return data.get("ata_smart_data", {}).get("self_test", {})


def wait_for_test(device, kind, before):
    minutes = self_test(before).get("polling_minutes", {}).get(
        "short" if kind == "short" else "extended"
    )
    print("Оценка диска, мин:", minutes or "неизвестно", flush=True)
    deadline = time.monotonic() + 60 * (2 * (minutes or 720) + 10)
    idle = 0
    while time.monotonic() < deadline:
        time.sleep(10)
        data, code = read_disk(device)
        if data.get("serial_number") != before.get("serial_number"):
            raise SystemExit("Диск изменился")
        status = self_test(data).get("status", {})
        if "remaining_percent" in status:
            print("Осталось:", status["remaining_percent"], "%", flush=True)
            idle = 0
            continue
        log = history(data)
        if log and log != history(before):
            entry = log[0]
            if entry["type"]["value"] == (1 if kind == "short" else 2):
                result = entry["status"]["value"] >> 4
                if result != 15:
                    warning = summary(data, code)
                    if result in (1, 2, 3):
                        raise SystemExit("Тест прерван или не завершён")
                    return warning if result == 0 else 1
        idle += 1
        if idle >= 6:
            raise SystemExit("Новой записи о тесте нет. Результат не подтверждён")
    raise SystemExit("Время ожидания истекло. Проверьте smartctl -c")


def main():
    parser = argparse.ArgumentParser(description="Сводка SMART и самотест ATA")
    parser.add_argument("device")
    parser.add_argument("test", nargs="?", choices=["short", "long"])
    args = parser.parse_args()
    device = os.path.realpath(args.device)
    if not stat.S_ISBLK(os.stat(device).st_mode) or os.path.exists(
        f"/sys/class/block/{os.path.basename(device)}/partition"
    ):
        parser.error("Укажите диск, например /dev/sda")
    data, code = read_disk(device)
    warning = summary(data, code)
    test = self_test(data)
    if "remaining_percent" in test.get("status", {}):
        print("Тест уже идёт. Осталось:", test["status"]["remaining_percent"], "%")
        return 1 if args.test else warning
    if not args.test:
        return warning
    if "status" not in test or "standard" not in data.get("ata_smart_self_test_log", {}):
        parser.error("Для самотеста нужны статус и стандартный журнал ATA")
    if data.get("smart_status", {}).get("passed") is False:
        parser.error("SMART FAILED. Сначала спасите данные")
    subprocess.run(["smartctl", "-t", args.test, device], check=True, timeout=60)
    return wait_for_test(device, args.test, data)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("Опрос остановлен. Запущенный тест может продолжаться на диске")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
