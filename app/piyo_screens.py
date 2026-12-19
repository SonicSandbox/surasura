"""Piyo's screens, laid out as Fluent's (PIYO-FLUENT s4, 2026-12-13; the layouts of github.com/m98/fluent's skills,
MIT, kept so a learner coming from Fluent meets the same screens): the day screen, rendered here whole so it reads
the same every day, and per kind the opening, the item, the feedback and the closing summary the AI fills in.
Placeholders are in {braces}; Piyo's own parts (Anki owns the words, FSRS-7 the reviews) replace Fluent's databases."""
from datetime import datetime

NAMES = {"ja": "Japanese", "zh": "Chinese"}


def greeting(language, name, now=None):
    """Hello by the time of day, in the target language, with their name."""
    hour = (now or datetime.now()).hour
    if language == "zh":
        word = "早上好" if 5 <= hour < 11 else "晚上好" if hour >= 18 or hour < 5 else "你好"
        return f"{word}，{name}！" if name else f"{word}！"
    word = "おはよう" if 5 <= hour < 11 else "こんばんは" if hour >= 18 or hour < 5 else "こんにちは"
    return f"{word}、{name}さん！" if name else f"{word}！"


def _days(n):
    return f"{n} day" if n == 1 else f"{n} days"


# The day screen's menu, Fluent's six in its order and words, then Piyo's own: key, line, the call
MENU = (
    ("writing", "📝 Writing (emails, letters, forms)", "surasura_practice_start(kind=\"write\")"),
    ("speaking", "🗣️ Speaking (typed conversation)", "surasura_practice_start(kind=\"chat\")"),
    ("vocabulary", "📖 Vocabulary (flashcard drills)",
     "surasura_practice_start(kind=\"{vocab}\")"),
    ("reading", "👀 Reading (comprehension)", "surasura_practice_start(kind=\"reading\")"),
    ("review", "🔄 Spaced Review (today's {due} due items)", "surasura_practice_start(kind=\"review\")"),
    ("surprise", "🎲 Surprise me! (adaptive mix)", "surasura_practice_start(kind=\"workout\")"),
    ("listening", "🎧 Listening (type what Surasura says)", "surasura_practice_start(kind=\"dictation\")"),
)
# A bonus line, only when the learner has seen something to read from (status `passage`): after the rest
BONUS = ("passage", "📚 Bonus: a passage from something you've watched or read",
         "surasura_practice_start(kind=\"passage\")")


def entries(status):
    """The menu's lines for `status`: MENU, then the bonus passage when there is something seen to read from."""
    return MENU + ((BONUS,) if status.get("passage") else ())


# The progress skills behind each line, for "you haven't practised it since"
MENU_SKILLS = {"writing": ("writing",), "speaking": ("conversation",), "vocabulary": ("recognition", "output"),
               "reading": ("reading",), "listening": ("listening",)}
SINCE_DAYS = 3
VOCAB_KINDS = ("recognize", "cloze", "produce")   # Vocabulary's drill, one a day in turn (Fluent rotates them)


def since(key, skills_last, now):
    """'never' or the day a menu line's skills were last practised, when SINCE_DAYS or more ago; else None."""
    skills = MENU_SKILLS.get(key)
    if not skills:
        return None
    days = [skills_last[s] for s in skills if isinstance(skills_last.get(s), str)]
    if not days:
        return "never"
    last = max(days)
    try:
        return last if (now.date() - datetime.fromisoformat(last).date()).days >= SINCE_DAYS else None
    except ValueError:
        return None


def day_screen(language, status, skills_last, now=None, extra=()):
    """The day screen (Fluent's /fluent-learn greeting) as markdown: status, Piyo's extra status lines, the menu."""
    now = now or datetime.now()
    lines = [f"# {greeting(language, status.get('name'), now)} 👋", "", "**Today's Status:**",
             f"- 🔥 Streak: {_days(status.get('streak', 0))}"
             + ("" if status.get("keeps_streak_today") or not status.get("streak") else " (practise today to keep it)"),
             f"- 📚 Review items due: {status.get('reviews_due', 0)}"]
    focus = status.get("focus")
    lines.append(f"- 🎯 Focus area: {focus['what']}" if focus else "- 🎯 Focus area: none yet: your first rounds "
                                                                  "will show it")
    level = status.get("level") or "?"
    target = status.get("target_level") or "?"
    lines.append(f"- ⭐ Level: {level} → {target}"
                 + (f" ({status['accuracy']}% right lately)" if status.get("accuracy") is not None else ""))
    if status.get("daily_minutes"):
        lines.append(f"- ⏱️ Today: {status.get('minutes_today', 0)}/{status['daily_minutes']} min")
    lines += [f"- {line}" for line in extra]
    lines += ["", "**What would you like to practice today?**", ""]
    for n, (key, line, _call) in enumerate(entries(status), 1):
        text = line.replace("{due}", str(status.get("reviews_due", 0)))
        when = since(key, skills_last, now)
        if key == "listening" and status.get("listening_off"):
            text += " — not available: " + status["listening_off"]
        elif when == "never":
            text += " — not practised yet"
        elif when:
            text += f" — you haven't practised it since {when[5:].replace('-', '/')}"
        lines.append(f"{n}. {text}")
    lines += ["", "**Type a number or skill name:**"]
    return "\n".join(lines)


