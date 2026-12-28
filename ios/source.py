"""Describes a release for AltStore and SideStore, so that they offer updates on the iPhone.

python ios/source.py <Info.plist of the built app> <.ipa> <owner/repo> <release tag> > apps.json
"""

import json
import plistlib
import sys
from datetime import UTC, datetime
from pathlib import Path


def describe(info: dict, size: int, repo: str, tag: str) -> dict:
    name = info.get("CFBundleDisplayName") or info["CFBundleName"]
    raw = f"https://raw.githubusercontent.com/{repo}/{tag}/ios/BankGuru/Assets.xcassets/AppIcon.appiconset/icon.png"
    version = {
        "version": info["CFBundleShortVersionString"],
        "buildVersion": info["CFBundleVersion"],
        "date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "localizedDescription": f"Änderungen: https://github.com/{repo}/releases/tag/{tag}",
        "downloadURL": f"https://github.com/{repo}/releases/download/{tag}/{name}.ipa",
        "size": size,
        "minOSVersion": info["MinimumOSVersion"],
    }
    app = {
        "name": name,
        "bundleIdentifier": info["CFBundleIdentifier"],
        "developerName": repo.split("/")[0],
        "subtitle": "Einnahmen und Ausgaben auf dem eigenen Server",
        "localizedDescription": "Zeigt die Daten deines eigenen Servers. Ohne ihn kann die App nichts.",
        "iconURL": raw,
        "versions": [version],
        # The stores refuse an app that asks for more than what is declared here.
        "appPermissions": {
            "entitlements": [],
            "privacy": {k: v for k, v in info.items() if k.endswith("UsageDescription")},
        },
    }
    return {"name": name, "identifier": info["CFBundleIdentifier"] + ".source", "apps": [app], "news": []}


if __name__ == "__main__":
    plist, ipa, repo, tag = sys.argv[1:]
    found = describe(plistlib.loads(Path(plist).read_bytes()), Path(ipa).stat().st_size, repo, tag)
    print(json.dumps(found, ensure_ascii=False, indent=2))
