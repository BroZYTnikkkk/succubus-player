# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Playback speed and independent tone (pitch) for the player, globally and per song.

MediaController rounds music speed to 0.1 and VideoPlayer only accepts locked pitch or 1.0/0.98. SpeedController
writes exact PlaybackParameters(speed, pitch) directly to ExoPlayer (0.01 steps: speed 0.25..3.00, pitch 0.50..2.00),
keeps MediaController's in-memory music speed in sync without overwriting the client's global musicPlaybackSpeed with
a per-song value, and stores per-song entries in filesDir/sculpt_data/song_speeds.json.
"""

import math
import re
import threading
import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jclass, jint
from java.lang import Boolean as JBoolean, Float as JFloat

from .common import CONFIG, MEDIA_CONTROLLER, SLIDER_HELPERS, _dp, _log, first_class, run_on_work, sculpt_method
from .i18n import tr
from .music import local_path

PRESETS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
MIN_SPEED = 0.25
MAX_SPEED = 3.00
MIN_PITCH = 0.50
MAX_PITCH = 2.00
STEP = 0.01
EPS = 0.005
TOGGLE_DOT_DP = 15.0  # MusicPlayerSheet.TOGGLE_DOT_DP
MENU_SWAP_MS = 180
FILE_NAME = "song_speeds.json"

SETTING_GENERAL = "speed_general"
SETTING_PITCH_LINK = "speed_pitch_link"
SETTING_PITCH = "speed_pitch"
SETTING_CUSTOM = "speed_custom"
LEGACY_CUSTOM = "custom_playback_speed"

_NUMBER = re.compile(r"^(?:\d+(?:\.\d+)?|\.\d+)$")
_SUFFIX = re.compile(r"\s*[xX\u0445\u0425\u00d7]+$")
_slider_proxies = {}


def round_speed(value):
    return max(MIN_SPEED, min(MAX_SPEED, round(float(value), 2)))


def round_pitch(value):
    return max(MIN_PITCH, min(MAX_PITCH, round(float(value), 2)))


def format_speed(value):
    """Number trimmed of trailing zeros: 1.00 -> '1', 0.75 -> '0.75', 1.50 -> '1.5'."""
    return ("%.2f" % round_speed(value)).rstrip("0").rstrip(".")


def speed_label(value):
    return format_speed(value) + "x"


def semitone_label(pitch):
    """Semitone equivalent of a pitch factor (1.00 -> '0 пт', 1.07 -> '+1.2 пт')."""
    semi = 12.0 * math.log2(max(MIN_PITCH, float(pitch)))
    if abs(semi) < 0.05:
        return tr("%s пт") % "0"
    sign = "+" if semi > 0 else "\u2212"
    val = abs(semi)
    num = "%d" % round(val) if abs(val - round(val)) < 0.05 else "%.1f" % val
    return tr("%s пт") % (sign + num)


def effective_pitch(speed, pitch_link, pitch):
    """Record mode on: pitch follows speed; off: independent pitch factor."""
    return round_speed(speed) if pitch_link else round_pitch(pitch)


def _parse_factor(text, low, high, empty_msg, range_msg):
    raw = str(text or "").strip()
    if not raw:
        return None, empty_msg
    cleaned = _SUFFIX.sub("", raw).strip().replace(",", ".")
    if not _NUMBER.match(cleaned):
        return None, empty_msg
    try:
        value = float(cleaned)
    except ValueError:
        return None, empty_msg
    if not math.isfinite(value):
        return None, empty_msg
    if value < low - 1e-6 or value > high + 1e-6:
        return None, range_msg
    return max(low, min(high, round(value, 2))), None


def parse_speed(text):
    """(speed, None) for a number in 0.25..3.00 (dot or comma), else (None, error message)."""
    return _parse_factor(
        text, MIN_SPEED, MAX_SPEED,
        tr("Введи число от 0,25 до 3,00, например 1,35."),
        tr("Скорость должна быть от 0,25 до 3,00."),
    )


def parse_pitch(text):
    """(pitch, None) for a number in 0.50..2.00 (dot or comma), else (None, error message)."""
    return _parse_factor(
        text, MIN_PITCH, MAX_PITCH,
        tr("Введи число от 0,50 до 2,00, например 1,07."),
        tr("Тон должен быть от 0,50 до 2,00."),
    )


def preset_index(speed):
    for index, value in enumerate(PRESETS):
        if abs(speed - value) < EPS:
            return index
    return -1


def is_music(message):
    if message is None:
        return False
    try:
        return bool(message.isMusic())
    except Exception:
        return False


def song_key(message):
    """Stable song key matching stats.py: local file path, or 'tg:<dialog>:<id>' for chat audio."""
    if message is None:
        return None
    path = local_path(message)
    if path is not None:
        return path
    try:
        return "tg:%d:%d" % (int(message.getDialogId()), int(message.getId()))
    except Exception:
        return None


def song_meta(plugin, message):
    if message is None:
        return "", ""
    path = local_path(message)
    music = getattr(plugin, "music", None)
    if path is not None and music is not None:
        track = music.by_path.get(path) or {}
        title = track.get("title") or ""
        artist = track.get("artist") or ""
    else:
        title = artist = ""
    if not title:
        try:
            title = str(message.getMusicTitle() or "")
        except Exception:
            title = ""
    if not artist:
        try:
            artist = str(message.getMusicAuthor() or "")
        except Exception:
            artist = ""
    return title, artist


def _declared_field(obj, name):
    cls = obj.getClass()
    while cls is not None:
        try:
            field = cls.getDeclaredField(name)
            field.setAccessible(True)
            return field
        except Exception:
            cls = cls.getSuperclass()
    raise LookupError(name)


class SpeedController:
    def __init__(self, plugin):
        self.plugin = plugin
        self.lock = threading.Lock()
        self.songs = {}
        self.dirty = False
        self.buttons_hooked = False
        self.active_per_song = False  # cached for applySpeedColors animation frames
        self._updating = False
        self._live_general = None
        self._last_applied = None
        self._player_fields = {}
        self._exo_methods = {}
        self._text_drawable_field = None
        self._dot_ok = True
        self._load()

    def _load(self):
        music = getattr(self.plugin, "music", None)
        if music is None:
            return
        raw = music._load(FILE_NAME, {})
        entries = raw.get("songs") if isinstance(raw, dict) else None
        if not isinstance(entries, dict):
            return
        loaded = {}
        for key, item in entries.items():
            if not isinstance(key, str) or not key or not isinstance(item, dict):
                continue
            try:
                spd = round_speed(item.get("speed", 1.0))
            except (TypeError, ValueError):
                spd = 1.0
            link = bool(item.get("pitch_link", False))
            try:
                if "pitch" in item:
                    ptc = round_pitch(item.get("pitch", 1.0))
                elif "semitones" in item:
                    ptc = round_pitch(2.0 ** (float(item.get("semitones", 0)) / 12.0))
                else:
                    ptc = 1.0
            except (TypeError, ValueError):
                ptc = 1.0
            loaded[key] = {
                "speed": spd,
                "pitch_link": link,
                "pitch": ptc,
                "title": str(item.get("title") or ""),
                "artist": str(item.get("artist") or ""),
                "updated": int(item.get("updated") or 0),
            }
        with self.lock:
            self.songs = loaded

    def _snapshot(self):
        with self.lock:
            return {"version": 1, "songs": {k: dict(v) for k, v in self.songs.items()}}

    def save(self):
        music = getattr(self.plugin, "music", None)
        if music is None or not self.dirty:
            return
        self.dirty = False
        payload = self._snapshot()
        run_on_work(lambda: music._save(FILE_NAME, payload))

    def save_now(self):
        music = getattr(self.plugin, "music", None)
        if music is None or not self.dirty:
            return
        self.dirty = False
        music._save(FILE_NAME, self._snapshot())

    def saved_custom(self):
        for key in (SETTING_CUSTOM, LEGACY_CUSTOM):
            raw = self.plugin.get_setting(key, None)
            if raw is None or raw == "":
                continue
            try:
                val = float(raw)
                if math.isfinite(val) and MIN_SPEED <= val <= MAX_SPEED:
                    return round_speed(val)
            except (TypeError, ValueError):
                continue
        return None

    def save_custom(self, value):
        self.plugin.set_setting(SETTING_CUSTOM, round_speed(value))

    def general(self):
        if self._live_general is not None:
            return self._live_general
        raw_speed = self.plugin.get_setting(SETTING_GENERAL, None)
        if raw_speed is None:
            try:
                adopted = float(jclass(MEDIA_CONTROLLER).getInstance().getPlaybackSpeed(True))
                speed = round_speed(adopted) if math.isfinite(adopted) else 1.0
            except Exception:
                speed = 1.0
            self.plugin.set_setting(SETTING_GENERAL, speed)
        else:
            try:
                speed = round_speed(raw_speed)
            except (TypeError, ValueError):
                speed = 1.0

        raw_link = self.plugin.get_setting(SETTING_PITCH_LINK, None)
        if raw_link is None:
            try:
                link = bool(jclass(CONFIG).getPlayerSpeedPitch())
            except Exception:
                link = False
            self.plugin.set_setting(SETTING_PITCH_LINK, link)
        else:
            link = bool(raw_link)

        raw_pitch = self.plugin.get_setting(SETTING_PITCH, None)
        if raw_pitch is None:
            pitch = 1.0
        else:
            try:
                pitch = round_pitch(raw_pitch)
            except (TypeError, ValueError):
                pitch = 1.0
        return speed, link, pitch

    def for_song(self, key):
        if not key:
            return None
        with self.lock:
            entry = self.songs.get(key)
            if entry is None:
                return None
            return entry["speed"], entry["pitch_link"], entry["pitch"]

    def effective(self, message):
        if is_music(message):
            own = self.for_song(song_key(message))
            if own is not None:
                return own[0], own[1], own[2], True
        speed, link, pitch = self.general()
        return speed, link, pitch, False

    def _exo_access(self, exo):
        cls = exo.getClass()
        name = str(cls.getName())
        cached = self._exo_methods.get(name)
        if cached is not None:
            return cached
        get_params = cls.getMethod("getPlaybackParameters")
        params = get_params.invoke(exo)
        params_cls = params.getClass()
        ctor = params_cls.getConstructor(JFloat.TYPE, JFloat.TYPE)
        speed_f = params_cls.getField("speed")
        pitch_f = params_cls.getField("pitch")
        set_params = None
        for method in cls.getMethods():
            if str(method.getName()) == "setPlaybackParameters" and len(method.getParameterTypes()) == 1:
                set_params = method
                break
        if set_params is None:
            raise LookupError("setPlaybackParameters")
        cached = (get_params, set_params, ctor, speed_f, pitch_f)
        self._exo_methods[name] = cached
        return cached

    def _update_crossfade(self, speed, pitch):
        try:
            running = sculpt_method("sculpt.Crossfade", "running")
            if running is not None and int(running.invoke(None)) > 0:
                update = sculpt_method("sculpt.Crossfade", "updateSpeed")
                if update is not None:
                    update.invoke(None, JFloat(float(speed)), JFloat(float(pitch)))
                    return True
        except Exception as e:
            _log("speed crossfade: %s" % e)
        return False

    def apply_to_audio(self, controller, speed, pitch, force=True):
        """Sets exact PlaybackParameters(speed, pitch) on ExoPlayer and updates active AutoMix recovery if running."""
        applied = False
        try:
            audio_player = self.plugin.media_fields.get(controller, "audioPlayer")
            if audio_player is not None:
                vp_cls = audio_player.getClass()
                vp_name = str(vp_cls.getName())
                p_field = self._player_fields.get(vp_name)
                if p_field is None:
                    p_field = _declared_field(audio_player, "player")
                    self._player_fields[vp_name] = p_field
                exo = p_field.get(audio_player)
                if exo is not None:
                    get_params, set_params, ctor, speed_f, pitch_f = self._exo_access(exo)
                    if not force:
                        cur = get_params.invoke(exo)
                        if cur is not None:
                            if abs(float(speed_f.getFloat(cur)) - speed) < 1e-4 and abs(float(pitch_f.getFloat(cur)) - pitch) < 1e-4:
                                self._update_crossfade(speed, pitch)
                                return True
                    next_params = ctor.newInstance(JFloat(float(speed)), JFloat(float(pitch)))
                    set_params.invoke(exo, next_params)
                    applied = True
        except Exception as e:
            self.plugin.report("speed_audio", e)
        self._update_crossfade(speed, pitch)
        return applied

    def _write_global_speed(self, controller, speed):
        """Writes ONLY the general speed (never a per-song speed) to Telegram's GlobalMainSettings."""
        try:
            editor = jclass("org.telegram.messenger.MessagesController").getGlobalMainSettings().edit()
            editor.putFloat("musicPlaybackSpeed", float(speed))
            if abs(speed - 1.0) > EPS:
                try:
                    self.plugin.media_fields.set_float(controller, "fastMusicPlaybackSpeed", float(speed))
                except Exception:
                    pass
                editor.putFloat("fastMusicPlaybackSpeed", float(speed))
            editor.apply()
        except Exception as e:
            _log("speed global settings: %s" % e)

    def _notify_speed_changed(self, animated=True):
        notified = False
        try:
            nc = jclass("org.telegram.messenger.NotificationCenter")
            nc.getGlobalInstance().postNotificationName(int(nc.messagePlayingSpeedChanged))
            notified = True
        except Exception as e:
            _log("speed notify: %s" % e)
        player = self.plugin.player
        if player is not None and player.sheet is not None:
            if not notified:
                self.refresh_open_sheet(animated)
            elif not self.buttons_hooked:
                self.update_button(player.sheet, animated)

    def refresh_open_sheet(self, animated=True):
        player = self.plugin.player
        if player is None or player.sheet is None:
            return
        try:
            self.plugin.sheet_method("updateSpeedButtons", JBoolean.TYPE).invoke(player.sheet, JBoolean(bool(animated)))
            if not self.buttons_hooked:
                self.update_button(player.sheet, animated)
        except Exception:
            self.update_button(player.sheet, animated)

    def sync_client(self, controller, speed, write_global=False, notify=True, animated=True):
        self._updating = True
        try:
            try:
                self.plugin.media_fields.set_float(controller, "currentMusicPlaybackSpeed", float(speed))
            except Exception as e:
                _log("speed field: %s" % e)
            if write_global:
                self._write_global_speed(controller, speed)
            if notify:
                self._notify_speed_changed(animated=animated)
        finally:
            self._updating = False

    def set_current(self, speed, pitch_link, pitch, per_song, message=None, save=True):
        speed = round_speed(speed)
        pitch_link = bool(pitch_link)
        pitch = round_pitch(pitch)
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        target = message if is_music(message) else (playing if is_music(playing) else None)
        key = song_key(target) if target is not None else None

        if per_song and key:
            self._live_general = None
            title, artist = song_meta(self.plugin, target)
            with self.lock:
                old = self.songs.get(key) or {}
                self.songs[key] = {
                    "speed": speed,
                    "pitch_link": pitch_link,
                    "pitch": pitch,
                    "title": title or old.get("title") or "",
                    "artist": artist or old.get("artist") or "",
                    "updated": int(time.time()),
                }
                self.dirty = True
            if save:
                self.save()
            write_global = False
        else:
            if key:
                removed = False
                with self.lock:
                    if key in self.songs:
                        del self.songs[key]
                        self.dirty = True
                        removed = True
                if removed and save:
                    self.save()
            if save:
                self._live_general = None
                self.plugin.set_setting(SETTING_GENERAL, speed)
                self.plugin.set_setting(SETTING_PITCH_LINK, pitch_link)
                self.plugin.set_setting(SETTING_PITCH, pitch)
            else:
                self._live_general = (speed, pitch_link, pitch)
            write_global = bool(save)

        if is_music(playing) and (target is None or song_key(playing) == key):
            self.active_per_song = bool(per_song and key)
            self.frame_dot()
            epitch = effective_pitch(speed, pitch_link, pitch)
            self.apply_to_audio(controller, speed, epitch, force=True)
            self._last_applied = (speed, epitch, self.active_per_song)
            self.sync_client(controller, speed, write_global=write_global, notify=bool(save))
        elif write_global:
            self.sync_client(controller, speed, write_global=True, notify=True)

    def reset_current(self, message=None):
        """Resets to 1x, normal tone (1.00), record mode off, and removes any per-song entry for this song."""
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        target = message if is_music(message) else (playing if is_music(playing) else None)
        key = song_key(target) if target is not None else None
        if key:
            removed = False
            with self.lock:
                if key in self.songs:
                    del self.songs[key]
                    self.dirty = True
                    removed = True
            if removed:
                self.save()
        self._live_general = None
        self.plugin.set_setting(SETTING_GENERAL, 1.0)
        self.plugin.set_setting(SETTING_PITCH_LINK, False)
        self.plugin.set_setting(SETTING_PITCH, 1.0)
        self.active_per_song = False
        self.frame_dot()
        if is_music(playing):
            self.apply_to_audio(controller, 1.0, 1.0, force=True)
            self._last_applied = (1.0, 1.0, False)
        self.sync_client(controller, 1.0, write_global=True, notify=True)
        return 1.0, False, 1.0, False

    def frame_dot(self):
        """The dot under the speed button is drawn by sculpt.Frame (applySpeedColors): it learns at once."""
        link = getattr(self.plugin, "frame", None)
        if link is not None:
            link.push(main=False)

    def on_song_started(self):
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        if not is_music(playing):
            self.active_per_song = False
            return
        speed, pitch_link, pitch, is_per_song = self.effective(playing)
        epitch = effective_pitch(speed, pitch_link, pitch)
        prev_per_song = self.active_per_song
        self.active_per_song = is_per_song
        self.apply_to_audio(controller, speed, epitch, force=False)
        try:
            cur_mc = float(controller.getPlaybackSpeed(True))
        except Exception:
            cur_mc = speed
        state = (speed, epitch, is_per_song)
        need_notify = abs(cur_mc - speed) > 1e-4 or prev_per_song != is_per_song or self._last_applied != state
        self._last_applied = state
        # Never write GlobalMainSettings["musicPlaybackSpeed"] on track starts (could be a per-song speed).
        self.sync_client(controller, speed, write_global=False, notify=need_notify)

    def sync_playing(self):
        try:
            self.on_song_started()
        except Exception as e:
            _log("speed sync_playing: %s" % e)

    def on_restore_speed(self):
        """After MediaController.restoreMusicPlaybackSpeed (end of fast-forward rewind or SpeedPitchMenuItem)."""
        if self._updating:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        if not is_music(playing):
            return
        speed, pitch_link, pitch, is_per_song = self.effective(playing)
        self.active_per_song = is_per_song
        self.apply_to_audio(controller, speed, effective_pitch(speed, pitch_link, pitch), force=True)

    def on_external_speed(self, music, raw_speed):
        """After MediaController.setPlaybackSpeed(music, speed) from outside (e.g. chat mini-player bar, CastSync)."""
        if self._updating or not music:
            return
        try:
            speed = round_speed(float(raw_speed))
        except (TypeError, ValueError):
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        if is_music(playing):
            key = song_key(playing)
            own = self.for_song(key)
            if own is not None:
                _, pitch_link, pitch = own
                title, artist = song_meta(self.plugin, playing)
                with self.lock:
                    old = self.songs.get(key) or {}
                    self.songs[key] = {
                        "speed": speed,
                        "pitch_link": pitch_link,
                        "pitch": pitch,
                        "title": title or old.get("title") or "",
                        "artist": artist or old.get("artist") or "",
                        "updated": int(time.time()),
                    }
                    self.dirty = True
                self.save()
                self.active_per_song = True
                # Restore the client's global preference so a per-song change in the mini-player never pollutes it.
                gen_speed = self.general()[0]
                self._write_global_speed(controller, gen_speed)
                epitch = effective_pitch(speed, pitch_link, pitch)
                self.apply_to_audio(controller, speed, epitch, force=True)
                self.sync_client(controller, speed, write_global=False, notify=True)
                return
            _, pitch_link, pitch = self.general()
            self.plugin.set_setting(SETTING_GENERAL, speed)
            self.active_per_song = False
            self.apply_to_audio(controller, speed, effective_pitch(speed, pitch_link, pitch), force=True)
            self.refresh_open_sheet(True)
        else:
            self.plugin.set_setting(SETTING_GENERAL, speed)

    def on_unload(self):
        self._live_general = None
        self.save_now()
        if self.active_per_song:
            try:
                controller = jclass(MEDIA_CONTROLLER).getInstance()
                gen_speed = self.general()[0]
                playing = controller.getPlayingMessageObject()
                if is_music(playing):
                    self.apply_to_audio(controller, gen_speed, 1.0, force=True)
                self.sync_client(controller, gen_speed, write_global=False, notify=False)
            except Exception as e:
                _log("speed unload: %s" % e)
        self.active_per_song = False

    def apply_button_colors(self, sheet, colors):
        """Called from SpeedColorsHook (runs during toggle/color animations: O(1), no JNI media queries)."""
        if not self._dot_ok:
            return
        try:
            bg = self.plugin.sheet_fields.get(sheet, "speedBackground")
            if bg is not None:
                bg.setDot(jint(int(colors.accent) if self.active_per_song else 0), float(TOGGLE_DOT_DP))
        except Exception as e:
            self._dot_ok = False
            _log("speed dot: %s" % e)

    def update_button(self, sheet, animated=False):
        """Exact 0.01 label, 13.5dp squeeze for 5-char labels on 40dp buttons, highlight + per-song dot even at 1x."""
        if sheet is None:
            return
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            playing = controller.getPlayingMessageObject()
            speed, pitch_link, pitch, is_per_song = self.effective(playing)
            self.active_per_song = is_per_song
            label = speed_label(speed)
            fields = self.plugin.sheet_fields

            if self._text_drawable_field is not False:
                try:
                    icon = fields.get(sheet, "speedIcon")
                    if icon is not None:
                        td_field = self._text_drawable_field
                        if td_field is None:
                            td_field = _declared_field(icon, "textDrawable")
                            self._text_drawable_field = td_field
                        td = td_field.get(icon)
                        if td is not None:
                            # DESIGN: 40dp speed button fits 5-char labels ("1.25x") at 13.5dp, shorter ones at 16dp
                            td.setTextSize(float(_dp(13.5 if len(label) >= 5 else 16)))
                            if str(td.getText() or "") != label:
                                td.cancelAnimation()
                                td.setText(label, bool(animated))
                                icon.invalidateSelf()
                except Exception as e:
                    self._text_drawable_field = False
                    _log("speed icon text: %s" % e)

            epitch = effective_pitch(speed, pitch_link, pitch)
            changed = abs(speed - 1.0) > EPS or abs(epitch - 1.0) > EPS or is_per_song
            bg = fields.get(sheet, "speedBackground")
            if bg is not None:
                bg.setSelected(bool(changed), bool(animated))
            btn = fields.get(sheet, "speedButton")
            if btn is not None:
                btn.setContentDescription("%s: %s" % (tr("Скорость"), label))
            try:
                self.plugin.sheet_method("updateToggleColors").invoke(sheet)
            except Exception:
                colors = fields.get(sheet, "colors")
                if colors is not None:
                    self.apply_button_colors(sheet, colors)
        except Exception as e:
            self.plugin.report("speed_button", e)


