#!/usr/bin/env bash
# Assemble the test or Developer ID signed disk image on a macOS runner.
set -euo pipefail

out=$1
mode=$2
image="$out/Bible-arm64-test.dmg"
staging=$(mktemp -d "${RUNNER_TEMP}/bible-dmg.XXXXXX")
keychain="$staging/signing.keychain-db"
cleanup() {
  if [[ -f "$keychain" ]]; then security delete-keychain "$keychain"; fi
  rm -rf "$staging"
}
trap cleanup EXIT

case "$mode" in
  adhoc) ;;
  notarized)
    : "${MACOS_DEVELOPER_ID_P12:?Configure the base64 Developer ID Application certificate}"
    : "${MACOS_DEVELOPER_ID_PASSWORD:?Configure the certificate password}"
    : "${MACOS_NOTARY_APPLE_ID:?Configure the notarization Apple ID}"
    : "${MACOS_NOTARY_PASSWORD:?Configure the notarization app-specific password}"
    : "${MACOS_NOTARY_TEAM_ID:?Configure the notarization team ID}"
    umask 077
    password=$(openssl rand -hex 32)
    printf '%s' "$MACOS_DEVELOPER_ID_P12" | base64 -D > "$staging/signing.p12"
    security create-keychain -p "$password" "$keychain"
    security unlock-keychain -p "$password" "$keychain"
    security import "$staging/signing.p12" -k "$keychain" -f pkcs12 \
      -P "$MACOS_DEVELOPER_ID_PASSWORD" -T /usr/bin/codesign
    security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain"
    identity=$(security find-identity -v -p codesigning "$keychain" | awk '/"Developer ID Application:/ {print $2}')
    [[ "$identity" =~ ^[0-9A-Fa-f]{40}$ ]]
    while IFS= read -r -d '' binary; do
      if [[ $(file -b "$binary") == Mach-O* ]]; then
        codesign --force --keychain "$keychain" --sign "$identity" --timestamp --options runtime "$binary"
      fi
    done < <(find "$out/Bible.app/Contents" -type f -print0)
    codesign --force --keychain "$keychain" --sign "$identity" --timestamp --options runtime "$out/Bible.app"
    codesign --verify --deep --strict "$out/Bible.app"
    ;;
  *) printf 'Unknown signing mode %s\n' "$mode" >&2; exit 1 ;;
esac

mkdir "$staging/image"
ditto "$out/Bible.app" "$staging/image/Bible.app"
ln -s /Applications "$staging/image/Applications"
hdiutil create -srcfolder "$staging/image" -volname 'Bible' -format UDZO "$image"
if [[ "$mode" == notarized ]]; then
  codesign --keychain "$keychain" --sign "$identity" --timestamp "$image"
  xcrun notarytool submit "$image" --apple-id "$MACOS_NOTARY_APPLE_ID" \
    --password "$MACOS_NOTARY_PASSWORD" --team-id "$MACOS_NOTARY_TEAM_ID" --wait --timeout 15m
  xcrun stapler staple "$image"
  xcrun stapler validate "$image"
  spctl --assess --type open --context context:primary-signature "$image"
fi
printf '%s\n' "$mode" > "$out/SIGNING_MODE"
