# Суккуб плеер (Succubus Player)

Плагин-плеер для exteraGram 13.x (бывший Sculpt Player): перекраивает родной M3E-плеер, добавляет медиатеку с
песнями телефона, очередь, плейлисты, поиск и скачивание через расширения Mornye, статистику, дизайны плеера и стекло.

Авторы: BroNik ([@BroZYTnikkkk](https://github.com/BroZYTnikkkk)), Project 20s ([@Twentis](https://github.com/Twentis)).

## Сборка

Нужны Python 3.11, JDK 21 и Android SDK (platform 35, build-tools 35.0.0); пути — в `build_dex.py`
(переменные `SCULPT_JDK`, `SCULPT_ANDROID_SDK`).

```
python build_dex.py   # только если менялся java/src: собирает assets/sculpt.dex
python build.py       # упаковывает всё в succubus_player.elyx
```

Сборки в git не хранятся (`*.elyx` в `.gitignore`).

## Установка

Первый раз — отправить `succubus_player.elyx` себе в «Избранное» и установить из сообщения. Дальше обновлять
можно через dev-сервер приложения (Plugins → Developer Mode). При первом запуске плагин забирает настройки
старого `sculpt_player`; данные (`filesDir/sculpt_data`) общие. Старый Sculpt Player нужно выключить или удалить.

## Устройство

- `main.py` → `sculpt/plugin.py` (класс плагина, хуки в `sculpt/hooks.py`).
- `sculpt/player.py`, `styles.py`, `looks.py` — раскладка и дизайны плеера; `backdrop.py` — фоны.
- `java/src/sculpt/*.java` — свой DEX (визуализатор, стекло, Canvas, очередь); Python вызывает только статические
  методы (`sculpt_method("sculpt.X", "name")`), объекты этих классов в Python не держать.
- Тексты: русская строка в коде через `tr("…")`, переводы в `sculpt/texts.py` (`UK`, `EN`).
- Модули (LyricFy и другие, ставятся отдельно): `sculpt/modules/`, папка `modules/`, описание — `MODULES.md`.
- Заметки: `REDESIGN.md` (дизайны, стекло, Canvas), `NIGHT.md` (журнал), `ROADMAP.md` (задачи: баги, планы, идеи), `docs/todo-archive.md` (сделанное), `docs/notes/reference.md` (справка).

## Ловушки Chaquopy

- Python `int` выбирает перегрузку с `long`; в `param.args` и `Method.invoke` — только `JInteger`/`JFloat`/`JBoolean`.
- Классы приложения из своего потока — через загрузчик приложения (`_java_class` в `common.py`).
- Прокси (`dynamic_proxy`) — только для интерфейсов.
