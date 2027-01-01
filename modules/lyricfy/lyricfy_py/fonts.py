"""Custom font manager for LyricFy pane.

Supports one default custom font or per-script fonts mapped to LyricsMath.SCRIPT_* slots.
All persistence goes through api.get/api.set so settings survive module updates.
"""

import importlib
import os
import struct
import sys
import threading
import urllib.request

try:
    from java import jarray, jbyte, jclass, jint
except Exception:
    jarray = jbyte = jclass = jint = None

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

SLOT_INACTIVE = 10
SLOT_INACTIVE_LATIN = 11
SLOT_INACTIVE_CYRILLIC = 12
SLOT_INACTIVE_DIGITS = 13
SLOT_INACTIVE_CJK = 14
SLOT_INACTIVE_ARABIC = 15

INACTIVE_SLOT_FOR = {
    SLOT_DEFAULT: SLOT_INACTIVE,
    SLOT_LATIN: SLOT_INACTIVE_LATIN,
    SLOT_CYRILLIC: SLOT_INACTIVE_CYRILLIC,
    SLOT_DIGITS: SLOT_INACTIVE_DIGITS,
    SLOT_CJK: SLOT_INACTIVE_CJK,
    SLOT_ARABIC: SLOT_INACTIVE_ARABIC,
}
INACTIVE_SLOTS = (
    SLOT_INACTIVE,
    SLOT_INACTIVE_LATIN,
    SLOT_INACTIVE_CYRILLIC,
    SLOT_INACTIVE_DIGITS,
    SLOT_INACTIVE_CJK,
    SLOT_INACTIVE_ARABIC,
)
INACTIVE_SLOT_ORDER = (
    SLOT_INACTIVE_CYRILLIC,
    SLOT_INACTIVE_LATIN,
    SLOT_INACTIVE_DIGITS,
    SLOT_INACTIVE_CJK,
    SLOT_INACTIVE_ARABIC,
    SLOT_INACTIVE,
)

SLOT_NAMES[SLOT_INACTIVE] = "inactive"
SLOT_NAMES[SLOT_INACTIVE_LATIN] = "inactive_latin"
SLOT_NAMES[SLOT_INACTIVE_CYRILLIC] = "inactive_cyrillic"
SLOT_NAMES[SLOT_INACTIVE_DIGITS] = "inactive_digits"
SLOT_NAMES[SLOT_INACTIVE_CJK] = "inactive_cjk"
SLOT_NAMES[SLOT_INACTIVE_ARABIC] = "inactive_arabic"

SLOT_LABELS[SLOT_INACTIVE] = "Неактивный шрифт (морф)"
SLOT_LABELS[SLOT_INACTIVE_LATIN] = "Неактивный: Латиница"
SLOT_LABELS[SLOT_INACTIVE_CYRILLIC] = "Неактивный: Кириллица"
SLOT_LABELS[SLOT_INACTIVE_DIGITS] = "Неактивный: Цифры и символы"
SLOT_LABELS[SLOT_INACTIVE_CJK] = "Неактивный: Иероглифы (CJK)"
SLOT_LABELS[SLOT_INACTIVE_ARABIC] = "Неактивный: Арабский (RTL)"

# Weight: 0 = auto/default. (label, value)
WEIGHT_OPTIONS = (
    ("По умолчанию", 0),
    ("Тонкий (200)", 200),
    ("Лёгкий (300)", 300),
    ("Обычный (400)", 400),
    ("Средний (500)", 500),
    ("Полужирный (600)", 600),
    ("Жирный (700)", 700),
    ("Очень жирный (800)", 800),
    ("Чёрный (900)", 900),
)
WEIGHT_KEYS = ("font_main_min_w", "font_main_max_w", "font_bg_min_w", "font_bg_max_w")

_fvar_cache = {}  # (path, mtime, size) -> (min, def, max) or None


MAX_BYTES = 64 * 1024 * 1024
VALID_HEADERS = (b"\x00\x01\x00\x00", b"OTTO", b"true", b"typ1", b"ttcf")
FONT_EXTS = (".ttf", ".otf", ".ttc")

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


def _validate_font_header(head, size):
    if size <= 0:
        return "Файл пустой."
    if size > MAX_BYTES:
        return "Файл слишком большой (максимум 64 МБ)."
    if bytes(head[:4]) not in VALID_HEADERS:
        return "Это не файл шрифта TTF/OTF/TTC."
    return None


def validate_font_bytes(data):
    if not data:
        return "Файл пустой."
    return _validate_font_header(data[:4], len(data))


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


