# SimpleInk for Android

Native Kotlin + Jetpack Compose + Material 3 port of SimpleInk iOS, featuring **Sign in with Google** as the sole authentication method, instant frame-0 cached library launch, automatic Light & Dark mode, and a zero-input Android Share Sheet with live ink-drawing cover animation.

## Build & Install

```bash
cd android
./gradlew assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

## Google Sign-In OAuth Setup (One-Time in GCP)

Android Credential Manager (`GetSignInWithGoogleOption`) requires two OAuth 2.0 Client IDs in the same Google Cloud project (`gen-lang-client-0352763467`):

1. **Android OAuth Client ID:**
   - Package name: `com.hridayc.simpleink`
   - SHA-1 fingerprint: run `keytool -list -v -keystore ~/.android/debug.keystore -alias androiddebugkey -storepass android -keypass android | grep SHA1` (and your Play App Signing SHA-1 for release).
2. **Web Application OAuth Client ID:**
   - Copy the **Web Client ID** into `android/gradle.properties` as `SIMPLEINK_GOOGLE_WEB_CLIENT_ID=<web-client-id>`.
   - Append that Web Client ID to Cloud Run's `GOOGLE_OAUTH_CLIENT_ID` env var (comma-separated alongside the iOS Client ID):
     ```bash
     gcloud run services update send-to-kindle \
       --region us-west1 --project gen-lang-client-0352763467 \
       --update-env-vars "GOOGLE_OAUTH_CLIENT_ID=<ios-client-id>,<web-client-id>"
     ```
