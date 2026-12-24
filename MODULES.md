# Модули Суккуб плеера

Модуль — часть плеера, которая ставится, обновляется и удаляется отдельно от него. Базовый набор лежит в этом
репозитории (`modules/`), плеер берёт его отсюда; любой может собрать свой модуль и прислать его файлом `.sbm` в чат.

## Откуда плеер их берёт

- **Каталог**: `modules/index.json` в ветке `main` этого репозитория, по адресу
  `https://raw.githubusercontent.com/BroZYTnikkkk/succubus-player/main/modules/index.json`. Каждый файл модуля
  скачивается отдельно и сверяется с `sha256` из каталога. **Репозиторий должен быть публичным**, иначе телефоны
  получат 404.
- **Файл из чата**: `.sbm` (zip той же папки). В меню сообщения с файлом — «Установить модуль плеера», плеер
  спрашивает подтверждение.
- Установленное лежит в `filesDir/sculpt_data/modules/<id>/` на телефоне. Вкл/выкл — настройка `modules_enabled`.
- Экран: Настройки плеера → «Модули» (установленные, переключатели, обновление, удаление, каталог).

## Как устроен модуль

Папка `modules/<id>/` с файлом `module.json`:

```json
{
  "id": "my_module",                 // a-z, 0-9, _ ; совпадает с именем папки
  "name": "Мой модуль",
  "version": "1.0.0",
  "description": "Что делает",
  "authors": ["@me"],
  "translations": {                  // необязательно, с 0.93.0: имя и описание на языке плеера
    "uk": {"name": "Мій модуль", "description": "Що робить"},
    "en": {"name": "My module", "description": "What it does"}
  },
  "min_player": "0.58.0",            // необязательно
  "plugins": ["main.plugin"],        // необязательно: обычные плагины exteraGram, по порядку
  "entry": "succubus.py"             // необязательно: setup(api) / teardown()
}
```

Нужно хотя бы одно из `plugins` или `entry`.

### plugins: обычный .plugin внутри модуля

Файл плагина exteraGram (класс-наследник `BasePlugin`) запускается как есть: `sculpt/modules/compat.py` подсовывает
ему свой `base_plugin.BasePlugin`. Работают `get_setting`/`set_setting` (под `__id__` плагина — настройки отдельно
установленного плагина переходят сами), `log`, `hook_method`/`hook_all_methods`/`hook_all_constructors`, частичные
хуки, `add_menu_item`/`remove_menu_item`. При выключении модуля все хуки и пункты меню снимаются, вызывается
`on_plugin_unload`. **Не работают** хуки запросов и сообщений (`add_hook`, `add_on_send_message_hook` и т. п.) — им
нужен отдельный плагин в приложении. Экран настроек плагина (`create_settings`) плеер пока не показывает.

### entry: модуль для плеера

```python
def setup(api):
    api.log("hello")
    api.provide("lyrics_viewer", open_my_lyrics)   # то, что плеер умеет брать у модулей
    value = api.get("key", 0); api.set("key", 1)   # настройки модуля
    api.hook_method(method, MyHook())              # снимается при выключении
    player = api.player()                          # открытый плеер или None
    api.settings(build_page)                       # свои настройки модуля (с 0.63)

def teardown():
    pass
```

Что плеер берёт у модулей (`api.provide`):

| Имя | Что это | Где используется |
|---|---|---|
| `lyrics_viewer` | функция без аргументов, открывает экран текста | кнопка текста в плеере при «Экран текста: LyricFy» |
| `experimental:<id>` | `(title, hint, get, set)`: `get()` → bool, `set(on)` (с 0.74.5) | переключатель в «Экспериментальных функциях» экрана разработчика |
| `lyrics_better` | функция `(title, artist, duration, tier)`: есть ли у модуля текст лучше сохранённого в тегах (tier: 2 — по словам, 1 — по строкам, 0 — без времени) | текст в тегах, взятый с сервиса и никем не правленный; свой или изменённый плеер не заменяет |
| `lyrics_controls` | функция без аргументов, отдаёт список своих кнопок над текстом (видов) (с 0.74.3) | плеер гасит их вместе со своими, когда текст читают (Настройки → Текст → «Прятать кнопки над текстом») |
| `settings:<id>` | `build(page)`, то же, что `api.settings(build)` | экран модуля: Настройки → Модули → модуль |
| `tab_menu:<id>` | `build(page)`, тот же `page`, что у настроек (с 0.74.0) | меню модуля во вкладке «Модули» плеера; без него там строка к экрану модуля |