# -- UI sheet built from sheets.py pieces

def _slider_proxy(kind):
    found = _slider_proxies.get(kind)
    if found is not None:
        return found
    if kind == "change":
        class Changed(dynamic_proxy(jclass("com.google.android.material.slider.Slider$OnChangeListener"))):
            def __init__(self, action):
                super().__init__()
                self.action = action

            def onValueChange(self, slider, value, from_user, *more):
                if bool(from_user) and self.action is not None:
                    self.action(float(value))
        found = Changed
    elif kind == "touch":
        class Touched(dynamic_proxy(jclass("com.google.android.material.slider.Slider$OnSliderTouchListener"))):
            def __init__(self, action):
                super().__init__()
                self.action = action

            def onStartTrackingTouch(self, slider, *more):
                parent = slider.getParent()
                if parent is not None:
                    parent.requestDisallowInterceptTouchEvent(True)

            def onStopTrackingTouch(self, slider, *more):
                if self.action is not None:
                    self.action(float(slider.getValue()))
        found = Touched
    else:
        class Seeked(dynamic_proxy(jclass("android.widget.SeekBar$OnSeekBarChangeListener"))):
            def __init__(self, changed, done):
                super().__init__()
                self.changed, self.done = changed, done

            def onProgressChanged(self, bar, progress, from_user, *more):
                if bool(from_user) and self.changed is not None:
                    self.changed(int(progress))

            def onStartTrackingTouch(self, bar, *more):
                parent = bar.getParent()
                if parent is not None:
                    parent.requestDisallowInterceptTouchEvent(True)

            def onStopTrackingTouch(self, bar, *more):
                if self.done is not None:
                    self.done(int(bar.getProgress()))
        found = Seeked
    _slider_proxies[kind] = found
    return found


