# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Who may give the player code: the public keys of its authors, and the check of their signatures.

The player downloads two kinds of code from its GitHub repository: modules (modules/host.py) and its own updates
(updater.py). Their sha256 lies in the same repository, so it only catches a broken download. The signature is made
on an author's computer with a key that is never on GitHub (sign.py): whoever takes over the repository cannot make
one, and the player refuses the files. ECDSA P-256 with SHA-256, checked by Android itself.

Dev builds are made by GitHub Actions, which has no key: they are not signed, and the Dev channel says so."""

import base64

# (name, what the key may sign: module ids, "player", or None for everything; the public key, X.509 DER in base64)
KEYS = (
    ("BroNik", None,
     "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE/2H12PzQ1bGRUf7ZLDvmQpHwfkh4QXNZrqCmvJqHPfvkXBlDzJ3FfciYywSXKViujGoTbl+I0D2g/toHH6PJHg=="),
    ("Twentis", None,
     "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEKVSVz+r65DLQpqy0KtD/i+DXuDyU2JfwYBrdT27EXrHrglCn2PIyphiyWlm29eOlHmPRYTCADJjVh2A3ul4tCg=="),
)

# releases made before the signatures (up to 0.92.0), by the sha256 of their succubus_player.elyx
OLD_RELEASES = {
    "0.92.0": "ed69b4016a346d5d24c4ee25592ad806ceb5c492527749a09a25d7a6babbed0e",
    "0.92.0-beta.5": "8807a9a64c38ba0bd2351ef8af9922d12a98bb7313954df96eafcd5a6c2a859f",
    "0.92.0-beta.4": "1cea285ee494ae178d8a78f7ba41d6314e73f23325c482fe0cc2b5c2a1e044dc",
    "0.92.0-beta.3": "0b0ed6b024e2f1ee87b30fe3bb7745a3a09ff9b98c9c480dc36a5aba668e299d",
    "0.92.0-beta.2": "b5c9c1b9c58473d11d7929c8e4dca97b0bfd305d8aa16bfc598e9a8c4ad5d886",
    "0.92.0-beta.1": "6a63055870c4aa0dfb97d1598b206418823e701b17740458aee7002069156edb",
    "0.91.0": "098a4b3078945dff7232e57645b53e9497bc8eae480d70814564b673e5f761ac",
    "0.91.0-beta.6": "0d61bd92dfd90549857e3c0a43c249069a3226b07f19f66d8dca5c17aba998c6",
    "0.91.0-beta.5": "70b14964b5a80fc0b290c740fe5e4d587342fbfba264286391d61826207f7a1e",
    "0.91.0-beta.4": "ec657f4d12c7808cffd105ee4f8892074b38e174c80dfa133437bc5bc193f004",
    "0.91.0-beta.3": "ec2c43a9d97a317c31c2ce8da3c4a51e4159d0895b308b7b73a08353f7365d42",
    "0.91.0-beta.2": "6a028f33347d79488cd78c542387c888a80960be6c048c22410275f0122a6f53",
    "0.91.0-beta.1": "d686ddee8bd4602c96470c1b153edb7095b225a038d43979aced4cd06f3f84ec",
    "0.90.1": "fe3f943d2d7d056b7dbb86739267e8fc146b1305c0b3350a5b3e85585357616c",
    "0.67.0": "664ff0ae5e6bb2fe16fd2d96e4796905bf095e94aa41057c6a62993f5026d6ac",
    "0.65.9": "6385833077d5f1b8a38d181f58d09b38488fa9b6d9a96746695f43cca36c16ba",
}


def module_text(entry):
    """What the signature of a catalog entry covers: its id, version and every file's name, sha256 and size."""
    lines = ["succubus-module-1", entry["id"], entry["version"]]
    lines += ["%s %d %s" % (item["sha256"], item["size"], item["name"])
              for item in sorted(entry["files"], key=lambda item: item["name"])]
    if any("\n" in line for line in lines):
        raise ValueError("signature: a line break in the catalog entry")
    return "\n".join(lines).encode("utf-8")


def player_text(version, sha256):
    return ("succubus-player-1\n%s\n%s" % (version, sha256.lower())).encode("utf-8")


def signer(text, signature, subject):
    """The name of the author whose key made the signature of text (bytes), or None. subject: a module id or
    "player", for keys that may sign only some things."""
    if not signature:
        return None
    from java import jarray, jbyte, jclass
    try:
        raw = jarray(jbyte)(base64.b64decode(signature))
        factory = jclass("java.security.KeyFactory").getInstance("EC")
        for name, allowed, key in KEYS:
            if allowed is not None and subject not in allowed:
                continue
            check = jclass("java.security.Signature").getInstance("SHA256withECDSA")
            check.initVerify(factory.generatePublic(
                jclass("java.security.spec.X509EncodedKeySpec")(jarray(jbyte)(base64.b64decode(key)))))
            check.update(jarray(jbyte)(text))
            try:
                if check.verify(raw):
                    return name
            except Exception:  # not a signature at all: SignatureException
                continue
    except Exception as e:
        from .common import _log
        _log("signature check: %s" % e)
    return None


def module_signer(entry):
    try:
        return signer(module_text(entry), entry.get("signature"), entry["id"])
    except (KeyError, TypeError, ValueError):
        return None
