"""Writes modules/index.json (the catalog the player reads from GitHub) and dist/<id>.sbm (to send in a chat).

Run after any change in a module's folder, then commit modules/: the player checks every file it downloads
against the sha256 written here, and takes only entries signed by an author (sign.py). Without a key the entries that
did not change keep their signature, and the changed ones wait for an author who has one."""
import hashlib
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist")
sys.path.insert(0, ROOT)
import sign  # noqa: E402


def files_of(folder):
    out = []
    for base, dirs, names in os.walk(folder):
        # java/: the sources of the module's DEX, which ships built (module.json "dex")
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not (base == folder and d == "java"))
        for name in sorted(names):
            if name.endswith(".pyc"):
                continue
            path = os.path.join(base, name)
            out.append((os.path.relpath(path, folder).replace(os.sep, "/"), path))
    return out


def signature_of(entry):
    """The signature the entry had, when it still fits; else a new one; None without a key for this module."""
    text = sign.trust().module_text(entry)
    try:
        with open(os.path.join(HERE, "index.json"), encoding="utf-8") as f:
            old = next((e for e in json.load(f)["modules"] if e["id"] == entry["id"]), {})
    except (OSError, ValueError, KeyError):
        old = {}
    if sign.signer(text, old.get("signature"), entry["id"]):
        return old["signature"]
    if sign.can_sign(entry["id"]):
        return sign.sign(text)
    return None


def main():
    modules = []
    os.makedirs(DIST, exist_ok=True)
    for name in sorted(os.listdir(HERE)):
        folder = os.path.join(HERE, name)
        manifest_path = os.path.join(folder, "module.json")
        if not os.path.isfile(manifest_path):
            continue
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)
        assert manifest["id"] == name, "folder name and id differ: %s" % name
        entries = []
        sbm = os.path.join(DIST, name + ".sbm")
        with zipfile.ZipFile(sbm, "w", zipfile.ZIP_DEFLATED) as archive:
            for rel, path in files_of(folder):
                with open(path, "rb") as f:
                    data = f.read()
                entries.append({"name": rel, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
                archive.writestr(rel, data)
        modules.append({key: manifest.get(key) for key in ("id", "name", "version", "description", "authors")}
                       | ({"translations": manifest["translations"]} if manifest.get("translations") else {})
                       | {"path": "modules/" + name, "files": entries})
        modules[-1]["signature"] = signature_of(modules[-1])
        print("%s %s: %d files, %s" % (name, manifest.get("version"), len(entries), os.path.relpath(sbm, ROOT)))
        if modules[-1]["signature"] is None:
            print("  NOT SIGNED: the player will not install it. An author with a key runs this script (sign.py).")
    with open(os.path.join(HERE, "index.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"version": 1, "modules": modules}, f, ensure_ascii=False, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main()