class _SwitchOwner:
    """Adapter giving ext_ui.make_switch the .context, .plugin, .colors and .color(role) interface from a Sheet's Palette."""

    def __init__(self, context, palette, player=None):
        self.context = context
        self.palette = palette
        self.plugin = getattr(player, "plugin", None)
        self.colors = getattr(player, "colors", None)
        self.icon_color = palette.gray
        if player is not None and getattr(player, "sheet", None) is not None:
            try:
                c = player.plugin.sheet_fields.get(player.sheet, "colors")
                if c is not None:
                    self.colors = c
                    self.icon_color = int(c.icon)
            except Exception:
                pass

    def color(self, role):
        if role == "accent":
            return self.palette.accent
        if role == "background":
            return self.palette.background
        return self.icon_color


def _set_switch(view, checked):
    from .ext_ui import set_switch_checked
    set_switch_checked(view, checked, animate=True)


def _make_slider(context, colors, low, high, step, value, on_live, on_done, cleanup_list):
    """Material continuous slider (stepSize 0, rounded to 0.01 in Python) with SeekBar fallback."""
    track_off = colors.surface_highest if getattr(colors, "m3e", False) else (
        jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(colors.text, 50)
    )
    try:
        Helper = jclass(first_class(SLIDER_HELPERS).getName())
        slider = Helper.create(context)
        Helper.applyContinuousStyle(slider)
        Helper.applyColors(slider, colors.accent, track_off)
        slider.setValueFrom(float(low))
        slider.setValueTo(float(high))
        slider.setStepSize(0.0)
        Helper.setValue(slider, float(max(low, min(high, value))))
        changed = _slider_proxy("change")(on_live)
        touched = _slider_proxy("touch")(on_done)
        slider.addOnChangeListener(changed)
        slider.addOnSliderTouchListener(touched)
        cleanup_list.append((slider, (changed, touched), "material"))

        def setter(val):
            Helper.setValue(slider, float(max(low, min(high, val))))

        return slider, setter
    except Exception as e:
        _log("speed slider: material failed (%s), using SeekBar" % type(e).__name__)
        bar = jclass("android.widget.SeekBar")(context)
        count = int(round((high - low) / step))
        bar.setMax(count)
        bar.setProgress(int(round((max(low, min(high, value)) - low) / step)))
        States = jclass("android.content.res.ColorStateList")
        tint = States.valueOf(colors.accent)
        bar.setProgressTintList(tint)
        bar.setThumbTintList(tint)
        bar.setProgressBackgroundTintList(States.valueOf(track_off))
        listener = _slider_proxy("seek")(
            lambda n: on_live(low + n * step),
            lambda n: on_done(low + n * step),
        )
        bar.setOnSeekBarChangeListener(listener)
        cleanup_list.append((bar, (listener,), "system"))

        def setter(val):
            bar.setProgress(int(round((max(low, min(high, val)) - low) / step)))

        return bar, setter


