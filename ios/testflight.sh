#!/bin/bash
# Signs the app with the developer's own certificates, checks it and sends it to TestFlight.
# Runs on a Mac at GitHub, see .github/workflows/ios.yml. UPLOAD=1 sends it, otherwise nothing leaves the Mac.
#
# Why not with the certificates that Apple keeps in the cloud: special characters in the name of the account
# break their signature, and App Store Connect rejects the app (ITMS-90035).
set -euo pipefail
cd "$(dirname "$0")/.."

missing=
for name in SIGNING_CERTS_P12 SIGNING_CERTS_PASSWORD ASC_KEY_P8 ASC_KEY_ID ASC_ISSUER_ID APPLE_TEAM_ID; do
  [ -n "${!name:-}" ] || { echo "::error::This secret is missing, see the README: $name"; missing=1; }
done
[ -z "$missing" ] || exit 1

work="$RUNNER_TEMP/testflight" keychain="$RUNNER_TEMP/signing.keychain-db"
rm -rf "$work" && mkdir -m 700 "$work"
trap 'security delete-keychain "$keychain" || true; rm -rf "$work"' EXIT

echo "==> Certificates"
password="$(uuidgen)"
security create-keychain -p "$password" "$keychain"
security set-keychain-settings -lut 21600 "$keychain"
security unlock-keychain -p "$password" "$keychain"
for p12 in "$SIGNING_CERTS_P12" "${SIGNING_DEV_P12:-}"; do
  [ -n "$p12" ] || continue
  printf '%s' "$p12" | base64 --decode > "$work/certs.p12"
  security import "$work/certs.p12" -k "$keychain" -f pkcs12 -P "$SIGNING_CERTS_PASSWORD" -T /usr/bin/codesign -T /usr/bin/security
  rm "$work/certs.p12"
done
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain" > /dev/null
# shellcheck disable=SC2046  # one word for each keychain
security list-keychains -d user -s "$keychain" $(security list-keychains -d user | tr -d '"')
security find-identity -v -p codesigning "$keychain" | tail -1  # only how many: the log is public, the names are not needed

printf '%s\n' "$ASC_KEY_P8" > "$work/key.p8"
auth=(-allowProvisioningUpdates -authenticationKeyPath "$work/key.p8" -authenticationKeyID "$ASC_KEY_ID" -authenticationKeyIssuerID "$ASC_ISSUER_ID")
version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' backend/moneander/__init__.py)"
build="$(date -u +%y%m%d%H%M)"  # always higher than the last one, as Apple wants it

echo "==> Version $version ($build)"
xcodebuild archive -project ios/Moneander.xcodeproj -scheme Moneander -configuration Release -destination 'generic/platform=iOS' \
  -archivePath "$work/app.xcarchive" "${auth[@]}" DEVELOPMENT_TEAM="$APPLE_TEAM_ID" MARKETING_VERSION="$version" CURRENT_PROJECT_VERSION="$build" -quiet

# "export" writes the app to a folder, "upload" sends it to App Store Connect
deliver() {
  cat > "$work/$1.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>method</key><string>app-store-connect</string>
  <key>destination</key><string>$1</string>
  <key>signingStyle</key><string>automatic</string>
  <key>teamID</key><string>$APPLE_TEAM_ID</string>
  <key>manageAppVersionAndBuildNumber</key><false/>
</dict></plist>
PLIST
  xcodebuild -exportArchive -archivePath "$work/app.xcarchive" -exportOptionsPlist "$work/$1.plist" -exportPath "$work/$1" "${auth[@]}" -quiet
}

echo "==> Signature"
deliver export
unzip -q "$work"/export/*.ipa -d "$work/check"
app="$work/check/Payload/Moneander.app"
codesign --verify --deep --strict "$app"
[[ "$(codesign -dvv "$app" 2>&1)" == *$'\nAuthority=Apple Distribution'* ]] || { echo "::error::Not signed with a certificate of the kind Apple Distribution"; exit 1; }
# What Apple checks, too: the app has to meet its own requirement
codesign --verify -R="$(codesign -d -r- "$app" 2>&1 | sed -n 's/^designated => //p')" "$app"

result="Version $version ($build) is signed correctly. Nothing was sent."
if [ "${UPLOAD:-}" = 1 ]; then
  echo "==> Upload"
  deliver upload
  result="Version $version ($build) is on its way to TestFlight. Apple needs 5 to 30 minutes before it appears there."
fi
echo "$result" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