### Окна модуля

Вопросы, ввод текста и выбор — листами плеера, не `AlertDialog`: `part("sheets").confirm(context, title, text,
button, action, owner=screen.owner, icons=("msg_delete",), danger=True)`, `ask_text(...)`, `pick(...)` (с 0.70.0,
поставить `min_player` не ниже). С `owner` лист берёт цвета обложки, без него — тему Telegram.

### Экран модуля и его настройки

У каждого модуля есть свой экран: нажатие на модуль в «Модулях». Там переключатель «Модуль включён», описание и
авторы из `module.json`, настройки модуля, обновление из каталога, текст ошибки и «Удалить». Свои настройки модуль
отдаёт через `api.settings(build)`. Плеер вызывает `build(page)` каждый раз, когда строит экран; у `page` есть
`section(title)`, `note(text)`, `toggle(title, hint, value, changed)`, `choice(title, labels, index, changed)`,
`action(title, hint, run, icons=None)` (иконки — с 0.74.0), `toast(text)` и `refresh()` (построить экран заново); с 0.74.5 — `ask_text(title, value, done, hint="")` (строка ввода на карточке) и `dev` (включён ли режим разработчика: настройки для опытных показывать только тогда; на старых плеерах — `getattr(page, "dev", False)`). Модулю для плееров старше 0.63
вместо `api.settings` годится `api.provide("settings:" + api.id, build)`: старый плеер его просто не спросит.

## Выпуск

```
python modules/build_index.py   # пересчитывает modules/index.json и собирает dist/<id>.sbm
```

Закоммитить `modules/` (вместе с `index.json`) и запушить в `main` — телефоны увидят новую версию в «Модулях».
**Подпись (с 0.92.1).** Плеер ставит из каталога только то, что подписано ключом автора: `build_index.py` подписывает
изменённые модули сам, если на компьютере есть ключ (`~/.succubus/signing_key.pem`). Без ключа он пишет `NOT SIGNED`:
такую версию телефоны не увидят, пока тот, у кого ключ есть, не запустит скрипт и не запушит `index.json`. Кто чем
подписан: `python sign.py check`. Свой ключ новому автору: `python sign.py new-key ИМЯ`, напечатанную строку — в `KEYS`
(`sculpt/trust.py`), с перечнем его модулей; ключ работает в плеерах, выпущенных после этого. Файл ключа никому не
отдавать и в репозиторий не класть.

`dist/` в git не идёт: `.sbm` оттуда отправляют в чат. Файлы модулей хранятся байт в байт (`.gitattributes`:
`modules/** -text`), иначе `sha256` не сойдутся.

## Базовый набор

- **LyricFy** (`modules/lyricfy`) — Project 20s: @mrtwentis, @Beefba, @whyfantiq. LyricFy 0.27 и его аддоны
  (Lyric Search, Importer, Predict, MoreVoices, Anim Features, Visual Features, OnlySweep, Gestures, AutoSync),
  переписанные заново одним модулем: см. docs/LYRICFY_MODULE.md. Аддоны — разделы его экрана настроек, каждый эффект
  включается и выключается отдельно. Отдельно установленные плагины LyricFy надо выключить.
- **Mornye Link** (`modules/mornye_link`) — связь с Mornye на компьютере (Mornye by zarzet, LGPL-3.0): библиотека
  компьютера в плеере, песни телефона на компьютере, пульт. До 0.68.0 был частью плеера; кто им пользовался, получает
  модуль сам при первом запуске 0.68 (`SPLIT_MODULES` в `sculpt/plugin.py`).
- **Mornye: поиск и загрузки** (`modules/mornye_search`) — расширения Mornye (Mornye by zarzet, LGPL-3.0): поиск
  в сервисах, скачивание, вкладка «Загрузки», каталог расширений, тексты и теги из расширений. До 0.69.0 был частью
  плеера; у кого есть расширения, получает модуль сам при первом запуске 0.69 (`SPLIT_MODULES`: проверка
  `plugin.has_mornye_extensions`). Даёт плееру `plugin.extensions` и экраны (`search_screen`, `downloads_root`,
  `download_settings`, `remote`, `download_sheet` и др., см. его `succubus.py`). Без него вкладка «Поиск» ищет по
  медиатеке, а «Загрузок» нет в панели (`common.tab_available`).