def ask_custom_speed(player, controller, state):
    """Centered ask_text card for typing an exact 0.01 speed (0.25..3.00)."""
    from .sheets import ask_text
    current = state["speed"]
    saved = controller.saved_custom()
    if abs(current - 1.0) > EPS:
        initial = format_speed(current)
    elif saved is not None:
        initial = format_speed(saved)
    else:
        initial = "1.25"

    def done(typed):
        val, err = parse_speed(typed)
        if err or val is None:
            return
        controller.save_custom(val)
        controller.set_current(val, state["pitch_link"], state["pitch"], state["per_song"],
                               message=state["message"], save=True)

    ask_text(
        player.context,
        tr("Своя скорость"),
        initial,
        tr("Применить"),
        done,
        owner=player,
        hint="0.25 – 3.00",
        text=tr("От 0,25 до 3,00 с точностью до 0,01"),
        max_length=8,
        check=lambda typed: parse_speed(typed)[1],
    )


def ask_custom_pitch(player, controller, state):
    """Centered ask_text card for typing an exact 0.01 tone factor (0.50..2.00)."""
    from .sheets import ask_text
    initial = "%.2f" % state["pitch"]

    def done(typed):
        val, err = parse_pitch(typed)
        if err or val is None:
            return
        controller.set_current(state["speed"], state["pitch_link"], val, state["per_song"],
                               message=state["message"], save=True)

    ask_text(
        player.context,
        tr("Свой тон"),
        initial,
        tr("Применить"),
        done,
        owner=player,
        hint="0.50 – 2.00",
        text=tr("От 0,50 до 2,00 с точностью до 0,01"),
        max_length=8,
        check=lambda typed: parse_pitch(typed)[1],
    )


