#!/usr/bin/env bash
# Vanilla automation only: no multiplayer listener, accounts, or downloaded plugins.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
java_home=$(realpath -- "$1")
bundle=$(realpath -- "$2")
work=$(mkdir -- "$3" && realpath -- "$3")
printf '%s  %s\n' 20079a472e74225dc17f924ae69eb7710b372f58 "$bundle" | sha1sum -c
cd "$work"
unzip -oq "$bundle" 'META-INF/versions/*' 'META-INF/libraries/*'
mkdir classes
python3 "$here/make_test_pack.py" packs
classpath="META-INF/versions/26.4.1/server-26.4.1.jar:$(find META-INF/libraries -name '*.jar' | LC_ALL=C sort | paste -sd:)"
"$java_home/bin/javac" -cp "$classpath" -d classes "$here/FarmlandOracle.java"
"$java_home/bin/java" -Xmx660m -cp "classes:$classpath" FarmlandOracle \
  --tests 'dirtmc:*' --packs packs --universe world --report vanilla-26.4.1-farmland.xml