def _remove_quiet(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def _commit_temp_font(api, slot, tmp, dst, display_name):
    if jclass is not None:
        ok_tf, tf_err = _verify_typeface(tmp)
        if not ok_tf:
            _remove_quiet(tmp)
            return None, "Android не смог открыть этот шрифт (%s)." % (tf_err or "invalid")
    os.replace(tmp, dst)
    _cleanup_slot_files_except(api, slot, dst)
    api.set(path_key(slot), dst)
    api.set(name_key(slot), str(display_name or os.path.basename(dst)))
    _cache.pop(_cache_key_for(dst), None)
    return dst, None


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
        return _commit_temp_font(api, slot, tmp, dst, display_name)
    except Exception as e:
        _remove_quiet(tmp)
        return None, "Не удалось сохранить шрифт: %s" % e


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
    for slot in INACTIVE_SLOTS:
        clear_slot(api, slot)
    set_vector_morph_enabled(api, False)
    for key in WEIGHT_KEYS:
        api.set(key, 0)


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



def _fixed_16_16(raw):
    # signed 16.16 fixed-point
    if raw >= 0x80000000:
        raw -= 0x100000000
    return raw / 65536.0


def _read_u32(data, off):
    return struct.unpack_from(">I", data, off)[0]


def _read_u16(data, off):
    return struct.unpack_from(">H", data, off)[0]


def _read_i32(data, off):
    return struct.unpack_from(">i", data, off)[0]


def _parse_sfnt_tables(data):
    # Returns dict tag(bytes)->(offset,length). Handles TTF/OTF and TTC (font 0).
    if len(data) < 12:
        return {}
    tag = data[:4]
    if tag == b"ttcf":
        # TTC header: ttcf, version(u32), numFonts(u32), offsets...
        if len(data) < 16:
            return {}
        num_fonts = _read_u32(data, 8)
        if num_fonts < 1:
            return {}
        off0 = _read_u32(data, 12)
        if off0 + 12 > len(data):
            return {}
        return _parse_sfnt_tables_at(data, off0)
    return _parse_sfnt_tables_at(data, 0)


def _parse_sfnt_tables_at(data, base):
    if base + 12 > len(data):
        return {}
    num_tables = _read_u16(data, base + 4)
    tables = {}
    rec_off = base + 12
    for i in range(num_tables):
        off = rec_off + i * 16
        if off + 16 > len(data):
            break
        ttag = data[off:off + 4]
        toff = _read_u32(data, off + 8)
        tlen = _read_u32(data, off + 12)
        tables[ttag] = (toff, tlen)
    return tables


def _parse_fvar_table(fvar_data):
    """Parse (min, default, max) for 'wght' axis from raw 'fvar' table bytes."""
    length = len(fvar_data)
    if length < 16:
        return None
    # fvar header: major(u16), minor(u16), axesArrayOffset(u16), reserved(u16),
    # axisCount(u16), axisSize(u16), instanceCount(u16), instanceSize(u16)
    axes_off = _read_u16(fvar_data, 4)
    axis_count = _read_u16(fvar_data, 8)
    axis_size = _read_u16(fvar_data, 10)
    if axes_off < 16 or axis_count <= 0 or axis_size < 20 or axes_off + axis_count * axis_size > length:
        return None
    for i in range(axis_count):
        aoff = axes_off + i * axis_size
        if aoff + 20 > length:
            break
        axis_tag = fvar_data[aoff:aoff + 4]
        min_v = _read_i32(fvar_data, aoff + 4)
        def_v = _read_i32(fvar_data, aoff + 8)
        max_v = _read_i32(fvar_data, aoff + 12)
        if axis_tag == b"wght":
            min_f = _fixed_16_16(min_v & 0xFFFFFFFF)
            def_f = _fixed_16_16(def_v & 0xFFFFFFFF)
            max_f = _fixed_16_16(max_v & 0xFFFFFFFF)
            if min_f <= def_f <= max_f and max_f > min_f:
                return (min_f, def_f, max_f)
            return None
    return None


def parse_variable_weight_axis(data):
    """Return (min, default, max) for 'wght' axis from SFNT 'fvar', or None."""
    try:
        if not data:
            return None
        tables = _parse_sfnt_tables(data)
        rec = tables.get(b"fvar")
        if not rec:
            return None
        off, length = rec
        if length < 16 or off + length > len(data):
            return None
        return _parse_fvar_table(data[off:off + length])
    except Exception:
        return None


def _read_variable_weight_axis_from_file(path):
    """Read only SFNT/TTC header, table directory and 'fvar' table bytes."""
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        file_size = f.tell()
        if file_size < 12:
            return None
        f.seek(0)
        head = f.read(12)
        if len(head) < 12:
            return None
        base = 0
        if head[:4] == b"ttcf":
            if file_size < 16:
                return None
            num_fonts = _read_u32(head, 8)
            if num_fonts < 1:
                return None
            off_raw = f.read(4)
            if len(off_raw) < 4:
                return None
            base = _read_u32(off_raw, 0)
            if base + 12 > file_size:
                return None
            f.seek(base)
            head = f.read(12)
            if len(head) < 12:
                return None
        num_tables = _read_u16(head, 4)
        dir_size = num_tables * 16
        if num_tables <= 0 or base + 12 + dir_size > file_size:
            return None
        dir_data = f.read(dir_size)
        if len(dir_data) < dir_size:
            return None
        fvar_off = None
        fvar_len = 0
        for i in range(num_tables):
            off = i * 16
            if dir_data[off:off + 4] == b"fvar":
                fvar_off = _read_u32(dir_data, off + 8)
                fvar_len = _read_u32(dir_data, off + 12)
                break
        if fvar_off is None or fvar_len < 16 or fvar_len > 4 * 1024 * 1024 or fvar_off + fvar_len > file_size:
            return None
        f.seek(fvar_off)
        fvar_data = f.read(fvar_len)
        if len(fvar_data) < fvar_len:
            return None
        return _parse_fvar_table(fvar_data)


def file_supports_variable_weight(path):
    if not path or not os.path.isfile(path):
        return False
    key = _cache_key_for(path)
    cached = _fvar_cache.get(key)
    if cached is not None:
        # cached stores tuple (known, value) to distinguish "not variable" from miss
        return bool(cached[0] and cached[1] is not None)
    # miss
    value = None
    try:
        value = _read_variable_weight_axis_from_file(path)
    except Exception:
        value = None
    _fvar_cache[key] = (True, value)
    # keep cache bounded
    if len(_fvar_cache) > 64:
        try:
            for k in list(_fvar_cache.keys())[:16]:
                _fvar_cache.pop(k, None)
        except Exception:
            pass
    return value is not None


def _configured_custom_slots(api):
    slots = [SLOT_DEFAULT] if not is_multi_enabled(api) else list(SLOT_ORDER)
    out = []
    for slot in slots:
        path = get_path(api, slot)
        if path and os.path.isfile(path):
            out.append((slot, path))
    return out


def _android_api_level():
    try:
        Build = jclass("android.os.Build$VERSION")
        return int(Build.SDK_INT)
    except Exception:
        return 0


def check_weight_support(api):
    """Return (ok, warning_or_error). ok=False means weight change should not be applied silently."""
    if not is_custom_enabled(api):
        sdk = _android_api_level()
        if sdk == 0:
            # desktop / non-Android context: allow
            return (True, None)
        if sdk >= 28:
            return (True, None)
        return (False, "Системный шрифт на Android ниже 9 не поддерживает настраиваемую толщину.")
    configured = _configured_custom_slots(api)
    if not configured:
        # custom enabled but no files yet -> system font in effect
        return (True, None)
    variable = []
    static = []
    for slot, path in configured:
        if file_supports_variable_weight(path):
            variable.append(slot)
        else:
            static.append(slot)
    if static and not variable:
        return (False, "Выбранный шрифт статический и не поддерживает изменение толщины (нужен системный или Variable-шрифт).")
    if static and variable:
        return (True, "Часть выбранных шрифтов статична - толщина применится только к вариативным и системным.")
    return (True, None)


def is_vector_morph_enabled(api):
    return bool(api.get("font_vector_morph", False))


def set_vector_morph_enabled(api, on):
    api.set("font_vector_morph", bool(on))


def get_weight(api, key):
    try:
        return int(api.get(key, 0) or 0)
    except Exception:
        return 0


def set_weight(api, key, val):
    try:
        v = int(val)
    except Exception:
        v = 0
    if v < 0:
        v = 0
    api.set(key, v)


def _weight_pair(min_v, max_v, def_min, def_max):
    min_v = int(min_v or 0)
    max_v = int(max_v or 0)
    if min_v > 0 and max_v <= 0:
        max_v = def_max
    if max_v > 0 and min_v <= 0:
        min_v = def_min
    if min_v > 0 and max_v > 0 and min_v > max_v:
        min_v, max_v = max_v, min_v
    return (min_v, max_v)


def build_font_morph_args(api):
    """Return (inactive_arr, active_paths_arr, weights_arr) for Pane.fontMorph."""
    inactive_arr = None
    active_paths_arr = None
    weights_arr = None
    try:
        multi = is_multi_enabled(api)
        if jclass is not None and jarray is not None:
            Typeface = jclass("android.graphics.Typeface")
            if is_vector_morph_enabled(api):
                inactive_values = [None] * 6
                inactive_values[SLOT_DEFAULT] = _load_typeface(api, get_path(api, SLOT_INACTIVE))
                if multi:
                    for script_slot in (SLOT_LATIN, SLOT_CYRILLIC, SLOT_DIGITS, SLOT_CJK, SLOT_ARABIC):
                        inactive_values[script_slot] = _load_typeface(
                            api, get_path(api, INACTIVE_SLOT_FOR[script_slot])
                        )
                if any(tf is not None for tf in inactive_values):
                    inactive_arr = jarray(Typeface)(6)
                    for i, tf in enumerate(inactive_values):
                        if tf is not None:
                            inactive_arr[i] = tf
            if is_custom_enabled(api):
                String = jclass("java.lang.String")
                paths = jarray(String)(6)
                has_path = False
                active_slots = SLOTS if multi else (SLOT_DEFAULT,)
                for slot in active_slots:
                    p = get_path(api, slot)
                    if p and os.path.isfile(p):
                        paths[slot] = String(str(p))
                        has_path = True
                if has_path:
                    active_paths_arr = paths
        main_min, main_max = _weight_pair(get_weight(api, "font_main_min_w"), get_weight(api, "font_main_max_w"), 400, 700)
        bg_min, bg_max = _weight_pair(get_weight(api, "font_bg_min_w"), get_weight(api, "font_bg_max_w"), 300, 600)
        morph_flag = 1 if is_vector_morph_enabled(api) else 0
        if jarray is not None and jint is not None:
            weights_arr = jarray(jint)([int(main_min), int(main_max), int(bg_min), int(bg_max), int(morph_flag)])
        else:
            weights_arr = [int(main_min), int(main_max), int(bg_min), int(bg_max), int(morph_flag)]
    except Exception as e:
        _log(api, "build_font_morph_args: %s" % e)
    return (inactive_arr, active_paths_arr, weights_arr)

def _display_name_from_uri(context, uri):
    name = ""
    try:
        resolver = context.getContentResolver()
        cursor = resolver.query(uri, None, None, None, None)
        if cursor is not None:
            try:
                idx = -1
                try:
                    OpenableColumns = jclass("android.provider.OpenableColumns")
                    idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                except Exception:
                    idx = -1
                if idx < 0:
                    idx = cursor.getColumnIndex("_display_name")
                if idx < 0:
                    idx = cursor.getColumnIndex("display_name")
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


def _copy_uri_to_file(context, uri, dst_path):
    resolver = context.getContentResolver()
    stream = resolver.openInputStream(uri)
    if stream is None:
        raise RuntimeError("Не удалось открыть файл.")
    out = None
    total = 0
    try:
        FileOutputStream = jclass("java.io.FileOutputStream")
        out = FileOutputStream(str(dst_path))
        buf = jarray(jbyte)(64 * 1024)
        while True:
            n = stream.read(buf)
            if n is None or int(n) <= 0:
                break
            n = int(n)
            total += n
            if total > MAX_BYTES:
                raise RuntimeError("Файл слишком большой (максимум 64 МБ).")
            out.write(buf, 0, n)
    finally:
        if out is not None:
            try:
                out.flush()
            except Exception:
                pass
            try:
                out.close()
            except Exception:
                pass
        try:
            stream.close()
        except Exception:
            pass
    return total


def _install_from_uri(api, slot, context, uri, display_name):
    if jclass is None or jarray is None or jbyte is None:
        data = _read_uri_bytes(context, uri)
        return _store_bytes(api, slot, data, display_name)
    root = fonts_dir(api)
    try:
        os.makedirs(root, exist_ok=True)
    except Exception:
        pass
    ext = _safe_ext(display_name)
    dst = slot_file(api, slot, display_name)
    tmp = os.path.join(root, ".verify_%s%s" % (_slot_key(slot), ext))
    try:
        _copy_uri_to_file(context, uri, tmp)
        size = os.path.getsize(tmp)
        with open(tmp, "rb") as f:
            head = f.read(4)
        err = _validate_font_header(head, size)
        if err:
            _remove_quiet(tmp)
            return None, err
        return _commit_temp_font(api, slot, tmp, dst, display_name)
    except RuntimeError as e:
        _remove_quiet(tmp)
        return None, str(e)
    except Exception as e:
        _remove_quiet(tmp)
        return None, "Не удалось сохранить шрифт: %s" % e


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
                raise RuntimeError("Файл слишком большой (максимум 64 МБ).")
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
                _, err = _install_from_uri(api, slot, context, uri, name)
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
                    raise RuntimeError("Файл слишком большой (максимум 64 МБ).")
                chunks.append(chunk)
            return b"".join(chunks)
    except ImportError:
        pass
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read(MAX_BYTES + 1)


def install_from_local_path(api, slot, src_path):
    try:
        size = os.path.getsize(src_path)
        if size <= 0:
            return False, "Файл пустой."
        if size > MAX_BYTES:
            return False, "Файл слишком большой (максимум 64 МБ)."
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
    if int(slot) in INACTIVE_SLOTS and int(slot) != SLOT_INACTIVE:
        return "Как активный"
    return "Системный"
