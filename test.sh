#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
for script in *.sh drweb-scan drweb-bootscan install-drweb; do
    bash -n "$script"
done
python3 -B -m unittest discover -v
./test-drweb-scan.sh
expect_usage() {
    local message
    if message=$(./build.sh "$@" 2>&1); then exit 1; fi
    [[ $message == Usage:* ]]
}
expect_usage --second-layout us,ru
expect_usage --clamav-mirror 'bad/host'
expect_usage --swap-mib 2049
expect_usage --swap-mib 128 --swap-count 0
expect_usage --drweb --drweb-key /dev/null
# Check examples without running any of the documented disk operations.
for doc in README.md README.ru.md; do
    sed -n '/^```sh$/,/^```$/{ /^```/!p; }' "$doc" | bash -n
done
