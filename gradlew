#!/bin/sh
# Bootstrap do Gradle: usa o wrapper oficial se existir; caso contrário baixa o Gradle 8.11.1.
set -e
GRADLE_VERSION="8.11.1"
DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$DIR/gradle/wrapper/gradle-wrapper.jar" ]; then
  exec java -classpath "$DIR/gradle/wrapper/gradle-wrapper.jar" org.gradle.wrapper.GradleWrapperMain "$@"
fi
CACHE="${GRADLE_BOOTSTRAP_DIR:-$HOME/.cache/tikmusic-gradle}"
GRADLE_HOME="$CACHE/gradle-$GRADLE_VERSION"
if [ ! -x "$GRADLE_HOME/bin/gradle" ]; then
  mkdir -p "$CACHE"
  ZIP="$CACHE/gradle-$GRADLE_VERSION-bin.zip"
  URL="https://services.gradle.org/distributions/gradle-$GRADLE_VERSION-bin.zip"
  if command -v curl >/dev/null 2>&1; then curl -fsSL "$URL" -o "$ZIP"; else wget -q "$URL" -O "$ZIP"; fi
  unzip -q -o "$ZIP" -d "$CACHE"
  rm -f "$ZIP"
fi
exec "$GRADLE_HOME/bin/gradle" -p "$DIR" "$@"
