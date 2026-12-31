"""Custom font manager for LyricFy pane.

Supports one default custom font or per-script fonts mapped to LyricsMath.SCRIPT_* slots.
All persistence goes through api.get/api.set so settings survive module updates.
"""

import importlib
import os
import sys
import threading
import urllib.request

try:
    from java import jarray, jbyte, jclass
except Exception:
    jarray = jbyte = jclass = None

# Must match lyricfy.LyricsMath.SCRIPT_* exactly.
SLOT_DEFAULT = 0
SLOT_LATIN = 1
SLOT_CYRILLIC = 2
SLOT_DIGITS = 3
SLOT_CJK = 4
SLOT_ARABIC = 5

SLOTS = (SLOT_DEFAULT, SLOT_LATIN, SLOT_CYRILLIC, SLOT_DIGITS, SLOT_CJK, SLOT_ARABIC)
SLOT_NAMES = {
    SLOT_DEFAULT: "default",
    SLOT_LATIN: "latin",
    SLOT_CYRILLIC: "cyrillic",
    SLOT_DIGITS: "digits",
    SLOT_CJK: "cjk",
    SLOT_ARABIC: "arabic",
}
SLOT_LABELS = {
    SLOT_DEFAULT: "Основной шрифт",
    SLOT_LATIN: "Латиница",
    SLOT_CYRILLIC: "Кириллица",
    SLOT_DIGITS: "Цифры и символы",
    SLOT_CJK: "Иероглифы (CJK)",
    SLOT_ARABIC: "Арабский (RTL)",
}
SLOT_ORDER = (SLOT_CYRILLIC, SLOT_LATIN, SLOT_DIGITS, SLOT_CJK, SLOT_ARABIC, SLOT_DEFAULT)
SLOT_ORDER_SINGLE = (SLOT_DEFAULT,)

MAX_BYTES = 20 * 1024 * 1024
VALID_HEADERS = (b"\x00\x01\x00\x00", b"OTTO", b"true", b"typ1", b"ttcf")
FONT_EXTS = (".ttf", ".otf")

_cache = {}  # (path, mtime, size) -> Typeface or None


def _log(api, text):
    try:
        api.log("fonts: %s" % text)
    except Exception:
        pass


def _ui_thread(fn):
    try:
        from android_utils import run_on_ui_thread
        run_on_ui_thread(fn)
    except Exception:
        fn()


def fonts_dir(api):
    path = ""
    try:
        path = os.path.join(api.host.folder(api.id), "fonts")
    except Exception:
        pass
    if not path:
        base = os.path.dirname(os.path.dirname(__file__))
        path = os.path.join(base, "fonts")
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path


def _slot_key(slot):
    return SLOT_NAMES.get(int(slot), "default")


def path_key(slot):
    return "font_path_%s" % _slot_key(slot)


def name_key(slot):
    return "font_name_%s" % _slot_key(slot)


def get_path(api, slot):
    return str(api.get(path_key(slot), "") or "")


def get_name(api, slot):
    return str(api.get(name_key(slot), "") or "")


def is_custom_enabled(api):
    return bool(api.get("font_custom", False))


def is_multi_enabled(api):
    return bool(api.get("font_multi", False))


def set_custom_enabled(api, on):
    api.set("font_custom", bool(on))


def set_multi_enabled(api, on):
    api.set("font_multi", bool(on))


def _safe_ext(name):
    ext = os.path.splitext(str(name or ""))[1].lower()
    if ext in FONT_EXTS:
        return ext
    return ".ttf"


def slot_file(api, slot, name="font.ttf"):
    return os.path.join(fonts_dir(api), "%s%s" % (_slot_key(slot), _safe_ext(name)))


def validate_font_bytes(data):
    if not data:
        return "Файл пустой."
    if len(data) > MAX_BYTES:
        return "Файл слишком большой (максимум 20 МБ)."
    head = bytes(data[:4])
    if head not in VALID_HEADERS:
        return "Это не файл шрифта TTF/OTF/TTC."
    return None


