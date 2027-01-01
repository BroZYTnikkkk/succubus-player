"""The module's words in the player's language (Russian, Ukrainian, English). The Russian text in the code is the key,
as in the player (sculpt/i18n.py); the language is the one the player uses."""

import importlib

_player = {"i18n": None}


def bind(plugin):
    """Called by succubus.setup(): the running player knows the language."""
    try:
        root = type(plugin).__module__.rpartition(".")[0]
        _player["i18n"] = importlib.import_module(root + ".i18n")
    except Exception:
        _player["i18n"] = None


def language():
    i18n = _player["i18n"]
    return i18n.language() if i18n is not None else "ru"


def tr(text):
    code = language()
    return text if code == "ru" else (UK if code == "uk" else EN).get(text, text)


def decimal(text):
    """A number as the listener's language writes it."""
    return text.replace(".", ",") if language() in ("ru", "uk") else text


class Page:
    """The player's ModulePage with everything the settings say translated on the way. The rest is the page's own."""

    def __init__(self, ui):
        self._ui = ui

    def __getattr__(self, name):
        return getattr(self._ui, name)

    def section(self, title):
        self._ui.section(tr(title))

    def note(self, text):
        self._ui.note(tr(text))

    def toggle(self, title, hint, value, changed):
        self._ui.toggle(tr(title), tr(hint), value, changed)

    def choice(self, title, labels, index, changed):
        self._ui.choice(tr(title), [tr(label) for label in labels], index, changed)

    def action(self, title, hint, run):
        self._ui.action(tr(title), tr(hint), run)

    def ask_text(self, title, value, done, hint="", text=None, steps=None):
        if not self.can_ask_text():
            return
        kwargs = {"hint": tr(hint) if hint else ""}
        if text is not None:
            kwargs["text"] = tr(text)
        if steps is not None:
            kwargs["steps"] = steps
        self._ui.ask_text(tr(title), value, done, **kwargs)

    def can_ask_text(self):
        return hasattr(self._ui, "ask_text")

    def toast(self, text):
        self._ui.toast(tr(text))


