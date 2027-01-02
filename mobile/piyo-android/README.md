# Piyo ぴよ for Android

A small companion app to Surasura: it plays practice packs that Surasura makes on the PC, fully offline, and gives
the results back to the PC. It is not a phone version of Surasura.

Status: phase 3, the pack player: choice, cloze, dictation and scene rounds from a `.piyo` pack, results shared as
a `.piyoresults` file. The formats are in `docs/formats.md`.

Feedback: each answer gets a badge (right, a miss, a run of 3, 5, 8… right first time), a short sound and a light
buzz; a round's end shows what it earned. The sounds are plain tones made by `tools/make_sounds.sh` (no recorded or
third-party audio); they stay quiet with the in-app switch off or the phone on silent, and the motion follows the
phone's animation setting. The buzz needs no permission.

Bluetooth headphones sleep when nothing plays, and the start of the next line is lost while they wake. So while a round
is open on the screen the app plays a noise too low to hear, over Bluetooth only (`audio/Awake.kt`), and the round's
first line waits until they have woken. The delay Bluetooth itself has stays.

## Online tutor (optional)

Off by default. The learner turns it on under Tutor and pastes their own Anthropic API key; usage is billed to their
Anthropic account. The key is kept encrypted with the Android Keystore, never backed up, and can be removed at any
time. The learner picks the model (Sonnet 5.6 by default; Opus 5.6; Haiku 5.5), with a warning that cheaper models
are more often wrong. A request sends only the exercise, the learner's answer, the round's words and the pack's
`learner` line, never Anki cards or the library. Everything the tutor says is marked "AI, unchecked" and kept with the
round's results, and Surasura on the PC checks it all again when the results come back.

## Build

Needs JDK 17 or newer and the Android SDK (`ANDROID_HOME`, or `sdk.dir` in `local.properties`).

```
./gradlew :app:testDebugUnitTest :app:lintDebug :app:assembleDebug
./gradlew :app:installDebug        # to a phone with USB debugging on
```

## Rules

- One permission, the network, used to link to Surasura on the local network (`docs/sync.md`) and, only when the
  learner turns it on, by the online tutor. Playing never needs it; plain HTTP is refused, and on the local network
  only Surasura's own pinned certificate is trusted.
- Every colour is a Surasura token, written once in `ui/PiyoTokens.kt`.
- Every label lives in `res/values/strings.xml`; none depends on the study language.

`AppRulesTest` checks these.
