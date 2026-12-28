#!/bin/sh
# The app must only use the model on the phone, never the one on Apple's servers.
cd "$(dirname "$0")" || exit 1
if grep -rniE 'PrivateCloudCompute|private-cloud-compute' --include='*.swift' --include='*.plist' --include='*.entitlements' --include='*.pbxproj' .; then
  echo "Private Cloud Compute darf in dieser App nicht vorkommen." >&2
  exit 1
fi
echo "Nur das Modell auf dem Gerät."
