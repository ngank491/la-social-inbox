#!/bin/bash
# Dựng bản cài đặt Windows (dist/LA-Social-Inbox-Setup-<phiên bản>.exe) — chạy trên Linux, cần: python3 + pip, curl,
# unzip, node + npm, makensis (apt install nsis). Không cần Windows. PYTHON=<python có pip> nếu python3 của máy không có pip.
#   bash windows/build.sh [phiên bản]     (phiên bản lấy từ lasi/version.py)
# Gồm: Python nhúng cho Windows, thư viện trong requirements.txt (bản win_amd64), mã lasi/ + webui/, ffprobe.exe (FFmpeg LGPL).
set -euo pipefail
cd "$(dirname "$0")"
VERSION="$(sed -n 's/^VERSION = "\([0-9]*\.[0-9]*\.[0-9]*\)".*/\1/p' ../lasi/version.py)"
[ -n "$VERSION" ] || { echo "Không đọc được phiên bản trong lasi/version.py" >&2; exit 1; }
if [ -n "${1:-}" ] && [ "$1" != "$VERSION" ]; then      # lệch số thì phần mềm sẽ báo cập nhật sai
  echo "lasi/version.py ghi $VERSION, khác $1 — sửa lasi/version.py trước." >&2; exit 1
fi
PYVER=3.12.10
PYTAG=312
NODEVER=24.19.0
NODESHA=57f71ab3652e797d84acddc79c81cc9ff1c6ddb2a1974cdb83f00fee9bff4c73      # nodejs.org/dist/v<bản>/SHASUMS256.txt
FFMPEG_URL=https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n8.1-latest-win64-lgpl-8.1.zip
BUILD=build
STAGE=$BUILD/stage
DL=$BUILD/dl

mkdir -p "$DL"
rm -rf "$STAGE"
mkdir -p "$STAGE/python" "$STAGE/app" "$STAGE/bin"

# 1. Python nhúng
[ -s "$DL/python-$PYVER-embed-amd64.zip" ] || curl -fsSL -o "$DL/python-$PYVER-embed-amd64.zip" \
  "https://www.python.org/ftp/python/$PYVER/python-$PYVER-embed-amd64.zip"
unzip -q "$DL/python-$PYVER-embed-amd64.zip" -d "$STAGE/python"
cat > "$STAGE/python/python$PYTAG._pth" <<EOF
python$PYTAG.zip
.
Lib\\site-packages
..\\app
import site
EOF

# 2. Thư viện bản Windows. pip không xét điều kiện "sys_platform == win32" cho máy đích nên thêm tay những gói chỉ
#    Windows mới cần (colorama cho click + loguru, win32-setctime cho loguru, tzdata cho zoneinfo + pandas).
"${PYTHON:-python3}" -m pip install -q --disable-pip-version-check --no-compile --target "$STAGE/python/Lib/site-packages" \
  --platform win_amd64 --python-version "$PYTAG" --implementation cp --abi "cp$PYTAG" --only-binary=:all: \
  -r ../requirements.txt colorama tzdata win32-setctime
# Báo nếu còn gói phụ thuộc chỉ dành cho Windows mà chưa có
"${PYTHON:-python3}" - "$STAGE/python/Lib/site-packages" <<'EOF'
import pathlib, re, sys
sp = pathlib.Path(sys.argv[1])
have = {re.sub(r"[-_.]+", "-", p.name.split("-")[0]).lower() for p in sp.glob("*.dist-info")}
miss = set()
for meta in sp.glob("*.dist-info/METADATA"):
    for line in meta.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"Requires-Dist: ([A-Za-z0-9_.-]+).*;(.*)", line)
        if m and re.search(r"""(sys_platform\s*==\s*["']win32|platform_system\s*==\s*["']Windows|os_name\s*==\s*["']nt)""", m[2]) \
                and "extra" not in m[2]:
            name = re.sub(r"[-_.]+", "-", m[1]).lower()
            if name not in have:
                miss.add(name)
if miss:
    sys.exit("Thiếu gói chỉ dành cho Windows: " + ", ".join(sorted(miss)))
EOF
find "$STAGE/python/Lib/site-packages" -name "__pycache__" -prune -exec rm -rf {} +

# 3. Mã nguồn
cp -r ../lasi ../webui ../LICENSE ../THIRD-PARTY-NOTICES.md ../README.md ../requirements.txt "$STAGE/app/"
find "$STAGE/app" -name "__pycache__" -prune -exec rm -rf {} +

# 4. ffprobe.exe (đọc kích thước / thời lượng video khi đăng)
[ -s "$DL/ffmpeg.zip" ] || curl -fsSL -o "$DL/ffmpeg.zip" "$FFMPEG_URL"
unzip -q -j -o "$DL/ffmpeg.zip" "*/bin/ffprobe.exe" -d "$STAGE/bin"
unzip -q -j -o "$DL/ffmpeg.zip" "*/LICENSE.txt" -d "$STAGE/bin"
mv "$STAGE/bin/LICENSE.txt" "$STAGE/bin/FFmpeg-LICENSE.txt"

# 5. Bộ kết nối Zalo: node.exe + mã + thư viện (thuần JavaScript nên cài trên Linux dùng được cho Windows)
[ -s "$DL/node-$NODEVER.zip" ] || curl -fsSL -o "$DL/node-$NODEVER.zip" "https://nodejs.org/dist/v$NODEVER/node-v$NODEVER-win-x64.zip"
echo "$NODESHA  $DL/node-$NODEVER.zip" | sha256sum -c --quiet -
unzip -q -j -o "$DL/node-$NODEVER.zip" "*/node.exe" -d "$STAGE/bin"
unzip -q -p "$DL/node-$NODEVER.zip" "node-v$NODEVER-win-x64/LICENSE" > "$STAGE/bin/Node-LICENSE.txt"
mkdir -p "$STAGE/app/zalo"
cp -r ../zalo/src ../zalo/package.json ../zalo/package-lock.json "$STAGE/app/zalo/"
(cd "$STAGE/app/zalo" && npm ci --omit=dev --ignore-scripts --no-audit --no-fund)
if find "$STAGE/app/zalo/node_modules" -name "*.node" | grep -q .; then
  echo "Có thư viện Zalo biên dịch riêng cho Linux, không dùng được trên Windows." >&2; exit 1
fi

# 6. Đóng gói
mkdir -p ../dist
makensis -V2 -DVERSION="$VERSION" -DSTAGE="$STAGE" -DOUTFILE="../dist/LA-Social-Inbox-Setup-$VERSION.exe" installer.nsi
ls -la "../dist/LA-Social-Inbox-Setup-$VERSION.exe"
