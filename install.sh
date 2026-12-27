#!/bin/sh
# Run with: sh install.sh. No automatic privilege escalation.
set -eu
cd "$(dirname "$0")"
if [ "$(uname -s)" != Linux ] || [ "$(id -u)" = 0 ]; then
    echo 'Для установки запустите мастер под обычным пользователем Linux.'
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys;sys.exit(sys.version_info < (3,11))'; then
    echo 'Требуется Python 3.11 или новее. См. INSTALL.md.'
    exit 1
fi
if [ ! -f installer/files.sha256 ] || ! sha256sum -c --quiet installer/files.sha256; then
    echo 'Не все файлы совпадают с выпуском. Распакуйте ZIP целиком в новую папку.'
    exit 1
fi
exec python3 -E -s -B simon.py "$@"
