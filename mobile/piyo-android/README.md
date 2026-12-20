# Piyo ぴよ for Android

A small companion app to Surasura: it plays practice packs that Surasura makes on the PC, fully offline, and gives
the results back to the PC. It is not a phone version of Surasura.

Status: phase 3, the pack player: choice, cloze, dictation and scene rounds from a `.piyo` pack, results shared as
a `.piyoresults` file. The formats are in `docs/formats.md`.

Feedback: each answer gets a badge (right, a miss, a run of 3, 5, 8… right first time), a short sound and a light
buzz; a round's end shows what it earned. The sounds are plain tones made by `tools/make_sounds.sh` (no recorded or
third-party audio); they stay quiet with the in-app switch off or the phone on silent, and the motion follows the
phone's animation setting. The buzz needs no permission.

## Build

Needs JDK 17 or newer and the Android SDK (`ANDROID_HOME`, or `sdk.dir` in `local.properties`).

```
./gradlew :app:testDebugUnitTest :app:lintDebug :app:assembleDebug
./gradlew :app:installDebug        # to a phone with USB debugging on
```

## Rules

- One permission, the network, used only to link to Surasura on the local network (`docs/sync.md`). Playing
  never needs it; plain HTTP is refused, and only Surasura's own pinned certificate is trusted.
- Every colour is a Surasura token, written once in `ui/PiyoTokens.kt`.
- Every label lives in `res/values/strings.xml`; none depends on the study language.

`AppRulesTest` checks these.
