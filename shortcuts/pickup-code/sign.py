#!/usr/bin/env python3
"""iOS Shortcut Signer - via HubSign API (RoutineHub)"""
import plistlib, json, os
from urllib.request import Request, ProxyHandler, build_opener

PROXY = os.environ.get("HUBSIGN_PROXY", "http://127.0.0.1:1080")
_opener = build_opener(ProxyHandler({"http": PROXY, "https": PROXY}) if PROXY else ProxyHandler({}))

HUBSIGN_URL = "https://hubsign.routinehub.services/sign"
HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": "cherri/1.0",
    "Origin": "https://routinehub.co",
    "Referer": "https://routinehub.co/",
}


def sign(shortcut_plist, name="Untitled"):
    """Sign a shortcut plist via HubSign, returns signed binary"""
    xml = plistlib.dumps(shortcut_plist, fmt=plistlib.FMT_XML).decode()
    payload = json.dumps({"shortcutName": name, "shortcut": xml}).encode()
    req = Request(HUBSIGN_URL, data=payload, headers=HEADERS, method="POST")
    with _opener.open(req, timeout=60) as resp:
        data = resp.read()
    if data[:4] != b"AEA1":
        raise ValueError(f"Invalid signature magic: {data[:4].hex()}")
    return data


def sign_file(input_path, output_path=None, name=None):
    """Sign a .shortcut plist file (bplist or XML)"""
    with open(input_path, "rb") as f:
        sc = plistlib.loads(f.read())
    shortcut_name = name or os.path.splitext(os.path.basename(input_path))[0]
    signed = sign(sc, shortcut_name)
    out = output_path or input_path.replace(".shortcut", ".signed.shortcut")
    with open(out, "wb") as f:
        f.write(signed)
    return out, len(signed)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="iOS Shortcut Signer")
    ap.add_argument("input", help="Input .shortcut file (bplist/XML)")
    ap.add_argument("-o", "--output", help="Output file")
    ap.add_argument("-n", "--name", help="Shortcut name")
    args = ap.parse_args()
    out, size = sign_file(args.input, args.output, args.name)
    print(f"OK: {out} ({size}B)")