# Russian: (Ukrainian, English)
WORDS = {
    # settings: effects
    "LyricFy: эффекты": ("LyricFy: ефекти", "LyricFy: effects"),
    "Эффекты LyricFy": ("Ефекти LyricFy", "LyricFy effects"),
    "Строки рисует LyricFy (на Java, каждый кадр); выключено — родной экран клиента и ни один эффект ниже.": (
        "Рядки малює LyricFy (на Java, кожен кадр); вимкнено — рідний екран клієнта й жоден ефект нижче.",
        "LyricFy draws the lines (in Java, every frame). Off: the client's own lyrics, without the effects below."),
    "LyricFy: сброс": ("LyricFy: скидання", "LyricFy: reset"),
    "Сбросить эффекты": ("Скинути ефекти", "Reset effects"),
    "Вернуть экран, голоса, жесты и фон как в LyricFy по умолчанию.": (
        "Повернути екран, голоси, жести й фон, як у LyricFy за замовчуванням.",
        "Brings back LyricFy's default look, voices, gestures and background."),
    "Анимация строки": ("Анімація рядка", "Line animation"),
    "Текущая строка загорается плавно или заливается по словам; выключено — сразу целиком.": (
        "Поточний рядок засвічується плавно або заливається за словами; вимкнено — одразу цілком.",
        "The current line lights up smoothly or fills word by word. Off: the whole line at once."),
    "Как загорается": ("Як засвічується", "How it lights up"),
    "Плавно": ("Плавно", "Smoothly"),
    "Заливка по словам (Sweep)": ("Заливка за словами (Sweep)", "Word by word (Sweep)"),
    "Кривая строки": ("Крива рядка", "Line curve"),
    "Линейная": ("Лінійна", "Linear"),
    "Синус": ("Синус", "Sine"),
    "Плавная": ("Плавна", "Smooth"),
    "Квадрат": ("Квадрат", "Quadratic"),
    "Куб": ("Куб", "Cubic"),
    "Четвёртая степень": ("Четвертий степінь", "Quartic"),
    "Круговая": ("Кругова", "Circular"),
    "Экспонента": ("Експонента", "Exponential"),
    "Окно строки": ("Вікно рядка", "Line window"),
    "Вокруг начала": ("Навколо початку", "Around the start"),
    "С начала": ("З початку", "From the start"),
    "Полная яркость, % строки": ("Повна яскравість, % рядка", "Full brightness, % of the line"),
    "Гаснет после слов, мс": ("Згасає після слів, мс", "Fades after the words, ms"),
    "Заливка гасит спетое после, % строки": ("Заливка гасить проспіване після, % рядка",
                                             "Sweep dims sung words after, % of the line"),
    "Кривая заливки": ("Крива заливки", "Sweep curve"),
    "Мягкие края заливки": ("М’які краї заливки", "Soft sweep edges"),
    "Слова по их таймингам": ("Слова за їхніми таймінгами", "Words by their timings"),
    "Каждое слово загорается в своё время, а не вся строка сразу.": (
        "Кожне слово засвічується у свій час, а не весь рядок одразу.",
        "Each word lights up at its own time, not the whole line at once."),
    "Слова по буквам": ("Слова за літерами", "Words letter by letter"),
    "Слово загорается буква за буквой.": ("Слово засвічується літера за літерою.", "A word lights up letter by letter."),
    "Свечение спетого": ("Світіння проспіваного", "Glow of sung words"),
    "Мягкий свет вокруг уже спетых слов.": ("М’яке світло навколо вже проспіваних слів.",
                                            "A soft light around the words already sung."),
    "Размытие дальних строк": ("Розмиття далеких рядків", "Blur of distant lines"),
    "Чем дальше строка от текущей, тем она размытее.": ("Що далі рядок від поточного, то він розмитіший.",
                                                        "The farther a line is from the current one, the blurrier."),
    "Анимация прокрутки": ("Анімація прокручування", "Scroll animation"),
    "Строки плавно едут к текущей; выключено — переходят сразу.": (
        "Рядки плавно їдуть до поточного; вимкнено — переходять одразу.",
        "The lines glide to the current one. Off: they jump."),
    "Как едут строки": ("Як їдуть рядки", "How the lines move"),
    "Кинетически": ("Кінетично", "Kinetic"),
    "Вместе со строкой": ("Разом із рядком", "With the line"),
    "Скорость прокрутки, мс": ("Швидкість прокручування, мс", "Scroll time, ms"),
    "Тень под текстом": ("Тінь під текстом", "Text shadow"),
    "Тень под строками, чтобы их было видно на светлой обложке.": (
        "Тінь під рядками, щоб їх було видно на світлій обкладинці.",
        "A shadow under the lines, so they can be read over a light cover."),
    "Сила тени": ("Сила тіні", "Shadow strength"),
    "Лёгкая": ("Легка", "Light"),
    "Обычная": ("Звичайна", "Normal"),
    "Заметная": ("Помітна", "Noticeable"),
    "Сильная": ("Сильна", "Strong"),
    # look
    "LyricFy: вид": ("LyricFy: вигляд", "LyricFy: look"),
    "Текст без таймингов": ("Текст без таймінгів", "Lyrics without timings"),
    "Мельница": ("Млин", "Mill"),
    "Барабан": ("Барабан", "Drum"),
    "Плоско": ("Пласко", "Flat"),
    "Размер текста": ("Розмір тексту", "Text size"),
    "Прозрачность остальных строк": ("Прозорість інших рядків", "Opacity of the other lines"),
    "Размер остальных строк": ("Розмір інших рядків", "Size of the other lines"),
    "Где текущая строка": ("Де поточний рядок", "Where the current line is"),
    "Выше": ("Вище", "Higher"),
    "Чуть выше центра": ("Трохи вище центру", "Just above the center"),
    "По центру": ("По центру", "In the center"),
    "Сдвиг анимаций, с": ("Зсув анімацій, с", "Animation shift, s"),
    # words and voices
    "LyricFy: слова и голоса": ("LyricFy: слова й голоси", "LyricFy: words and voices"),
    "Подсветка по слогам": ("Підсвічування за складами", "Highlight by syllables"),
    "Слоги вместо целых слов: и у угаданных, и у настоящих таймингов.": (
        "Склади замість цілих слів: і в угаданих, і в справжніх таймінгів.",
        "Syllables instead of whole words, for both guessed and real timings."),
    "Второй голос с другой стороны": ("Другий голос з іншого боку", "Second voice on the other side"),
    "Дуэт: второй голос у другого края, третий и хор — по центру.": (
        "Дует: другий голос біля іншого краю, третій і хор — по центру.",
        "Duet: second voice on the other edge, third voice and chorus centered."),
    "Яркость бэк-вокала": ("Яскравість бек-вокалу", "Backing vocals brightness"),
    "Размер бэк-вокала": ("Розмір бек-вокалу", "Backing vocals size"),
    # gestures
    "LyricFy: жесты": ("LyricFy: жести", "LyricFy: gestures"),
    "Двойное касание текущей строки — пауза": ("Подвійний дотик до поточного рядка — пауза",
                                              "Double tap on the current line pauses"),
    "Двойное касание другой строки — переход и play; мимо строк — play/пауза.": (
        "Подвійний дотик до іншого рядка — перехід і play; повз рядки — play/пауза.",
        "A double tap on another line goes there and plays; beside the lines: play/pause."),
    "К строке только двойным касанием": ("До рядка лише подвійним дотиком", "Go to a line only by a double tap"),
    "Одиночное касание больше не перематывает.": ("Одиночний дотик більше не перемотує.",
                                                  "A single tap no longer seeks."),
    "Касание между строками": ("Дотик між рядками", "Tap between lines"),
    "Берёт ближайшую строку, если она не дальше 48 dp.": ("Бере найближчий рядок, якщо він не далі 48 dp.",
                                                         "Takes the nearest line if it is within 48 dp."),
    "Свайпы": ("Свайпи", "Swipes"),
    "Влево — следующая песня; вправо — с начала, а в первые 3 секунды — предыдущая.": (
        "Ліворуч — наступна пісня; праворуч — з початку, а в перші 3 секунди — попередня.",
        "Left: the next song. Right: from the start, or the previous song in the first 3 seconds."),
    "Перемотка удержанием": ("Перемотування утриманням", "Hold to seek"),
    "Удержи текущую строку и веди палец вверх или вниз: строки идут по одной, чем дальше палец — тем быстрее.": (
        "Утримай поточний рядок і веди палець угору чи вниз: рядки йдуть по одному, що далі палець — то швидше.",
        "Hold the current line and move your finger up or down: the lines go one by one, faster the farther you move."),
    "Отдача вибрацией": ("Віддача вібрацією", "Vibration"),
    "Все строки в полный размер": ("Усі рядки на повний розмір", "All lines at full size"),
    "Пока идёт перемотка.": ("Поки триває перемотування.", "While seeking."),
    "Плашка контуром": ("Плашка контуром", "Outlined plate"),
    "Вместо заливки.": ("Замість заливки.", "Instead of a filled one."),
    "Задержка удержания, мс": ("Затримка утримання, мс", "Hold delay, ms"),
    "Скорость перемотки": ("Швидкість перемотування", "Seek speed"),
    "Заливка плашки": ("Заливка плашки", "Plate fill"),
    # the viewer
    "LyricFy: свой экран": ("LyricFy: свій екран", "LyricFy: full screen"),
    "Экран LyricFy на весь экран (кнопка в углу текста): обложка под строками и эффекты поверх неё.": (
        "LyricFy на весь екран (кнопка в куті тексту): обкладинка під рядками й ефекти поверх неї.",
        "LyricFy in full screen (the button in the corner of the lyrics): the cover under the lines, effects over it."),
    "Затемнение обложки": ("Затемнення обкладинки", "Cover dimming"),
    "Обложка под строками темнее.": ("Обкладинка під рядками темніша.", "The cover under the lines is darker."),
    "Сила затемнения": ("Сила затемнення", "Dimming strength"),
    "Виньетка": ("Віньєтка", "Vignette"),
    "Края экрана темнее середины.": ("Краї екрана темніші за середину.",
                                     "The edges of the screen are darker than the middle."),
    "Сила виньетки": ("Сила віньєтки", "Vignette strength"),
    "Слабая": ("Слабка", "Weak"),
    "Максимум": ("Максимум", "Maximum"),
    "Зерно": ("Зерно", "Grain"),
    "Плёночный шум поверх обложки.": ("Плівковий шум поверх обкладинки.", "Film noise over the cover."),
    "Сила зерна": ("Сила зерна", "Grain strength"),
    "Слабое": ("Слабке", "Weak"),
    "Обычное": ("Звичайне", "Normal"),
    "Сильное": ("Сильне", "Strong"),
    # search
    "LyricFy: поиск": ("LyricFy: пошук", "LyricFy: search"),
    "Порядок сервисов: нажатие поднимает сервис на одну строку (первый уходит в конец). "
    "Сверху — те, чей ответ лучше.": (
        "Порядок сервісів: натискання піднімає сервіс на один рядок (перший іде в кінець). "
        "Зверху — ті, чия відповідь краща.",
        "Order of the services: a tap moves a service one row up (the first one goes to the end). "
        "Put those with better answers on top."),
    "Сервер LyricFy": ("Сервер LyricFy", "LyricFy server"),
    "KuGou (по словам)": ("KuGou (за словами)", "KuGou (by words)"),
    "lrc.red (по словам)": ("lrc.red (за словами)", "lrc.red (by words)"),
    "Unison (по словам)": ("Unison (за словами)", "Unison (by words)"),
    "LRCLIB (по словам и строкам)": ("LRCLIB (за словами й рядками)", "LRCLIB (by words and lines)"),
    "Текст из Unison": ("Текст з Unison", "Lyrics from Unison"),
    "Источник текста: %s": ("Джерело тексту: %s", "Lyrics source: %s"),
    "файл песни": ("файл пісні", "the song's file"),
    "прислано: %s": ("надіслано: %s", "submitted by %s"),
    "Genius (только текст)": ("Genius (лише текст)", "Genius (text only)"),
    "Свой сервер автора LyricFy: тексты по словам там, где их нет у других.": (
        "Власний сервер автора LyricFy: тексти за словами там, де їх немає в інших.",
        "The LyricFy author's own server: lyrics by words where the others have none."),
    "Тексты из «Избранного»": ("Тексти зі «Збереженого»", "Lyrics from Saved Messages"),
    ".lrc, .ttml, .krc и другие файлы в Избранном, по имени файла («Исполнитель Название» или «Название»).": (
        ".lrc, .ttml, .krc та інші файли у Збереженому, за назвою файлу («Виконавець Назва» або «Назва»).",
        ".lrc, .ttml, .krc and other files in Saved Messages, by file name (“Artist Title” or “Title”)."),
    "Файл .lrc рядом с песней": ("Файл .lrc поруч із піснею", "A .lrc file beside the song"),
    "«Песня.lrc» в одной папке с «Песня.mp3»: этот текст идёт первым, раньше поиска. Две строки с одним временем — "
    "строка и её перевод.": (
        "«Пісня.lrc» в одній теці з «Пісня.mp3»: цей текст іде першим, раніше за пошук. Два рядки з одним часом — "
        "рядок і його переклад.",
        "“Song.lrc” in the same folder as “Song.mp3”: this text goes first, before the search. Two lines with the same "
        "time are a line and its translation."),
    "Повторять поиск в фоне": ("Повторювати пошук у фоні", "Retry in the background"),
    "Если текста нет нигде: ещё 6 попыток за 6 минут, с другими формами названия.": (
        "Якщо тексту немає ніде: ще 6 спроб за 6 хвилин, з іншими формами назви.",
        "When no lyrics were found: 6 more tries in 6 minutes, with other forms of the title."),
    "Копия в Загрузки": ("Копія в Завантаження", "A copy in Downloads"),
    "Каждый найденный текст ещё и в Download/LyricFy как .ttml.": (
        "Кожен знайдений текст ще й у Download/LyricFy як .ttml.",
        "Every text found is also kept in Download/LyricFy as .ttml."),
    "Удалено текстов из кэша: %d": ("Видалено текстів із кешу: %d", "Lyrics removed from the cache: %d"),
    "Очистить кэш": ("Очистити кеш", "Clear the cache"),
    "%d текстов, %.1f МБ. Хранятся 15 дней.": ("Текстів: %d, %.1f МБ. Зберігаються 15 днів.",
                                              "Lyrics: %d, %.1f MB. Kept for 15 days."),
    # developer
    "LyricFy: для разработчика": ("LyricFy: для розробника", "LyricFy: for developers"),
    "Ждать сервис выше, с": ("Чекати на вищий сервіс, с", "Wait for a higher service, s"),
    "Адрес сервера LyricFy": ("Адреса сервера LyricFy", "LyricFy server address"),
    " (по умолчанию)": (" (за замовчуванням)", " (default)"),
    "http://адрес:порт": ("http://адреса:порт", "http://address:port"),
    "LyricFy: угадывать слова": ("LyricFy: вгадувати слова", "LyricFy: guess the words"),
    "У текста только по строкам LyricFy сам раскладывает слоги по ритму строки (как LFy Predict). "
    "Повторы строк поются одинаково.": (
        "У тексті лише за рядками LyricFy сам розкладає склади за ритмом рядка (як LFy Predict). "
        "Повтори рядків співаються однаково.",
        "For lyrics timed only by lines, LyricFy spreads the syllables over the line itself (like LFy Predict). "
        "Repeated lines are sung the same way."),
    "LyricFy: текст без таймингов — по длине песни": ("LyricFy: текст без таймінгів — за довжиною пісні",
                                                     "LyricFy: untimed lyrics spread over the song"),
    "Строки идут по песне, каждая по доле своих букв (как LFy AutoSync). Грубо: начало и паузы не угадываются.": (
        "Рядки йдуть по пісні, кожен за часткою своїх літер (як LFy AutoSync). Грубо: початок і паузи не вгадуються.",
        "The lines follow the song, each by its share of the letters (like LFy AutoSync). Rough: the intro and the "
        "pauses are not guessed."),
    # text
    "LyricFy: текст": ("LyricFy: текст", "LyricFy: text"),
    "Скобки — в бэк-вокал": ("Дужки — у бек-вокал", "Brackets become backing vocals"),
    "«(yeah, yeah)» и «[oh]» внутри строки уходят под неё отдельной строкой бэк-вокала, со своими таймингами.": (
        "«(yeah, yeah)» і «[oh]» усередині рядка йдуть під нього окремим рядком бек-вокалу, зі своїми таймінгами.",
        "“(yeah, yeah)” and “[oh]” inside a line go under it as backing vocals, with their own timings."),
    "Строки с одним временем — бэк-вокал": ("Рядки з одним часом — бек-вокал", "Lines with the same time are backing"),
    "Строка, что начинается вместе с предыдущей, становится её бэк-вокалом.": (
        "Рядок, що починається разом із попереднім, стає його бек-вокалом.",
        "A line that starts together with the one before it becomes its backing vocals."),
    "Нужно число секунд, например -0,4 или 1,25": ("Потрібне число секунд, наприклад -0,4 або 1,25",
                                                   "Type a number of seconds, for example -0.4 or 1.25"),
    "Сдвиг всех текстов": ("Зсув усіх текстів", "Shift of all lyrics"),
    "Сдвиг всех текстов, секунды": ("Зсув усіх текстів, секунди", "Shift of all lyrics, seconds"),
    "например -0,4 или 1,25": ("наприклад -0,4 або 1,25", "for example -0.4 or 1.25"),
    "Секунды: плюс — строки позже, минус — раньше. Кнопки двигают на шаг, своё число — в поле.": (
        "Секунди: плюс — рядки пізніше, мінус — раніше. Кнопки рухають на крок, своє число — у полі.",
        "Seconds: plus makes the lines later, minus earlier. The buttons move by a step, or type your own number."),
    "Плюс — строки позже, минус — раньше. Для одной песни — кнопка с часами под текстом; оба сдвига складываются.": (
        "Плюс — рядки пізніше, мінус — раніше. Для однієї пісні — кнопка з годинником під текстом; обидва зсуви "
        "додаються.",
        "Plus makes the lines later, minus earlier. For one song, use the clock button under the lyrics; both shifts "
        "add up."),
    "Без сдвига": ("Без зсуву", "No shift"),
    " с": (" с", " s"),
    # under the lyrics
    "Файл .lrc": ("Файл .lrc", ".lrc file"),
    "Избранное": ("Збережене", "Saved Messages"),
    "Инструментал": ("Інструментал", "Instrumental"),
    "Нечего сохранять: этот текст нашёл не LyricFy": ("Нема чого зберігати: цей текст знайшов не LyricFy",
                                                     "Nothing to keep: LyricFy did not find this text"),
    "Текст закреплён: он будет показываться для этой песни": ("Текст закріплено: він показуватиметься для цієї пісні",
                                                             "Lyrics pinned: they will be shown for this song"),
    "Текст больше не закреплён": ("Текст більше не закріплено", "Lyrics are no longer pinned"),
    "Другого текста не нашлось, этот убран": ("Іншого тексту не знайшлося, цей прибрано",
                                             "No other lyrics found, this text is removed"),
    "Другого текста не нашлось, остаётся этот": ("Іншого тексту не знайшлося, лишається цей",
                                                 "No other lyrics found, these stay"),
    "Другого текста не нашлось": ("Іншого тексту не знайшлося", "No other lyrics found"),
    "Все тексты были запрещены, показываю снова. ": ("Усі тексти були заборонені, показую знову. ",
                                                    "All lyrics were turned down, showing them again. "),
    "Снова закреплённый текст: %s": ("Знову закріплений текст: %s", "The pinned lyrics again: %s"),
    "Текст: %s. Закреплённый вернётся, когда закроешь текст": (
        "Текст: %s. Закріплений повернеться, коли закриєш текст",
        "Lyrics: %s. The pinned ones come back when you close the lyrics"),
    "Текст: %s": ("Текст: %s", "Lyrics: %s"),
    "Сохранить этот текст в песню": ("Зберегти цей текст у пісню", "Save these lyrics into the song"),
    "Другой текст": ("Інший текст", "Other lyrics"),
    "Закрепить текст": ("Закріпити текст", "Pin the lyrics"),
    "Текст закреплён": ("Текст закріплено", "Lyrics pinned"),
    "Не тот текст": ("Не той текст", "Wrong lyrics"),
    "Сдвиг текста": ("Зсув тексту", "Lyrics shift"),
    "Нажми ⊖ ещё раз: этот текст больше не будет показываться для песни": (
        "Натисни ⊖ ще раз: цей текст більше не показуватиметься для пісні",
        "Tap ⊖ again: this text will no longer be shown for the song"),
    "Уже ищу другой текст…": ("Уже шукаю інший текст…", "Already looking for other lyrics…"),
    "Ищу другой текст…": ("Шукаю інший текст…", "Looking for other lyrics…"),
    "Не вышло: %s": ("Не вийшло: %s", "It did not work: %s"),
    "Секунды, только для этой песни: плюс — строки позже, минус — раньше. Кнопки двигают на шаг, своё число — в поле. "
    "0 — без сдвига. Сдвиг для всех песен — в настройках LyricFy": (
        "Секунди, лише для цієї пісні: плюс — рядки пізніше, мінус — раніше. Кнопки рухають на крок, своє число — у "
        "полі. 0 — без зсуву. Зсув для всіх пісень — у налаштуваннях LyricFy",
        "Seconds, for this song only: plus makes the lines later, minus earlier. The buttons move by a step, or type "
        "your own number. 0 is no shift. The shift for all songs is in LyricFy's settings"),
    " (сейчас %s).": (" (зараз %s).", " (now %s)."),
    "Сдвиг текста: %s": ("Зсув тексту: %s", "Lyrics shift: %s"),
    "Готово": ("Готово", "Done"),
    "Закрыть": ("Закрити", "Close"),
    # phase 2: scroll timings, case, auto-pauses, cache upgrade, advanced fx
    "Возврат после прокрутки, с": ("Повернення після прокручування, с", "Return after manual scroll, s"),
    "Сразу": ("Одразу", "Immediately"),
    "Опережение прокрутки, с": ("Випередження прокручування, с", "Scroll lead offset, s"),
    "Паузы при проигрыше": ("Паузи на програші", "Instrumental pause dots"),
    "Показывать три точки в паузах дольше 5 секунд.": (
        "Показувати три крапки в паузах довших за 5 секунд.",
        "Show three dots during music breaks longer than 5 seconds."),
    "Заглавная в начале строки": ("Велика літера на початку рядка", "Capitalize first letter"),
    "Первая буква каждой строки становится заглавной.": (
        "Перша літера кожного рядка стає великою.",
        "Capitalize the first letter of every lyric line."),
    "Все буквы заглавные": ("Усі літери великі", "All caps"),
    "Отображать строки текста прописными буквами.": (
        "Відображати рядки тексту великими літерами.",
        "Render lyric lines in uppercase."),
    "Кроме бэк-вокала": ("Крім бек-вокалу", "Exclude backing vocals"),
    "Оставлять бэк-вокал в обычном регистре.": (
        "Залишати бек-вокал у звичайному регістрі.",
        "Keep backing vocals in their original letter case."),
    "Улучшать тексты в кэше": ("Покращувати тексти в кеші", "Upgrade cached lyrics"),
    "Раз в сутки проверять в фоне, появился ли текст по словам вместо построчного или обычного.": (
        "Раз на добу перевіряти у фоні, чи з’явився текст за словами замість порядкового або звичайного.",
        "Check in the background once a day for word-synced lyrics to replace line-synced or plain cached ones."),
    "LyricFy: тонкая настройка": ("LyricFy: тонке налаштування", "LyricFy: fine tuning"),
    "Тонкая настройка эффектов": ("Тонке налаштування ефектів", "Fine-tune effects"),
    "Дополнительные параметры заливки, размытия, отступов, пауз и плашки.": (
        "Додаткові параметри заливки, розмиття, відступів, пауз і плашки.",
        "Extra tuning for sweep, blur, line spacing, pause dots, and scrub plate."),
    "Дополнительные параметры заливки, размытия, колеса, пауз и плашки.": (
        "Додаткові параметри заливки, розмиття, колеса, пауз і плашки.",
        "Extra tuning for sweep, blur, untimed wheel, pause dots, and scrub plate."),
    "Кривая пословной заливки": ("Крива заливки за словами", "Word sweep curve"),
    "Вокальная": ("Вокальна", "Vocal"),
    "Сглаженная": ("Згладжена", "Smoothed"),
    "Разгон": ("Розгін", "Ease-in"),
    "Затухание": ("Згасання", "Ease-out"),
    "По кривой заливки": ("За кривою заливки", "Match sweep curve"),
    "Запас края заливки, %": ("Запас краю заливки, %", "Sweep edge lead, %"),
    "Обратная заливка по словам": ("Зворотна заливка за словами", "Reverse sweep by words"),
    "Гасить спетые слова по их таймингам, а не равномерно.": (
        "Гасити проспівані слова за їхніми таймінгами, а не рівномірно.",
        "Dim sung words following their own timings instead of uniformly."),
    "Ширина мягкого края, dp": ("Ширина м’якого краю, dp", "Soft edge width, dp"),
    "Проявление буквы, % слова": ("Проявлення літери, % слова", "Letter fade window, % of word"),
    "Яркость неспетых слов": ("Яскравість непроспіваних слів", "Unsung words brightness"),
    "Резкость замедления прокрутки": ("Різкість сповільнення прокручування", "Scroll deceleration factor"),
    "Сила размытия, dp": ("Сила розмиття, dp", "Blur strength, dp"),
    "Отступ между строками, dp": ("Відступ між рядками, dp", "Line spacing, dp"),
    "Радиус мельницы, %": ("Радіус млина, %", "Mill wheel radius, %"),
    "Дрейф колеса на строке, %": ("Дрейф колеса на рядку, %", "Wheel drift per line, %"),
    "Загорание паузы, мс": ("Засвічування паузи, мс", "Pause dots fade-in, ms"),
    "Угасание паузы, мс": ("Згасання паузи, мс", "Pause dots fade-out, ms"),
    "Авто": ("Авто", "Auto"),
    "Кривая загорания паузы": ("Крива засвічування паузи", "Pause fade-in curve"),
    "Кривая угасания паузы": ("Крива згасання паузи", "Pause fade-out curve"),
    "Отступ плашки, dp": ("Відступ плашки, dp", "Scrub plate padding, dp"),
    "Скругление плашки": ("Заокруглення плашки", "Scrub plate corner radius"),
    # stage 2: parallel search, remote tokenizer, debug log
    "Параллельный поиск": ("Паралельний пошук", "Parallel search"),
    "Опрашивать все сервисы одновременно; выключено — по очереди, по порядку выше (экономит трафик и батарею).": (
        "Опитувати всі сервіси одночасно; вимкнено — по черзі, за порядком вище (заощаджує трафік і батарею).",
        "Query all services at once; off queries sequentially in priority order to save bandwidth and battery."),
    "Токенизация с сервера": ("Токенізація з сервера", "Server tokenization"),
    "Запрашивать разбиение на слоги с сервера LyricFy (/tokenize); при ошибке используется локальный разбор.": (
        "Запитувати розбиття на склади з сервера LyricFy (/tokenize); у разі помилки використовується локальний розбір.",
        "Request syllable spans from the LyricFy server (/tokenize); falls back to local tokenization on error."),
    "Скопировать debug-лог": ("Скопіювати debug-лог", "Copy debug log"),
    "Журнал событий в памяти и состояние панели (Pane.describe).": (
        "Журнал подій у пам’яті та стан панелі (Pane.describe).",
        "In-memory event ring buffer and pane status (Pane.describe)."),
    "Debug-лог скопирован в буфер обмена": (
        "Debug-лог скопійовано до буфера обміну",
        "Debug log copied to clipboard"),
    # fonts
    "Файл .ttf / .otf для текста песни: из файла, папки или по ссылке.": ("Файл .ttf / .otf для тексту пісні: з файлу, папки або за посиланням.", "A .ttf / .otf file for lyrics: from a file, folder, or link."),
    "Загрузить из ссылки": ("Завантажити за посиланням", "Download from link"),
    "Удалить выбранные файлы шрифтов и вернуться к системным.": ("Видалити вибрані файли шрифтів і повернутися до системних.", "Remove selected fonts and return to system fonts."),
    "LyricFy: шрифты": ("LyricFy: шрифти", "LyricFy: fonts"),
    "Свой шрифт": ("Свій шрифт", "Custom font"),
    "Свой файл .ttf / .otf для текста песни: из файла, папки или по ссылке.": (
        "Свій файл .ttf / .otf для тексту пісні: з файлу, папки або за посиланням.",
        "Use your own .ttf / .otf file for lyrics: from a file, folder, or link."),
    "Несколько шрифтов по языкам": ("Кілька шрифтів за мовами", "Different fonts by script"),
    "Отдельный шрифт для кириллицы, латиницы, цифр и символов, иероглифов и арабской.": (
        "Окремий шрифт для кирилиці, латиниці, цифр і символів, ієрогліфів та арабської.",
        "Separate fonts for Cyrillic, Latin, digits and symbols, CJK, and Arabic."),
    "Источник шрифта": ("Джерело шрифту", "Font source"),
    "Выбрать файл (.ttf / .otf)": ("Вибрати файл (.ttf / .otf)", "Choose file (.ttf / .otf)"),
    "Из папки Download/LyricFyFonts": ("З папки Download/LyricFyFonts", "From Download/LyricFyFonts folder"),
    "Загрузить по ссылке": ("Завантажити за посиланням", "Download from link"),
    "Сбросить": ("Скинути", "Reset"),
    "Положите .ttf/.otf в Download/LyricFyFonts": (
        "Покладіть .ttf/.otf у Download/LyricFyFonts",
        "Put .ttf/.otf files in Download/LyricFyFonts"),
    "Выберите шрифт": ("Виберіть шрифт", "Choose a font"),
    "В этой версии нельзя вставить ссылку здесь": (
        "У цій версії тут не можна вставити посилання",
        "This version cannot paste a link here"),
    "Загружаю шрифт...": ("Завантажую шрифт...", "Downloading font..."),
    "Ссылка на шрифт": ("Посилання на шрифт", "Font link"),
    "Вставьте прямую ссылку на .ttf или .otf файл.": (
        "Вставте пряме посилання на .ttf або .otf файл.",
        "Paste a direct link to a .ttf or .otf file."),
    "Шрифт применён: %s": ("Шрифт застосовано: %s", "Font applied: %s"),
    "Не удалось загрузить шрифт: %s": ("Не вдалося завантажити шрифт: %s", "Could not load font: %s"),
    "Шрифт сброшен": ("Шрифт скинуто", "Font reset"),
    "Сбросить все шрифты": ("Скинути всі шрифти", "Reset all fonts"),
    "Удалить выбранные файлы шрифтов и вернуться к системному.": (
        "Видалити вибрані файли шрифтів і повернутися до системного.",
        "Remove selected font files and go back to system font."),
    "Все шрифты сброшены": ("Усі шрифти скинуто", "All fonts reset"),
    "Отмена": ("Скасувати", "Cancel"),
    "Основной шрифт": ("Основний шрифт", "Main font"),
    "Латиница": ("Латиниця", "Latin"),
    "Кириллица": ("Кирилиця", "Cyrillic"),
    "Цифры и символы": ("Цифри та символи", "Digits and symbols"),
    "Иероглифы (CJK)": ("Ієрогліфи (CJK)", "CJK characters"),
    "Арабский (RTL)": ("Арабська (RTL)", "Arabic (RTL)"),
    "Резервный шрифт": ("Резервний шрифт", "Fallback font"),
    "Системный": ("Системний", "System"),

    # font weight / vector morph
    "Мин. толщина текста": ("Мін. товщина тексту", "Min text weight"),
    "Макс. толщина текста": ("Макс. товщина тексту", "Max text weight"),
    "Фон-текст: мин. толщина": ("Фон-текст: мін. товщина", "Background text: min weight"),
    "Фон-текст: макс. толщина": ("Фон-текст: макс. товщина", "Background text: max weight"),
    "По умолчанию": ("За замовчуванням", "Default"),
    "Тонкий (200)": ("Тонкий (200)", "Thin (200)"),
    "Лёгкий (300)": ("Легкий (300)", "Light (300)"),
    "Обычный (400)": ("Звичайний (400)", "Regular (400)"),
    "Средний (500)": ("Середній (500)", "Medium (500)"),
    "Полужирный (600)": ("Напівжирний (600)", "Semi-bold (600)"),
    "Жирный (700)": ("Жирний (700)", "Bold (700)"),
    "Очень жирный (800)": ("Дуже жирний (800)", "Extra bold (800)"),
    "Чёрный (900)": ("Чорний (900)", "Black (900)"),
    "Толщина применяется к системным шрифтам на Android 9+ и к вариативным (Variable) шрифтам.": (
        "Товщина застосовується до системних шрифтів на Android 9+ і до варіативних (Variable) шрифтів.",
        "Weight applies to system fonts on Android 9+ and to variable fonts."),
    "Системный шрифт на Android ниже 9 не поддерживает настраиваемую толщину.": (
        "Системний шрифт на Android нижче 9 не підтримує настроювану товщину.",
        "System font on Android below 9 does not support adjustable weight."),
    "Выбранный шрифт статический и не поддерживает изменение толщины (нужен системный или Variable-шрифт).": (
        "Вибраний шрифт статичний і не підтримує зміну товщини (потрібен системний або Variable-шрифт).",
        "The selected font is static and does not support weight changes (use a system or Variable font)."),
    "Часть выбранных шрифтов статична - толщина применится только к вариативным и системным.": (
        "Частина вибраних шрифтів статична - товщина застосується лише до варіативних і системних.",
        "Some selected fonts are static - weight will apply only to variable and system fonts."),
    "Векторный морфинг шрифта": ("Векторний морфінг шрифту", "Vector font morphing"),
    "Плавная геометрическая морфинг-форма из неактивного шрифта в активный по клику (экспериментально).": (
        "Плавна геометрична морфінг-форма з неактивного шрифту в активний по кліку (експериментально).",
        "Smooth geometric morph from the inactive font to the active one on tap (experimental)."),
    "Шрифт неактивной фазы": ("Шрифт неактивної фази", "Inactive phase font"),
    "Неактивный шрифт (морф)": ("Неактивний шрифт (морф)", "Inactive font (morph)"),
    "Неактивный: Латиница": ("Неактивний: Латиниця", "Inactive: Latin"),
    "Неактивный: Кириллица": ("Неактивний: Кирилиця", "Inactive: Cyrillic"),
    "Неактивный: Цифры и символы": ("Неактивний: Цифри та символи", "Inactive: Digits and symbols"),
    "Неактивный: Иероглифы (CJK)": ("Неактивний: Ієрогліфи (CJK)", "Inactive: CJK characters"),
    "Неактивный: Арабский (RTL)": ("Неактивний: Арабська (RTL)", "Inactive: Arabic (RTL)"),
    "Как активный": ("Як активний", "Same as active"),
}
UK = {key: pair[0] for key, pair in WORDS.items()}
EN = {key: pair[1] for key, pair in WORDS.items()}
