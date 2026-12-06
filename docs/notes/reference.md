# Справка и архив идей

Вынесено из прежнего ROADMAP.md 2026-12-06. Список дел — в [ROADMAP.md](../../ROADMAP.md); здесь только справка по Mornye, Mornye Link и cactus и старые идеи, на которые ссылаются строки «Идеи».

## Архив идей (из прежнего плана)

### Функции Musicolet (по скриншотам 6.14.1)

- **Медиатека шире:**
  - «Не играли»;
  - «Популярные» за неделю, месяц и всё время, со счётчиком прослушиваний;
  - периоды у «Недавно сыгранных» (1, 3, 7, 15, 30, 60 дней);
  - авторы альбома и композиторы;
  - фильтр по автору внутри жанра;
  - папки для сканирования и исключения, скрытие коротких файлов, статистика скана.
- **Воспроизведение:**
  - плавное нарастание при старте и затухание при паузе;
  - без пауз между песнями;
  - запоминание позиции в каждой песне;
  - поведение кнопки «назад»;
  - пауза при отключении наушников, правила продолжения;
  - действия на кнопку гарнитуры (двойное и тройное нажатие).
- **Эквалайзер и эффекты:**
  - свой 10-полосный эквалайзер с пресетами;
  - бас, объём, усилитель (−9 дБ / 0 / +9 дБ бас), стерео и моно, баланс каналов;
  - реверберация (8 параметров);
  - отдельные настройки для динамика и наушников.
- **Интерфейс и очереди:**
  - порядок и видимость вкладок;
  - выбор пунктов в меню;
  - имя файла вместо названия;
  - режимы перемешивания;
  - правило для очереди с тем же именем.

Плагину внутри Telegram недоступно и в план не входит: виджеты рабочего стола, свой экран блокировки, свой декодер.

### Пути в Mornye 5.3.1 (образцы для функций из списка дел)

Все под `lib/`: `services/replaygain_service.dart`, `widgets/player_lyrics_word_sweep.dart`, `providers/lyrics_translation_provider.dart`, `screens/lyrics_share_screen.dart`, `services/autoplay_taste.dart`, `services/library_mixes.dart`, `screens/listening_rewind_screen.dart`, `widgets/duplicate_review_sheet.dart`, `widgets/hires_check_card.dart`, `widgets/audio_analysis_spectrogram.dart`, `screens/track_metadata_edit_sheet.dart`.

### Приложение-компаньон

Пока не делаем: сборку очереди оно не ускорит, потому что Telegram играет только `MessageObject` из своего процесса, а скан MediaStore и так быстрый. Нужно для того, что должно работать при закрытом Telegram:

- сервер для ПК;
- фоновые загрузки;
- бэкапы по расписанию;
- постоянное соединение Link.

Готовый образец установки компаньона из плагина — cactus (раздел ниже).

## Справка для работы

### Mornye Link (Mornye 5.3.1)

- **Сервер.** Его поднимает Mornye Desktop, crate на Rust: `rust_backend/crates/link`. Протокол: HTTPS с самоподписанным сертификатом ECDSA P-256, клиент закрепляет его отпечаток.
- **Поиск ПК.** mDNS `_mornye._tcp`, TXT: `v`, `id`, `fp`. Порты 47710–47729. Есть ручной ввод `host:port`.
- **Сопряжение.** На ПК показывается 6-значный PIN, окно сопряжения живёт 5 минут.
  1. `GET /mornye/v1/info`.
  2. `POST /mornye/v1/pair` с proof = HMAC-SHA256(ключ = PIN, `mornye-link-pair-v1:<fp в нижнем регистре>:<deviceId>`) (`lib/services/link/link_protocol.dart:467`).
- **Дальше:** `Authorization: Bearer <ключ устройства>`.
- **Маршруты:**
  - `/rest/*` — OpenSubsonic: stream с Range, download, getCoverArt, getLyricsBySongId;
  - `GET /mornye/v1/ws` — WebSocket;
  - `PUT /mornye/v1/files/<name>` — загрузка с телефона на ПК, до 2 ГиБ;
  - остальное уходит в приложение (`rust_backend/crates/link/src/api.rs:34`).
- **Сообщения WebSocket:** `player.state`, `command`, `open`, `downloads.*`, `collections.changed`, `catalog.changed`, `files.request` / `files.lyrics` / `files.delete`, `transfers.offer` / `status` / `cancel` (`link_protocol.dart:132-180`).

### Метаданные и тексты (Mornye 5.3.1)

- **Поиск песни:** MusicBrainz (поиск записи, ISRC с url-rels), Deezer (`api.deezer.com`: ISRC `search/track?q=isrc:`, текстовый `search/track`, `track/<id>`). Сначала ISRC.
- **Сопоставление:** название, автор, длительность с допуском 10 секунд (`rust_backend/crates/core/src/lyrics/matching.rs:124-146`).
- **Тексты:** LRCLIB, LyricsPlus, прокси Musixmatch, Genius, QQ Music, Apple.
- **Размытие текста:** 0 у текущей строки, 2.4 на соседней, дальше сильнее (`lib/widgets/player_lyrics.dart:1179-1196`); фон — размытая обложка (`lib/widgets/material_player_backdrop.dart`).
- **Пилл качества:** `lib/controllers/player_metadata_controller.dart:399-419`; подсветка при 24 бит или больше 900 кбит/с (`lib/utils/audio_quality_badge_policy.dart`).

### Авторы Mornye (для раздела «О Mornye»)

- **Автор:** zarzet (© 2026 Zarz Eleutherius).
- **Участники:** Amonoman, Ruubiiiii, binimum, sachinsenal0x64, Pedro Marcondes, Serhii Ilchenko.
- **GitHub:** github.com/mornyeapp/Mornye, github.com/mornyeapp/Mornye-Desktop.
- **Telegram:** t.me/mornyeupdates, t.me/mornyecommunity.
- **Поддержать:** ko-fi.com/zarzet, github.com/sponsors/zarzet.
- **Лицензия:** GNU LGPL v3.0 (LGPL-3.0-only). Код, взятый из Mornye, сохраняет эту лицензию и отметку об авторстве, как уже сделано в Mornye Player.

### Music Player Actions (cactus), разбор 1.3.0

- **Состав.** Логика во встроенном DEX (`org.pixwet.music.actions.Main`), компаньон `com.exteragram.messenger.mediabridge`. Компаньон читает чужие медиасессии через доступ к уведомлениям и передаёт в Telegram только ключи сессий (Messenger, проверка подписи).
- **Как показывает трек.** В Telegram он строит трек из метаданных сессии и показывает его в родном `MusicPlayerSheet` через рефлексию. `MediaController` этот трек не играет.
- **Свои треки** помечает id ≤ −2 100 000 000; наши id выше этой границы, поэтому конфликта нет. Сессию самого Telegram пропускает по имени пакета.
- **Аудиоданных для визуализатора нет.** Тексты не ищет, подключает только родной вид текста.
- **Вероятные причины багов с аватарками:**
  - поздняя обложка записывается в старый трек без проверки, что он ещё текущий;
  - ключ кэша — название и автор без альбома.
- **Установка компаньона:** через `PackageInstaller` с подтверждением пользователя.
