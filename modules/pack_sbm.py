"""Packs a single module folder into a .sbm archive (without modifying modules/index.json).

Usage:
    python modules/pack_sbm.py lyricfy [--version 0.1.0-dev.1] [--out dist/LyricFY-dev.sbm]
        [--catalog-json dist/LyricFY-beta.json] [--sign]

Skips java/ sources, __pycache__, and .pyc files (matching modules/build_index.py).
If --version is given, overrides module.json's "version" inside the archive without editing the file on disk.
If --catalog-json is given, writes a catalog entry matching modules/index.json format; with --sign, signs it via sign.py.
"""
import argparse
import hashlib
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist")


def files_of(folder):
    out = []
    for base, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not (base == folder and d == "java"))
        for name in sorted(names):
            if name.endswith(".pyc"):
                continue
            path = os.path.join(base, name)
            out.append((os.path.relpath(path, folder).replace(os.sep, "/"), path))
    return out


def pack(module_id, version=None, out_path=None, catalog_json=None, do_sign=False):
    folder = os.path.join(HERE, module_id)
    manifest_path = os.path.join(folder, "module.json")
    if not os.path.isfile(manifest_path):
        sys.exit("pack_sbm: no module.json in %s" % folder)
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    if manifest.get("id") != module_id:
        sys.exit("pack_sbm: id mismatch (%r != %r)" % (manifest.get("id"), module_id))
    if version:
        manifest["version"] = version
    ver = str(manifest.get("version") or "0.0.0")
    name = str(manifest.get("name") or module_id)
    if not out_path:
        os.makedirs(DIST, exist_ok=True)
        out_path = os.path.join(DIST, "%s-%s.sbm" % (name, ver))
    else:
        parent = os.path.dirname(os.path.abspath(out_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
    entries = files_of(folder)
    file_records = []
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for rel, path in entries:
            if rel == "module.json" and version:
                data = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            else:
                with open(path, "rb") as f:
                    data = f.read()
            file_records.append({"name": rel, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
            archive.writestr(rel, data)
    with open(out_path, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    size = os.path.getsize(out_path)
    print("packed %s %s: %d files, %d bytes, sha256=%s -> %s" % (name, ver, len(entries), size, sha, out_path))
    if catalog_json or do_sign:
        meta = {key: manifest.get(key) for key in ("id", "name", "version", "description", "authors")}
        if manifest.get("translations"):
            meta["translations"] = manifest["translations"]
        meta["files"] = file_records
        if do_sign:
            if ROOT not in sys.path:
                sys.path.insert(0, ROOT)
            import sign
            if not sign.can_sign(module_id):
                sys.exit("pack_sbm: no signing key available for %r" % module_id)
            meta["signature"] = sign.sign(sign.trust().module_text(meta))
            signer_name = sign.signer(sign.trust().module_text(meta), meta["signature"], module_id)
            if not signer_name:
                sys.exit("pack_sbm: signature self-check failed")
            print("signed %s %s by %s" % (module_id, ver, signer_name))
        if catalog_json:
            cparent = os.path.dirname(os.path.abspath(catalog_json))
            if cparent:
                os.makedirs(cparent, exist_ok=True)
            with open(catalog_json, "w", encoding="utf-8", newline="\n") as f:
                json.dump(meta, f, ensure_ascii=False, indent=2)
                f.write("\n")
            print("wrote catalog metadata -> %s" % catalog_json)
    return out_path, ver, sha


def main():
    parser = argparse.ArgumentParser(description="Pack a Succubus Player module into .sbm")
    parser.add_argument("module_id", help="Module folder name under modules/ (e.g. lyricfy)")
    parser.add_argument("--version", default=None, help="Override manifest version inside the archive")
    parser.add_argument("--out", default=None, help="Output .sbm path")
    parser.add_argument("--catalog-json", default=None, help="Output signed/unsigned catalog entry JSON path")
    parser.add_argument("--sign", action="store_true", help="Sign the catalog JSON using sign.py")
    args = parser.parse_args()
    pack(args.module_id, version=args.version, out_path=args.out, catalog_json=args.catalog_json, do_sign=args.sign)


if __name__ == "__main__":
    main()
