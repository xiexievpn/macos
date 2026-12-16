# XiexieVPN (macOS Client)

Xiexie VPN – https://xiexievpn.com

## Build Steps on macOS

1. Install **Python 3.11+** (with Tcl/Tk included) from https://www.python.org/downloads/macos/, then install Python dependencies:

```bash
python3 -m pip install -r requirements.txt
```

2. Download `sing-box` v1.10.7 for your Mac architecture (`arm64` on Apple Silicon, `amd64` on Intel) and rule-sets into the repository root:

```bash
ARCH="$(uname -m | sed 's/x86_64/amd64/')"
curl -fSL -o sing-box.tar.gz "https://github.com/SagerNet/sing-box/releases/download/v1.10.7/sing-box-1.10.7-darwin-${ARCH}.tar.gz"
tar -xzf sing-box.tar.gz "sing-box-1.10.7-darwin-${ARCH}/sing-box"
mv -f "sing-box-1.10.7-darwin-${ARCH}/sing-box" ./sing-box
rm -rf sing-box.tar.gz "sing-box-1.10.7-darwin-${ARCH}"
chmod +x sing-box internet.sh close.sh repair_on_login.sh
curl -fSL -o geoip-cn.srs "https://raw.githubusercontent.com/SagerNet/sing-geoip/rule-set/geoip-cn.srs"
curl -fSL -o geosite-cn.srs "https://raw.githubusercontent.com/SagerNet/sing-geosite/rule-set/geosite-cn.srs"
```

3. Build `dist/XiexieVPN.app` with PyInstaller:

```bash
pyinstaller \
  --noconfirm \
  --clean \
  --noupx \
  --windowed \
  --name "XiexieVPN" \
  --icon "favicon.icns" \
  --add-data "favicon.icns:." \
  --add-data "favicon.ico:." \
  --add-data "internet.sh:." \
  --add-data "close.sh:." \
  --add-data "repair_on_login.sh:." \
  --add-data "sing-box:." \
  --add-data "geoip-cn.srs:." \
  --add-data "geosite-cn.srs:." \
  --add-data "languages.json:." \
  --add-data "flags:flags" \
  main_macos.py
```

4. Ad-hoc sign the app bundle (required on Apple Silicon / macOS):

```bash
codesign --force --deep --sign - dist/XiexieVPN.app
```

The built bundle is `dist/XiexieVPN.app` (archived for release as `XieXieVPN-mac.zip`).
