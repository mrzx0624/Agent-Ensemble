#!/bin/bash
# Usage: bash macos/build.sh [output-directory]
set -euo pipefail

[[ "$(uname -s -m)" == "Darwin arm64" ]] || {
  echo "请在 Apple 芯片的 Mac 上使用原生终端构建。" >&2
  exit 1
}
out="${1:-$(mktemp -d "${TMPDIR:-/tmp}/Agent-Ensemble.XXXXXXXX")}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
app="$out/万籁有声.app"
zip="$out/Agent-Ensemble-macOS-arm64.zip"
[[ ! -e "$app" && ! -e "$zip" ]] || {
  echo "输出已存在，请指定新的输出目录。" >&2
  exit 1
}
cd "$(dirname "$0")/.."
work="$(mktemp -d "${TMPDIR:-/tmp}/Agent-Ensemble-build.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
contents="$work/万籁有声.app/Contents"
resources="$contents/Resources"
binary="$contents/MacOS/AgentEnsemble"
cache="${TMPDIR:-/tmp}/agent-ensemble-swift-modules"
mkdir -p "$resources" "$contents/MacOS"
python3 -B agent_ensemble/cli.py pack "$resources/agent-ensemble.pyz"
# Keep only the installer inputs. It rebuilds the personal market after confirmation.
python3 -B tools/codex_plugin.py build --mcp-only "$work/plugin.zip" >/dev/null
ditto -x -k "$work/plugin.zip" "$work/unpacked"
plugin="plugins/agent-ensemble"
mkdir -p "$resources/Codex/$plugin/assets"
(
  cd "$work/unpacked/agent-ensemble-codex"
  cp install.py "$resources/Codex/"
  cp "$plugin/agent-ensemble.pyz" "$plugin/LICENSE" "$resources/Codex/$plugin/"
  cp "$plugin/assets/icon.svg" "$resources/Codex/$plugin/assets/"
)
cp LICENSE "$resources/"
cp 万籁有声.svg "$resources/Brand.svg"
# Keep the glyph, background and ink together. The first developer is the example on the home screen.
python3 -B - "$resources" <<'PY'
from pathlib import Path
from xml.etree import ElementTree as ET
import plistlib, sys

page = Path("万籁有声.html").read_text(encoding="utf-8")
sprite = ET.fromstring(page.split("<!-- role-marks -->")[1])
ET.register_namespace("", "http://www.w3.org/2000/svg")
marks = {}
for symbol in sprite.findall(".//{*}symbol"):
    duty = symbol.attrib["data-roles"].split()[0]
    if duty not in ("统筹", "分析", "开发", "测试", "评审") or duty in marks:
        continue
    name = symbol.attrib["id"].removeprefix("mark-")
    ink = next(item.attrib["stroke"] for item in symbol.iter() if "stroke" in item.attrib)
    icon = ET.Element(sprite.tag, width="144", height="144", viewBox=symbol.attrib["viewBox"])
    icon.extend(symbol)
    marks[duty] = dict(name=name, ink=int(ink[1:], 16), image=ET.tostring(icon, encoding="utf-8"))
if len(marks) != 5:
    sys.exit("缺少启动页角色图标")
(Path(sys.argv[1]) / "Roles.plist").write_bytes(plistlib.dumps(marks, fmt=plistlib.FMT_BINARY))
PY
cat > "$contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>io.github.mrzx0624.AgentEnsemble</string>
  <key>CFBundleName</key><string>万籁有声</string>
  <key>CFBundleDisplayName</key><string>万籁有声 · Agent Ensemble</string>
  <key>CFBundleExecutable</key><string>AgentEnsemble</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>3.0.1</string>
  <key>CFBundleVersion</key><string>3.0.1</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSRequiresNativeExecution</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
PLIST
plutil -lint "$contents/Info.plist"
xcrun swift -module-cache-path "$cache" macos/Icon.swift 万籁有声.svg "$resources/AppIcon.icns"
xcrun swiftc -module-cache-path "$cache" -swift-version 5 -target arm64-apple-macosx13.0 \
  -Osize -Xlinker -dead_strip macos/main.swift macos/ProjectHome.swift -o "$binary"
xcrun strip -x "$binary"
[[ "$(lipo -archs "$binary")" == arm64 ]]
codesign --force --sign - "$work/万籁有声.app"
codesign --verify --strict --verbose=2 "$work/万籁有声.app"
"$binary" --self-test
ditto -c -k --keepParent --norsrc "$work/万籁有声.app" "$work/App.zip"
mv "$work/万籁有声.app" "$app"
mv "$work/App.zip" "$zip"
echo "$app"
echo "$zip"