def _verify_typeface(path):
    try:
        Typeface = jclass("android.graphics.Typeface")
        tf = Typeface.createFromFile(str(path))
        if tf is None:
            return False, "Typeface.createFromFile returned null"
        return True, None
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e)


def _cleanup_slot_files(api, slot):
    name = _slot_key(slot)
    root = fonts_dir(api)
    try:
        for ext in FONT_EXTS:
            path = os.path.join(root, name + ext)
            if os.path.exists(path):
                os.remove(path)
    except Exception:
        pass


def _bytes(arr, length):
    try:
        return bytes(arr[:length])
    except Exception:
        return bytes(int(arr[i]) & 0xFF for i in range(length))


def _store_bytes(api, slot, data, display_name):
    err = validate_font_bytes(data)
    if err:
        return None, err
    root = fonts_dir(api)
    try:
        os.makedirs(root, exist_ok=True)
    except Exception:
        pass
    ext = _safe_ext(display_name)
    dst = slot_file(api, slot, display_name)
    tmp = os.path.join(root, ".verify_%s%s" % (_slot_key(slot), ext))
    try:
        with open(tmp, "wb") as f:
            f.write(data)
        if jclass is not None:
            ok_tf, tf_err = _verify_typeface(tmp)
            if not ok_tf:
                try:
                    os.remove(tmp)
                except Exception:
                    pass
                return None, "Android не смог открыть этот шрифт (%s)." % (tf_err or "invalid")
        os.replace(tmp, dst)
    except Exception as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return None, "Не удалось сохранить шрифт: %s" % e
    _cleanup_slot_files_except(api, slot, dst)
    api.set(path_key(slot), dst)
    api.set(name_key(slot), str(display_name or os.path.basename(dst)))
    _cache.pop(_cache_key_for(dst), None)
    return dst, None


def _cleanup_slot_files_except(api, slot, keep_path):
    name = _slot_key(slot)
    keep = os.path.normcase(os.path.abspath(str(keep_path)))
    root = fonts_dir(api)
    try:
        for ext in FONT_EXTS:
            path = os.path.join(root, name + ext)
            if os.path.exists(path) and os.path.normcase(os.path.abspath(path)) != keep:
                os.remove(path)
    except Exception:
        pass


def clear_slot(api, slot):
    _cleanup_slot_files(api, slot)
    old = get_path(api, slot)
    if old:
        _cache.pop(_cache_key_for(old), None)
    api.set(path_key(slot), "")
    api.set(name_key(slot), "")


def clear_all(api):
    for slot in SLOTS:
        clear_slot(api, slot)


def _cache_key_for(path):
    try:
        st = os.stat(path)
        return (str(path), int(st.st_mtime), int(st.st_size))
    except Exception:
        return (str(path), 0, 0)


def _load_typeface(api, path):
    if not path or not os.path.isfile(path):
        return None
    key = _cache_key_for(path)
    if key in _cache:
        return _cache[key]
    tf = None
    try:
        Typeface = jclass("android.graphics.Typeface")
        tf = Typeface.createFromFile(str(path))
    except Exception as e:
        _log(api, "load %s: %s" % (path, e))
        tf = None
    _cache[key] = tf
    return tf


def build_typeface_array(api):
    if not is_custom_enabled(api) or jarray is None or jclass is None:
        return None
    Typeface = jclass("android.graphics.Typeface")
    default_tf = _load_typeface(api, get_path(api, SLOT_DEFAULT))
    multi = is_multi_enabled(api)
    values = [default_tf, None, None, None, None, None]
    if multi:
        for slot in (SLOT_LATIN, SLOT_CYRILLIC, SLOT_DIGITS, SLOT_CJK, SLOT_ARABIC):
            values[slot] = _load_typeface(api, get_path(api, slot))
    if not any(tf is not None for tf in values):
        return None
    arr = jarray(Typeface)(6)
    for i, tf in enumerate(values):
        if tf is not None:
            arr[i] = tf
    return arr


