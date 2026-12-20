#!/usr/bin/env sh
# Makes the app's short feedback sounds from plain sine tones (no recorded or third-party audio), into
# app/src/main/res/raw as mono Ogg Vorbis. Needs ffmpeg. Run from mobile/piyo-android: sh tools/make_sounds.sh
set -e
out=app/src/main/res/raw
mkdir -p "$out"

# note START FREQ DECAY: a soft bell (a sine and a quiet octave, a 5 ms attack, an exponential tail)
note() {
  printf '(gte(t,%s)*min(1,(t-%s)*200)*exp(-(t-%s)*%s)*(sin(2*PI*%s*(t-%s))+0.18*sin(4*PI*%s*(t-%s))))' \
    "$1" "$1" "$1" "$3" "$2" "$1" "$2" "$1"
}

make() { # NAME SECONDS VOLUME EXPRESSION
  ffmpeg -hide_banner -loglevel error -y -f lavfi -i "aevalsrc='$3*($4)':s=44100:d=$2" \
    -af "afade=t=out:st=$(awk "BEGIN{print $2 - 0.05}"):d=0.05" -ac 1 -c:a libvorbis -q:a 4 "$out/$1.ogg"
}

# right: two rising notes (E5, B5)
make sound_right 0.6 0.32 "$(note 0 659.25 9)+$(note 0.09 987.77 7)"
# miss: one low, soft note (A3), never harsh
make sound_miss 0.4 0.22 "$(note 0 220 10)"
# streak: three quick rising notes (C6, E6, G6)
make sound_streak 0.7 0.26 "$(note 0 1046.5 9)+$(note 0.07 1318.5 9)+$(note 0.14 1568 7)"
# round end: an arpeggio up to C6 with a longer tail
make sound_round_end 1.4 0.26 "$(note 0 523.25 5)+$(note 0.1 659.25 5)+$(note 0.2 783.99 4.5)+$(note 0.3 1046.5 3.5)"
