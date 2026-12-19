---
name: changes
description: Reports who changed what in Succubus Player and whose change brought a bug, by person (BroNik, Twentis / Project 20s), from git and GitHub. Use at the start of a session to see what the other author pushed, when someone asks for a changelog or a summary of work ("кто что менял", "что нового", "доложи ченджлог", "что сделал Twentis"), and when a bug is found or fixed ("кто сломал", "откуда баг", "после чего перестало работать").
---

# Who changed what

Nearly every commit is authored by "Claude", so `git log` and `git blame` do not tell the two authors apart. GitHub
remembers who pushed, and the script reads that. It needs git and a signed-in `gh` (`gh auth status`); it only reads.

Run from the repository, after `git pull --rebase`:

```
python .claude/skills/changes/scripts/changes.py                        the last three days, by person
python .claude/skills/changes/scripts/changes.py --since v0.93.0        from a tag, a commit or a date
python .claude/skills/changes/scripts/changes.py --after Twentis        what the others pushed since Twentis's last push
python .claude/skills/changes/scripts/changes.py --bug <fix commit>     whose lines the fix replaced
python .claude/skills/changes/scripts/changes.py --lines sculpt/fab.py:40-60    who wrote these lines
```

## The report

Write it in Russian, in simple words, one block per person, what a user of the player would notice first. Skip empty
lines. Take "не проверено" from the rows of these plans in ROADMAP.md, not from a guess.

```
**BroNik** (12 коммитов, 18–19 декабря)
Новое: кнопка FAB на списке чатов (P-166)
Исправлено: двойная обложка в конце морфинга (P-167); баг из 1a2b3c4, BroNik
Изменилось поведение: полоска Telegram остаётся, пока песня не закрыта
Не проверено: exteraGram, горизонтальный экран
```

- A change that another person's work has to live with (a new speed, a removed setting, another default) always gets
  its own line, also when its commit calls it a fix.
- The commit subject is a hint. Where it is vague or packs several things, read the diff (`git show --stat`, then the files).
- Give the report to the person who asked. Do not send it to a chat yourself.

## Where a bug came from

1. Known fix: `--bug <its commit>`. Bug not fixed yet: find the lines that cause it, then `--lines file:from-to`.
2. What the script names are **suspects**: whoever last touched the line may only have moved or renamed it. Read
   `git show <suspect> -- <file>` and say how that change leads to the bug. If it does not, look one step further back
   (`git log -L from,to:file`).
3. When only the behaviour is known ("it worked yesterday"), list the commits in between with `--since` and check the
   ones that touch the place; `git bisect` needs a phone at every step, so it comes last.
4. Say what is proven and what is a guess. Nothing fits: "источник не найден" is an answer.
5. Name the commit first, then the person. The point is to know where to look and whom to ask, not whose fault it is.

## What keeps this working

- The fix of a bug whose source is known ends its message with a line `Fixes: <commit>` (next to `Co-Authored-By`).
  The script shows it, and nobody has to search again.
- Push your own work yourself. Commits count for the one who pushed them to `main`: a pull request merged by the other
  author counts for the one who merged it, so for merged branches check the pull request.
- GitHub's record starts on 2026-12-04; older commits show as unknown.

`CHANGELOG.md` is another thing: one or two lines per version for users of the player. Do not put names or this report there.
