# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The player's Sound button (P-124): the transition between songs, the AutoMix mode and the skipping of intros and
outros, picked right over the player; the phone's own equalizer is one row below. A pick is kept at once and the
sheet opens again with it, so a second change is one tap away."""

from java import jclass

from .common import _dp
from .i18n import tr
from .sheets import Sheet, drawable, pressable, with_alpha, pick


def open_sheet(player):
    from . import vibes
    from .transitions import MIX_AUTOMIX, MIX_OFF
    plugin = player.plugin
    context = player.context
    sheet = Sheet(context, player)
    sheet.icon(("msg_photo_settings", "msg_settings"))
    sheet.title(tr("Звук"))
    colors = sheet.colors
    LinearLayout = jclass("android.widget.LinearLayout")
    column = LinearLayout(context)
    column.setOrientation(1)

    def again():
        open_sheet(player)

    def row(title, value, action, icon=None):
        line = LinearLayout(context)
        line.setOrientation(0)
        line.setGravity(16)
        line.setPadding(_dp(16), _dp(13), _dp(14), _dp(13))
        texts = LinearLayout(context)
        texts.setOrientation(1)
        head = sheet.label(16, colors.text)
        head.setText(title)
        texts.addView(head)
        if value:
            sub = sheet.label(13, colors.accent)
            sub.setText(value)
            sub.setPadding(0, _dp(2), 0, 0)
            texts.addView(sub)
        line.addView(texts, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
        mark = jclass("android.widget.ImageView")(context)
        arrow = drawable(context, (icon,) if icon else ("msg_arrowright", "arrow_more"))
        if arrow is not None:
            arrow.setTint(colors.gray)
            mark.setImageDrawable(arrow)
        line.addView(mark, jclass("android.widget.LinearLayout$LayoutParams")(_dp(24), _dp(24)))
        pressable(line, colors.plate, _dp(16), with_alpha(colors.text, 40))
        sheet.click(line, lambda: (sheet.close(), action()))
        column.addView(line, sheet.params(-1, -2, top=8 if column.getChildCount() else 0))

    def kept(key, value):
        if key == vibes.MIX_KEY:
            vibes.set_mix_mode(plugin, value)
        else:
            plugin.set_setting(key, value)
            transitions = getattr(plugin, "transitions", None)
            if transitions is not None:
                transitions.plan = None
                transitions.plan_asked = None
                transitions.song_started()
        again()

    def choose(key, title, options, values, current):
        index = values.index(current) if current in values else 0
        pick(context, title, options, index, lambda i: kept(key, values[i]), owner=player)

    mode = int(plugin.get_setting("mix_mode", MIX_OFF))
    mix_labels = [tr("Без перехода"), tr("Кроссфейд"), tr("AutoMix")]
    mix_texts = [tr("Песня кончается, следующая начинается."), tr("Конец плавно затихает под начало следующей."),
                 tr("Сводит песни по такту, как диджей.")]
    row(tr("Переход"), mix_labels[max(0, min(2, mode))],
        lambda: choose("mix_mode", tr("Переход"), list(zip(mix_labels, mix_texts)), [0, 1, 2], mode))
    if mode == MIX_AUTOMIX:
        names, texts, vibe = vibes.mix_names(), vibes.mix_descriptions(), vibes.mix_mode(plugin)
        row(tr("Режим AutoMix"), names[vibe],
            lambda: choose(vibes.MIX_KEY, tr("Режим AutoMix"), [(names[m], texts[m]) for m in vibes.MIX_ORDER],
                           list(vibes.MIX_ORDER), vibe))
        skips = [tr("Целиком"), tr("Где звучит хорошо"), tr("Смело")]
        skip_texts = [tr("Песни звучат до конца и с самого начала."),
                      tr("Тихое вступление или затухание до 16 с пропускается."), tr("То же, до 30 с.")]
        skip = max(0, min(2, int(plugin.get_setting("automix_skip", 0))))
        row(tr("Вступление и концовка"), skips[skip],
            lambda: choose("automix_skip", tr("Вступление и концовка"), list(zip(skips, skip_texts)), [0, 1, 2], skip))
    row(tr("Эквалайзер телефона"), None, plugin.show_equalizer)
    sheet.view(column, top=18)
    sheet.button(tr("Закрыть"), None, kind="tonal")
    return sheet.show()
