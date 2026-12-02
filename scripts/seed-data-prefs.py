#!/usr/bin/env python3
"""Merge preference values into a copy of a packed Data seed.

  seed-data-prefs.py BASE.dbr OUTPUT.dbr DOMAIN KEY JSON [DOMAIN KEY JSON ...] [--home mobile]

Each triple sets KEY in /private/var/<home>/Library/Preferences/DOMAIN.plist to the JSON value (objects become dictionaries).
BASE is a DBRDISK1 packed APFS container (drivers/DarwinBoot/Test/packed_ramdisk.py format); it is expanded, attached read-write
on this Mac with owners off, edited, and packed again. The volume UUID is unchanged and BASE is not modified. A changed seed
starts a new persistent store: boot it with data-reset=1.

Example (iOS 27: without an offline dictation status, AFDictationConnection re-announces a dictation availability change on
every availability query, and the iPhone keyboard's dock rebuilds itself in a loop):

  seed-data-prefs.py data.dbr data-dictation.dbr com.apple.assistant.support 'Offline Dictation Status' '{}'
"""
import json, os, plistlib, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'drivers/DarwinBoot/Test'))
import packed_ramdisk


def main():
    args = sys.argv[1:]
    home = 'mobile'
    if '--home' in args:
        i = args.index('--home')
        home = args[i + 1]
        del args[i:i + 2]
    if len(args) < 5 or (len(args) - 2) % 3:
        sys.exit(__doc__)
    base, output = Path(args[0]).resolve(), Path(args[1]).resolve()
    prefs = [(args[i], args[i + 1], json.loads(args[i + 2])) for i in range(2, len(args), 3)]
    if output.exists():
        sys.exit('Refuse to overwrite ' + str(output))
    logical, extents = packed_ramdisk.regions(base.read_bytes())
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='data-seed-', dir=output.parent) as td:
        raw = Path(td) / 'seed.raw'
        with raw.open('wb') as f:
            f.truncate(logical)
            for offset, data in extents:
                f.seek(offset)
                f.write(data)
        mount = Path(td) / 'mount'
        mount.mkdir()
        attached = plistlib.loads(subprocess.check_output(
            ['hdiutil', 'attach', '-imagekey', 'diskimage-class=CRawDiskImage', '-nobrowse', '-owners', 'off',
             '-mountpoint', str(mount), '-plist', str(raw)]))
        device = attached['system-entities'][0]['dev-entry']
        try:
            if not (mount / home).is_dir():
                sys.exit(f'The Data seed has no /{home}; wrong base image?')
            for domain, key, value in prefs:
                path = mount / home / 'Library/Preferences' / (domain + '.plist')
                path.parent.mkdir(parents=True, exist_ok=True)
                data = plistlib.loads(path.read_bytes()) if path.exists() else {}
                data[key] = value
                path.write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_BINARY))
                os.chmod(path, 0o600)
                print('pref', home, domain, key, json.dumps(value))
        finally:
            subprocess.run(['hdiutil', 'detach', device], check=True)
        if raw.read_bytes()[32:36] != b'NXSB':
            sys.exit('The edited image is no APFS container any more')
        metadata = packed_ramdisk.pack(raw, output)
    report = dict(base_sha256=packed_ramdisk.inspect(base)[0]['sha256'], output=metadata, home=home,
                  preferences=[dict(domain=d, key=k, value=v) for d, k, v in prefs])
    output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
