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
# wow: five or more in a row, a quick run up to a bright ringing chord (G4 C5 E5 G5, then C6 E6 G6)
make sound_wow 1.9 0.17 "$(note 0 392 9)+$(note 0.07 523.25 9)+$(note 0.14 659.25 9)+$(note 0.21 783.99 9)+$(note 0.32 1046.5 2.6)+$(note 0.34 1318.5 2.6)+$(note 0.36 1568 2.4)+0.5*$(note 0.5 2093 4)"
# round end: an arpeggio up to C6 with a longer tail
make sound_round_end 1.4 0.26 "$(note 0 523.25 5)+$(note 0.1 659.25 5)+$(note 0.2 783.99 4.5)+$(note 0.3 1046.5 3.5)"

# sweep START FROM TO LENGTH: a short whistle that bends from one pitch to another
sweep() {
  printf '(between(t,%s,%s)*sin(PI*(t-%s)/%s)*(sin(2*PI*(%s*(t-%s)+(%s-%s)*(t-%s)*(t-%s)/(2*%s)))+0.12*sin(4*PI*(%s*(t-%s)+(%s-%s)*(t-%s)*(t-%s)/(2*%s)))))' \
    "$1" "$(awk "BEGIN{print $1 + $4}")" "$1" "$4" "$2" "$1" "$3" "$2" "$1" "$1" "$4" "$2" "$1" "$3" "$2" "$1" "$1" "$4"
}

# pop: a soft drop of water, for a round that opens
make sound_pop 0.18 0.30 "$(sweep 0 420 980 0.09)"
# chirp: Piyo, two quick whistles
make sound_chirp 0.32 0.20 "$(sweep 0 2100 3000 0.08)+$(sweep 0.12 2300 3500 0.12)"
# run: the road lighting up, five notes of the five-note scale from C5
make sound_run 1.0 0.20 "$(note 0 523.25 9)+$(note 0.09 587.33 9)+$(note 0.18 659.25 9)+$(note 0.27 783.99 9)+$(note 0.36 880 6)"
# bell: one star (A5); the app bends it up and down the scale
make sound_bell 1.1 0.20 "$(note 0 880 5)+0.35*$(note 0 2637 11)"
# chord: every star lit, or every day ready (C5 E5 G5 C6 E6, spread a little)
make sound_chord 2.2 0.13 "$(note 0 523.25 2.2)+$(note 0.04 659.25 2.2)+$(note 0.08 783.99 2.2)+$(note 0.12 1046.5 2)+$(note 0.2 1318.5 1.9)"
# go: yes to making days again, two notes up (G4, D5)
make sound_go 0.6 0.26 "$(note 0 392 9)+$(note 0.1 587.33 6)"
# low: a warning, one round low note (D4)
make sound_low 0.6 0.24 "$(note 0 293.66 6)"