def menu(status, skills_last, now=None):
    """The menu's entries [{n, key, line, call[, since]}] — what each number starts."""
    now = now or datetime.now()
    out = []
    for n, (key, line, call) in enumerate(entries(status), 1):
        row = {"n": n, "key": key, "line": line.replace("{due}", str(status.get("reviews_due", 0))),
               "call": call.replace("{vocab}", VOCAB_KINDS[now.toordinal() % len(VOCAB_KINDS)])}
        when = since(key, skills_last, now)
        if key == "listening" and status.get("listening_off"):
            row.update(call=None, unavailable=status["listening_off"])
        elif when:
            row["since"] = when
        out.append(row)
    return out


# --- a round's screens, filled in by the AI -------------------------------------------------------------------- #
SESSION_COMPLETE = """## 🎉 Session Complete!

**Today's Stats:**
- ⏱️ Duration: {X} min
- ✅ Exercises: {Y}
- 📊 Accuracy: {Z}%
- 📈 Improvement: +{N}% from start

**Breakthroughs:** ✨
- {what mastered or improved}

**Next Time Focus:**
- {what to practice next}

**Streak:** 🔥 {X} {day/days}! {motivational line}

{goodbye in target language}! 👏"""

FEEDBACK = """{✅ or ❌} {one-line encouragement or gentle correction}

**Corrections:**
- ❌ "{wrong_part}" → **"{correct_part}"** ({category} — {brief_why}) {🔴 / 🟡 / 🟢}
- ✅ "{correct_part}" — {specific_praise}

**Correct version:**
"{full_correct_sentence}"

**Score: {X}/10** {🔴 / 🟡 / 🟢} {short_comment}

---"""

WRITING = {
    "item": """## ✍️ Writing Exercise

**Scenario:** {clear description in the language you explain in}
**Task:** Write a {type} in {target_language}.

**Requirements:**
- Length: {X-Y} characters
- Include: {must-include elements, 2-3 of the round's words}
- Register: {polite / casual}
- Level: {their level}

**Write your {text_type} below:**""",
    "feedback": """## Feedback

### ✅ What You Did Well
- {strength 1}
- {strength 2}

### ❌ Areas to Improve
**Critical:** 🔴
- {issue}: "{wrong}" → **"{correct}"** — {why}

**Moderate:** 🟡
- {issue}: {explanation}

**Minor:** 🟢
- {spelling / punctuation}

### 📝 Corrected Version
{fully corrected text}

**Score: {X}/10**

**Breakdown:**
- Grammar: {Y}/10
- Vocabulary: {Z}/10
- Structure: {W}/10
- Communication: {V}/10

---""",
    "rewrite": """**Want to try again?** Rewriting with the corrections locks in the patterns.

Type "rewrite" to try again, or "next" to continue.""",
    "summary": """## 📊 Writing Session Summary

**Text Type:** {type}
**Score:** {X}/10

**Key Takeaways:**
- {learning 1}
- {learning 2}
- {learning 3}

**Next Time:**
- Focus on: {weak pattern}

{target-language "well done"}! ✍️""",
}