def _display_name_from_uri(context, uri):
    name = ""
    try:
        resolver = context.getContentResolver()
        cursor = resolver.query(uri, None, None, None, None)
        if cursor is not None:
            try:
                idx = cursor.getColumnIndex("display_name")
                if idx < 0:
                    OpenableColumns = jclass("android.provider.OpenableColumns")
                    idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if idx >= 0 and cursor.moveToFirst():
                    name = str(cursor.getString(idx) or "")
            finally:
                cursor.close()
    except Exception:
        name = ""
    if not name:
        try:
            name = str(uri.getLastPathSegment() or "")
        except Exception:
            name = ""
    name = name.replace("\\", "/").split("/")[-1].strip()
    return name or "font.ttf"


def _read_uri_bytes(context, uri):
    resolver = context.getContentResolver()
    stream = resolver.openInputStream(uri)
    if stream is None:
        raise RuntimeError("Не удалось открыть файл.")
    try:
        chunks = []
        total = 0
        buf = jarray(jbyte)(16 * 1024)
        while True:
            n = stream.read(buf)
            if n is None or int(n) <= 0:
                break
            n = int(n)
            total += n
            if total > MAX_BYTES:
                raise RuntimeError("Файл слишком большой (максимум 20 МБ).")
            chunks.append(_bytes(buf, n))
        return b"".join(chunks)
    finally:
        try:
            stream.close()
        except Exception:
            pass


def _resolve_pick_file(api):
    """Finds Succubus Player's tags.pick_file inside the loaded .elyx plugin package."""
    plugin = getattr(api, "plugin", None)
    pkg = ""
    if plugin is not None:
        mod_name = getattr(plugin.__class__, "__module__", "") or ""
        if "." in mod_name:
            pkg = mod_name.rsplit(".", 1)[0]
    candidates = []
    if pkg:
        candidates.append(pkg + ".tags")
    candidates.extend(("sculpt.tags", "succubus_player.tags"))
    for name in candidates:
        mod = sys.modules.get(name)
        if mod is None:
            try:
                mod = importlib.import_module(name)
            except Exception:
                mod = None
        fn = getattr(mod, "pick_file", None) if mod is not None else None
        if callable(fn):
            return fn
    for name, mod in list(sys.modules.items()):
        if not name.endswith(".tags") or mod is None:
            continue
        fn = getattr(mod, "pick_file", None)
        if callable(fn) and callable(getattr(mod, "listen", None)):
            return fn
    return None


def pick_from_system(api, slot, done):
    pick_file = _resolve_pick_file(api)
    if pick_file is None:
        _log(api, "pick: tags.pick_file not found")
        done(False, "Проводник недоступен — используйте папку или ссылку.")
        return False

    def on_picked(result_code, intent):
        if int(result_code) != -1 or intent is None:
            _ui_thread(lambda: done(False, "Выбор файла отменён."))
            return
        uri = intent.getData()
        if uri is None:
            _ui_thread(lambda: done(False, "Файл не выбран."))
            return

        def work():
            try:
                context = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
                name = _display_name_from_uri(context, uri)
                data = _read_uri_bytes(context, uri)
                _, err = _store_bytes(api, slot, data, name)
                if err:
                    _ui_thread(lambda: done(False, err))
                    return
                _ui_thread(lambda: done(True, name))
            except Exception as e:
                _log(api, "pick: %s" % e)
                _ui_thread(lambda: done(False, str(e)))

        threading.Thread(target=work, name="lyricfy-font-pick", daemon=True).start()

    # Pass mime="*/*" with empty kinds so Android DocumentsUI never greys out .ttf/.otf files.
    ok = pick_file(api.plugin, on_picked, mime="*/*", kinds=())
    if not ok:
        done(False, "Не удалось открыть выбор файла.")
    return ok


