# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Settings -> About the player: the player's icon, name and version, what it is, who made it (cards with their
Telegram avatars), the modules installed, thanks, and the links: source, what is new, all versions."""

from android_utils import run_on_ui_thread
from java import jclass, jlong

from .common import VERSION, _dp, _log
from .ext_ui import ExtScreen
from .i18n import tr
from .sheets import glowing, player_icon

REPO_URL = "https://github.com/BroZYTnikkkk/succubus-player"

# (name, Telegram username, GitHub name, what they do); the avatar and the tap come from the Telegram one
AUTHORS = (("BroNik", "BroZYTnikkkk", "BroZYTnikkkk", tr("Автор плеера")),
           ("Project 20s", "mrtwentis", "Twentis", tr("Соавтор, автор LyricFy")))

_users = {}  # username -> TLRPC.User, once resolved: a screen opened again does not ask Telegram again


def describe():
    return tr("Плеер для exteraGram и AyuGram. Не новый плеер с нуля, а родной плеер клиента, переделанный "
              "хуками: обложка и визуализатор в её цветах, тексты песен, медиатека с телефона, очередь, плейлисты "
              "и модули — поиск и загрузки Mornye, Mornye Link, LyricFy.")


def load_avatar(image, username, name):
    """A letter avatar at once, the real one when Telegram answers (contacts.resolveUsername)."""
    AvatarDrawable = jclass("org.telegram.ui.Components.AvatarDrawable")
    placeholder = AvatarDrawable()
    placeholder.setInfo(jlong(abs(hash(username)) % 1000000), name, "")
    image.setImageDrawable(placeholder)

    def show(user):
        try:
            image.setForUserOrChat(user, AvatarDrawable(user))
        except Exception as e:
            _log("about avatar: %s" % e)

    user = _users.get(username)
    if user is not None:
        show(user)
        return
    try:
        from client_utils import send_request
        TLRPC = jclass("org.telegram.tgnet.TLRPC")
        account = jclass("org.telegram.messenger.UserConfig").selectedAccount
        controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
        request = TLRPC.TL_contacts_resolveUsername()
        request.username = username

        def answered(response, error):
            try:
                users = getattr(response, "users", None) if error is None and response is not None else None
                if users is None or users.size() == 0:
                    return
                found = users.get(0)
                controller.putUser(found, False)
                _users[username] = found
                run_on_ui_thread(lambda: show(found))
            except Exception as e:
                _log("about avatar answer: %s" % e)

        send_request(request, answered)
    except Exception as e:
        _log("about avatar request: %s" % e)


def authors_view(context, colors, open_url):
    """The authors side by side: avatar, name, @username, what they do; a tap opens their Telegram. colors: a
    sheets.Palette (the player's colors in the player, Telegram's on the client's settings page). Returns the row
    and the cards, whose listeners the caller lets go."""
    from android_utils import OnClickListener
    from .sheets import pressable, with_alpha
    LinearLayout = jclass("android.widget.LinearLayout")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    row = LinearLayout(context)
    row.setOrientation(0)
    row.setPadding(_dp(16), _dp(6), _dp(16), _dp(6))
    cards = []
    for index, (name, username, github, role) in enumerate(AUTHORS):
        card = LinearLayout(context)
        card.setOrientation(1)
        card.setGravity(1)
        card.setPadding(_dp(10), _dp(16), _dp(10), _dp(14))
        pressable(card, colors.plate, _dp(24 if getattr(colors, "m3e", False) else 20), with_alpha(colors.text, 40))
        avatar = jclass("org.telegram.ui.Components.BackupImageView")(context)
        avatar.setRoundRadius(_dp(32))
        load_avatar(avatar, username, name)
        card.addView(avatar, Params(_dp(64), _dp(64)))
        for text, size, color, bold, top in ((name, 16, colors.text, True, 10), ("@" + username, 13, colors.accent, False, 0),
                                             (role, 13, colors.gray, False, 6),
                                             ("GitHub · " + github, 12, colors.gray, False, 4)):
            label = jclass("android.widget.TextView")(context)
            label.setText(text)
            label.setTextSize(2, float(size))
            label.setTextColor(color)
            label.setGravity(17)
            if bold:
                label.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
            at = Params(-1, -2)
            at.topMargin = _dp(top)
            card.addView(label, at)
        card.setContentDescription("%s, @%s. %s. GitHub %s" % (name, username, role, github))
        card.setOnClickListener(OnClickListener(lambda _, u=username: open_url("https://t.me/" + u)))
        cards.append(card)
        at = Params(0, -2, 1.0)
        if index:
            at.setMarginStart(_dp(10))
        row.addView(card, at)
    return row, cards


class AboutScreen(ExtScreen):
    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("О плеере"))
        self.plugin = owner.plugin
        self.page()
        self.hero()
        self.section(self.content, tr("Разработчики"))
        self.authors()
        self.modules()
        self.section(self.content, tr("Спасибо"))
        self.item_row(self.content, "Mornye", tr("zarzet и участники: расширения, поиск, загрузки и Mornye Link"),
                      action=lambda *_: self.guarded(owner.open_about), icons=("msg_info",))
        self.item_row(self.content, "exteraGram", tr("Родной плеер клиента, на котором построен Суккуб плеер"),
                      icons=("msg_media", "msg_music"))
        self.section(self.content, tr("Ссылки"))
        self.item_row(self.content, tr("Исходный код"), REPO_URL.replace("https://", ""),
                      action=lambda *_: self.guarded(owner.open_url, REPO_URL), icons=("msg_link",))
        self.item_row(self.content, tr("Что нового в %s") % VERSION, tr("Описание этой версии с GitHub"),
                      action=lambda *_: self.guarded(self.show_notes), icons=("msg_info", "msg_help"))
        self.item_row(self.content, tr("Все версии"), tr("Архив выпусков и откат на прошлую версию"),
                      action=lambda *_: self.guarded(owner.open_versions), icons=("msg_download",))
        self.m3e_segment_body()

    # -- the head: icon, name, version, what it is

    def hero(self):
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        column = LinearLayout(self.owner.context)
        column.setOrientation(1)
        column.setGravity(1)
        column.setPadding(_dp(20), 0, _dp(20), _dp(4))
        from .sheets import Palette
        column.addView(glowing(self.owner.context, player_icon(self.owner.context, 96), 96, 156,
                               Palette(self.owner).accent), Params(_dp(156), _dp(156)))
        name = self.label(24, "text", True)
        name.setText(tr("Суккуб плеер"))
        name.setGravity(17)
        at = Params(-1, -2)
        at.topMargin = -_dp(16)
        column.addView(name, at)
        from . import updater
        line = self.label(14, "accent", True)
        line.setText(tr("Версия %s · %s") % (VERSION, updater.CHANNELS[updater.channel(self.plugin)]))
        line.setGravity(17)
        at = Params(-1, -2)
        at.topMargin = _dp(4)
        column.addView(line, at)
        text = self.label(15, "textSecondary")
        text.setSingleLine(False)
        text.setGravity(17)
        text.setLineSpacing(float(_dp(2)), 1.0)
        text.setText(describe())
        at = Params(-1, -2)
        at.topMargin = _dp(12)
        column.addView(text, at)
        column.setTag("m3e_keep")
        self.content.addView(column, Params(-1, -2))

    # -- who made it

    def authors(self):
        from .sheets import Palette
        view, self.author_cards = authors_view(self.owner.context, Palette(self.owner),
                                               lambda url: self.guarded(self.owner.open_url, url))
        view.setTag("m3e_keep")
        self.content.addView(view, jclass("android.widget.LinearLayout$LayoutParams")(-1, -2))

    def retint(self):
        ExtScreen.retint(self)
        if getattr(self.look, "key", None) == "m3e" and getattr(self, "author_cards", None):
            from .sheets import Palette, pressable, with_alpha
            pal = Palette(self.owner)
            for card in self.author_cards:
                pressable(card, pal.plate, _dp(24), with_alpha(pal.text, 40))

    def dispose(self):
        for card in getattr(self, "author_cards", ()):
            card.setOnClickListener(None)
        self.author_cards = []
        ExtScreen.dispose(self)

    # -- modules

    def modules(self):
        host = getattr(self.plugin, "modules", None)
        installed = host.installed() if host is not None else []
        if not installed:
            return
        self.section(self.content, tr("Модули"))
        for manifest in installed:
            on = host.enabled(manifest["id"])
            subtitle = tr("Версия %s") % manifest.get("version", "?")
            if not on:
                subtitle += " · " + tr("выключен")
            self.item_row(self.content, manifest.get("name") or manifest["id"], subtitle,
                          action=lambda *_: self.guarded(self.owner.open_modules), icons=("msg_plugins", "msg_bots"))

    # -- what is new in this version

    def show_notes(self):
        from . import updater
        self.say(tr("Загружаю описание с GitHub…"))

        def found(versions):
            for item in versions or ():
                if item["version"] == VERSION:
                    from .update_sheet import UpdateSheet
                    UpdateSheet(self.owner.context, VERSION, item["notes"], plugin=self.plugin).show()
                    return
            self.say(tr("На GitHub нет описания версии %s.") % VERSION)

        self.run(lambda _: updater.fetch_all(self.plugin), found,
                 lambda text: self.say(tr("Не удалось загрузить описание: %s") % text))


def client_header(context):
    """The head of the player's page in the client's plugin settings: icon, name, version, what it is. In Telegram's
    theme: that page is the client's, not the player's."""
    from .sheets import Palette
    colors = Palette()
    LinearLayout = jclass("android.widget.LinearLayout")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    column = LinearLayout(context)
    column.setOrientation(1)
    column.setGravity(1)
    column.setPadding(_dp(24), _dp(4), _dp(24), _dp(18))
    column.addView(glowing(context, player_icon(context, 88), 88, 144, colors.accent), Params(_dp(144), _dp(144)))
    bold = jclass("org.telegram.messenger.AndroidUtilities").bold()
    for text, size, color, is_bold, top in ((tr("Суккуб плеер"), 22, colors.text, True, -14),
                                            (tr("Версия %s") % VERSION, 14, colors.accent, True, 2),
                                            (describe(), 14, colors.gray, False, 10)):
        label = jclass("android.widget.TextView")(context)
        label.setText(text)
        label.setTextSize(2, float(size))
        label.setTextColor(color)
        label.setGravity(17)
        label.setLineSpacing(float(_dp(2)), 1.0)
        if is_bold:
            label.setTypeface(bold)
        at = Params(-1, -2)
        at.topMargin = _dp(top)
        column.addView(label, at)
    return column


def client_palette():
    from .sheets import Palette
    return Palette()