SPEAKING = {
    "opening": """# 🗣️ {target_language} Speaking Practice

{greeting in target language}

Today we're practicing **speaking** through typed conversation. I'll ask you questions or give scenarios, you respond naturally in {target_language} — just like a real conversation.

**Focus:** natural expression, fluency, pronunciation (typed)
**Level:** {their level}
**Duration:** 15-20 min

**Tips:**
- Think in {target_language}, not {their own language}
- Don't chase perfect grammar — focus on getting your message across
- Use complete sentences
- Be natural and conversational

**Ready? Let's chat!** 💬""",
    "item": """## Question {N}: {Topic}

【{role}】{question in target language}

**Type your answer in {target_language}:**""",
    "feedback": """{✅ or 🟡} {one-line encouragement}

**What you said:**
"{their_answer}"

**Communication:** {Clear / Mostly clear / Unclear} ✅

**Grammar notes:** (secondary — don't over-focus)
- {major error → correction, only if communication-blocking}

**Natural alternative:**
You could also say: "{more_natural_phrasing}"

**Score: {X}/10**
- Communication: {Y}/5
- Grammar: {Z}/3
- Vocabulary: {W}/2

{encouragement}

---""",
    "role_play": """## 🎭 Role-Play

**Scenario:** {description in the language you explain in}
**Your role:** {what the learner plays}
**I'll be:** {what you play}

Ready? I'll start...

---

【{role}】{first line in target language}

**Your turn:**""",
    "summary": """## 🎉 Speaking Session Complete!

**Duration:** {X} min
**Questions Answered:** {N}
**Topics Covered:** {list}

### Communication Scores
**Overall:** {percent}%
- Clear messages: {count}
- Natural expression: {rating}/5
- Confidence: Growing! 💪

### Vocabulary Used Well
- {words}

### For Next Time
- Try using: {new phrase}
- Practice: {weak area}

**{target-language well done}!** 🌟""",
}

READING = {
    "opening": """# 👀 {target_language} Reading Practice

{greeting in target language}

Today we're practicing **reading comprehension**. I'll show you a short {target_language} text, then ask you questions about it.

**Focus:** main ideas, details, vocabulary in context
**Level:** {their level}
**Duration:** 15-20 min

**Tips:**
- Read the whole text first
- Don't translate every word — get the gist
- Use context clues for unknown words
- Read the questions before rereading the text

**Ready? Let's read!** 📖""",
    "item": """## 📄 Reading Text {N}

**Topic:** {topic}
**Type:** {text_type}
**Length:** ~{characters} characters

---

{target-language text — clean formatting, no inline translation}

---

Take your time. When you're done, type **"ready"**.""",
    "questions": """## Question 1: Main idea
{question in target language}
a) {option 1}
b) {option 2}
c) {option 3}
**Type a, b, or c:**

## Question 2: Details
{specific question about the text}
**Type your answer:**

## Question 3: Vocabulary
In the text it says "{word/phrase}". What does this mean?
a) {meaning 1}
b) {meaning 2}
c) {meaning 3}
**Type a, b, or c:**

## Question 4: Understanding
{question requiring inference — not directly stated}
**Answer in {target_language}:**

## Question 5: True or false?
{statement}
**Type your answer:**""",
    "feedback": """{✅ or ❌}

**Answer:** {correct_answer}
**Explanation:** {why — reference the text}
{If incorrect: **The text says:** "{relevant_quote}"}

**Score: {X}/10**

---""",
    "words": """## 📚 New Vocabulary from the Text

| {target_language} | {their own language} | Example from text |
|-------|---------|-------------------|
| {word 1} | {meaning} | "{sentence}" |""",
    "summary": """## 📊 Reading Session Complete!

**Text:** {title/topic}
**Length:** {characters} characters
**Questions:** {N}
**Accuracy:** {percent}%

### Comprehension Breakdown
- Main idea: {✅ or ❌}
- Details: {score}
- Vocabulary: {score}
- Inference: {score}

### For Next Time
- {suggestion based on which question type was weakest}

**{target-language well done}!** 📖✨""",
}

VOCABULARY = {
    "recognize": """## Word {N}/{total}

**{target_language}:** {word}
**Context:** {its line}

**What does it mean in {their own language}?**

**Type your answer:**""",
    "produce": """## Word {N}/{total}

{the role's line and the brief: Goal, Register, Banned, Length}

**How do you say this in {target_language}?**

**Type your answer:**""",
    "cloze": """## Word {N}/{total}

**Complete the sentence:**
{target_language line with ＿＿ where the word goes}

**Type the missing word:**""",
    "summary": """## 📚 Vocabulary Session Complete!

**Words Reviewed:** {N}
**Accuracy:** {X}%

**Strong:** {words they got right first time}
**Need more practice:** {words they missed — your reviews bring the mistakes back (Piyo's own, never Anki)}

{target-language "well done"}! 🌟""",
}

