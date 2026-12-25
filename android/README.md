# LocationBridge Android source

`MockLocationService.java` is a dependency-free Android service. It accepts ADB
string extras named `longitude`, `latitude`, and `accuracy`, registers test GPS
and network providers, and publishes the same location once per second.

Required Android SDK components:

- `platforms;android-35`
- `build-tools;35.0.0`
- JDK 17

The packaged `../bin/LocationBridge.apk` was built with:

1. `javac -source 8 -target 8` against `android.jar`.
2. `aapt2 link` with min SDK 26 and target SDK 28.
3. `d8 --release --min-api 26`.
4. `zipalign -f 4`.
5. `apksigner sign` using a project-local debug key.

The app has no launcher Activity intentionally. ADB prepares its AppOp, then
the PC controller starts `MockLocationService` as a foreground service.
