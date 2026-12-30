#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
demo=$(mktemp -d)
trap 'rm -rf -- "$demo"' EXIT

for folder in WINDOWS/system32 'Program Files/Example' 'Documents/Архив'; do
    mkdir -p "$demo/disk/$folder"
    touch "$demo/disk/$folder"/file-{01..16}.dat
done

cat > "$demo/clamscan" <<'ENGINE'
#!/bin/bash
suffix=': OK'
separator=$'\n'
if [[ $0 == */drweb-ctl ]]; then
    suffix=' - Ok'
    separator=''
fi
while IFS= read -r -d "$separator" path; do
    printf '%s%s\n' "$path" "$suffix"
    /bin/sleep 0.1
done
if [[ $0 == */drweb-ctl ]]; then
    echo 'Scanned objects: 48, scan errors: 0, threats found: 0, threats neutralized: 0.'
else
    echo '----------- SCAN SUMMARY -----------'
    echo 'Scanned directories: 3'
    echo 'Scanned files: 48'
    echo 'Infected files: 0'
fi
ENGINE
chmod +x "$demo/clamscan"
ln -s clamscan "$demo/drweb-ctl"

echo 'DEMO ONLY — simulated files and results. No antivirus will run.'
# Only the two simulated scanners are visible to av-scan.
HOME="$demo" PATH="$demo" "$(command -v python3)" -B av_scan.py "$demo/disk" --engine both --no-log