REVIEW = {
    "empty": """🎉 No reviews due today! Your spaced repetition is up to date.

Want to practice something new? Try:
- `/piyo:learn` — adaptive mixed practice
- `/piyo:vocab` — drill your Anki words
- `/piyo:progress` — see your stats""",
    "opening": """# 🔄 Today's Spaced Repetition Review

{greeting in target language} Time to review items your brain is about to forget. This keeps everything fresh. 🧠

**Items Due Today:** {count}
**Estimated Time:** ~{minutes} min

Why review? Spaced repetition prevents forgetting, moves items into long-term memory, and builds automaticity.

**Ready? Let's start!** 💪""",
    "item": """## Review {N}/{total} — {🔴 critical / 🟡 high / 🟢 medium}
**Type:** {category: grammar, particles, word choice… — never the item's label before they answer}
**Last reviewed:** {X} days ago
**Current mastery:** {★ stars, 0-5}

{exercise}

**Type your answer:**""",
    "pulse": """## Progress Update

**Reviewed:** {N}/{total}
**Accuracy:** {percent}%
**Time Remaining:** ~{min} min

Keep going! 💪""",
    "summary": """## 🎉 Review Session Complete!

**Reviewed:** {count}
**Accuracy:** {percent}%
**Time:** {min} min

### Breakdown
**Mastered (no mistakes):** {count} — won't appear again for a while 🎉
**Good (minor slips):** {count} — next in {X} days
**Need more practice:** {count} — tomorrow again

### Next Review Schedule
- Tomorrow: {count}
- This week: {count}
- Next week: {count}

**Streak:** 🔥 {X} {day/days} 🔥

**Tip:** {one line of advice based on accuracy}

{target-language well done}! 🌟""",
}

MIX = {"item": """## Exercise {N}: {step: Warm-up, Drill 1, Drill 2, Task}

{exercise}

**Type your answer:**"""}

# A kind's screens: what its brief carries (every kind closes with its summary, or SESSION_COMPLETE)
BY_KIND = {"write": WRITING, "chat": SPEAKING, "reading": READING, "passage": READING, "recognize": VOCABULARY, "cloze": VOCABULARY,
           "produce": VOCABULARY, "review": REVIEW, "workout": MIX}
SKIP = {"recognize": ("produce", "cloze"), "cloze": ("recognize", "produce"), "produce": ("recognize", "cloze")}

RULE = ("Lay the round out on these `screens` (Fluent's), every time the same: the same headings, bold labels, "
        "emoji and order, the {…} filled in; labels as written, what you write in them in the language you explain "
        "in. They set the look only: the rules above decide what goes in. Close with the summary screen.")


def screens(kind, language):
    """The screens of a kind's round, its target language named."""
    found = BY_KIND.get(kind, {})
    out = {key: text for key, text in found.items() if key not in SKIP.get(kind, ())}
    if kind == "workout" or "summary" not in out:
        out["summary"] = SESSION_COMPLETE
    if kind not in ("write", "chat", "reading"):
        out.setdefault("feedback", FEEDBACK)
    name = NAMES.get(language, NAMES["ja"])
    return {key: text.replace("{target_language}", name) for key, text in out.items()}


def summary(kind, language):
    return screens(kind, language)["summary"]


DASHBOARD = """# 📊 {name}'s {target_language} Learning Dashboard

**Last Updated:** {today}

---

## 🎯 Overview

**Current Level:** {level}
**Target Level:** {target_level}
**Days Studying:** {days_practised} (since {first_practised})
**Current Streak:** 🔥 {streak} {day/days} {streak message}
**Total Sessions:** {rounds}
**Total Study Time:** {minutes this week} minutes this week

---

## 💪 Skills Mastery

### Writing ✍️
**Level:** {n}/5 {★★★☆☆}
**Accuracy:** {percent}%
**Last Practiced:** {date or never}

### Speaking 🗣️
(the same, for conversation)

### Vocabulary 📚
(the same, for recognition and output; the words themselves live in Anki)

### Reading 👀
(the same; Listening 🎧 and Review 🔄 after it when practised)

---

## 📈 Progress Trends

### Accuracy Over Time
{an ASCII bar per week from accuracy}

### This Week's Summary
- **Minutes:** {this_week}
- **Accuracy:** {percent}%
- **Skills Practiced:** {list}

---

## 🎯 Focus Areas

### 🔴 Critical (Needs Urgent Attention)
{the most frequent patterns}

### 🟡 Working On (Making Progress)
{patterns with fewer_lately, or fewer mistakes}

### 🟢 Strong (Almost Mastered)
{strengths lately}

---

## 🔄 Spaced Repetition Status

**Items Due Today:** {count}
**Items Due This Week:** {count}
**Items Mastered:** {count}

---

## 🏆 Achievements Unlocked

{earned, then 🔒 locked}"""
