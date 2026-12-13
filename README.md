# XiexieVPN (macOS Client)

## Local Build Command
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

The built bundle is `dist/XiexieVPN.app`, archived for release as `XieXieVPN-mac.zip`.
