# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Settings -> Mornye -> Скачивание -> Папка: where downloaded songs go, picked by walking the phone's folders.

Paths, not the system's document picker: downloads are written as files (sculpt/ext/downloads.py), and both clients
hold "all files" access. Without it Android lets an app make audio files only in Music/, Download/ and the like: the
chosen folder is tried with a file before it is taken (extensions.writable)."""

from .player import names, part
import os

from java import jclass

_dp = part("common")._dp
ButtonClick, ExtScreen = names("ext_ui", "ButtonClick", "ExtScreen")
tr = part("i18n").tr


def storage_root():
    return str(jclass("android.os.Environment").getExternalStorageDirectory().getAbsolutePath())


def pretty(path):
    """/storage/emulated/0/Music/Mornye -> Память телефона › Music › Mornye."""
    root = storage_root()
    if path == root or path.startswith(root + "/"):
        rest = path[len(root):].strip("/")
        return " › ".join([tr("Память телефона")] + (rest.split("/") if rest else []))
    return path


def tree_path(uri):
    """The path of a folder the system's picker gave (content://...tree/primary%3AMusic), or None when it is not a
    folder of the phone's storage that files can be written to by path."""
    doc = str(jclass("android.provider.DocumentsContract").getTreeDocumentId(uri))
    authority = str(uri.getAuthority())
    if doc.startswith("raw:"):
        return doc[4:]
    if authority == "com.android.externalstorage.documents":
        volume, _, rest = doc.partition(":")
        if volume == "home":  # the Documents folder, as some phones show it
            base = os.path.join(storage_root(), "Documents")
        else:
            base = storage_root() if volume == "primary" else "/storage/" + volume
        return os.path.join(base, rest) if rest else base
    if authority == "com.android.providers.downloads.documents" and doc == "downloads":
        Environment = jclass("android.os.Environment")
        return str(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS).getAbsolutePath())
    return None


def start_id(path):
    """The picker's document id for a folder of the phone's storage: it opens there."""
    root = storage_root()
    if path == root or path.startswith(root + "/"):
        return "primary:" + path[len(root):].strip("/")
    return None


def subfolders(path):
    try:
        names = [n for n in os.listdir(path) if not n.startswith(".") and os.path.isdir(os.path.join(path, n))]
    except OSError:
        return []
    return sorted(names, key=lambda n: n.lower())


class FolderScreen(ExtScreen):
    """The folder now open, "Save here" and "New folder", then its folders; ".." leads up to the phone's storage."""

    def __init__(self, owner, start, chosen):
        super().__init__(owner, tr("Папка для скачанного"))
        self.chosen = chosen
        self.root = storage_root()
        self.path = start if start and os.path.isdir(start) else self.root
        self.page()
        self.start_body()
        self.show()

    def show(self):
        self.clear_body()
        self.section(self.body, tr("Сейчас открыта"))
        self.note(self.body, pretty(self.path), role="text", size=15, top=0)
        LinearLayout = jclass("android.widget.LinearLayout")
        row = LinearLayout(self.owner.context)
        row.setOrientation(0)
        row.setPadding(_dp(20), _dp(12), _dp(20), _dp(8))
        row.addView(self.pill(tr("Сохранять сюда"), True, self.pick))
        new = self.pill(tr("Новая папка"), False, self.ask_name)
        at = jclass("android.widget.LinearLayout$LayoutParams")(-2, -2)
        at.setMarginStart(_dp(8))
        row.addView(new, at)
        self.body.addView(row)
        self.section(self.body, tr("Папки"))
        if self.path != self.root and self.path != "/":
            self.item_row(self.body, tr("Наверх"), pretty(os.path.dirname(self.path) or self.root), self.up,
                          icons=("msg_go_up", "msg_arrowright"))
        names = subfolders(self.path)
        for name in names:
            self.item_row(self.body, name, None, lambda n=name: self.enter(n), icons=("files_folder", "msg_folders"))
        if not names:
            self.note(self.body, tr("Здесь нет папок."))

    def enter(self, name):
        self.path = os.path.join(self.path, name)
        self.show()

    def up(self):
        self.path = os.path.dirname(self.path) or self.root
        self.show()

    def pick(self):
        from .extensions import writable
        try:
            writable(self.path)
        except Exception:
            self.say(tr("Android не даёт плееру писать в эту папку. Выбери папку внутри Music или Download."), "info")
            return
        self.chosen(self.path)
        self.owner.back()

    def ask_name(self):
        context = self.owner.context
        Theme = jclass("org.telegram.ui.ActionBar.Theme")
        field = jclass("android.widget.EditText")(context)
        field.setSingleLine(True)
        field.setHint(tr("Название папки"))
        field.setTextSize(2, 16.0)
        field.setTextColor(Theme.getColor(Theme.key_dialogTextBlack))
        field.setHintTextColor(Theme.getColor(Theme.key_dialogTextHint))
        frame = jclass("android.widget.FrameLayout")(context)
        place = jclass("android.widget.FrameLayout$LayoutParams")(-1, -2)
        place.setMargins(_dp(24), _dp(8), _dp(24), 0)
        frame.addView(field, place)

        def make():
            name = str(field.getText()).strip()
            if not name or name in (".", "..") or "/" in name:
                self.say(tr("Такое название папки не подходит."), "info")
                return
            path = os.path.join(self.path, name)
            try:
                os.makedirs(path, exist_ok=True)
            except OSError:
                self.say(tr("Не получилось создать папку здесь."), "info")
                return
            self.path = path
            self.show()

        builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")(context)
        builder.setTitle(tr("Новая папка"))
        builder.setView(frame)
        builder.setPositiveButton(tr("Создать"), ButtonClick(make))
        builder.setNegativeButton(tr("Отмена"), ButtonClick(None))
        builder.show()
