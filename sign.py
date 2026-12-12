"""The authors' signatures: what the player trusts in modules and in its own updates (sculpt/trust.py).

    python sign.py new-key NAME   make this computer's key and print the line for KEYS in sculpt/trust.py
    python sign.py check          say whose signature every module in modules/index.json has

modules/build_index.py and release.py sign by themselves. The key is ~/.succubus/signing_key.pem (or the path in
SUCCUBUS_SIGN_KEY). It never goes to GitHub, a chat or a CI secret; keep a copy somewhere safe. A new author's key
works only in the players released after its line was added to trust.py. Needs openssl (Git for Windows has it)."""
import base64
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def trust():
    """sculpt/trust.py by itself: the package around it needs Android."""
    spec = importlib.util.spec_from_file_location("succubus_trust", os.path.join(HERE, "sculpt", "trust.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def key_path():
    return os.environ.get("SUCCUBUS_SIGN_KEY") or os.path.join(os.path.expanduser("~"), ".succubus", "signing_key.pem")


def openssl(*args, data=None):
    tool = shutil.which("openssl")
    if tool is None:
        for folder in (r"C:\Program Files\Git\usr\bin", r"C:\Program Files\Git\mingw64\bin"):
            if os.path.isfile(os.path.join(folder, "openssl.exe")):
                tool = os.path.join(folder, "openssl.exe")
                break
    if tool is None:
        raise SystemExit("sign: openssl not found (Git for Windows has it in usr/bin)")
    return subprocess.run([tool] + list(args), input=data, capture_output=True)


def public_key():
    """This computer's public key as in trust.py, or None when there is no key."""
    if not os.path.isfile(key_path()):
        return None
    made = openssl("ec", "-in", key_path(), "-pubout", "-outform", "DER")
    if made.returncode:
        raise SystemExit("sign: the key does not open: %s" % made.stderr.decode("utf-8", "replace"))
    return base64.b64encode(made.stdout).decode("ascii")


def can_sign(subject):
    """Whether this computer's key is one the player takes for subject (a module id or "player")."""
    mine = public_key()
    return mine is not None and any(key == mine and (allowed is None or subject in allowed)
                                    for _, allowed, key in trust().KEYS)


def sign(text):
    made = openssl("dgst", "-sha256", "-sign", key_path(), data=text)
    if made.returncode:
        raise SystemExit("sign: %s" % made.stderr.decode("utf-8", "replace"))
    return base64.b64encode(made.stdout).decode("ascii")


def signer(text, signature, subject):
    """trust.signer on a computer: the name of the author whose key made the signature, or None."""
    if not signature:
        return None
    with tempfile.TemporaryDirectory() as folder:
        sig, pub = os.path.join(folder, "sig"), os.path.join(folder, "pub")
        with open(sig, "wb") as f:
            f.write(base64.b64decode(signature))
        for name, allowed, key in trust().KEYS:
            if allowed is not None and subject not in allowed:
                continue
            with open(pub, "wb") as f:
                f.write(base64.b64decode(key))
            if openssl("dgst", "-sha256", "-verify", pub, "-keyform", "DER", "-signature", sig, data=text).returncode == 0:
                return name
    return None


def new_key(name):
    path = key_path()
    if os.path.exists(path):
        raise SystemExit("sign: there is a key already: %s" % path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    made = openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", path)
    if made.returncode:
        raise SystemExit("sign: %s" % made.stderr.decode("utf-8", "replace"))
    print("The key is %s. Never share it; keep a copy somewhere safe.\nThe line for KEYS in sculpt/trust.py "
          "(instead of None, the modules it may sign, as (\"lyricfy\",)):\n" % path)
    print('    ("%s", None,\n     "%s"),' % (name, public_key()))


def check():
    with open(os.path.join(HERE, "modules", "index.json"), encoding="utf-8") as f:
        entries = json.load(f)["modules"]
    bad = 0
    for entry in entries:
        name = signer(trust().module_text(entry), entry.get("signature"), entry["id"])
        bad += name is None
        print("%s %s: %s" % (entry["id"], entry["version"], name or "NOT SIGNED, the player will not install it"))
    return bad


if __name__ == "__main__":
    if sys.argv[1:2] == ["new-key"] and len(sys.argv) == 3:
        new_key(sys.argv[2])
    elif sys.argv[1:] == ["check"]:
        sys.exit(1 if check() else 0)
    else:
        print(__doc__)