def _scan_roots():
    roots = [
        "/storage/emulated/0/Download/LyricFyFonts",
        "/sdcard/Download/LyricFyFonts",
        "/storage/emulated/0/Download",
        "/storage/emulated/0/Telegram/LyricFyFonts",
        "/storage/emulated/0/Telegram/Telegram Documents",
    ]
    if jclass is not None:
        try:
            ctx = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
            ext_dir = ctx.getExternalFilesDir(None) if ctx is not None else None
            if ext_dir is not None:
                base = str(ext_dir.getAbsolutePath())
                roots.append(os.path.join(base, "Telegram", "Telegram Documents"))
                roots.append(os.path.join(base, "LyricFyFonts"))
        except Exception:
            pass
    out = []
    seen = set()
    for root in roots:
        if root in seen:
            continue
        seen.add(root)
        out.append(root)
    return out


def list_folder_fonts(api):
    roots = _scan_roots()
    roots.append(fonts_dir(api))
    found = []
    seen = set()
    for root in roots:
        try:
            if not root or not os.path.isdir(root):
                continue
            for name in os.listdir(root):
                low = name.lower()
                if not low.endswith(FONT_EXTS) or name.startswith("."):
                    continue
                path = os.path.join(root, name)
                if not os.path.isfile(path):
                    continue
                key = os.path.normcase(os.path.abspath(path))
                if key in seen:
                    continue
                seen.add(key)
                found.append({"name": name, "path": path})
        except Exception:
            continue
    found.sort(key=lambda it: (it["name"].lower(), it["path"].lower()))
    return found[:40]


def normalize_font_url(url):
    url = str(url or "").strip()
    # Convert GitHub web blob links to direct raw file URLs.
    if url.startswith("https://github.com/") and "/blob/" in url:
        rest = url[len("https://github.com/"):]
        parts = rest.split("/blob/", 1)
        if len(parts) == 2 and parts[0].count("/") == 1:
            return "https://raw.githubusercontent.com/%s/%s" % (parts[0], parts[1])
    return url


def _download_bytes(url):
    headers = {"User-Agent": "LyricFy/1.0"}
    try:
        import requests
        with requests.get(url, headers=headers, timeout=20, stream=True) as resp:
            resp.raise_for_status()
            chunks = []
            total = 0
            for chunk in resp.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_BYTES:
                    raise RuntimeError("Файл слишком большой (максимум 20 МБ).")
                chunks.append(chunk)
            return b"".join(chunks)
    except ImportError:
        pass
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read(MAX_BYTES + 1)


def install_from_local_path(api, slot, src_path):
    try:
        with open(src_path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
        name = os.path.basename(str(src_path) or "font.ttf")
        _, err = _store_bytes(api, slot, data, name)
        if err:
            return False, err
        return True, name
    except Exception as e:
        return False, str(e)


def install_from_url(api, slot, url, done):
    url = normalize_font_url(url)
    if not (url.startswith("http://") or url.startswith("https://")):
        done(False, "Нужна ссылка http:// или https://")
        return

    def work():
        try:
            data = _download_bytes(url)
            name = url.split("?", 1)[0].split("#", 1)[0].rstrip("/").split("/")[-1] or "font.ttf"
            _, err = _store_bytes(api, slot, data, name)
            if err:
                _ui_thread(lambda: done(False, err))
                return
            _ui_thread(lambda: done(True, name))
        except Exception as e:
            _log(api, "url: %s" % e)
            _ui_thread(lambda: done(False, str(e)))

    threading.Thread(target=work, name="lyricfy-font-url", daemon=True).start()


def slot_label(slot):
    return SLOT_LABELS.get(int(slot), _slot_key(slot))


def slot_status(api, slot):
    name = get_name(api, slot)
    path = get_path(api, slot)
    if name and path and os.path.isfile(path):
        return name
    if path and os.path.isfile(path):
        return os.path.basename(path)
    return "Системный"
