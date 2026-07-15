#!/usr/bin/env bash
# Build an installable .deb (no debhelper needed).  Output: dist/*.deb
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
APP_ID="com.snchomelab.SnippetExpander"
VERSION="$(python3 -c "import sys; sys.path.insert(0,'$HERE'); import snippet_expander; print(snippet_expander.VERSION)")"
PKG="snippet-expander"
BUILD="$HERE/build/deb"
DIST="$HERE/dist"

rm -rf "$BUILD"
mkdir -p "$BUILD/DEBIAN" \
         "$BUILD/usr/bin" \
         "$BUILD/usr/lib/python3/dist-packages" \
         "$BUILD/usr/share/applications" \
         "$BUILD/usr/share/icons/hicolor/scalable/apps" \
         "$BUILD/usr/share/metainfo" \
         "$BUILD/lib/udev/rules.d"

# -- python package -------------------------------------------------------
cp -r "$HERE/snippet_expander" "$BUILD/usr/lib/python3/dist-packages/"
find "$BUILD/usr/lib/python3/dist-packages/snippet_expander" -name '__pycache__' -type d -prune -exec rm -rf {} +

# -- launcher -------------------------------------------------------------
cat > "$BUILD/usr/bin/$PKG" <<'EOF'
#!/bin/sh
exec python3 -m snippet_expander "$@"
EOF
chmod 0755 "$BUILD/usr/bin/$PKG"

# -- data -----------------------------------------------------------------
cp "$HERE/data/$APP_ID.desktop"          "$BUILD/usr/share/applications/"
cp "$HERE/data/icons/$APP_ID.svg"        "$BUILD/usr/share/icons/hicolor/scalable/apps/"
cp "$HERE/data/$APP_ID.metainfo.xml"     "$BUILD/usr/share/metainfo/"
cat > "$BUILD/lib/udev/rules.d/99-$PKG-uinput.rules" <<'EOF'
# Allow the input group to use /dev/uinput (Snippet Expander, Wayland backend)
KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"
EOF

# -- control --------------------------------------------------------------
INSTALLED_KB=$(du -sk "$BUILD/usr" "$BUILD/lib" | awk '{s+=$1} END{print s}')
cat > "$BUILD/DEBIAN/control" <<EOF
Package: $PKG
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, libx11-6, libxtst6, libxkbcommon0
Recommends: python3-evdev, gir1.2-ayatanaappindicator3-0.1
Installed-Size: $INSTALLED_KB
Maintainer: SNC Home Lab <stephen@snchomelab.com>
Description: System-wide text expander (Beeftext-style)
 Snippet Expander replaces short triggers with longer snippets as you type,
 in any application, using a GTK4 / libadwaita interface. Supports groups,
 snippet variables, and both X11 and Wayland sessions.
EOF

# -- maintainer scripts ---------------------------------------------------
cat > "$BUILD/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -qtf /usr/share/icons/hicolor 2>/dev/null || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q 2>/dev/null || true
fi
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules 2>/dev/null || true
    udevadm trigger /dev/uinput 2>/dev/null || true
fi
echo "Snippet Expander installed. For the Wayland backend, add yourself to the"
echo "'input' group:  sudo usermod -aG input \"\$USER\"   (then log out and back in)."
exit 0
EOF
chmod 0755 "$BUILD/DEBIAN/postinst"

# -- build ----------------------------------------------------------------
mkdir -p "$DIST"
OUT="$DIST/${PKG}_${VERSION}_all.deb"
dpkg-deb --root-owner-group --build "$BUILD" "$OUT"
echo "Built: $OUT"
dpkg-deb --info "$OUT" | sed -n '1,20p'
