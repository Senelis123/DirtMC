#!/usr/bin/env bash
# Vanilla automation only: no multiplayer listener, accounts, or downloaded plugins.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
java_home=$(realpath -- "$1")
bundle=$(realpath -- "$2")
case "${4:-farmland}" in
  farmland) suite=farmland; oracle=FarmlandOracle ;;
  tripwire) suite=tripwire; oracle=TripwireOracle ;;
  shulker) suite=shulker; oracle=ShulkerOracle ;;
  cushion) suite=cushion; oracle=CushionOracle ;;
  armor_stand) suite=armor_stand; oracle=ArmorStandOracle ;;
  painting) suite=painting; oracle=PaintingOracle ;;
  vault) suite=vault; oracle=VaultOracle ;;
  sculk_catalyst) suite=sculk_catalyst; oracle=SculkCatalystOracle ;;
  stand_equipment) suite=stand_equipment; oracle=ArmorStandEquipmentOracle ;;
  *) printf 'Unknown oracle: %s\n' "$4" >&2; exit 2 ;;
esac
work=$(mkdir -- "$3" && realpath -- "$3")
printf '%s  %s\n' 20079a472e74225dc17f924ae69eb7710b372f58 "$bundle" | sha1sum -c
cd "$work"
unzip -oq "$bundle" 'META-INF/versions/*' 'META-INF/libraries/*'
mkdir classes
python3 "$here/make_armor_stand_equipment_pack.py" packs --suite "$suite"
classpath="META-INF/versions/26.4.1/server-26.4.1.jar:$(find META-INF/libraries -name '*.jar' | LC_ALL=C sort | paste -sd:)"
"$java_home/bin/javac" -cp "$classpath" -d classes "$here/$oracle.java"
"$java_home/bin/java" -Xmx660m -cp "classes:$classpath" "$oracle" \
  --tests 'dirtmc:*' --packs packs --universe world --report "vanilla-26.4.1-$suite.xml"
