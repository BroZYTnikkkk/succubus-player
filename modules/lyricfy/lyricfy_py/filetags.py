"""The ISRC a song's file carries in its tags: the exact recording, so its text is found without guessing by names."""

import re

_ISRC = re.compile(r"[A-Z]{2}[A-Z0-9]{3}\d{7}")


def isrc_in(path):
    """The file's ISRC, "" without one (or without mutagen, which the player brings). Reads the disk."""
    try:
        import mutagen
        tags = mutagen.File(path).tags
        for key in list(tags.keys()):
            # TSRC in ID3, ISRC in FLAC and Ogg, ----:com.apple.iTunes:ISRC in M4A
            if str(key).upper().rpartition(":")[2] not in ("TSRC", "ISRC"):
                continue
            value = getattr(tags[key], "text", tags[key])
            for one in value if isinstance(value, (list, tuple)) else [value]:
                one = bytes(one).decode("utf-8", "replace") if isinstance(one, (bytes, bytearray)) else str(one)
                found = _ISRC.search(re.sub(r"[\s-]", "", one).upper())
                if found:
                    return found.group(0)
    except Exception:
        pass
    return ""
