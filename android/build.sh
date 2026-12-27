#!/bin/bash
# Builds Pico-Terminal.apk without Gradle: aapt2 + javac + dx + apksigner.
set -euo pipefail
export JAVA_TOOL_OPTIONS=
ROOT="$(cd "$(dirname "$0")" && pwd)"
REPO="$(dirname "$ROOT")"
# À fournir (voir README) : outils, fichiers du Pico et mot de passe de ta clé.
TC="${TC:-$REPO/toolchain}"
CIRCUITPY="${CIRCUITPY:-$REPO/fs/CIRCUITPY}"
SD="${SD:-$REPO/fs/sd}"
KEYSTORE="${KEYSTORE:-$ROOT/release.p12}"
KS_PASS="${KS_PASS:?Définis KS_PASS, le mot de passe de ta clé de signature}"
export KS_PASS
for p in "$TC" "$CIRCUITPY" "$SD" "$REPO/web/brython"; do [ -e "$p" ] || { echo "Introuvable : $p (voir README)"; exit 1; }; done
AAPT2="${AAPT2:-$TC/aapt2}"
ANDROID_JAR="${ANDROID_JAR:-$TC/android.jar}"
DX="java -jar $TC/dx.jar"
APKSIGNER="java -jar $TC/apksigner.jar"
B=$ROOT/build
OUT=${OUT:-$ROOT/out}

rm -rf "$B"
mkdir -p "$B/assets/web" "$B/assets/fs" "$B/res" "$B/gen" "$B/classes" "$OUT"

echo "== assets"
cp "$REPO/web/index.html" "$REPO/web/main.js" "$REPO/web/worker.js" "$REPO/web/hw.js" "$B/assets/web/"
cp -r "$REPO/web/brython" "$REPO/web/py" "$B/assets/web/"
find "$B/assets/web" -name __pycache__ -prune -exec rm -rf {} +
mkdir -p "$B/assets/fs/CIRCUITPY" && (cd "$CIRCUITPY" && tar cf - --exclude=__pycache__ --exclude="*.pyc" .) | (cd "$B/assets/fs/CIRCUITPY" && tar xf -)
mkdir -p "$B/assets/fs/sd" && (cd "$SD" && tar cf - .) | (cd "$B/assets/fs/sd" && tar xf -)
python3 - "$B/assets/fs" <<'EOF'
import os, sys
base = sys.argv[1]
lines = []
for root in ("CIRCUITPY", "sd"):
    top = os.path.join(base, root)
    for d, dirs, files in os.walk(top):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(d, f)
            rel = os.path.relpath(p, top).replace(os.sep, "/")
            lines.append("%s\t%s\t%d" % ("sd" if root == "sd" else "c", rel, os.path.getsize(p)))
        if not files and not dirs:
            pass
open(os.path.join(base, "manifest.tsv"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(len(lines), "files in manifest")
EOF

echo "== resources"
$AAPT2 compile --dir $ROOT/res -o "$B/res/res.zip"
$AAPT2 link -o "$B/unsigned.apk" -I "$ANDROID_JAR" --manifest $ROOT/AndroidManifest.xml \
    -A "$B/assets" --java "$B/gen" --min-sdk-version 24 --target-sdk-version 34 \
    --version-code 2 --version-name 1.1 "$B/res/res.zip"

echo "== java"
javac -nowarn -source 8 -target 8 -bootclasspath "$ANDROID_JAR" -classpath "$ANDROID_JAR" \
    -d "$B/classes" $(find $ROOT/src "$B/gen" -name '*.java') 2>&1 | grep -v "warning: \[options\]" || true
(cd "$B" && $DX --dex --min-sdk-version=24 --output=classes.dex classes)

echo "== package"
cp "$B/unsigned.apk" "$B/with-dex.apk"
(cd "$B" && zip -q -0 with-dex.apk classes.dex)
python3 $ROOT/zipalign.py "$B/with-dex.apk" "$B/aligned.apk"

echo "== sign"
if [ ! -f "$KEYSTORE" ]; then
  keytool -genkeypair -keystore "$KEYSTORE" -storetype PKCS12 -storepass "$KS_PASS" -keypass "$KS_PASS" \
    -alias pico -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Pico-Terminal Android, O=fLO, C=FR" >/dev/null
fi
$APKSIGNER sign --ks "$KEYSTORE" --ks-pass env:KS_PASS --ks-key-alias pico \
    --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled false \
    --min-sdk-version 24 --out "$OUT/Pico-Terminal.apk" "$B/aligned.apk"
$APKSIGNER verify --min-sdk-version 24 --verbose "$OUT/Pico-Terminal.apk" | head -8
ls -la "$OUT/Pico-Terminal.apk"
