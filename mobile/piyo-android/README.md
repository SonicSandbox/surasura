# Piyo ぴよ for Android

A small companion app to Surasura: it plays practice packs that Surasura makes on the PC, fully offline, and gives
the results back to the PC. It is not a phone version of Surasura.

Status: phase 0, the app's frame. Nothing to play yet.

## Build

Needs JDK 17 or newer and the Android SDK (`ANDROID_HOME`, or `sdk.dir` in `local.properties`).

```
./gradlew :app:testDebugUnitTest :app:lintDebug :app:assembleDebug
./gradlew :app:installDebug        # to a phone with USB debugging on
```

## Rules

- No permissions at all, the network included: Piyo works offline by construction.
- Every colour is a Surasura token, written once in `ui/PiyoTokens.kt`.
- Every label lives in `res/values/strings.xml`; none depends on the study language.

`AppRulesTest` checks these.