def open_sheet(player):
    """Opens the playback speed and tone bottom sheet built from sheets.py pieces."""
    from .ext_ui import is_switch_checked, make_switch, release_m3e_switch
    from .sheets import Sheet, pressable, rounded, with_alpha

    plugin = player.plugin
    controller = plugin.speed
    if controller is None or player.context is None:
        return False
    context = player.context
    mc = jclass(MEDIA_CONTROLLER).getInstance()
    playing = mc.getPlayingMessageObject()
    music_playing = playing if is_music(playing) else None
    speed, pitch_link, pitch, per_song = controller.effective(music_playing)

    state = {
        "speed": speed,
        "pitch_link": pitch_link,
        "pitch": pitch,
        "per_song": per_song,
        "message": music_playing,
        "live_dirty": False,
        "syncing_ui": False,
    }
    sliders_cleanup = []
    switches_cleanup = []

    def on_close():
        if state["live_dirty"]:
            state["live_dirty"] = False
            controller.set_current(state["speed"], state["pitch_link"], state["pitch"], state["per_song"],
                                   message=state["message"], save=True)
        for slider, listeners, kind in sliders_cleanup:
            for listener in listeners:
                for attr in ("action", "changed", "done"):
                    if hasattr(listener, attr):
                        setattr(listener, attr, None)
            try:
                if kind == "material":
                    slider.clearOnChangeListeners()
                    slider.clearOnSliderTouchListeners()
                else:
                    slider.setOnSeekBarChangeListener(None)
            except Exception:
                pass
        del sliders_cleanup[:]
        for view, listener in switches_cleanup:
            if hasattr(listener, "action"):
                listener.action = None
            if hasattr(listener, "view"):
                listener.view = None
            release_m3e_switch(view)
            try:
                view.setOnClickListener(None)
            except Exception:
                pass
            try:
                view.setOnCheckedChangeListener(None)
            except Exception:
                pass
        del switches_cleanup[:]

    sheet = Sheet(context, owner=player, on_close=on_close)
    colors = sheet.colors
    LinearLayout = jclass("android.widget.LinearLayout")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    TruncateAt = jclass("android.text.TextUtils$TruncateAt")

    sheet.title(tr("Скорость"))

    # DESIGN: large speed readout flanked by -0.01 / +0.01 fine-step buttons and a compact status line
    readout_row = LinearLayout(context)
    readout_row.setOrientation(0)
    readout_row.setGravity(17)

    def make_step_button(label, action):
        if sheet.m3e:
            btn = sheet.label(14, colors.on_secondary_container, bold=True, center=True)
            btn.setText(label)
            btn.setSingleLine(True)
            btn.setPadding(_dp(12), 0, _dp(12), 0)
            pressable(btn, colors.secondary_container, _dp(18), with_alpha(colors.on_secondary_container, 45))
        else:
            btn = sheet.label(14, colors.accent, bold=True, center=True)
            btn.setText(label)
            btn.setSingleLine(True)
            btn.setPadding(_dp(10), 0, _dp(10), 0)
            pressable(btn, with_alpha(colors.accent, 28), _dp(12), with_alpha(colors.accent, 60))
        sheet.click(btn, action)
        return btn

    speed_minus = make_step_button("\u22120.01", lambda: nudge_speed(-STEP))
    speed_value = sheet.label(34, colors.text, bold=True, center=True)
    try:
        speed_value.setFontFeatureSettings("tnum")
    except Exception:
        pass
    speed_value.setPadding(_dp(14), _dp(2), _dp(14), _dp(2))
    pressable(speed_value, 0, _dp(14), with_alpha(colors.text, 34))
    sheet.click(speed_value, lambda: open_custom_speed())
    speed_plus = make_step_button("+0.01", lambda: nudge_speed(STEP))

    at_minus = Params(-2, _dp(36))
    at_minus.rightMargin = _dp(6)
    readout_row.addView(speed_minus, at_minus)
    readout_row.addView(speed_value, Params(-2, -2))
    at_plus = Params(-2, _dp(36))
    at_plus.leftMargin = _dp(6)
    readout_row.addView(speed_plus, at_plus)
    sheet.view(readout_row, top=10)

    status_line = sheet.label(13, colors.gray, center=True)
    status_line.setSingleLine(True)
    status_line.setEllipsize(TruncateAt.END)
    sheet.view(status_line, top=4)

    # DESIGN: continuous speed slider (0.25..3.00, 0.01 steps) with range end labels
    speed_box = LinearLayout(context)
    speed_box.setOrientation(1)
    speed_slider, set_speed_slider = _make_slider(
        context, colors, MIN_SPEED, MAX_SPEED, STEP, speed,
        lambda val: on_speed_slider(val, save=False),
        lambda val: on_speed_slider(val, save=True),
        sliders_cleanup,
    )
    speed_box.addView(speed_slider, Params(-1, _dp(42)))
    speed_ends = LinearLayout(context)
    speed_ends.setOrientation(0)
    speed_ends.setPadding(_dp(6), 0, _dp(6), 0)
    low_lbl = sheet.label(12, colors.gray)
    low_lbl.setText("0.25x")
    high_lbl = sheet.label(12, colors.gray)
    high_lbl.setText("3x")
    speed_ends.addView(low_lbl, Params(0, -2, 1.0))
    speed_ends.addView(high_lbl, Params(-2, -2))
    speed_box.addView(speed_ends, Params(-1, -2))
    sheet.view(speed_box, top=6)

    # DESIGN: speed preset chips (0.5, 0.75, 1, 1.25 / 1.5, 2, Custom) laid out in two rows for 360dp width
    chips_box = LinearLayout(context)
    chips_box.setOrientation(1)
    preset_views = []

    def make_chip_row(items, top_margin=0):
        row = LinearLayout(context)
        row.setOrientation(0)
        for idx, (label, action, weight) in enumerate(items):
            chip = sheet.label(14, colors.text, bold=True, center=True)
            chip.setText(label)
            chip.setSingleLine(True)
            chip.setEllipsize(TruncateAt.END)
            chip.setPadding(_dp(6), 0, _dp(6), 0)
            sheet.click(chip, action)
            at = Params(0, _dp(38), float(weight))
            at.leftMargin = _dp(3) if idx else 0
            at.rightMargin = _dp(3) if idx < len(items) - 1 else 0
            row.addView(chip, at)
            preset_views.append(chip)
        chips_box.addView(row, sheet.params(-1, -2, top=top_margin))

    make_chip_row([(speed_label(p), lambda v=p: pick_preset(v), 1.0) for p in PRESETS[:4]], top_margin=0)
    make_chip_row(
        [(speed_label(p), lambda v=p: pick_preset(v), 1.0) for p in PRESETS[4:]]
        + [(tr("Своя…"), lambda: open_custom_speed(), 1.25)],
        top_margin=6,
    )
    custom_chip = preset_views[-1]
    sheet.view(chips_box, top=10)

    # DESIGN: tone plate — record-mode switch ("Менять тон со скоростью") + independent 0.50..2.00 pitch controls
    switch_owner = _SwitchOwner(context, colors, player)

    def make_switch_row(title, subtitle, checked, changed):
        row = LinearLayout(context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(14), _dp(11), _dp(12), _dp(11))
        texts = LinearLayout(context)
        texts.setOrientation(1)
        head = sheet.label(15, colors.text, bold=True)
        head.setText(title)
        texts.addView(head)
        sub_view = None
        if subtitle:
            sub_view = sheet.label(12, colors.gray)
            sub_view.setText(subtitle)
            sub_view.setSingleLine(True)
            sub_view.setEllipsize(TruncateAt.END)
            sub_view.setPadding(0, _dp(2), 0, 0)
            texts.addView(sub_view)
        row.addView(texts, Params(0, -2, 1.0))
        sw, listener = make_switch(switch_owner, checked, changed, title)
        switches_cleanup.append((sw, listener))
        own = sw.getLayoutParams()
        at = Params(own.width, own.height) if own is not None else Params(-2, -2)
        at.leftMargin = _dp(10)
        row.addView(sw, at)

        def row_tapped():
            if state["syncing_ui"]:
                return
            next_val = not is_switch_checked(sw)
            state["syncing_ui"] = True
            try:
                _set_switch(sw, next_val)
            finally:
                state["syncing_ui"] = False
            changed(next_val)

        pressable(row, 0, _dp(20 if sheet.m3e else 16), with_alpha(colors.text, 30))
        sheet.click(row, row_tapped)
        return row, sw, sub_view

    tone_plate = LinearLayout(context)
    tone_plate.setOrientation(1)
    if sheet.m3e:
        tone_plate.setBackground(rounded(colors.plate, _dp(20)))
    else:
        tone_plate.setBackground(rounded(colors.plate, _dp(18), _dp(1), colors.edge))

    record_row, record_switch, _ = make_switch_row(
        tr("Менять тон со скоростью"),
        tr("Как на пластинке"),
        pitch_link,
        lambda on: on_pitch_link(bool(on)),
    )
    tone_plate.addView(record_row, Params(-1, -2))

    # Independent tone controls (hidden when record mode is on: Q1 variant A)
    pitch_box = LinearLayout(context)
    pitch_box.setOrientation(1)
    pitch_box.setPadding(_dp(14), _dp(2), _dp(14), _dp(12))

    pitch_head = LinearLayout(context)
    pitch_head.setOrientation(0)
    pitch_head.setGravity(16)
    pitch_title = sheet.label(14, colors.soft, bold=True)
    pitch_title.setText(tr("Тон"))
    pitch_head.addView(pitch_title, Params(0, -2, 1.0))

    pitch_minus = make_step_button("\u22120.01", lambda: nudge_pitch(-STEP))
    pitch_value = sheet.label(19, colors.text, bold=True, center=True)
    try:
        pitch_value.setFontFeatureSettings("tnum")
    except Exception:
        pass
    pitch_value.setPadding(_dp(8), _dp(2), _dp(4), _dp(2))
    pressable(pitch_value, 0, _dp(10), with_alpha(colors.text, 34))
    sheet.click(pitch_value, lambda: open_custom_pitch())

    pitch_semi = sheet.label(12, colors.gray, center=True)
    try:
        pitch_semi.setFontFeatureSettings("tnum")
    except Exception:
        pass
    pitch_semi.setPadding(_dp(4), _dp(4), _dp(8), _dp(4))
    pressable(pitch_semi, 0, _dp(8), with_alpha(colors.text, 30))
    sheet.click(pitch_semi, lambda: set_pitch(1.0, save=True, update_slider=True))

    pitch_plus = make_step_button("+0.01", lambda: nudge_pitch(STEP))

    pm_at = Params(-2, _dp(32))
    pm_at.rightMargin = _dp(4)
    pitch_head.addView(pitch_minus, pm_at)
    pitch_head.addView(pitch_value, Params(-2, -2))
    pitch_head.addView(pitch_semi, Params(-2, -2))
    pp_at = Params(-2, _dp(32))
    pp_at.leftMargin = _dp(4)
    pitch_head.addView(pitch_plus, pp_at)
    pitch_box.addView(pitch_head, Params(-1, -2))

    pitch_slider, set_pitch_slider = _make_slider(
        context, colors, MIN_PITCH, MAX_PITCH, STEP, pitch,
        lambda val: on_pitch_slider(val, save=False),
        lambda val: on_pitch_slider(val, save=True),
        sliders_cleanup,
    )
    pitch_box.addView(pitch_slider, sheet.params(-1, _dp(40), top=2))

    pitch_ends = LinearLayout(context)
    pitch_ends.setOrientation(0)
    pitch_ends.setPadding(_dp(6), 0, _dp(6), 0)
    p_low = sheet.label(12, colors.gray)
    p_low.setText("0.50")
    p_mid = sheet.label(12, colors.gray, center=True)
    p_mid.setText("1.00")
    p_high = sheet.label(12, colors.gray)
    p_high.setText("2.00")
    p_high.setGravity(5)
    pitch_ends.addView(p_low, Params(0, -2, 1.0))
    pitch_ends.addView(p_mid, Params(0, -2, 1.0))
    pitch_ends.addView(p_high, Params(0, -2, 1.0))
    pitch_box.addView(pitch_ends, Params(-1, -2))

    tone_plate.addView(pitch_box, Params(-1, -2))
    sheet.view(tone_plate, top=12)

    # DESIGN: per-song switch plate (shown only when a music track is active)
    song_switch = None
    if music_playing is not None and song_key(music_playing):
        title, artist = song_meta(plugin, music_playing)
        song_label = "%s — %s" % (artist, title) if artist and title else (title or tr("Текущий трек"))
        song_plate = LinearLayout(context)
        song_plate.setOrientation(1)
        if sheet.m3e:
            song_plate.setBackground(rounded(colors.plate, _dp(20)))
        else:
            song_plate.setBackground(rounded(colors.plate, _dp(18), _dp(1), colors.edge))
        song_row, song_switch, _ = make_switch_row(
            tr("Для этой песни"),
            song_label,
            per_song,
            lambda on: on_per_song(bool(on)),
        )
        song_plate.addView(song_row, Params(-1, -2))
        sheet.view(song_plate, top=10)

    # DESIGN: bottom action buttons (Reset stays open; Done closes)
    sheet.button(tr("Сбросить"), lambda: on_reset(), kind="tonal", close=False)
    reset_btn = sheet.buttons.getChildAt(sheet.buttons.getChildCount() - 1)
    sheet.button(tr("Готово"), None, kind="primary")

    def refresh_ui(update_speed_bar=False, update_pitch_bar=False):
        state["syncing_ui"] = True
        try:
            spd = state["speed"]
            lnk = state["pitch_link"]
            ptc = state["pitch"]
            own = state["per_song"]

            speed_value.setText("%.2fx" % spd)
            at_low = spd <= MIN_SPEED + 1e-4
            at_high = spd >= MAX_SPEED - 1e-4
            speed_minus.setEnabled(not at_low)
            speed_minus.setAlpha(0.4 if at_low else 1.0)
            speed_plus.setEnabled(not at_high)
            speed_plus.setAlpha(0.4 if at_high else 1.0)

            if update_speed_bar:
                set_speed_slider(spd)

            parts = []
            if lnk:
                parts.append(tr("Тон со скоростью"))
            elif abs(ptc - 1.0) > EPS:
                parts.append(tr("Тон %s (%s)") % ("%.2f" % ptc, semitone_label(ptc)))
            if own:
                parts.append(tr("для этой песни"))
            status_line.setText(" · ".join(parts) if parts else tr("Общая скорость"))

            matched = preset_index(spd)
            for idx, p_val in enumerate(PRESETS):
                chip = preset_views[idx]
                active = idx == matched
                if sheet.m3e:
                    chip.setTextColor(colors.on_primary_container if active else colors.text)
                    pressable(
                        chip,
                        colors.primary_container if active else colors.plate,
                        _dp(19),
                        with_alpha(colors.on_primary_container if active else colors.text, 45),
                    )
                else:
                    chip.setTextColor(colors.accent if active else colors.text)
                    pressable(
                        chip,
                        with_alpha(colors.accent, 32) if active else colors.plate,
                        _dp(13),
                        with_alpha(colors.accent if active else colors.text, 50),
                        outline=with_alpha(colors.accent, 150) if active else colors.edge,
                    )
            custom_active = matched < 0
            custom_chip.setText((tr("Своя (%s)") % speed_label(spd)) if custom_active else tr("Своя…"))
            if sheet.m3e:
                custom_chip.setTextColor(colors.on_primary_container if custom_active else colors.text)
                pressable(
                    custom_chip,
                    colors.primary_container if custom_active else colors.plate,
                    _dp(19),
                    with_alpha(colors.on_primary_container if custom_active else colors.text, 45),
                )
            else:
                custom_chip.setTextColor(colors.accent if custom_active else colors.text)
                pressable(
                    custom_chip,
                    with_alpha(colors.accent, 32) if custom_active else colors.plate,
                    _dp(13),
                    with_alpha(colors.accent if custom_active else colors.text, 50),
                    outline=with_alpha(colors.accent, 150) if custom_active else colors.edge,
                )

            if is_switch_checked(record_switch) != lnk:
                _set_switch(record_switch, lnk)
            pitch_box.setVisibility(8 if lnk else 0)

            pitch_value.setText("%.2f" % ptc)
            pitch_semi.setText(semitone_label(ptc))
            p_at_low = ptc <= MIN_PITCH + 1e-4
            p_at_high = ptc >= MAX_PITCH - 1e-4
            pitch_minus.setEnabled(not p_at_low)
            pitch_minus.setAlpha(0.4 if p_at_low else 1.0)
            pitch_plus.setEnabled(not p_at_high)
            pitch_plus.setAlpha(0.4 if p_at_high else 1.0)
            if update_pitch_bar:
                set_pitch_slider(ptc)

            if song_switch is not None and is_switch_checked(song_switch) != own:
                _set_switch(song_switch, own)

            is_default = abs(spd - 1.0) <= EPS and not lnk and abs(ptc - 1.0) <= EPS and not own
            if reset_btn is not None:
                reset_btn.setEnabled(not is_default)
                reset_btn.setAlpha(0.45 if is_default else 1.0)
        finally:
            state["syncing_ui"] = False

    def apply_state(save=True, update_speed_bar=False, update_pitch_bar=False):
        state["live_dirty"] = not save
        controller.set_current(state["speed"], state["pitch_link"], state["pitch"], state["per_song"],
                               message=state["message"], save=save)
        refresh_ui(update_speed_bar=update_speed_bar, update_pitch_bar=update_pitch_bar)

    def on_speed_slider(raw_val, save):
        if state["syncing_ui"]:
            return
        val = round_speed(raw_val)
        if not save and abs(val - state["speed"]) < 1e-4:
            return
        state["speed"] = val
        apply_state(save=save, update_speed_bar=False)

    def nudge_speed(delta):
        state["speed"] = round_speed(state["speed"] + delta)
        apply_state(save=True, update_speed_bar=True)

    def pick_preset(val):
        state["speed"] = round_speed(val)
        apply_state(save=True, update_speed_bar=True)

    def on_pitch_link(on):
        if state["syncing_ui"]:
            return
        state["pitch_link"] = bool(on)
        apply_state(save=True)

    def set_pitch(val, save, update_slider=False):
        val = round_pitch(val)
        if not save and abs(val - state["pitch"]) < 1e-4:
            return
        state["pitch"] = val
        apply_state(save=save, update_pitch_bar=update_slider)

    def on_pitch_slider(raw_val, save):
        if state["syncing_ui"]:
            return
        set_pitch(raw_val, save=save, update_slider=False)

    def nudge_pitch(delta):
        set_pitch(state["pitch"] + delta, save=True, update_slider=True)

    def on_per_song(on):
        if state["syncing_ui"]:
            return
        if on:
            state["per_song"] = True
            apply_state(save=True)
        else:
            state["per_song"] = False
            # Remove this song's entry and switch back to the general speed and tone
            gen_spd, gen_lnk, gen_ptc = controller.general()
            state["speed"] = gen_spd
            state["pitch_link"] = gen_lnk
            state["pitch"] = gen_ptc
            apply_state(save=True, update_speed_bar=True, update_pitch_bar=True)

    def on_reset():
        spd, lnk, ptc, own = controller.reset_current(message=state["message"])
        state["speed"] = spd
        state["pitch_link"] = lnk
        state["pitch"] = ptc
        state["per_song"] = own
        state["live_dirty"] = False
        refresh_ui(update_speed_bar=True, update_pitch_bar=True)

    def open_custom_speed():
        if state["live_dirty"]:
            state["live_dirty"] = False
            controller.set_current(state["speed"], state["pitch_link"], state["pitch"], state["per_song"],
                                   message=state["message"], save=True)
        snapshot = dict(state)
        sheet.close()
        run_on_ui_thread(lambda: ask_custom_speed(player, controller, snapshot), MENU_SWAP_MS)

    def open_custom_pitch():
        if state["live_dirty"]:
            state["live_dirty"] = False
            controller.set_current(state["speed"], state["pitch_link"], state["pitch"], state["per_song"],
                                   message=state["message"], save=True)
        snapshot = dict(state)
        sheet.close()
        run_on_ui_thread(lambda: ask_custom_pitch(player, controller, snapshot), MENU_SWAP_MS)

    refresh_ui(update_speed_bar=False, update_pitch_bar=False)
    sheet.show()
    return True
