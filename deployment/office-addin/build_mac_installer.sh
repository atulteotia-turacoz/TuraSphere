#!/bin/bash
# Builds the Mac installer for the TuraQuant Live Poll PowerPoint add-in:
#   frontend/public/downloads/TuraQuant-PowerPoint-AddIn.pkg
# Run on a Mac (needs pkgbuild/productbuild). Rebuild only if the live domain or
# the add-in manifest changes. Usage: ./build_mac_installer.sh [https://turasphere.com]
set -euo pipefail
BASE="${1:-https://turasphere.com}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/frontend/public/downloads/TuraQuant-PowerPoint-AddIn.pkg"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/scripts" "$WORK/res" "$(dirname "$OUT")"

MANIFEST="$(curl -fsSL "$BASE/api/v1/public/office-addin/manifest.xml?origin=$BASE")"
grep -q "<SourceLocation DefaultValue=\"$BASE/office/poll\"" <<<"$MANIFEST" || { echo "Manifest from $BASE looks wrong"; exit 1; }

# postinstall: write the manifest into the signed-in user's PowerPoint add-in folder,
# as that user (so PowerPoint's own container is never created root-owned).
cat > "$WORK/scripts/postinstall" <<EOF
#!/bin/bash
U="\$(stat -f%Su /dev/console)"
[ -z "\$U" ] || [ "\$U" = "root" ] && U="\$USER"
H="\$(dscl . -read "/Users/\$U" NFSHomeDirectory | awk '{print \$2}')"
D="\$H/Library/Containers/com.microsoft.Powerpoint/Data/Documents/wef"
as_user() { if [ "\$(id -u)" = "0" ]; then sudo -u "\$U" "\$@"; else "\$@"; fi; }
as_user mkdir -p "\$D"
as_user /bin/sh -c 'rm -f "\$1"/turaquant-live-poll-manifest*.xml' _ "\$D"
as_user tee "\$D/turaquant-live-poll.xml" >/dev/null <<'XML'
$MANIFEST
XML
exit 0
EOF
chmod +x "$WORK/scripts/postinstall"

cat > "$WORK/res/conclusion.html" <<'EOF'
<html><body style="font-family:-apple-system,Helvetica,sans-serif">
<h2>TuraQuant Live Poll is installed</h2>
<ol>
<li>Quit PowerPoint completely (<b>⌘Q</b>) and open it again.</li>
<li>Go to <b>Insert → Add-ins → My Add-ins</b> and choose <b>TuraQuant Live Poll</b>.</li>
<li>Sign in once and pick your poll. Live results appear right on the slide.</li>
</ol></body></html>
EOF
cat > "$WORK/res/welcome.html" <<'EOF'
<html><body style="font-family:-apple-system,Helvetica,sans-serif">
<h2>TuraQuant Live Poll for PowerPoint</h2>
<p>Adds TuraQuant live polls to PowerPoint, with results shown inside your slides.</p>
</body></html>
EOF

pkgbuild --nopayload --scripts "$WORK/scripts" --identifier com.turaquant.livepoll.addin \
  --version 1.0 "$WORK/core.pkg" >/dev/null
cat > "$WORK/dist.xml" <<'EOF'
<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
  <title>TuraQuant Live Poll for PowerPoint</title>
  <welcome file="welcome.html" mime-type="text/html"/>
  <conclusion file="conclusion.html" mime-type="text/html"/>
  <options customize="never" require-scripts="false" hostArchitectures="x86_64,arm64"/>
  <domains enable_currentUserHome="false" enable_localSystem="true"/>
  <choices-outline><line choice="default"/></choices-outline>
  <choice id="default" title="TuraQuant Live Poll"><pkg-ref id="com.turaquant.livepoll.addin"/></choice>
  <pkg-ref id="com.turaquant.livepoll.addin" version="1.0">core.pkg</pkg-ref>
</installer-gui-script>
EOF
productbuild --distribution "$WORK/dist.xml" --resources "$WORK/res" --package-path "$WORK" "$OUT" >/dev/null
echo "Built $OUT"
