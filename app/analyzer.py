import os
import sys

# Ensure package root is in sys.path
if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Run as a script (`python app/analyzer.py`: the window's Generate from source, the benches), the run is the ONE
# imported module's, as the frozen app's `analyzer` verb runs it. This file's body run as `__main__` was a second copy
# beside `app.analyzer`, which names.py and the token store import: their JoinedWord was not its own, so a known
# katakana name's pieces were never marked known (ENTRY-ONCE, 3.0.21). Before the body, so it never runs twice.
if __name__ == "__main__":
    from app import analyzer as _one
    sys.exit(_one.main() or 0)

import json
import re
import csv
import hashlib
import numbers
import shutil
import threading
import time
import unicodedata
# Heavy libraries are imported LAZILY (inside the tokenizer classes / extract_text / main), NOT at
# module top. `jieba` alone costs ~0.17s to import, `fugashi` loads for Japanese, `pysrt` only for
# .srt files; pandas not at all (E-WRITE: the two lists are the csv module's, `write_rows`).
# Consequences: a "nothing changed" skip builds no tokenizer and writes no CSV, so it imports NONE of
# them; a Japanese run never loads jieba; a Chinese run never loads fugashi. (Python caches imports,
# so the repeated `import` inside a method is a cheap dict lookup.)
import bisect
from collections import defaultdict, Counter, namedtuple
from itertools import accumulate, chain, compress, repeat
from operator import attrgetter, eq, itemgetter, methodcaller
from datetime import datetime
import abc

from app.path_utils import (get_user_file, get_resource, get_data_path, get_user_files_path,
                            is_content_file, infer_source_type, library_available, library_path, list_reader,
                            read_source_marker, read_text, report_name, SUBTITLE_EXTENSIONS)
from app import settings_manager
from app import word_selection
from app import modality
from app import zh_script   # cheap: its tables decode only on the first conversion
from app import names       # cheap: its tables decode only when a Japanese word is first read
from app import song_lines  # pure: the songs left out of the counts (§ Songs out of the counts)
from app.batch_gc import without_cycle_collection
from app import child_io
from app.unicode_ranges import HAN, KANA, KANA_LETTERS
from app import plan_rules  # the rules a Generate and the fast re-plan share (Orth / Forms, the progressive pass)
from app import sentence_cover   # Coverage % by sentences (COVERAGE-SENT): pure, numpy handed in
from app import walk_core    # the walk, a batch of files at a time: numpy taken from the walk it is given

# Default Weights (Overwritten by settings.json if present)
WEIGHT_HIGH = 10
WEIGHT_LOW = 5
WEIGHT_GOAL = 2

# Filters
SKIP_SINGLE_CHARS = True
MIN_FREQ = 0  # Hide words with frequency <= MIN_FREQ
SANITIZE_JA = False # Strip -suffixes for Japanese
ONLY_I_PLUS_ONE = False
# Give the last example slot to a sentence you can hear, when none of the chosen ones came
# with audio. Off by default; set from --ensure-audio-example.
ENSURE_AUDIO_EXAMPLE = False

# BUMP THIS whenever a change alters what a run OUTPUTS for unchanged inputs — new/renamed CSV
# columns, different sentence selection, different scoring. It feeds the run-signature, so a bump
# invalidates every stored signature and forces a real re-run.
#
# Without it the signature's only engine component is `__version__`, which moves once per RELEASE:
# during development (and for any hotfix shipped without a version bump) identical inputs matched the
# stored signature and the analyzer served the OLD report from before the change.
# 10: Japanese words are keyed by the lemma's reading (UniDic lForm) — one row per word, however it
#     is conjugated (JapaneseTokenizer.tokenize_sentences).
# 11: library_frequency.json is written on every run and carries each word's first file, score and
#     spelling (Junban places a mined word below the list's cut-off where the journey meets it).
# 12: a Japanese example sentence loses a leading verse number (「13そこで…」 -> 「そこで…」,
#     strip_verse_number) — never a counted number (「3人で」, 「5番目」).
# 13: words keep their prefixes and suffixes — 不自然, 新幹線, 可能性 are one word each (join_affixes);
#     one you can read through its known word (利用者, 利用 known) scores half and is no unknown in a
#     sentence (U9).
# 14: the join table's お / ご words are decided once per word, however UniDic tags each spelling
#     (おやすみ, ご存知 / ご存じ); さ after a な-word and a prefix after a number stay apart (複雑さ, 三大祭り);
#     a Chinese run reads no Japanese spoken ranks, so no 文 badge on 描写. Still 2.3: one re-analysis with 13.
# 15: the parsing fixes (2026-09-27): every file read in its own encoding; subtitle markup
#     stripped but not its letters, and each format's own conventions honoured (headers, SDH cues, Aozora ruby,
#     scripture apparatus); sentences end per UAX #29 and the file's timing; the tagger reads NFKC (ﾅｲﾌ is ナイフ);
#     numbers and symbols are no words; Han by Unicode's own ranges; a hiragana list line names its word.
# 16: names stay whole (app/names.py) — a katakana name no dictionary lists, a katakana run the library keeps using
#     as one, and a JMnedict person name the library holds 3+ times are one word each, every switch in Settings.
#     Still 2.4: one re-analysis with 15.
# 17: a word stretched with a wave dash or a long mark is that word (すご～い is 凄い) and 𠮟 is 叱; quotations in a row
#     taken by what follows are one sentence, and a comma after closing marks continues it; a Chinese caption's line
#     break joins; broadcast captions part by speaker colour; a known-word entry is cut at a space only when no
#     Japanese follows, and KnownWord.json's IGNORED entries are ignored; a card field is its one word, a する or
#     copula form goes to its word, a kanji card read alone as one word is placed without asking. Still 2.4.
# 18: words made of words are one word (上層部, 一生懸命, 二十歳, 走り出す) and take their affixes (同性愛者); a sound
#     word + と is its word, shown with と (ドキッと); お守り and お帰り are words of their own; laughter in katakana
#     stays in pieces (アッハハ). A compound you can read through words you know sits lower and is no unknown; a rare
#     compound counts toward its parts. Still 2.4: one re-analysis with 15, 16 and 17.
# 19: a card with a polite お / ご, a plural (たち, ら, ども) or a noun-making さ / み on it is its word — 順, the "In
#     Anki" mark, パターン and 例文 read お部屋 as 部屋, 俺たち as 俺 and 優しさ as 優しい, as the list always has; an
#     お / ご word you can read through its word (お茶 through 茶) sits lower and is no unknown. Still 2.4: one
#     re-analysis with 15–18.
# 20: a story's own kanji words that the library keeps using as one are one word (logic.names_work_terms);
#     auto-generated captions don't count toward them. A katakana word the lists hold but no dictionary join makes
#     is one word, and a katakana name no longer takes the head of a word written on in hiragana. Still 2.4: one
#     re-analysis with 15–19.
# 21: a word general text writes as words, though the tagger reads it otherwise alone, is one word (出来損ない, 通行止め,
#     郵便受け), and a verb's stem may stand in a noun the dictionaries mark (立ち位置, 待ち時間, 見間違い) — so a card's
#     word alone is that noun too (出来損ない, not 出来る + 損なう). Still 2.4: one re-analysis with 15–20.
# 22: the dictionary decides whether a card is the word it is read as — a card JMdict gives an entry of its own (心する,
#     一気に, 揚げる, the noun 集い in the verb 集う's spellings) is a word of its own in 順, the "In Anki" mark, パターン
#     and 例文, never that word's row, known status, lines or sentences. Still 2.4: one re-analysis with 15–21.
# 23: sounds and dashes — two fillers the tagger cut out of one interjection are that word (まあ, ああ～, いえ), a sound
#     said three times or more that the dictionary doesn't know is the sound word said twice (ハァハァハァ is はあはあ),
#     a dash drawn out inside a word is a stretch (ザ─────ック, お母さ───ん), a dash is never a word (－ read as から),
#     and the next line's opening bracket glued to a full stop opens the next sentence (｡｢). Still 2.4: one re-analysis
#     with 15–22.
# 24: idioms and set phrases get rows of their own (logic.phrase_rows: 気がする, 腑に落ちる, もしかしたら) — a phrase whose
#     words you know sits lower, one waiting for a new word sorts after it; a word that lives only inside a phrase
#     (手っ取り) gives it its uses; a word's example sentences without a new phrase come first. Still 2.4: one
#     re-analysis with 15–23.
# 25: one-kanji dictionary words are list words (手, 目, 顔, こと, もの — app/one_kanji_data.py), counted where they
#     stand on their own (not 斬 in 斬魄刀, not 年 in 三年); a one-character word the list can never offer (は, スバル
#     read as 昴) keeps no sentence from i+1 and counts as nothing to learn in a file; each file names its one-kanji
#     words the list can't offer. Still 2.4: one re-analysis with 15–24.
# 26: Chinese reads like Chinese — …… and ；no longer end a sentence; Traditional text read as-is is cut through
#     Simplified (為什麼 one word, spelled as written); only jieba's dictionary makes a word (他来 is 他 + 来; a guessed
#     name led by a surname is kept); a jieba phrase CC-CEDICT doesn't list is its words (吃了饭 is 吃 + 了 + 饭, a count
#     its number and measure word: 一个 is 一 + 个); a number is no word; a doubled form is its word (开开心心 is 开心);
#     Traditional is written in Taiwan's standard characters (吃飯, 裡面); 著急 is read as 着急 where CC-CEDICT pairs
#     them; a Chinese card's field is its one word (学习 (xuéxí) is 学习; 认真地 认真, 吃了 吃). Still 2.4: one
#     re-analysis with 15–25.
# 27: words the tagger cuts at their grammar are the dictionary's words — a verb + its negative or causative JMdict's
#     editors list (くだらない, つまらない, 知らせる, 思わず; すまない only in kana) and a word + particles it lists as
#     an adverb or a conjunction (いつも, ちなみに, どうにか, a clause's でも), each counted as itself; a pronoun + a
#     suffix the lists carry is one word (何様, 俺様, お前さん — logic.pronoun_bases); a katakana word stretched inside
#     that is no word with its one ー is read without the stretch where that is a word (バイバ～イ is バイバイ); a
#     pre-noun phrase usually written in kana counts only written in kana (そういった). Still 2.4: one re-analysis
#     with 15–26.
# 28: a sound word said with と and without (one row) shows its と form when JMdict lists the word with its と
#     (ドキッと, ぐっと, はっと — _display_orth), so the list and the cards made from it write it as dictionaries do.
#     Still 2.4: one re-analysis with 15–27.
# 29: a one-kanji word right after a number's counter written in kanji is a piece of the count — the 目 of ２時間目
#     'second period', the 前 of 三週間前 — no use of 目 'eye' (_bound_at). Still 2.4: one re-analysis with 15–28.
# 30: the idiom data is rebuilt: a dictionary spelling the tokenizer reads as other words keys no phrase — 彼の方 'that
#     person' read 彼 'he' + の + 方 counted every 彼のほう 'his side', 口の端 'gossip' every corner of a mouth
#     (scripts/build_phrase_data.py, R6). Still 2.4: one re-analysis with 15–29.
# 31: Japanese TV captions are read through the caption cleaner (app/caption_clean.py, P1.3 row 1.3.2, ✅ G1.3-11 and
#     P1.3-1 a): a word's reading written as a small-type row of its own is no line and no words (its kana counted as
#     words before) — the list reads the lines Connect's pick and Anki Miner read. The release after 2.5: one re-analysis, with SCHEMA_VERSION 20.
# 32: the 3.0 batch (S4.0): a word a frequency list names twice keeps its commoner rank in every list, as a Chinese one
#     read in another script did (a Japanese list names 方 as かた and as ほう: as common as its commoner row, never its
#     last — load_yomitan_frequency_list), so its frequency tier (the report's G-n badge) can move; a library holding a missing item lists it from its cached
#     words (E2.2 K2). No tokenizing changed: SCHEMA_VERSION stays 20. 3.0: one re-analysis with 31.
# 33: Finished content is reference (W-1b): its names are the name tables' evidence, as a watched episode's are, so a
#     name met in a finished show stays whole in the episodes ahead — a library holding Finished content can list its
#     words differently with nothing changed in it. Never counted, as before. The token store moves its rows from kept
#     to set aside in place, nothing tokenized: SCHEMA_VERSION stays 20. 3.0: one re-analysis with 31–32.
# 34: A known sentence's set phrases are known (Sonic, alpha 9 try): a known entry that is a sentence — a sentence field
#     synced from Anki — marks the set phrases Generate finds in it known, as it marks its words, so 気がする leaves the
#     list of a learner whose cards' sentences hold it (load_known_words). No tokenizing changed: SCHEMA_VERSION stays
#     20; the known-words cache reads every KnownWord.json again (its key holds the finder: Store._known_key). 3.0: one
#     re-analysis with 31–33.
# 35: Context 1 is always the sentence the learner first meets the word in, outside *Only i+1* (Sonic 2026-11-06): it
#     was pinned only when the pick reached it, and the pick stops after enough clean sentences, so for 1–8 % of words
#     another sentence stood in (航空's first sentence lost to a later one). The first sentence is now looked at first.
#     *Only i+1* is unchanged. No tokenizing changed: SCHEMA_VERSION stays 20. 3.0, with 31–34.
# 36: a sentence that opens with a written number keeps it (strip_verse_number): 20,000人 was shown as ,000人 and
#     １．５倍 as ．５倍 — UniDic tags "," a 記号 and "．" a noun, neither the punctuation that kept a number. The
#     verse numbers (「13そこで…」) still go, and so does one before a fullwidth space (「13　そこで…」 kept its number:
#     the space was read as punctuation). Only the sentence shown changes: SCHEMA_VERSION stays 20. 3.0, with 31–35.
# 37: Example sentences no longer hang on the order (F7, RP-11; Sonic 2026-11-06 "build it with the new version only.
#     60 is fine."): each row's shortlist is 60 sentences ranked by the whole library's counts and a hash of the text,
#     at most 2 from one file unless the spread can't fill it; what the learner watched is a source (up to 15 a row:
#     set-aside watched episodes, then Finished, the newest first); each row's first sentence in every file is kept,
#     and those of the 10 files after its first meeting are candidates too; the pick (one rule with the plan engine:
#     plan_rules.ContextPicker) weighs every candidate and, among equals, takes the watched lines first, then
#     recency, then the nearest file. Every learner's sentences change once. No tokenizing changed: SCHEMA_VERSION
#     stays 20. 3.0, with 31–36.
# 38: grammar and Kansai (Sonic 2026-11-07): a grammar expression JMdict lists (かもしれない, として, について, という,
#     でなければならない — scripts/build_phrase_data.py's RG) is a row of its own, learned as one unit, the way a set
#     phrase is, and marked as grammar (Connect sends it only while "Send grammar words" is on); the word inside it gives
#     its use there to the row (知れる in かもしれない; 気心が知れる is still 知れる's). Kansai forms read as Kansai
#     (§ Kansai): やってへん counts やる and the ending — never 辺 —, 来えへん 来る, ちゃう 違う, and JMdict's Kansai
#     words the tagger can't read are words (あかん, おかん — app/kansai_data.py). SCHEMA_VERSION 21: every file is
#     tokenized again. 3.0, with 31–37.
# 39: Words the lists carry that the part tests left in pieces are one word: a pronoun is a compound's part (私生活 =
#     私 + 生活), and a verb's stem carries a suffix that makes a noun of it (言い方 = 言い + 方, 書き手); one that makes an
#     adjective or a verb of it stays the verb with its grammar (読み + やすい). The reference data is rebuilt (+279
#     affix joins, +149 compounds): SCHEMA_VERSION 22. 3.0, with 31–38.
# 40: a subtitle line shown again is one line (shown_again; SPEC card-lines rule 5, Sonic 2026-11-09 "Yes build it"):
#     the same text as cues back to back, each starting as the one before ends (streaming subtitles showing a line
#     through another speaker's), or drawn twice at one time (an .ass layer) was read two or three times — its words
#     counted again, its sentence again. It is read once; the cue reader keeps the copy, not counted (cues.Cue.repeats),
#     so the file's cues and their order stay Anki Miner's. SCHEMA_VERSION 23: every subtitle is tokenized again. 3.0,
#     with 31–39.
# 41: A set phrase shows the spelling and the reading the library uses. A phrase ending in a form of its own is that
#     form whatever its last word (ごめんなさい, never ごめんなさる; ざまあみろ; だけじゃない is no だけでなく, 何にする no
#     何にせよ), and its Orth keeps the voicing the text gives its last word (いつもどおり, not いつもとおり) —
#     phrases.MATCHER_VERSION 6. Phrase rows gain `Kana`, the reading of the spelling shown (いい感じ イイカンジ beside
#     the row's ヨイカンジ; plan_rules.display_reading), shown by the journey; the row stays (Word, Reading). The plan
#     carries each phrase row's dictionary spelling: PLAN_FORMAT 4. 3.0, with 31–40.
# 42: a word the tagger doesn't know, cut at a kanji it does (§ Words the tagger doesn't know): an unknown word of two
#     kanji or more and the one-kanji nouns / な-words touching it are one word — 犍陀多 was 犍陀 + 多 and 犍陀 topped the
#     Japanese sample's list. SCHEMA_VERSION 24. 3.0.x.
# 43: sounds are no words (§ Sounds are no words): a filler, an interjection of one mora said alone or cut short (ほっ,
#     なっ, え？) or a laugh (えへへ, ふふっ) standing on its own is no use, no row and no card. SCHEMA_VERSION 25.
# 44: a transcript's groups in parentheses are no speech (_TRANSCRIPT_GROUP_RE: SUB-PARENS, widened): a Netflix
#     transcript's speaker labels and sound notes no longer count as words, nor the speakers' names once per line they
#     speak. SCHEMA_VERSION 26. 3.0.17.
# 45: a show's own name clues (names § A show's own name clues): in a file, a run its speaker labels or the readings
#     it gives spell is ONE person's name, keyed by its reading (爽子 サワコ, not 爽 + 子; 平野 ヒラノ, not 'plain'), and
#     a reading + ちん or っち is a nickname (やのちん); name_data gains SHOW_NAMES. SCHEMA_VERSION 27. 3.0.17.
# 46: a show's opening and ending songs are out of the counts while logic.count_song_lyrics is off (the default;
#     app/song_lines.py, `songs_left_out`): an .ass event in a song style, a run of lines repeated in a quarter of a
#     title's episodes, a ♪ line that is one of them. The token store keeps each sentence's line (`lines`):
#     SCHEMA_VERSION 28. 3.0.17.
# 47: Sentences per word (logic.context.max_contexts) 0 is All (J-SET, journey v3): a row gets every sentence the list
#     keeps for it, and the list as many Context / Src columns as its widest row (plan_rules.context_limit /
#     context_columns; the plan's re-pick the same) — 0 wrote no column before. Only a list with 0 changes; no
#     tokenizing changed: SCHEMA_VERSION stays 28. 3.0.19.
# 48: a Generate writes the journey's counts beside its plan (results/plan_counts.bin, `plan_engine.CountsTable`: the
#     listed rows' uses in each file and each file's known / counted tokens, from the lines that write the plan), which
#     the journey reads instead of the plan's tables (J-CUT, the lead's ruling). The plan and the lists are unchanged;
#     SCHEMA_VERSION stays 28. 3.0.19.
# 49: the run's per-file rows name a file by its path from the data folder (E-NAMES; `path_utils.library_path`, the
#     library store's rel_path): the progressive list's `Source Path` beside `Source File`, file statistics' `Path`
#     beside `File`, the counts table's files (its format 2) — two shows' 第01集 were one file to every reader. No
#     tokenizing changed: SCHEMA_VERSION stays 28. 3.0.19.
# 50: the sentence choice is on (plan_rules.SENTENCE_TABLE 0 → 2, E-JOURNEY's flip): a Generate writes the sentence
#     table alone (results/sentences.bin, no shortlists, no first-sentence tables), the plan's format 5, and the
#     list's, the journey's and the word card's sentences are the one reader's (app/sentence_score.py), as the card's
#     are. Every token store is indexed again with each line's counts: SCHEMA_VERSION 29. 3.0.19.
# 51: two lines of a caption one character each join with nothing between them (_join_lines: a line typeset one
#     character an event read as お願い, never 御 + 願), and a one-kanji word right after a lone Latin letter is a piece
#     of the label, as after a number (_after_label: A棟's 棟 offers no むね). SCHEMA_VERSION 31. 3.0.19.
# 52: a verb's stem + つかれ in kana is 疲れる, never 突く's passive (_tsukare: 歩きつかれた is 歩き疲れる, 書きつかれた
#     書き + 疲れる), and 棟 right after a kanji or a katakana word is a piece of it (_after_a_word: 研究棟's 棟 is とう,
#     never the noun むね). SCHEMA_VERSION 32. 3.0.20.
# 53: kana つかれ with no stem before it is 疲れる where nothing before it can be what a つく verb takes (_tsukare's
#     _alone: もうつかれた, つかれた！, お前はつかれた, おつかれ is お疲れ; 嘘つかれた, 不意をつかれた, 狐につかれた keep
#     the tagger's). SCHEMA_VERSION 33.
# 54: the songs a run leaves out are out of the token store's counts too (RARITY-SONGS; KO2-D3): each counted file's
#     share kept beside the songs (Store.keep_song_counts, the store's `songs` table), so the Rarity readout, Automatic
#     rarity and Generate's floor — the library's tokens, the rare compounds, the rows that can reach the cut-off, the
#     shortlist's ranking — count what the list counts; the first pass without the store reads the songs blanked
#     (`_sentences_of`). No tokenizing changed: SCHEMA_VERSION stays 33 (a store made before gets the table at its
#     next open). 3.0.21.
# 55: a use of a longer set phrase is a use of each shorter one inside it (phrases.PhraseSet._inside: 身に余る光栄 counts
#     for 身に余る; MATCHER_VERSION 7), a word living only inside a phrase given once however many stand over it.
# 56: a studied card written in kana alone is known as the word its own sentence shows it to be (KANA-KNOWN; the rule
#     Junban and the ✓ chip read, anki_match.card_word_in_sentence): a かなう card in 兄にかないません knows 敵う, never
#     the 適う its letters read alone — the sync keeps those cards' sentences beside KnownWord.json
#     (token_index.KANA_SENTENCES_FILE; anki_sync READING_VERSION 3 reads the cards studied before once), and
#     load_known_words reads them. No tokenizing changed: SCHEMA_VERSION stays 33. 3.0.22.
# 57: a part a compound's reading doesn't say as that word gives that part nothing (KOTOBA-R5; the reference data's
#     parts table marks it, app/reference_data.py, built by scripts/build_reference_data.py said_parts): a rare 毒棘
#     (どくきょく) is one unknown, never given back to 毒 + 棘 (とげ), and counts for 毒 alone; a compound is never read
#     through such a part; a known 毒棘 makes 毒 known, never 棘. 1,916 of the table's 45,662 compounds hold one
#     (雀牌's 雀 すずめ, 外骨格's 外 そと). SCHEMA_VERSION 34. 3.0.22.
# 58: a godan verb's potential that JMdict lists as a transitive verb of its own is that verb where を is the nearest
#     case particle before it or it stands alone in the dictionary form (§ A potential that is a verb of its own:
#     顔を近づける is 近付ける, #807; a command said alone, 休めよ, stays 休む's; app/dictionary_data.py's own_verbs(),
#     from the reference data build, which also brings 歩きつかれる as 歩き疲れる's spelling); the set phrases whose verb
#     that reads after を keyed so (手を休める: app/phrase_data.py); kanji 一 + 杯 is one word 一杯, as kana いっぱい is
#     (§ Kanji 一杯: お腹一杯, 一杯飲む). SCHEMA_VERSION 35. 3.0.23.
# 59: real sentences in a transcript whose captions carry no punctuation (§ a transcript's sentences, SENTENCES-1):
#     a stretch past 100 characters with no 。！？ is cut — Japanese auto captions by grammar and the caption joins,
#     any other kind at each caption join (a comma or an arrow runs on); before, such a video read as one sentence
#     (no examples, no i+1). And two speakers in one cue — every line opening with a dash — are two sentences
#     (close_caption; the cue reader closes them the same way). SCHEMA_VERSION 36. 3.0.25.
# 60: *Known sentences* (COMPREHENSION-1): each file's sentences holding a counted word, those with no word left to
#     learn and those one word away — the report's Known Sentences (%) column, the plan line's "ks" and the counts
#     table's three arrays (COUNTS_FORMAT 3). The list and its words are unchanged; SCHEMA_VERSION unchanged (36). 3.0.25.
# 61: Chinese names (NAMES-ZH-1): a run of 2+ single characters right before 先生 / 小姐 / 女士 / 太太 / 夫人 is one
#     name (chinese_cut's `_address_names`: 阿兹克先生); a show's own names and terms the library keeps using
#     together are one word (app/names.py § Chinese, behind logic.names_zh_terms); Ignore names reads Chinese.
#     SCHEMA_VERSION 37. (59: SENTENCES-1, 60: COMPREHENSION-1.)
# 62: the Chinese cut (ZH-CUT-1): right after a number or 这 / 那 / 哪 / 几 / 每 / 某, a measure word jieba glued to
#     its noun is cut off (三本书 is 三 + 本 + 书: chinese_cut's `_guessed_names`, app/cedict_data.py's measure_nouns());
#     十分 / 非常 / 比较 … + an adjective is read as its two words, and a hand-checked list of literal verb + object
#     phrases as theirs (喝咖啡 is 喝 + 咖啡) — new rows of app/cedict_data.py's SPLITS. SCHEMA_VERSION 38.
# 63: a show's Chinese names and terms (ZH-CUT-2): a part of a run joins only from FLOOR distinct lines, never from one
#     line said again and again (记得带伞 in 100 files made 带伞 a word): each file's record keeps its runs' lines
#     (app/names.py § Chinese, "l"); and the Chinese cut's next round: a count jieba writes as one piece (十几, 三十多,
#     第三, 半) counts as a number does (`_counts`: 十几本书 is 十几 + 本 + 书), and hand-checked lists of 十分 / 比较 … +
#     a verb (十分想念) and of a verb's potential complement (看不到 is 看 + 不 + 到) are read as their words — new rows
#     of app/cedict_data.py's SPLITS. SCHEMA_VERSION 39.
# 64: KOTOBA-B — 〜たげ after a verb, before だ / です, に / の / さ, a mark, a space or the line's end, is the suffix たげ,
#     never たげる 'do for' (§ 〜たげ: 言いたげな); a sound-symbolic adverb of one mora said twice or more, cut short and
#     standing alone, is a sound (§ Sounds are no words: ぐぐっ, タタッ); the set phrases: 6-12 words now (the phrase
#     build's R3, MAX_WORDS: the proverbs the lists rank, 鴨が葱を背負って来る), a kana ending for a grammar word's kanji
#     form (しょってくる) and no grammar expression starting inside another inner phrase (それはそうとして:
#     phrases.MATCHER_VERSION 8). SCHEMA_VERSION 40.
# 66: Coverage % counts sentences (COVERAGE-SENT, 3.0.27; app/sentence_cover.py): *Choose words by › Coverage %* lists
#     words until N % of the library's sentences hold no new word (*Known sentences*' count), by the learner's
#     order — the list's Score order (*By leverage*) or episode by episode, each to N % (*As I'll meet it*); the
#     word-coverage cut is gone (a learner on it moved over once: `coverage_move`). A Coverage run's list changes
#     for unchanged args; Level and Word list runs are unchanged.
# 68 (67 is COVERAGE-SPEED's): a row break (§ A row break; KOTOBA-ROWBREAK): an ASCII space or tab before kanji,
#     katakana, でも or a cry cuts the Japanese tagger's reading, set against the glued read (焦るな␣階段 is 焦る + な,
#     ミジャ␣君 キミ); the transcript splitter reads glued. SCHEMA_VERSION 43.
# 69: a set phrase whose spelling writes an inner 無い as 〜き (亡き父, 亡き者, 完膚なきまで) is found only where the text
#     writes 〜き too, with 亡 where the spelling has it — 僕じゃない父 and 穢れ無き者 are no 亡き父 / 亡き者 (KOTOBA-29,
#     decision PHRASE-INNER-FORM; phrases.MATCHER_VERSION 9). No SCHEMA_VERSION: the token store counts phrases again.
# 70: a transcript whose header names its captions `transcribed` (a YouTube video's words heard by Anki Miner's speech
#     model at arrival, Michi-YT3) is machine-made (`AUTO_CAPTIONS`): its names never teach the library a story's
#     words — such files may exist already where #457's branch ran. SCHEMA_VERSION 44.
# 71: fansub ruby is no speech (caption_clean § Fansub ruby; KOTOBA-32): a .ja.ass that draws each kanji's reading as a
#     separate event of its line's time in a small "Furigana" style (no \fscx / \fscy) — Mushoku Tensei S2 13–24 —
#     read every reading as words (空洞くうどう gave the list くう and どう), and its one-event-a-word rows read with a
#     cut between each piece (魔法 + 陣) and the bottom row first. The readings go, and in such a file a row's pieces are
#     one text, in \pos x order, rows top first. Every other .ass reads as before (257 real files: 12 change).
#     SCHEMA_VERSION 45. Also 71 (the same release): a set phrase said in a potential or ra-nuki form is named by
#     its dictionary form (phrases.spellings: 顔を出せなかった is 顔を出す, never 顔を出せる — the list's spelling and
#     Connect's card front; phrases.MATCHER_VERSION 10).
# 72: a set phrase JMdict spells in a godan verb's imperative (安らかに眠れ 'rest in peace', あっち行け 'go away') is no
#     use where the text says that verb's potential in its own dictionary form (眠れる 'can sleep', 行ける 'can go';
#     phrases.as_potential; phrases.MATCHER_VERSION 11). Its other forms (眠れない) count as
#     before. No SCHEMA_VERSION: the token store counts phrases again.
# 73: the grammar table's part (YARDSTICK): a Japanese Generate writes results/grammar_clear_ja.bin — each counted
#     file's clear lines (the walk's Known sentences none of whose words is left to learn), one bit a sentence, in the
#     study order, and the set-aside files; the window folds the JLPT grammar table (results/grammar_ja.json) from it
#     off the Generate (`jlpt.refresh`). Every other output as before.
# 74: a known sentence's speaker label (Host:はい / Learner:はい — a Latin name and a colon at its start) is no word of
#     it: the sentence's words are read without it (`_unlabelled`, KNOWN-COUNT), so "Host" and "Learner" are no longer
#     known through every line they open. The known cache reads again (`token_index.KNOWN_READING`).
# 75: a katakana word JMdict marks as an abbreviation is never taken apart (ABBR; the reference data's parts table
#     marks every part of one as it marks a part a reading doesn't say, 57: scripts/build_reference_data.py said_parts):
#     a rare テンプレ is one word to learn, never テン + プレ, and counts for neither; ボイトレ is never read through ボーイ
#     and トレ; a known one makes no piece known. 203 of the table's 45,662 spellings. No tokenizing changed: no
#     SCHEMA_VERSION; the known cache reads again (`token_index.KNOWN_READING` 2).
# 76: a word of one JMdict entry the tagger reads another way than the dictionary, where the dictionary itself speaks
#     against the tagger's reading, is read as the dictionary reads it (§ The dictionary's reading; app/reading_data.py,
#     176 words): 鍛冶 is カジ, never タンヤ; 欠片's two rows (ケッペン, カケラ) are one. SCHEMA_VERSION 46, the known cache
#     reads again (`token_index.KNOWN_READING` 3).
# 77: どうして, ようこそ, すみません and 二度と are words where their pieces can't be meant (§ Words whose pieces don't give
#     their meaning); 俺達, 彼等 and 奴等 are uses of 俺, 彼 and 奴, as 俺たち is (`_plural_person`); a fansub's Chinese lines
#     in a Japanese file count no words (`counted_rows`). SCHEMA_VERSION 47, the known cache reads again
#     (`token_index.KNOWN_READING` 4).
# 78: more everyday words the tagger cuts are words where their pieces can't be meant (§ Everyday words cut in pieces):
#     だから and its like where they open a clause, 一つ to 九つ, いくつ, 久しぶり, いつか, 誰か …; 一日 is いちにち unless a month
#     stands before it, 留まる とどまる; 男達 counts 男. SCHEMA_VERSION 48, the known cache reads again
#     (`token_index.KNOWN_READING` 5), and the words known by their pieces start known, once (`services.new_words`).
#     Also 78 (the same release): a じる verb's row shows the spelling its text writes (信じる, never UniDic's 信ずる) and
#     that spelling's reading; 私 and 明日 read ワタシ and アシタ (plan_rules.display_orth, word_reading). Orth, Forms and
#     Kana only: no key, count or order moves by it.
# 79: a run that lists no word writes the priority list empty (`PRIORITY_HEAD`) where it left the last run's: a pair
#     signed with an older list beside it is drawn once more. Nothing else moves.
ENGINE_REVISION = 79
COVERAGE_SENTENCES_REV = 66    # the revision from which Coverage % counts sentences (a plan before it counted words)

# Load Logic Settings from settings.json
LOGIC = {
    "weights": {"high": 10, "low": 5, "goal": 2},
    "tiers": {"thresholds": [2500, 5000, 7500, 10000]},
    "context": {"search_range": 20, "min_words": 4, "max_extra": 2, "preferred_max_chars": 50},
    "sentence_boundaries": {
        "ja": "。｡．！？!?\n",
        "zh": "。｡！？!?\n"
    },
    "priority_markers": {
        "priority_threshold": 0.5,
        "priority_min": 3,
        "lopsided_threshold": 0.8
    }
}

try:
    full_settings = settings_manager.load_settings()
    LOGIC.update(full_settings.get("logic", {}))
    
    # Update global weights for backward compatibility in the script
    WEIGHT_HIGH = LOGIC["weights"].get("high", 10)
    WEIGHT_LOW = LOGIC["weights"].get("low", 5)
    WEIGHT_GOAL = LOGIC["weights"].get("goal", 2)
except Exception as e:
    print(f"Warning: Could not load logic settings: {e}")

# Paths - Now determined dynamically in main()
# RESULTS_DIR remains shared for the "Active" analysis result
RESULTS_DIR = get_user_file("results")
if library_available():         # an installed library not there (offline, or a first start) is never made (S3.1 D3)
    os.makedirs(RESULTS_DIR, exist_ok=True)

OUTPUT_CSV = os.path.join(RESULTS_DIR, "priority_learning_list.csv")
# Its header when no word can be listed (all of them known or ignored, none said often enough): its rows' columns but
# the sentences', as `PROGRESSIVE_HEAD` below
PRIORITY_HEAD = ("Word", "Orth", "Forms", "Reading", "Kana", "Tier", "Score", "Occurrences", "Count (High)", "Count (Low)",
                 "Count (Goal)", "Modality", "Sources")
OUTPUT_STATS = os.path.join(RESULTS_DIR, "file_statistics.txt")
OUTPUT_PROGRESSIVE = os.path.join(RESULTS_DIR, "progressive_learning_list.csv")
# Its header when it lists no word (a target already met, everything known): its rows' columns but the sentences'
# (`Context n` / `Src n`, as many as the run keeps), in the order a row makes them below
PROGRESSIVE_HEAD = ("Sequence", "Source File", "Source Path", "Word", "Orth", "Forms", "Reading", "Kana", "Tier", "Score",
                    "Occurrences (Global)", "Occurrences (File)", "Count (High)", "Count (Low)", "Count (Goal)",
                    "Modality", "Baseline %", "Current %", "New %", "Known Count", "Total Count")


# --- Classes & Functions ---

class Tokenizer(abc.ABC):
    @abc.abstractmethod
    def tokenize(self, text):
        pass

    @abc.abstractmethod
    def tokenize_sentences(self, text):
        pass

# --- What the tagger reads ---------------------------------------------------------------------------- #
# A compatibility character is the same text in another form (Unicode NFKC): ﾅｲﾌ is ナイフ, ５０ is 50, ⽅ — the
# Kangxi radical PDF extraction emits for 方 — is 方, ㌔ is キロ. A tagger knows one form only: unidic-lite reads
# ﾅｲﾌ as an unknown word (the library's 6,727 half-width katakana tokens were never counted), １０分 as the
# loanword テン + ブン, ⽅法 as nothing; jieba cuts a word at an invisible zero-width space. So every tagger call —
# both tokenizers, the known words, the token store, パターン, the sentence dictionary, 順 — reads text through
# `tagger_text`: a character whose NFKC form is made of letters, marks and digits is read in that form (ｶﾞ → ガ,
# Ａ → A, ① → 1, and か + U+3099 → が), a default-ignorable one (a zero-width space, a variation selector,
# a soft hyphen) is not read at all, and punctuation, symbols and spaces are read as written. Those are never
# words; UniDic writes Japanese punctuation full width (its lemma for ! is ！); and NFKC would turn a full-width
# space — a token that keeps two words apart — into a space the tagger skips. Each token keeps the text's own
# spelling as its surface (`Tagger`): what a sentence shows, what the boundary test reads, what a source anchor
# finds.

# Default_Ignorable_Code_Point (Unicode's DerivedCoreProperties.txt): invisible, no text of their own.
_IGNORABLE = ((0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
              (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164),
              (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3),
              (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))
# One character, two code points — read as UniDic writes it. ～ (U+FF5E) is JIS X 0208's wave dash as Windows' code
# page 932 decodes it; the JIS standard's own mapping, and UniDic, write it 〜 (U+301C): すご〜い and あま〜い are
# words UniDic lists, where すご～い is none and its ～ is read から. And the 常用漢字表 (2010) allows 叱 for 𠮟 (its
# 許容字体): of the table's four such pairs that Unicode encodes apart (𠮟 叱, 塡 填, 剝 剥, 頰 頬), UniDic reads the
# other three under their word already, and drops 𠮟 — outside the Basic Multilingual Plane — as a symbol: 𠮟られた
# lost its 叱る.
_SAME_CHARACTER = {"\uff5e": "\u301c", "\U00020b9f": "\u53f1"}
_READ_AS = {}       # character -> what a tagger reads for it, where that differs ("" = nothing)
_COMBINES = set()   # characters that compose with the one before them (NFC): U+3099 in か + U+3099 = が
_READ_RE = []       # the pattern of those up to U+FFFF that `tagger_text` reads differently, made on first use
_READ_ASTRAL = set()  # and those above U+FFFF, made with it
_ASTRAL_RE = re.compile(r'[\U00010000-\U0010ffff]')


def _read_pattern():
    """The pattern of every character up to U+FFFF that `tagger_text` reads differently, and the set of those above it
    (_READ_ASTRAL) — once per process, on first use: a pass over Unicode's decompositions (about 0.07 s), so a line with
    none of them is read as written at regex speed. The ones above U+FFFF (about 6,000: invisible tags and variation
    selectors, compatibility ideographs, mathematical letters) stay out of the pattern: as about 90 more ranges in its
    class, `re` compared every character of every line with each of them in turn — measured on a 1,987-file library,
    0.92 s for the test instead of 0.13 s."""
    if not _READ_RE:
        # Only a character with a decomposition is read otherwise, and a run of characters none of which has one is
        # its own NFKD form (a decomposition always changes the text) — so each run of 4,096, then of 64, that NFKD
        # leaves as it is is passed over in C: about 23,000 characters are looked at one by one, not 1.1 million.
        for first in range(0, sys.maxunicode + 1, 4096):
            if unicodedata.is_normalized("NFKD", "".join(map(chr, range(first, first + 4096)))):
                continue
            for start in range(first, first + 4096, 64):
                if unicodedata.is_normalized("NFKD", "".join(map(chr, range(start, start + 64)))):
                    continue
                for point in range(start, start + 64):
                    ch = chr(point)
                    decomposition = unicodedata.decomposition(ch)
                    if not decomposition:
                        continue
                    parts = decomposition.split()
                    if len(parts) == 2 and not decomposition.startswith("<"):
                        _COMBINES.add(chr(int(parts[1], 16)))
                    form = unicodedata.normalize("NFKC", ch)
                    if form != ch and all(unicodedata.category(c)[0] in "LMN" for c in form):
                        _READ_AS[ch] = form
        _READ_AS.update(_SAME_CHARACTER)
        for first, last in _IGNORABLE:
            _READ_AS.update((chr(point), "") for point in range(first, last + 1))
        points, ranges = sorted({ord(ch) for ch in _READ_AS} | {ord(ch) for ch in _COMBINES}), []
        for point in points:
            if point > 0xFFFF:
                _READ_ASTRAL.add(chr(point))
            elif ranges and point == ranges[-1][1] + 1:
                ranges[-1][1] = point
            else:
                ranges.append([point, point])
        _READ_RE.append(re.compile("[" + "".join(f"\\U{a:08x}-\\U{b:08x}" for a, b in ranges) + "]"))
    return _READ_RE[0]


def _reads_differently(text):
    """Does `text` hold a character `tagger_text` reads differently? The pattern, then the set of those above U+FFFF —
    looked at only when `text` holds such a character (_read_pattern)."""
    return _read_pattern().search(text) is not None or (
        _ASTRAL_RE.search(text) is not None and not _READ_ASTRAL.isdisjoint(text))


def tagger_text(text, unread=()):
    """(read, at): `text` as every tagger reads it (§ above) and, for read[i:j], the part text[at[i]:at[j]] it was
    read from — or (text, None) when a tagger reads `text` as written, as it does most lines. A character that is
    not read rides with the one before it, so every character of `text` belongs to exactly one part; a piece that
    starts inside one character's reading (株式会社 read from ㍿ is 株式 + 会社) has an empty part after the first.
    `unread`: the indices of characters not to read at all — a stretched vowel's mark (§ A stretched vowel).

    Only the characters read otherwise are looked at one by one; the text between them is copied as it stands — a
    subtitle file is one line, and one ～ in an episode used to walk all of it a character at a time."""
    if not text or not (_reads_differently(text) or unread or _stretched(text)):
        return text, None
    groups = []                                     # [start, end, form]: the characters read as one; a run read
    last = 0                                        # as written is [start, end, its text, True]
    for i in _odd_characters(text, unread):
        if last < i:
            groups.append([last if groups else 0, i, text[last:i], True])
        last = i + 1
        form = "" if i in unread else _READ_AS.get(text[i], text[i])
        if groups and (not form or unicodedata.combining(form[0]) or form[0] in _COMBINES):
            group = groups[-1]
            if len(group) == 4:                     # a run read as written: its last character takes this one
                end = group[1]
                if len(group[2]) > 1:
                    group[1], group[2] = end - 1, group[2][:-1]
                    group = [end - 1, end, text[end - 1]]
                    groups.append(group)
                else:
                    group = groups[-1] = [group[0], end, group[2]]
            group[1], group[2] = i + 1, group[2] + form
        elif form:
            groups.append([i if groups else 0, i + 1, form])
    if last < len(text):
        groups.append([last if groups else 0, len(text), text[last:], True])
    read, at = [], []
    for group in _stretches(groups):
        start, end, form = group[0], group[1], group[2]
        if len(group) == 4:
            read.append(form)
            at.append(start)
            at.extend(range(end - len(form) + 1, end))
        else:
            form = unicodedata.normalize("NFC", form)
            read.append(form)
            at.extend([start] + [end] * (len(form) - 1))
    at.append(len(text))
    return "".join(read), at


_MARKS_RE = re.compile("[ー〜─━―—]")
_ATTACHING_RE = []  # the pattern of the combining marks up to U+FFFF, which ride with the character before them


def _odd_characters(text, unread):
    """The indices, in order, of the characters of `text` that tagger_text doesn't read one by one as themselves:
    those read in another form or composing with the one before (_read_pattern), every other combining mark (it rides
    with the character before it), the marks a stretched vowel may hold, and `unread`."""
    if not _ATTACHING_RE:
        points = [point for point in range(0x10000) if unicodedata.combining(chr(point))]
        _ATTACHING_RE.append(re.compile("[" + "".join(f"\\u{point:04x}" for point in points) + "]"))
    odd = {m.start() for m in _read_pattern().finditer(text)}
    odd.update(m.start() for m in _ATTACHING_RE[0].finditer(text))
    odd.update(m.start() for m in _MARKS_RE.finditer(text))
    if _ASTRAL_RE.search(text) is not None:
        odd.update(m.start() for m in _ASTRAL_RE.finditer(text)
                   if m.group() in _READ_ASTRAL or unicodedata.combining(m.group()))
    odd.update(unread)
    return sorted(odd)


# A stretched vowel. Inside a word — after a kana or a kanji, before a kana — a wave dash or a run of prolonged sound
# marks stands for one prolonged sound mark (長音符), as UniDic's own pronunciations read it (あま〜い is アマーイ):
# すご〜い, いらっしゃ～い and すごーーい are read すごーい and いらっしゃーい, spellings UniDic lists. Where it lists
# no stretched spelling of the word, the tagger reads the mark as a symbol of its own — ふるーい is 振る + ー + い,
# 暗ーい 暗 + ー + い — and after hiragana or a kanji the mark only lengthens the vowel before it: the word is read
# without it (ふるい, 暗い). Hiragana writes a long vowel with a vowel letter (現代仮名遣い: おかあさん), so a ー there is
# a stretch; katakana writes it with ー (外来語の表記: オットー, ゼニー), part of the word, so a mark after katakana stays.
# A dash drawn out — ─ ━ (box drawing, which web text writes for a dash), ― (the horizontal bar), — (an em dash) — is a
# stretch too, but only where it can't be the dash Japanese writes between two words far more often (それは──あなたの,
# メイド──ラム): before a ん / ン that ends the word (お母さ───ん, う────ん, ド────ン), and between katakana where the
# word goes on after a ッ, a small kana or ン, none of which begins a word (ザ─────ック, read ザーック as ザ～ック
# is). A ッ that ends the word is the catch of a shout (待て──ッ; read as a stretch, 何──ッ became 何 + つ), and a
# hiragana っ or ん that goes on starts the next word (──って, ──んだ): there the dash stays a dash.
# A katakana word stretched so (two marks or more, a wave dash, a dash run) that is no word with its one ー is read
# without it when that is a word — a headword of the lists, or one the tagger reads alone as one word it knows:
# バイバ～イ is バイバイ, スト～ップ ストップ, ジャ─────ック ジャック. One ー as written is the word's own (オットー), and a
# stretched spelling that is a word with one ー keeps it (スーーパー is スーパー).
_STRETCH_MARKS = frozenset("ー〜─━―—")
_DASHES = frozenset("─━―—")
_DASH_RUN = "[ー〜─━―—]*[─━―—][ー〜─━―—]*"
_DASH_STRETCH_RE = re.compile(
    f"(?<=[{KANA_LETTERS}{HAN}]){_DASH_RUN}(?=[んン](?![{KANA_LETTERS}]))"
    f"|(?<=[\u30a1-\u30fa\u30fd-\u30ff]){_DASH_RUN}(?=[ァィゥェォッャュョヮヵヶン][\u30a1-\u30fa\u30fd-\u30ff])")
_STRETCH_BEFORE = re.compile(f"[{KANA_LETTERS}{HAN}]")
_STRETCH_DROPPED_AFTER = re.compile(f"[\u3041-\u3096\u309d-\u309f{HAN}]")    # hiragana or a kanji
_STRETCH_DROPPED_RE = re.compile(f"[\u3041-\u3096\u309d-\u309f{HAN}]ー[{KANA_LETTERS}]")
_STRETCH_AFTER = re.compile(f"[{KANA_LETTERS}]")
_STRETCH_RE = re.compile(f"(?<=[{KANA_LETTERS}{HAN}])[ー〜]+(?=[{KANA_LETTERS}])")


def _stretched(text):
    """Does `text` hold a stretched vowel that is read otherwise than as written — a wave dash, two or more marks, or a
    dash inside a word? (A text with a ～ is read differently anyway.)"""
    return ((("〜" in text or "ーー" in text) and any(m.group() != "ー" for m in _STRETCH_RE.finditer(text)))
            or (("─" in text or "━" in text or "―" in text or "—" in text)
                and _DASH_STRETCH_RE.search(text) is not None))


def _stretches(groups):
    """tagger_text's `groups` with the marks of each stretched vowel read as one ー (§ above)."""
    out, i, n = [], 0, len(groups)
    while i < n:
        j = i
        while j < n and groups[j][2] in _STRETCH_MARKS:
            j += 1
        if i < j < n and out and _STRETCH_BEFORE.match(out[-1][2][-1]) and _inside_a_word(out[-1][2][-1], groups, i, j):
            out.append([groups[i][0], groups[j - 1][1], "ー"])
            i = j
        else:
            out.append(groups[i])
            i += 1
    return out


def _inside_a_word(before, groups, i, j):
    """Do the marks groups[i:j], after the letter `before`, stretch a vowel inside a word (§ above)? A wave dash or ー
    does before any kana; a run holding a dash only where _DASH_STRETCH_RE finds it."""
    run = "".join(group[2] for group in groups[i:j])
    if _DASHES.isdisjoint(run):
        return _STRETCH_AFTER.match(groups[j][2]) is not None
    after = "".join(group[2] for group in groups[j:j + 2])[:2]
    return _DASH_STRETCH_RE.match(before + run + after, 1) is not None


def _lone_marks(read, at, nodes):
    """The indices of the text `read` was read from (tagger_text) that hold a stretched vowel's mark the tagger read
    as a symbol of its own (§ A stretched vowel)."""
    lone, end = set(), 0
    for node in nodes:
        start = end + len(node.white_space)
        end = start + len(node.surface)
        if (node.surface == "ー" and start and end < len(read) and _STRETCH_DROPPED_AFTER.match(read[start - 1])
                and _STRETCH_AFTER.match(read[end])):
            lone.update(range(start, end) if at is None else range(at[start], at[end]))
    return lone


_KATAKANA_LETTER = re.compile("[\u30a1-\u30fa\u30fd-\u30ff]")
_KATAKANA_IN_A_WORD = re.compile("[\u30a1-\u30fa\u30fc-\u30ff]")


def _known_katakana(spelling):
    """Is `spelling` a katakana word the dictionaries know as one word — a headword of the lists, or one the tagger
    reads alone as one word it knows?"""
    listed = names.katakana_headwords()
    return (listed is not None and spelling in listed) or names._read_whole(spelling) is not None


def _katakana_stretches(text, read, at):
    """The indices of `text` holding the marks of a katakana word's stretch to read as nothing (§ A stretched vowel):
    a stretch tagger_text read as one ー — never one ー as written — between two katakana letters, in a word that is
    no word the dictionaries know with that ー and is one without it."""
    drop = set()
    for k in range(1, len(read) - 1):
        if (read[k] != "ー" or text[at[k]:at[k + 1]] == "ー" or not _KATAKANA_LETTER.match(read[k - 1])
                or not _KATAKANA_LETTER.match(read[k + 1])):
            continue
        a, b = k, k + 1
        while a and _KATAKANA_IN_A_WORD.match(read[a - 1]):
            a -= 1
        while b < len(read) and _KATAKANA_IN_A_WORD.match(read[b]):
            b += 1
        if not _known_katakana(read[a:b]) and _known_katakana(read[a:k] + read[k + 1:b]):
            drop.update(range(at[k], at[k + 1]))
    return drop


class ReadNode:
    """A tagger's node for text it read in another form (`tagger_text`): fugashi's feature, is_unk and white_space
    (the spaces before it), with the text's own spelling as its surface."""
    __slots__ = ("surface", "feature", "is_unk", "white_space")

    def __init__(self, surface, feature, is_unk, white_space=""):
        self.surface, self.feature, self.is_unk, self.white_space = surface, feature, is_unk, white_space


_FEATURES = {}          # a node's raw feature string -> fugashi's reading of it, for the entries met lately (Tagger)
_FEATURES_KEPT = 5000   # entries, about 7 MB — about 90% of a library's tokens; when full it starts again


# --- The dictionary's reading (READING-RULE, ENGINE_REVISION 76) -------------------------------------------- #
# UniDic holds カジ for 鍛冶 and gives タンヤ. A word of one JMdict entry whose own reading there speaks against the tagger's
# (app/reading_data.py, built by scripts/build_reading_data.py; no word list by hand) is read as the dictionary reads
# it, wherever the tagger reads it: its row, its card, its part in a compound, its furigana. Looked at once a
# dictionary entry (`Tagger`: `_FEATURES`), so a token costs nothing. UniDic's accent is the other reading's: none.
_DICTIONARY_READINGS = []       # reading_data's table once read ({} when it can't be: UniDic's readings stand)
_READING_FIELDS = ("lForm", "kana", "kanaBase", "pron", "pronBase", "form", "formBase")


def reads_otherwise(feature):
    """Is `feature` a word read as the dictionary reads it, not as UniDic does (§ above)?"""
    entry = _DICTIONARY_READINGS[0].get(feature.lemma) if _DICTIONARY_READINGS else None
    return entry is not None and feature.lForm == entry[1] and feature.orthBase == feature.lemma


def _dictionary_reading(feature):
    """`feature` (one of UniDic's entries) read as the dictionary reads the word (§ above) — itself, nearly always."""
    if not _DICTIONARY_READINGS:
        try:
            from app import reading_data
            _DICTIONARY_READINGS.append(reading_data.readings())
        except Exception:
            _DICTIONARY_READINGS.append({})
    entry = _DICTIONARY_READINGS[0].get(feature.lemma)
    if entry is None or feature.lForm != entry[0] or feature.orthBase != feature.lemma:
        return feature
    was, now = entry
    end = 0                     # the ending both share stays as this form writes it (迸っ: タバシッ is ホトバシッ)
    while (feature.pos1 in ("動詞", "形容詞") and end < min(len(was), len(now))
           and was[-1 - end] == now[-1 - end]):
        end += 1
    if end:
        stem, new = was[:-end], now[:-end]
        fields = {name: new + said[len(stem):] for name in _READING_FIELDS
                  if (said := getattr(feature, name) or "").startswith(stem)}
    else:
        fields = dict.fromkeys(_READING_FIELDS, now)
    return feature._replace(aType="*", **fields)


class Tagger:
    """fugashi's tagger reading text as every caller must (`tagger_text`): `tagger(text)` -> the nodes of `text` as
    read, each keeping the text's own spelling as its surface. The one tagger the tokenizer, パターン, the sentence
    dictionary and 順 make.

    Each node is a copy (ReadNode), valid after the next call too, whose feature is shared by every node of the same
    dictionary entry: fugashi splits a node's feature string into its 26 fields anew for every token — a library's
    5 million tokens are about 60,000 entries, and that splitting was a fifth of a full re-read."""

    def __init__(self, row_breaks=True):
        import fugashi   # lazy: only a Japanese run pays this import
        self._tagger = fugashi.Tagger()
        self._row_breaks = row_breaks   # False: a space never cuts the reading (the transcript splitter's own read)

    def __call__(self, text, unread=()):
        if unread or not self._row_breaks or (" " not in text and "\t" not in text):
            return self._read(text, unread)
        return _row_break_read(self, text)

    def _read(self, text, unread=()):
        """`text` read as one run, as MeCab reads it (an ASCII space or tab cuts nothing: § A row break)."""
        read, at = tagger_text(text, unread)
        nodes = self._tagger(read)
        if not unread and "ー" in read:
            # a stretch UniDic lists no spelling for, or a stretched katakana word no dictionary has with its one ー
            # where it has the word without it: read the word without the stretch (§ A stretched vowel)
            lone = _lone_marks(read, at, nodes) if _STRETCH_DROPPED_RE.search(read) else set()
            if at is not None:
                lone |= _katakana_stretches(text, read, at)
            if lone:
                return self._read(text, lone)
        out, end = [], 0
        for node in nodes:
            raw = node.feature_raw
            feature = _FEATURES.get(raw)
            if feature is None:
                feature = _dictionary_reading(node.feature)
                if len(_FEATURES) >= _FEATURES_KEPT:
                    _FEATURES.clear()
                _FEATURES[raw] = feature
            if at is None:
                out.append(ReadNode(node.surface, feature, node.is_unk, node.white_space))
                continue
            start = end + len(node.white_space)
            end = start + len(node.surface)
            if node.is_unk:
                # A word the dictionary doesn't know has no lemma: every caller names it by its text — the text
                # as read (ﾀﾅｶ is the name タナカ, ５０ is 50), not the spelling kept as its surface.
                feature = feature._replace(lemma=node.surface, orth=node.surface, orthBase=node.surface)
            out.append(ReadNode(text[at[start]:at[end]], feature, node.is_unk, node.white_space))
        return out


# --- A row break (decision SPACE-CUTS; KOTOBA-ROWBREAK, 3.0.27, Sonic's ruling 2026-12-09/10) ---------- #
# MeCab skips an ASCII space or tab and reads on as if the text were glued, where a full-width space or a line end
# cuts its reading: a caption's two rows, which `_join_lines` joins with a space, read 焦るな␣階段 as 焦 + るな (ルナ).
# So a space cuts the reading where the piece after it starts in kanji or katakana, with でも, or — that piece read
# alone — with an interjection (さあ, ねえ, よし); before any other start the line is read glued, as before (なんて,
# 二人とも, かけ直す keep their reading). Each piece is then read on its own and set against the glued read (the line
# as MeCab reads it across the spaces), by rules over the two reads — no word list:
# - the last word before a cut keeps the glued reading where the glued read has a word on just its span (点で␣私の:
#   で stays a particle, never a line's end だ);
# - edge: an interjection cuts only where no glued word begins inside it and runs on past it (おいで: glued お + いで,
#   never おい + で);
# - count: no cut after a digit (2␣杯, 10␣時, 24␣人 stay one count; a number before a line — a cue number left in
#   its text — reads glued too, as before);
# - first: one kanji read alone as a proper noun where the glued read has a common noun keeps the glued one (金 カネ);
# - verb: a piece's first word read alone as a noun where the glued read has a verb on just its span stays the verb
#   before に, a verb or an auxiliary (探しに行こう: 探す);
# - the guard: a glued word the pieces only split — its edges are theirs (十分 → 十 + 分, とも → と + も) — is put
#   back; final: never at a piece's end that the cut read ends in a sentence-end particle (終助詞, か) or in
#   interjections only (そうか, だな, おいおい are the pieces' words, not 爽果, 棚, 追い追い).
# Measured by KOTOBA-R6 s5–s9 (scorecard 0 broken; lib20k: 0.6 % of lines moved, about 7 in 8 of the changed ones
# right). The transcript splitter reads glued (`Tagger(row_breaks=False)`), so no transcript sentence is cut
# elsewhere. A change here changes cached tokenization: SCHEMA_VERSION + ENGINE_REVISION.
_ROW_START = re.compile(f"[{HAN}ァ-ヺヽ-ヿㇰ-ㇿｦ-ｯｱ-ﾝ]")         # a kanji or katakana start: the space cuts
_SPACE_RUN = re.compile(r"[ \t]+")


def _text_spans(nodes, text, at):
    """[(start, end)] of each node's surface in `text`, found in order from `at` — or None when one isn't there as
    written."""
    out, pos = [], at
    for node in nodes:
        start = text.find(node.surface, pos) if node.surface else pos
        if start < 0:
            return None
        pos = start + len(node.surface)
        out.append((start, pos))
    return out


def _pieces_spans(pieces):
    """The spans `_text_spans` finds for the pieces' nodes read on from the line's start, made from each piece's own
    spans ([(start, end, its spans)], in order) — or None where those might differ: a piece whose words aren't all
    there as written, starts with an empty word or, a cut after it, doesn't end at the cut's spaces."""
    out = []
    for k, (_a, b, spans) in enumerate(pieces):
        if not spans or spans[0][0] == spans[0][1] or (k < len(pieces) - 1 and spans[-1][1] != b):
            return None
        out += spans
    return out


def _ends_a_sentence(nodes):
    """Does the cut read of a glued word's span end as a sentence does (§ A row break's final)?"""
    last = nodes[-1].feature
    return (last.pos1 == "助詞" and (last.pos2 == "終助詞" or last.lemma == "か")
            or all(n.feature.pos1 == "感動詞" for n in nodes))


def _in_a_count(text, a):
    """count: is the space run starting at text[a] inside a count — a digit before it (2␣杯, 10␣時)?"""
    return text[a - 1].isdigit()


def _row_break_read(tagger, text):
    """`text`, holding an ASCII space or tab, read by tagger with its row breaks cut (§ A row break). Each stretch
    is read once a call: the glued line at most once, a piece read alone for its first word is the piece read; and
    each read's spans are found once (a piece's, the glued line's), the cut line's made from its pieces'."""
    alone = {}                                      # (start, end) -> text[start:end] read on its own
    alone_spans = {}                                # (start, end) -> its nodes' spans in `text`

    def read(a, b):
        nodes = alone.get((a, b))
        if nodes is None:
            nodes = alone[a, b] = tagger._read(text[a:b])
        return nodes

    def read_spans(a, b):
        spans = alone_spans.get((a, b), ())
        if spans == ():
            spans = alone_spans[a, b] = _text_spans(read(a, b), text, a)
        return spans

    glued = {}                                      # the line read as one run: "nodes", and their "spans" when asked

    def glued_read(part="nodes"):
        if "nodes" not in glued:
            glued["nodes"] = tagger._read(text)
        if part == "spans" and "spans" not in glued:  # only an interjection's edge and a cut line need them
            glued["spans"] = _text_spans(glued["nodes"], text, 0)
            glued["starts"] = None if glued["spans"] is None else [s for s, _e in glued["spans"]]
        return glued[part]

    cuts = []
    for m in _SPACE_RUN.finditer(text):
        a, at = m.start(), m.end()
        if not a or at == len(text) or _in_a_count(text, a):
            continue
        if text.startswith("でも", at) or _ROW_START.match(text, at):
            cuts.append(a)
            continue
        nxt = _SPACE_RUN.search(text, at)
        first = read(at, nxt.start() if nxt else len(text))
        if first and first[0].feature.pos1 == "感動詞":
            end = at + len(first[0].surface)
            spans = glued_read("spans")
            # edge: no glued word starts inside the cry and runs on past it — the words don't overlap, so only the
            # last one starting before the cry's end can
            i = -1 if spans is None else bisect.bisect_left(glued["starts"], end) - 1
            if i < 0 or not (at < spans[i][0] and end < spans[i][1]):
                cuts.append(a)
    g_nodes = glued_read()
    if not cuts:
        return g_nodes
    g_spans = glued_read("spans")
    by_span = {} if g_spans is None else dict(zip(g_spans, g_nodes))
    out, bounds, pieces = [], [0] + cuts + [len(text)], []
    for k in range(len(bounds) - 1):
        run = _SPACE_RUN.match(text, bounds[k])
        at = run.end() if run else bounds[k]
        spaces = at - bounds[k]
        nodes = list(read(at, bounds[k + 1]))
        p_spans = read_spans(at, bounds[k + 1])
        pieces.append((at, bounds[k + 1], p_spans))
        if nodes and k < len(bounds) - 2:           # a cut follows: the piece's last word
            g = None if p_spans is None else by_span.get(p_spans[-1])
            if g is not None:
                last = nodes[-1]
                nodes[-1] = ReadNode(last.surface, g.feature, g.is_unk, last.white_space)
        if nodes and k:                             # a cut precedes: the piece's first word
            n0 = nodes[0]
            g = by_span.get((at, at + len(n0.surface)))
            if (g is not None and len(n0.surface) == 1 and _HAN_RE.match(n0.surface) and n0.feature.pos2 == "固有名詞"
                  and g.feature.pos2 == "普通名詞"):                            # first
                nodes[0] = ReadNode(n0.surface, g.feature, g.is_unk, n0.white_space)
            elif (g is not None and len(nodes) > 1 and n0.feature.pos1 == "名詞" and g.feature.pos1 == "動詞"
                  and (nodes[1].feature.pos1 in ("動詞", "助動詞")
                       or (nodes[1].feature.pos1 == "助詞" and nodes[1].surface == "に"))):   # verb
                nodes[0] = ReadNode(n0.surface, g.feature, g.is_unk, n0.white_space)
        if nodes and spaces:
            n0 = nodes[0]
            nodes[0] = ReadNode(n0.surface, n0.feature, n0.is_unk, text[bounds[k]:at] + (n0.white_space or ""))
        out.extend(nodes)
    if g_spans is None:
        return out
    c_spans = _pieces_spans(pieces)
    if c_spans is None:
        c_spans = _text_spans(out, text, 0)
    if c_spans is None:
        return out
    first = {a: i for i, (a, _b) in enumerate(c_spans)}
    last = {b: i for i, (_a, b) in enumerate(c_spans)}
    put = {}                                        # a split's first piece -> (its last piece, the glued word)
    for (a, b), g in zip(g_spans, g_nodes):         # the guard
        i, j = first.get(a), last.get(b)
        if i is not None and j is not None and j > i:
            if (b == len(text) or text[b] in " \t") and _ends_a_sentence(out[i:j + 1]):        # final
                continue
            put[i] = (j, g)
    if not put:
        return out
    res, i = [], 0
    while i < len(out):
        if i in put:
            j, g = put[i]
            res.append(ReadNode(g.surface, g.feature, g.is_unk, out[i].white_space))
            i = j + 1
        else:
            res.append(out[i])
            i += 1
    return res


# --- What a token counts as ------------------------------------------------------------------------ #
# UniDic's symbol classes are never words: 補助記号 (punctuation, emoji), 空白 (spaces) and 記号 — a character read
# as a character (玖 キュウ in 玖渚, 乃 ノ in 二乃, しゃ in うっしゃ, the ああ it files as 記号). The filter named
# 记号, the Chinese spelling, so a 1-in-10 sample of the library kept 913 of those as words (about 9,100 library-
# wide: アア was list row #187, イー #641, ホウ #869). One kind of 記号 is text, though: a letter spelled out by its
# name (記号,文字 — デルタ, アルファ, ガンマ線's ガンマ), a word in JMdict, which counts under that name — UniDic's
# lForm, so アルファー is アルファ — and not under the symbol UniDic makes its lemma (δ, α-alpha); a letter written
# as the symbol itself (ω in a kaomoji) is no word. Nor is a number (the user's call, 2026-09-27):
# UniDic's 数詞 — 二十, 百, 〇, Ⅲ, 50, and 何 / 数 / 幾 counting (何人, 数十) — is never a list word and never an
# unknown in a sentence (二十 was row #28, 五十 #102). Nor is a dash, though UniDic reads one as a word by context — the
# full-width hyphen-minus － as から, 対, マイナス or 引く, the wave dash 〜 as から: Unicode's dash punctuation (Pd, and
# ～, which the tagger reads as the wave dash) is punctuation — between a heading's two parts (祈り－心からの願い), in a
# range, for a minus — never a word the text says. Every caller that reads words off the tagger keys through
# `word_lemma`: the tokenizer (so the token store, the known words, 例文 and card matching) and 順's sentences.
_DASH = frozenset(chr(point) for point in range(0x10000) if unicodedata.category(chr(point)) == "Pd") | {"\uff5e"}


def word_lemma(word):
    """The lemma a tagger's node counts under (§ above), before sanitizing — or None when it is no word."""
    f = word.feature
    if f.pos1 in ("補助記号", "空白") or f.pos2 == "数詞":
        return None
    if f.pos1 == "記号":
        return f.lForm if f.pos2 == "文字" and f.lForm and has_target_language(word.surface, "ja") else None
    if word.surface in _DASH:                           # one lookup: this runs for every token
        return None
    if word.__class__ is SoundNode:                     # a sound standing on its own (§ Sounds are no words)
        return None
    return f.lemma or word.surface


# --- Words keep their prefixes and suffixes (Patterns_Quality_Spec.md Part A) ----------------------- #
# UniDic's short units cut 接頭辞 and 接尾辞 off a word — 新幹線 is 新 + 幹線, 可能性 可能 + 性, 日本人 日本 +
# 人 — so the list counted 幹線, 可能 and 日本, and never offered the word the content says. A run is
# joined back where the joined form is a dictionary word: a headword of JPDB 2024 or Jiten, distilled at
# build time into reference_data's affix joins together with its reading (unidic-lite reads the suffix 人
# as ニン everywhere: 日本人 would be ニッポンニン). So names (レーマン人), counts (三回目, 3年生) and odd
# pieces (お兄) never become words. `join_affixes` is the ONE place this happens: the analyzer, the
# パターン builder and its lookup, the sentence dictionary, 順 and the reference-data build all key words
# through it.

# Never joined onto a word: plural / collective suffixes (私たち, 子供たち, 先生方). An honorific joins
# only where the dictionary has the word (母さん, 皆さん, 神様, お客様 — the user, checkpoint A); never
# after a name, since a name is no base (田中さん).
# A pronoun carries the suffixes after it too — 何様, 俺様, お前さん, それなり, これっぽっち: words of their own the
# lists carry — while Settings -> "Pronouns with a suffix as one word" is on (logic.pronoun_bases, the default); off,
# they count as their parts (何 + 様). Never a plural: the table's build reads 方 by the lists' reading, so あなた方
# (アナタガタ) is never a word here, though the tagger reads its 方 カタ.
_NEVER_JOINED = frozenset(("たち", "達", "ら", "等", "ども", "共", "がた"))
# A verb's stem carries a suffix that makes a noun of it — 言い + 方, 書き + 手, 焼き + たて: the lists' words, as
# a noun after a stem is a compound (待ち + 時間) — never one that makes an adjective or a verb of it: 読み + やすい and
# 分かり + づらい are the verb with its grammar, as 食べ + 始める is (`_join_affix_runs`).
# A nominalizer after a な-word stays a token of its own: 不自然さ counts toward 不自然 (the user, U2). UniDic
# files most な-words as nouns that can be one (複雑, 便利: 形状詞可能) — 複雑さ and 便利さ stay apart too, while
# 人間味 and よそみ, whose み is 味 and 見, still join. After a pronoun it is never one: これ + さ is これ and the
# particle さ.
_NOMINALIZERS = frozenset(("さ", "み"))
# UniDic files 感 as a noun, not a suffix, though it builds words the way 性 and 的 do: 違和感, 存在感,
# 緊張感, 罪悪感.
_NOUN_SUFFIXES = frozenset(("感",))
_ORTH, _SURFACE = attrgetter("feature.orth"), attrgetter("surface")   # a node's text as read, as written
# A suffix's category decides what the joined word is: 可能性 (形状詞 + 名詞的 性) is a noun, 具体的 (名詞 +
# 形状詞的 的) a な-adjective, 子供っぽい (名詞 + 形容詞的 っぽい) an adjective, 嫌がる (形状詞 + 動詞的 がる) a verb.
_SUFFIX_POS = {"名詞的": "名詞", "形状詞的": "形状詞", "形容詞的": "形容詞", "動詞的": "動詞"}


class JoinedWord:
    """A run of tokens joined into one word. Shaped like a fugashi node (`surface`, `feature`,
    `is_unk`, `white_space` — the spaces before its first piece), so every caller reads it the same way,
    plus `parts`: each piece's (surface, feature). Built from copies — a fugashi node is only valid until
    the tagger's next call."""
    __slots__ = ("surface", "feature", "parts", "is_unk", "white_space")

    def __init__(self, surface, feature, parts, white_space=""):
        self.surface, self.feature, self.parts, self.is_unk = surface, feature, parts, False
        self.white_space = white_space


class WorkName(JoinedWord):
    """A person's name the file itself says it holds — a speaker label, a reading it gives (names § A show's own name
    clues) — made one word in that file: keyed by its reading in katakana, as UniDic keys a person's name; Ignore names
    ignores it (names.name_lemma)."""
    __slots__ = ()


_MERGED = {}   # name -> (the tables a merged table below was built from, the merged table): built once


def _merged(name, sources, build):
    """The table `build(*sources)` makes, built once while `sources` (each generated table, as its module
    hands it out) stay the same objects."""
    held = _MERGED.get(name)
    if held is None or held[0] != sources:      # the same objects: an identity test per table (this runs per line)
        held = _MERGED[name] = (sources, build(*sources))
    return held[1]


_DICTIONARY = []   # app.dictionary_data, or None where it can't be imported: looked for once per process


def _dictionary_table(name, empty):
    """app/dictionary_data.py's table `name` — the part of the tables distilled from the EDRDG dictionaries
    (CC BY-SA 4.0, kept in a module of its own) — or `empty` when the module or the table can't be read. The
    module is looked for once: a failed import searches the disk again on every call, and this runs per line."""
    if not _DICTIONARY:
        try:
            from app import dictionary_data
        except Exception:
            dictionary_data = None
        _DICTIONARY.append(dictionary_data)
    if _DICTIONARY[0] is None:
        return empty
    try:
        return getattr(_DICTIONARY[0], name)() or empty
    except Exception:
        return empty


# join_affixes asks for its tables on every line (the affix joins, the compounds, the words the tagger cuts), and the
# full lookup — the import, both modules' accessors and the merge's identity test — cost more than a short line's own
# join. So each is resolved once and held with what it was resolved from: the reference module (a test can take it
# away), its accessor (a test can swap it) and the dictionaries' module (`_DICTIONARY`, which tests swap). A change to
# any of them resolves the table again.
_RESOLVED = {}   # name -> (app.reference_data, its accessor `name`, _DICTIONARY, the table)


def _resolved(name, resolve):
    """`resolve()`'s table — reference_data's `name`, with the dictionaries' part — held while what it came from stays
    the same objects (§ above)."""
    reference = sys.modules.get("app.reference_data")
    held = _RESOLVED.get(name)
    if (held is None or held[0] is not reference or held[1] is not getattr(reference, name, None)
            or held[2] is not _DICTIONARY):
        table = resolve()
        reference = sys.modules.get("app.reference_data")       # imported by `resolve`, when it can be
        held = _RESOLVED[name] = (reference, getattr(reference, name, None), _DICTIONARY, table)
    return held[3]


def affix_joins():
    """{written form: [lemma, reading]} — the dictionary words `join_affixes` may make: reference_data's
    table, with the お / ご words the dictionary lists with a meaning of their own (お守り 'amulet', お帰り
    'welcome home' — app/dictionary_data.py) added. Degrades to {} when the generated table is absent, as
    `_spelling_alias` does: words stay in UniDic's pieces. Resolved once (`_resolved`)."""
    return _resolved("affix_joins", _affix_joins)


def _affix_joins():
    try:
        from app import reference_data
        table = getattr(reference_data, "affix_joins", dict)()
    except Exception:
        return {}
    extra = _dictionary_table("ogo_joins", {})
    if not table or not extra:
        return table
    return _merged("affix_joins", (table, extra), lambda table, extra: dict(table, **extra))


def compound_joins():
    """{written form: (lemma, reading, kind, flags)} — the dictionary compounds `join_affixes` may make
    (§ Words made of words): reference_data's table, with the dictionaries' marks OR-ed into `flags` (1: a
    phrase or a title, joined only while logic.phrases_and_titles is on — app/dictionary_data.py) in place
    (`_mark`). `kind` is "N" (nouns, places, な-words), "Q" (a numeral that counts nothing) or "V" (verb + verb).
    What each is made of is `compound_parts`, a table of its own: a process that only tokenizes never decodes it.
    Degrades to {} when the table can't be read: words then stay in UniDic's pieces. Resolved once
    (`_resolved`)."""
    return _resolved("compound_joins", _compound_joins)


def _compound_joins():
    try:
        from app import reference_data
        table = reference_data.compound_joins()
    except Exception:
        return {}
    if not table:
        return {}
    _mark(table, _dictionary_table("compound_flags", {}))
    return table


# The dictionaries' marks go into reference_data's compound table itself — one table in memory, not a copy of it
# (about 2 MB). What a mark replaced is kept, so other marks (a test's), or none, first put the table back as it was
# decoded.
_MARKED = (None, None, {})   # (the table, the marks it holds, {written form: its entry before them})


def _mark(table, flags):
    """OR `flags` ({written form: flags}) into `table`'s entries in place, once per table and marks (§ above)."""
    global _MARKED
    held_table, held_flags, was = _MARKED
    if held_table is table and held_flags is flags:
        return
    if held_table is table:
        table.update(was)
    was = {}
    for key, flag in flags.items():
        entry = table.get(key)
        if entry is not None and flag:
            was[key] = entry
            table[key] = (entry[0], entry[1], entry[2], entry[3] | flag)
    _MARKED = (table, flags, was)


_UNSAID = 2                     # reference_data's flag for a part the compound doesn't say (KOTOBA-R5, ABBR)


def compound_parts():
    """{(lemma, reading): ((part lemma, part reading, free), …)} — what each compound word of `compound_joins`
    is made of (every kind, a phrase or a title too), keyed as a Japanese run keys the joined word — its lemma
    and reading, which the table holds as the tokenizer keys them (lemmas sanitized at build time, as every
    Japanese run sanitizes) — and each part as a run keys that part. `free`: the lists rank the part no
    rarer than the compound (a word of its own a learner meets anyway); a bound part (理 in 理不尽) is not; and
    None for a part the compound's reading doesn't say as that word (毒棘 どくきょく holds no 棘 とげ, 雀牌 じゃんぱい no
    雀 すずめ), and for every part of a katakana word JMdict marks as an abbreviation (テンプレ is no テン + プレ): no use
    of that word — never given back to, credited or read through (LearningView), never a known compound's piece
    (load_known_words). Where spellings share a word, the one spelled as its lemma speaks for it,
    else the first. No tagger call; reference_data's parts table is decoded here, the first time it is asked for.
    {} when either table can't be read."""
    table = compound_joins()
    try:
        from app import reference_data
        parts_of = reference_data.compound_parts()
    except Exception:
        return {}
    if not table or not parts_of:
        return {}

    def build(table, parts_of):
        out = {}
        for spelling, entry in table.items():
            lemma, reading = entry[0], entry[1]
            key = (lemma, reading)
            if key not in out or spelling == lemma:
                out[key] = tuple((part[0], part[1], None if part[2] == _UNSAID else bool(part[2]))
                                 for part in parts_of.get(spelling, ()))
        return out
    return _merged("compound_parts", (table, parts_of), build)


def _counters():
    """The spellings the lists carry as counters though UniDic files them as plain nouns or suffixes (人, 冊,
    軒 after a number) — reference_data's, as a set; empty when it can't be read."""
    try:
        from app import reference_data
        spellings = reference_data.counters()
    except Exception:
        return frozenset()
    return _merged("counters", (spellings,), frozenset)


def _is_base(word, honorific=False):
    """Can `word` carry a prefix or a suffix? A noun (never a number or a person's name — place names
    join: 日本人, アメリカ人) or a な-word; after お / ご / 御, also a verb in the 連用形 used as a noun
    (お願い, お休み, ご存じ)."""
    f = word.feature
    if word.is_unk:
        return False
    if f.pos1 == "名詞":
        return f.pos2 != "数詞" and not (f.pos2 == "固有名詞" and f.pos3 == "人名")
    if f.pos1 == "形状詞":
        return True
    return honorific and f.pos1 == "動詞" and str(f.cForm).startswith("連用形")


def _read(word):
    """A node's text as the tagger read it: UniDic's orth, which is its surface unless `tagger_text` read the text in
    another form (ｱﾒﾘｶ人 read as アメリカ人 meets the table's アメリカ人). An unknown word has no orth."""
    return word.feature.orth or word.surface


def _suffixed(words, end, key, pos1, joins):
    """-> (end, key, pos1) of the longest dictionary word that `key` (the word ending at words[end])
    grows into with the suffixes after it, each in its dictionary form (子供 + っぽく -> 子供っぽい) —
    through pieces that are no word themselves (お母 + さん -> お母さん) — or None."""
    found = (end, key, pos1) if key in joins else None
    while end + 1 < len(words):
        s = words[end + 1]
        f = s.feature
        if f.pos1 == "接尾辞":
            category, spelled = _SUFFIX_POS.get(f.pos2), f.orthBase or _read(s)
        elif f.pos1 == "名詞" and _read(s) in _NOUN_SUFFIXES:
            category, spelled = "名詞", _read(s)
        else:
            break
        if (category is None or _read(s) in _NEVER_JOINED or f.lemma in _NEVER_JOINED
                or (f.lemma == "方" and f.lForm == "ガタ")
                or (_read(s) in _NOMINALIZERS
                    and (pos1 in ("形状詞", "代名詞") or words[end].feature.pos3 == "形状詞可能"))):
            break
        key, pos1, end = key + spelled, category, end + 1
        if key in joins:
            found = (end, key, pos1)
    return found


def _joined(parts, key, pos1, entry):
    """One `JoinedWord` for the nodes `parts`: lemma and reading from the dictionary (日本人 ニホンジン,
    never the parts' ニッポン + ニン), the text's own spelling, the part of speech of the suffix — or, with
    only a prefix, of the base — and the conjugation of the last part (子供っぽく, 嫌がった)."""
    lemma, reading = entry
    snaps = tuple((w.surface, w.feature) for w in parts)
    last = snaps[-1][1]
    # A noun keeps its last part's use (真夜中 副詞可能, 再開発 サ変可能, 午前中 副詞可能); お + a verb is a
    # plain noun; only a verb or an adjective conjugates.
    pos3 = last.pos3 if pos1 == "名詞" and last.pos1 != "動詞" else "*"
    ctype, cform = (last.cType, last.cForm) if pos1 in ("動詞", "形容詞") else ("*", "*")
    surface = "".join(s for s, _ in snaps)
    read = "".join(f.orth or s for s, f in snaps)       # as the tagger read it (`_read`): the surface, mostly
    feature = last._replace(
        pos1=pos1, pos2="普通名詞" if pos1 == "名詞" else "一般", pos3=pos3 if pos3 else "*", pos4="*",
        cType=ctype, cForm=cform, lForm=reading, lemma=lemma, orth=read, orthBase=key,
        pron=reading, pronBase=reading, kana=reading, kanaBase=reading, form=reading, formBase=reading)
    return JoinedWord(surface, feature, snaps, getattr(parts[0], "white_space", ""))


def join_affixes(words, joins=None, library=True, compounds=None, cut_words=None, own_verbs=None, ippai=True):
    """`words` — one tagger call's nodes — with every prefix / suffix run that makes a dictionary word
    joined into one `JoinedWord` (§ above); every other node passes through untouched.

    A prefix joins the noun or な-word after it (不 + 自然, 新 + 幹線, お + 茶); a word then takes the
    suffixes that follow (可能 + 性, 日本 + 人, 子供 + っぽい), up to the longest run that `joins` has —
    the written form: prefix and base as the text writes them (as the tagger read it: `_read`), each suffix
    in its dictionary form.
    Nothing after a number is ever a base (3年生, 三回目, 第3話), nor does a prefix after one join its word:
    三大祭り is "the three great" festivals — 三 + 大 + 祭り, never 三 + 大祭り. `joins` defaults to
    reference_data's table.

    Then a run of words that spells a dictionary compound is one word (§ Words made of words: 上層部,
    一生懸命, 二十歳, 取り掛かる; `compounds` defaults to `compound_joins()`, {} joins none) — except a katakana
    compound the dictionaries don't list inside a katakana name (ビルデイング) — and a compound
    takes its own prefix and suffixes (同性愛 + 者); then two fillers cut out of one interjection are that word (ま +
    あ = まあ) and a sound said over and over that the dictionary doesn't know is its sound word (ハァハァハァ is はあはあ);
    then a sound word + と is that word shown with と (ドキッと); then a word the dictionary lists that the tagger cuts
    at its grammar is that word (§ Words the tagger cuts: くだらない, 知らせる, いつも, ちなみに; `cut_words` defaults to
    `cut_word_tables()`, ({}, {}) joins none), and so are どうして, ようこそ, すみません and 二度と where nothing else can be meant
    (§ Words whose pieces don't give their meaning); then the Kansai forms (§ Kansai), and a verb's stem + つかれ in kana is
    疲れる (§ 〜つかれた: 歩きつかれた); then a verb's "can …" that JMdict lists as a verb of its own is that verb where it
    takes an object or stands alone in the dictionary form (§ A potential that is a verb of its own: 顔を近づける;
    `own_verbs` defaults to `own_verb_table()`, {} reads none so); then kanji 一 + 杯 is 一杯, as kana いっぱい reads (§ Kanji 一杯; `ippai=False`
    keeps them apart: the reference data build); then a たげ the tagger reads as たげる's 連用形 after a verb, before
    だ / です, に / の / さ, a mark, a space or the line's end, is the suffix たげ (§ 〜たげ: 言いたげな). These depend on
    the text alone, so the token store caches them.

    Then a name the tagger cut into pieces is made one word (app/names.py): a katakana name no dictionary
    list spells (logic.names_katakana), and — with `library`, from the library's own tables — a katakana name
    the library keeps using (logic.names_recurring), a kanji name it holds (logic.names_kanji) and a story's own
    kanji term it keeps using as one (logic.names_work_terms). `library=False` is for what must not depend on one
    user's library: the token store's cached tokens (they record the candidates instead) and shared data."""
    if joins is None:
        joins = affix_joins()
    pos1s = [w.feature.pos1 for w in words]     # each token's part of speech, looked at once for every step
    fillers = "感動詞" in pos1s                  # a filler is an interjection (§ Sounds), and no join makes one
    # Only a line holding a prefix, a suffix or a noun that acts as one (`_NOUN_SUFFIXES`, as the tagger read it or as
    # written) can join one: most lines hold none and pass here in C.
    if joins and ("接頭辞" in pos1s or "接尾辞" in pos1s or not _NOUN_SUFFIXES.isdisjoint(map(_ORTH, words))
                  or not _NOUN_SUFFIXES.isdisjoint(map(_SURFACE, words))):
        joined = _join_affix_runs(words, joins)
        if len(joined) != len(words):           # a run was joined: the line's parts of speech are the joined words'
            words, pos1s = joined, [w.feature.pos1 for w in joined]
    if compounds is None:
        compounds = compound_joins()
    if compounds:
        at = []                                  # where each compound landed
        joined = _join_compounds(words, compounds, pos1s, at)
        if joined is not words:
            # A katakana compound the dictionaries don't list gives way to a katakana name around it (ビルデイング):
            # looked at only on lines where one landed.
            if LOGIC.get("names_katakana", True) and any(compounds[joined[k].feature.orthBase][3] & 4 for k in at):
                joined = _give_way_to_names(words, joined, at, compounds)
            # A compound takes its affixes (同性愛 + 者): Part A again, on lines where one meets a prefix or a suffix.
            if joins and any(_meets_an_affix(joined, k) for k in at):
                joined = _join_affix_runs(joined, joins)
            # Neither step makes or takes an adverb: the old list still says whether the line holds one.
            words, pos1s = joined, (None if "副詞" in pos1s else pos1s)
    if fillers or any(map(_UNKNOWN, words)):
        sounds = _sounds(words, fillers)
        if sounds is not words:
            words, pos1s = sounds, None             # a sound word may be an adverb: _join_sokuon_to looks again
        unknown = _unknown_kanji(words)
        if unknown is not words:
            words, pos1s = unknown, None
    words = _join_sokuon_to(words, pos1s)
    if cut_words is None:
        cut_words = cut_word_tables()
    if cut_words[0] or cut_words[1]:
        words = _join_cut_words(words, cut_words[0], cut_words[1])
        words = _whole_words(words)
        if not _FIXED_HEADS.isdisjoint(map(_SURFACE, words)):
            words = _fixed_words(words)
    words = _kansai(words)
    if _TSUKA in map(_SURFACE, words):
        words = _tsukare(words)
    if own_verbs is None:
        own_verbs = own_verb_table()
    if own_verbs:
        words = _own_verbs(words, own_verbs)
    if ippai and _CUP in map(_SURFACE, words):
        words = _ippai(words)
    if _TAGE in map(_SURFACE, words):
        words = _tage(words)
    if LOGIC.get("names_katakana", True):
        words = names.join_katakana(words)
    if library:
        words = names.join_library(words, LOGIC.get("names_recurring", True), LOGIC.get("names_kanji", True),
                                   LOGIC.get("names_work_terms", True))
    # Sounds are no words (§ Sounds are no words): only a line holding an interjection, a katakana gasp or an adverb
    # and a っ has one
    if (fillers or not _GASP_CHARS.isdisjoint(text := "".join(map(_SURFACE, words)))
            or ("っ" in text and "副詞" in map(_POS1, words))):
        words = _mark_sounds(words, fillers)
    return words


def _join_affix_runs(words, joins):
    """join_affixes' prefix / suffix joins (§ above)."""
    out, i, n = [], 0, len(words)
    pronouns = LOGIC.get("pronoun_bases", True)
    while i < n:
        w = words[i]
        f = w.feature
        found = None
        if f.pos1 == "接頭辞":
            if (i + 1 < n and _is_base(words[i + 1], honorific=f.lemma == "御")
                    and not (i and words[i - 1].feature.pos2 == "数詞")):
                base = words[i + 1]
                found = _suffixed(words, i + 1, _read(w) + _read(base),
                                  "名詞" if base.feature.pos1 == "動詞" else base.feature.pos1, joins)
                # A polite お / ご gives way to a longer word its base makes with the suffixes after it:
                # お父上 is お + 父上, never お父 + 上 (お父, おとう, is a word too).
                if found and f.lemma == "御" and _is_base(base):
                    own = _suffixed(words, i + 1, _read(base), base.feature.pos1, joins)
                    if own and own[0] > found[0]:
                        found = None
        elif (i + 1 < n and (words[i + 1].feature.pos1 == "接尾辞" or _read(words[i + 1]) in _NOUN_SUFFIXES)
                and (_is_base(w) or (pronouns and f.pos1 == "代名詞" and not w.is_unk)
                     or (_stem(w) and words[i + 1].feature.pos1 == "接尾辞" and words[i + 1].feature.pos2 == "名詞的"))
                and not (i and words[i - 1].feature.pos2 == "数詞")):
            found = _suffixed(words, i, _read(w), f.pos1, joins)
        if found and found[0] > i:
            end, key, pos1 = found
            out.append(_joined(words[i:end + 1], key, pos1, joins[key]))
            i = end + 1
        else:
            out.append(w)
            i += 1
    return out


# --- Words made of words: dictionary compounds ------------------------------------------------------ #
# UniDic's short units cut a compound into the words it is made of — 上層部 is 上層 + 部, 秘密結社 秘密 + 結社,
# 一生懸命 一生 + 懸命, and in a sentence 取り掛かった is 取り + 掛かっ — so the list counted 上層 and 部 and
# never offered the word the content says. A run is joined back where its spelling is a compound headword of
# JPDB 2024 or Jiten that the tagger reads as those words, distilled at build time into reference_data's
# compound table with the list's reading (株式会社 カブシキガイシャ, never the parts' カイシャ) — minus the
# spellings whose parts meet in general text no more often than chance would have them meet. Kinds:
#   N  two or three nouns — places (日本語, 鳥取県), な-words (自信満々) and pronouns (私生活: 私 + 生活)
#      among them; a な-word last makes a な-word (一生懸命に). Never a number, a person's name, a word the
#      dictionary lacks, or a grammar stem: バカみたい is バカ + みたい. Also a headword the tagger reads otherwise
#      alone that general text writes as nouns (出来損ない: 出来 + 損ない in a sentence, 出来る + 損なう alone).
#      A verb's stem may stand in a noun compound JMdict lists as a noun that the text, or the word alone, writes
#      with one (the dictionaries' mark 8): 立ち[立つ] + 位置, 待ち[待つ] + 時間, a card's 出来る + 損なう. A run of
#      nouns and stems (a verb's plain 連用形, never する's) spelling it joins as the noun — anywhere when it ends
#      in a noun, but when it ends in a stem only where nothing but closing punctuation follows on the line (a
#      card, a known word, a line that is the word): in a sentence 位置づけ + て is the verb.
#   Q  a word holding a numeral that counts nothing (up to four pieces): 十人十色, 二十歳 (はたち), 精一杯.
#      Counts stay apart — 二日, 五分, 十円玉, 三年生 are no table words — and a run that starts with a
#      numeral joins only a Q word, from the first numeral of its run (三 + 十八番 is never 十八番).
#   V  a verb in its 連用形 + a verb (取り + 掛かる, 走り + 出す), keyed as the first is written and the second in
#      its dictionary form. A second verb that also follows a verbal noun + し (勉強し始める) builds by grammar,
#      not the dictionary: the table leaves those out, and 食べ始める stays two words.
# The longest run from the left wins (4, then 3, then 2 pieces); never across a space; never a plural or a
# collective (先生方 is 先生 + 方, as 子供たち is 子供 + たち); and right after a number only where that
# number counts nothing in the word — its first part is no counter (何 + 得意気 joins, 10 + 円玉 doesn't). A
# phrase or a title the dictionaries mark as one (予想通り, 元首相, もののけ姫) joins only while
# logic.phrases_and_titles is on. A compound spelled in katakana alone that the dictionaries don't list (ビルデ =
# ビル + デ: the lists' tails hold pieces of foreign names) gives way to a katakana name around it: inside a longer
# katakana run that app/names.py would make one name from the tagger's own pieces, its pieces go back and the name
# stays one word (ビルデイング, never ビルデ + イング); one they list keeps its join (フジテレビ + アナウンサー). A compound
# keeps its parts: a known compound marks them known, and パターン counts them in context.
_FIRST_POS1 = frozenset(("名詞", "形状詞", "動詞", "代名詞"))     # what a compound can start with (a number is a 名詞)
_LATER_POS1 = frozenset(("名詞", "形状詞", "動詞", "接尾辞", "代名詞"))  # ...and go on with (a numeral word's 歳, 日)
_NA_WORD_CLASSES = frozenset(("一般", "タリ"))                   # a な-word proper — never 助動詞語幹 (みたい, そう)
_COUNTER_CLASSES = frozenset(("助数詞", "助数詞可能"))            # UniDic's own counters (日, 円, 階, 歳)
# A plural or collective suffix, and how the lists read it when it is one: 先生方 is センセイガタ (the tagger
# reads its 方 as ホウ), while 相手方 アイテカタ is a word and 上等 ジョウトウ no plural.
_PLURAL_READINGS = {"たち": ("タチ", "ダチ"), "達": ("タチ", "ダチ"), "ら": ("ラ",), "等": ("ラ",),
                    "ども": ("ドモ",), "共": ("ドモ",), "がた": ("ガタ",), "方": ("ガタ",)}


def _compound_part(word, kind="N"):
    """Can `word` be a part of a dictionary compound of `kind` (§ above)? Never a word the dictionary lacks.
    N: a noun that can carry an affix (`_is_base` — no number, no person's name; a place can: 日本 + 語), a
    pronoun (私 + 生活: a pronoun is a word like a noun, and the table holds only the lists' headwords) or a
    な-word proper (懸命, 満々 — never a grammar stem: みたい, そう). A word joined with its affixes is a part like
    any noun (お味噌 + 汁). Q: also a number or a noun suffix (二十 + 歳, 十 + 人 + 十 + 色). V: a verb other
    than する."""
    if word.is_unk:
        return False
    f = word.feature
    if kind == "V":
        return f.pos1 == "動詞" and f.lemma != "為る"
    if kind == "Q" and (f.pos2 == "数詞" or (f.pos1 == "接尾辞" and f.pos2 == "名詞的")):
        return True
    if f.pos1 == "形状詞":
        return f.pos2 in _NA_WORD_CLASSES
    return f.pos1 == "代名詞" or (f.pos1 == "名詞" and _is_base(word))


def _counter(word):
    """Is `word` a counter — one UniDic files as one (日, 円, 階), or one the lists carry after many numbers
    (人, 冊, 軒)? Right after a number, a compound starting with one is a count, never a word (10 + 円玉)."""
    return word.feature.pos3 in _COUNTER_CLASSES or _read(word) in _counters()


def _plural(last, reading):
    """Does a compound whose last part is written `last` and read `reading` by the lists end in a plural or
    collective suffix (§ above)?"""
    return reading.endswith(_PLURAL_READINGS.get(last, ()))


def _joins_here(words, i, run, entry, fringe):
    """May `run` (words[i:i + len(run)], nouns, a numeral or suffixes) be joined as the table's `entry` — its
    kind, its parts and the guards (§ above)?"""
    kind, numbers = entry[2], [w.feature.pos2 == "数詞" for w in run]
    if kind == "V" or (len(run) > 3 and kind != "Q") or (entry[3] & 1 and not fringe):
        return False
    after_number = i and words[i - 1].feature.pos2 == "数詞"
    if numbers[0]:
        if kind != "Q" or after_number:
            return False
    elif after_number and _counter(run[0]):
        return False
    if any(numbers):
        if numbers[-1]:
            return False                        # never ending in a bare number
        test = "Q"                              # a numeral inside the word counts nothing in it (精 + 一 + 杯)
    else:
        test = "Q" if kind == "Q" else "N"
    return (all(_compound_part(w, test) for w in run) and _pronoun_leads(run)
            and not _plural(_read(run[-1]), entry[1]))


_STEMS = 8                      # the dictionaries' mark: a verb's stem may stand in this noun compound (§ above)
_CLOSING = frozenset("。．.！？!?」』）)】〕…‥―ー～〜")   # what may follow a stem that ends the line's word


def _stem(word):
    """A verb's stem as a noun is written (出来, 損ない, 待ち): its 連用形 in the plain form — never する's, never a sound
    change (損なっ comes only before た / て)."""
    f = word.feature
    return f.pos1 == "動詞" and not word.is_unk and f.lemma != "為る" and str(f.cForm) == "連用形-一般"


_HAN_RE = re.compile(f"[{HAN}]")


def _pronoun_leads(run):
    """Does a pronoun among `run`'s parts stand where a compound may hold one (`_compound_part`)? Only first — 私 +
    生活, これ + 以上, 何 + 一 + つ — and one written in kana alone only before a part holding a kanji: the tagger reads
    kana pieces as pronouns (だれ in この前だれ, ほん, タ), and 前だれ, ほんそれ, はしわたし are no words there. Never
    before a counter: 何 + 年, 何 + 回 ask for a number, and a number + its counter is no word (§ above)."""
    if not any(w.feature.pos1 == "代名詞" for w in run):
        return True
    first = run[0]
    if first.feature.pos1 != "代名詞" or any(w.feature.pos1 == "代名詞" for w in run[1:]) or len(run) < 2:
        return False
    if _counter(run[1]):
        return False
    return bool(_HAN_RE.search(_read(first)) or _HAN_RE.search(_read(run[1])))


def _joins_with_stems(words, i, run, entry, fringe):
    """May `run` (words[i:i + len(run)]), nouns and at least one verb's stem, be joined as the noun compound `entry`
    — one a verb's stem may stand in (the mark 8, § above)? A run ending in a noun joins anywhere (待ち + 時間); one
    ending in a stem only when nothing but closing punctuation follows it on the line — a card, a known word, a line
    that is the word (出来る + 損なう) — never in a sentence, where 位置づけ + て is the verb. The guards of any compound
    hold: never after a number that counts its first part, never a plural."""
    if (entry[2] != "N" or not entry[3] & _STEMS or (entry[3] & 1 and not fringe) or len(run) > 3
            or not any(_stem(w) for w in run) or not all(_stem(w) or _compound_part(w, "N") for w in run)
            or not _pronoun_leads(run)):
        return False
    if i and words[i - 1].feature.pos2 == "数詞" and _counter(run[0]):
        return False
    if _plural(_read(run[-1]), entry[1]):
        return False
    return not _stem(run[-1]) or all(w.feature.pos1 in ("補助記号", "空白") and _CLOSING.issuperset(w.surface)
                                     for w in words[i + len(run):])


_HEADS = (None, frozenset())   # (a compound table, `_heads` of it): made once per table


def _heads(table):
    """Every spelling a word of `table` starts with, short of the whole (上, 上層 for 上層部), held as its hash: a
    run whose text so far hashes to none of them can grow into no table word, so most runs are given up after one
    lookup. Hashes, not the spellings: a third less memory, and a hash two spellings share only lets a run be read
    further — the table itself says what is a word — so the joins are the same. Made once per table, held while it
    is the same object (this runs per line)."""
    global _HEADS
    if _HEADS[0] is not table:
        _HEADS = (table, frozenset(hash(key[:end]) for key in table for end in range(1, len(key))))
    return _HEADS[1]


def _compound_at(words, i, table, heads, fringe):
    """-> (end, key, pos1, entry): the longest dictionary compound starting at words[i] (§ above), or None."""
    first = words[i]
    f = first.feature
    if f.pos1 == "動詞":
        second = words[i + 1]
        g = second.feature
        if g.pos1 == "動詞" and not getattr(second, "white_space", "") and str(f.cForm).startswith("連用形"):
            key = _read(first) + (g.orthBase or _read(second))
            entry = table.get(key)
            if (entry is not None and entry[2] == "V" and not (entry[3] & 1 and not fringe)
                    and _compound_part(first, "V") and _compound_part(second, "V")):
                return i + 1, key, "動詞", entry
        if not _stem(first):
            return None                         # a verb starts no other compound, save as a noun's stem (待ち + 時間)
    key = _read(first)
    if hash(key) not in heads:
        return None
    found = []                                  # (end, key, entry): the table's words from here, shortest first
    for j in range(i + 1, min(len(words), i + 4)):
        w = words[j]
        if w.feature.pos1 not in _LATER_POS1 or getattr(w, "white_space", ""):
            break
        key += _read(w)
        entry = table.get(key)
        if entry is not None:
            found.append((j, key, entry))
        if hash(key) not in heads:
            break
    for end, key, entry in reversed(found):
        run = words[i:end + 1]
        if f.pos1 != "動詞" and _joins_here(words, i, run, entry, fringe):
            return end, key, "形状詞" if words[end].feature.pos1 == "形状詞" else "名詞", entry
        if _joins_with_stems(words, i, run, entry, fringe):
            return end, key, "名詞", entry
    return None


def _meets_an_affix(words, k):
    """Can Part A join more at the compound words[k] — a prefix before it, a suffix after it? Only then is it run
    over the line again: one long subtitle line holding a compound cost a whole second pass."""
    return ((k and words[k - 1].feature.pos1 == "接頭辞")
            or (k + 1 < len(words) and (words[k + 1].feature.pos1 == "接尾辞" or _read(words[k + 1]) in _NOUN_SUFFIXES)))


def _join_compounds(words, table, pos1s=None, at=None):
    """join_affixes' compound joins (§ above): `words` with every compound the table spells joined into one
    word — the same list when none is. `pos1s`: each token's part of speech, when the caller has them; `at`, a
    list, receives where each compound landed. Only a token of a compound's parts of speech followed by another
    is looked at more closely, and most of those are given up after one lookup (`_heads`): the common path
    stays in C."""
    if pos1s is None:
        pos1s = [w.feature.pos1 for w in words]
    first, later = _FIRST_POS1, _LATER_POS1
    starts = [i for i in range(len(pos1s) - 1) if pos1s[i] in first and pos1s[i + 1] in later]
    if not starts:
        return words
    heads, fringe = _heads(table), LOGIC.get("phrases_and_titles", True)
    out, last = None, 0
    for i in starts:
        if i < last:
            continue
        w = words[i]
        if pos1s[i] != "動詞" and hash(w.feature.orth or w.surface) not in heads:
            continue                            # no table word starts so (`_compound_at`'s first test, `_read`)
        found = _compound_at(words, i, table, heads, fringe)
        if found is None:
            continue
        end, key, pos1, entry = found
        if out is None:
            out = []
        out.extend(words[last:i])
        if at is not None:
            at.append(len(out))
        out.append(_joined(words[i:end + 1], key, pos1, (entry[0], entry[1])))
        last = end + 1
    if out is None:
        return words
    out.extend(words[last:])
    return out


def _give_way_to_names(words, joined, at, table):
    """join_affixes' give-way (§ above): `joined` — `words` with the compounds joined, each landed at `at` — with
    every katakana compound the dictionaries don't list (flag 4) that sits inside a longer katakana run the
    katakana-name rule (app/names.py) would make one name from `words` put back in its pieces; that rule then makes
    the run one word. `at` is updated to where the compounds kept landed; `words` itself comes back when every
    compound gave way."""
    listed = names.katakana_headwords()
    if not listed:
        return joined
    runs = [(a, b) for a, b in names.katakana_runs(words) if names.katakana_kind(words[a:b], listed) == "name"]
    if not runs:
        return joined
    out, kept, landed, i = [], [], set(at), 0
    for k, word in enumerate(joined):
        n = len(word.parts) if k in landed else 1
        if (k in landed and table[word.feature.orthBase][3] & 4
                and any(a <= i and i + n <= b and b - a > n for a, b in runs)):
            out.extend(words[i:i + n])          # the name around it wins: the pieces go back
        else:
            if k in landed:
                kept.append(len(out))
            out.append(word)
        i += n
    if len(out) == len(joined):
        return joined
    at[:] = kept
    return words if not kept else out


# --- Sounds the tagger cut or left unknown ------------------------------------------------------------------------ #
# Two fillers cut out of one interjection: in speech without punctuation the tagger may prefer a chain of one-kana
# fillers — ま + あ for まあ, read まー + あー, or あ + あ～ for ああ～ — to the word it lists, and it reads the pair alone
# as that word. Two fillers in a row, each one kana (a stretch mark aside), are the interjection or adverb the pair
# reads as alone: まあ, ああ, いえ, ええ, うん. Only where the pair reads alone as ONE such word: ま + え (したまえ) and
# う + え (うえ～ん) stay as they are, as do two whole interjections (あー + あー, each ああ).
# A sound said over and over: the dictionary lists a sound word said twice (はあはあ, ふふ, だらだら), and the tagger
# leaves the same sound said three times or more as a katakana word it doesn't know (ハァハァハァ, ﾌﾌﾌﾌﾌ), counted as an
# unknown word of its own. Such a word is the sound word the tagger reads that sound said twice as, alone, when it is
# one — an interjection or an adverb — shown as written: ハァハァハァ is はあはあ's. A sound whose double is no such word
# stays as it was (ヘヘヘ: ヘヘ reads as two words; ゼロゼロゼロ).
_UNKNOWN, _POS1, _POS2 = attrgetter("is_unk"), attrgetter("feature.pos1"), attrgetter("feature.pos2")
_ONE_KANA = re.compile(f"^[{KANA_LETTERS}][ー〜]*$")      # UniDic spells some fillers with 〜 (え〜)
_KATAKANA_WORD = re.compile("^[\u30a1-\u30fa\u30fc-\u30ff]+$")
_SOUND_POS1 = frozenset(("感動詞", "副詞"))
_FILLER_MARKS = re.compile("[ー〜]")


def _sound_word(spelling):
    """The tagger's feature for `spelling` read alone, when it reads it as ONE interjection or adverb it knows — else
    None (asked once per spelling: app/names.py keeps the answers)."""
    whole = names._read_whole(spelling)
    return whole if whole is not None and whole.pos1 in _SOUND_POS1 else None


def _repeated_unit(text):
    """The sound a katakana word says three times or more, less a final ッ or ー (ハァ in ハァハァハァ, フ in フフフフッ) —
    else None."""
    if not _KATAKANA_WORD.match(text):
        return None
    spelling = text.rstrip("ッー")
    n = len(spelling)
    for k in range(1, n // 3 + 1):
        if n % k == 0 and spelling == spelling[:k] * (n // k):
            return spelling[:k]
    return None


def _sounds(words, fillers):
    """join_affixes' sounds (§ above): `words` with each unknown sound said three times or more read as its sound word
    and — on a line holding an interjection (`fillers`) — each pair of fillers that reads alone as one word joined into
    it; the same list when there is none. Only the unknown words and the fillers are looked at, each found in C."""
    n, found = len(words), {}           # where a sound word goes -> (the word, how many tokens it takes the place of)
    for i in compress(range(n), map(_UNKNOWN, words)):
        unit = _repeated_unit(_read(words[i]))
        whole = _sound_word(unit * 2) if unit else None
        if whole is not None:
            found[i] = (ReadNode(words[i].surface, whole, False, getattr(words[i], "white_space", "")), 1)
    if fillers:
        free = 0                        # the first token no pair has taken yet
        for i in compress(range(n - 1), map(eq, map(_POS2, words), repeat("フィラー"))):
            w, v = words[i], words[i + 1]
            if (i >= free and v.feature.pos2 == "フィラー" and not getattr(v, "white_space", "")
                    and _ONE_KANA.match(_read(w)) and _ONE_KANA.match(_read(v))):
                spelling = _read(w) + _read(v)
                whole = _sound_word(spelling) or _sound_word(_FILLER_MARKS.sub("", spelling))
                if whole is not None:
                    parts = ((w.surface, w.feature), (v.surface, v.feature))
                    found[i] = (JoinedWord(w.surface + v.surface, whole, parts, getattr(w, "white_space", "")), 2)
                    free = i + 2
    if not found:
        return words
    out, last = [], 0
    for i in sorted(found):
        word, width = found[i]
        out.extend(words[last:i])
        out.append(word)
        last = i + width
    out.extend(words[last:])
    return out


# --- Sounds are no words ------------------------------------------------------------------------------------------- #
# An interjection that is only a sound is said, not learned: never a use, a list row, an unknown in a sentence or a
# card. A sound is one of UniDic's fillers (フィラー: えー, あのー, えっと), an interjection of one mora said alone or cut
# short (あ, え, ん, は？, あっ, ほっ, なっ, ちぇっ — the sokuon is no mora here, a stretch is one: ねー stays ねえ), or a
# laugh: a mora with a consonant said twice or more, after at most one other mora (ふふ, ははは, くくっ, えへへ, あはは,
# はっはっは). A katakana gasp the tagger reads as a foreign name (ウッ, ナッ: one mora cut short) is one too.
# Only where it stands on its own, between marks, spaces or its line's edges, a mark or a space on one side at least:
# glued to a word, the tagger may have cut a word or a set phrase there (あっ + という + 間, 目 + ん + 玉, 様 + あー +
# 見る), and it stays as it is read — but for a と that ends the utterance: えっ + と, read in a longer line, is the
# filler えっと the tagger cut. A word read alone (a card's word, a known entry, an Ignore line: あっ, えっと) is a word
# given, never an utterance, and stays one; a subtitle cue alone has its 。 (close_cue), so えへへ said alone goes.
# Every other interjection is a word — ありがとう, こんにちは, はい, うん, ええ, ああ, おい, ねえ, くそ, よし, おっと —
# and nothing else changes: ほっと and はっと are adverbs, なっ in なっちゃった is 成る. Its text stays in the sentence;
# word_lemma counts it as no word (SoundNode), as it does a mark. A cry the tagger reads as a sound-symbolic adverb cut
# short (ぐぐっ, タタッ, ジジッ: 副詞 ぐぐ) is a sound too when one mora is said twice or more, standing on its own as above
# and never before a glued と / に (ぐぐっと押す is the adverb); one mora cut short (フッ, ふっ, くっ read as an adverb)
# stays a word.
class SoundNode(ReadNode):
    """An interjection that is a sound (§ Sounds are no words): read like the node it was, counted as no word."""
    __slots__ = ()


_SOUND_EDGES = frozenset(("補助記号", "空白"))
_GASP_ENDS = ("ッ", "ｯ")     # a katakana gasp ends so, full width or half (str.endswith takes the tuple)
_GASP_CHARS = frozenset(_GASP_ENDS)
_CUT_SHORT = ("っ",) + _GASP_ENDS        # a sound-symbolic adverb cut short ends so (ぐぐっ, タタッ)
_ADVERB_GLUED = ("と", "に")              # after a sound-symbolic adverb, glued: its own と-form (ぐぐっと), never a cry
_SOUND_SHAPES = {}          # (surface, kind) -> whether it is a sound's shape, asked once per spelling
_SMALL_JOINING = frozenset("ゃゅょゎ")
_SMALL_VOWELS = frozenset("ぁぃぅぇぉ")
_PLAIN_VOWELS = frozenset("あいうえお")


def _vowel(kana):
    """The vowel a hiragana letter ends in, from its Unicode name (HIRAGANA LETTER KA -> A; ん -> N)."""
    return unicodedata.name(kana, "?")[-1]


def _morae(surface):
    """`surface`'s morae as a sound says them — hiragana, katakana folded; っ is none; a stretch (ー 〜 ～, or a small
    vowel after its own vowel) is the mora "ー"; a small ゃ or ぇ joins the kana before it — or None when it holds
    anything but kana, or starts with a stretch."""
    out = []
    for ch in surface:
        if "ァ" <= ch <= "ヶ":
            ch = chr(ord(ch) - 0x60)
        if ch == "っ":
            continue
        if ch in "ー〜～" or (ch in _SMALL_VOWELS and out and _vowel(out[-1][-1]) == _vowel(ch)):
            if not out:
                return None
            out.append("ー")
        elif ch in _SMALL_JOINING or ch in _SMALL_VOWELS:
            if not out or out[-1] == "ー":
                return None
            out[-1] += ch
        elif "ぁ" <= ch <= "ゖ":
            out.append(ch)
        else:
            return None
    return out


def _sound_shape(surface, kind):
    """Is `surface` a sound's shape (§ above)? `kind`: "i" an interjection, "f" a filler, "n" a katakana proper noun,
    "a" a sound-symbolic adverb cut short (a laugh's shape, as an interjection's: one mora said twice or more after
    at most one other — never one mora alone)."""
    held = _SOUND_SHAPES.get((surface, kind))
    if held is None:
        morae = _morae(surface)
        if kind == "f":
            held = True
        elif not morae:
            held = False
        elif kind == "n":
            held = len(morae) == 1 and surface[-1] == "ッ"
        elif len(morae) == 1:
            held = kind == "i"          # an adverb of one mora cut short (フッ, くっ) stays a word
        else:
            last, k = morae[-1], 1
            while k < len(morae) and morae[-1 - k] == last:
                k += 1
            held = last not in _PLAIN_VOWELS and last not in ("ん", "ー") and k >= 2 and len(morae) - k <= 1
        if len(_SOUND_SHAPES) > 5000:       # a library's sounds are a few hundred spellings: start again past that
            _SOUND_SHAPES.clear()
        _SOUND_SHAPES[(surface, kind)] = held
    return held


def _sound_ends(words, j):
    """How an utterance ends before words[j]: 2 at a space or a mark, 1 at the line's end, 0 not at all."""
    if j >= len(words):
        return 1
    return 2 if getattr(words[j], "white_space", "") or words[j].feature.pos1 in _SOUND_EDGES else 0


def _sound_kind(w):
    """The kind `_sound_shape` judges `w` as ("f", "i", "n", "a"), or None when no sound can be one."""
    f = w.feature
    if isinstance(w, JoinedWord):
        return None
    if f.pos1 == "感動詞":
        return "f" if f.pos2 == "フィラー" else "i"
    if f.pos1 == "副詞":
        return "a" if w.surface.endswith(_CUT_SHORT) else None
    return "n" if f.pos2 == "固有名詞" and _read(w)[-1:] == "ッ" else None


def _mark_sounds(words, fillers):
    """join_affixes' last step (§ above): `words` with each sound standing on its own a SoundNode — the same list when
    there is none. Sounds in a row stand together (あっあっ, う + え～ + ん): the run is between marks, or none of it is.
    Only the interjections (on a line holding one: `fillers`) and the words ending in っ or ッ are looked at, found in
    C."""
    n = len(words)
    seen = set(compress(range(n), map(eq, map(_POS1, words), repeat("感動詞")))) if fillers else set()
    seen.update(compress(range(n), map(methodcaller("endswith", _CUT_SHORT), map(_SURFACE, words))))
    sounds = []
    for i in sorted(seen):
        kind = _sound_kind(words[i])
        if kind and _sound_shape(_read(words[i]), kind):      # as the tagger read it: ｱｯ is アッ
            if (kind == "a" and i + 1 < n and words[i + 1].surface.startswith(_ADVERB_GLUED)
                    and not getattr(words[i + 1], "white_space", "")):
                continue                                       # ぐぐっと: the adverb's own と-form
            sounds.append(i)
    out, k = None, 0
    while k < len(sounds):
        a = b = sounds[k]
        while k + 1 < len(sounds) and sounds[k + 1] == b + 1:      # a run of sounds, glued or spaced
            k += 1
            b = sounds[k]
        k += 1
        left = 1 if a == 0 else (2 if getattr(words[a], "white_space", "") or words[a - 1].feature.pos1 in _SOUND_EDGES
                                 else 0)
        right = _sound_ends(words, b + 1) or (words[b + 1].surface == "と" and _sound_ends(words, b + 2))
        if left + right < 3:        # glued to a word on a side (0), or a word read alone (1 + 1): no sound
            continue
        if out is None:
            out = list(words)
        for i in range(a, b + 1):
            w = words[i]
            out[i] = SoundNode(w.surface, w.feature, w.is_unk, getattr(w, "white_space", ""))
    return words if out is None else out


# Words the tagger doesn't know: UniDic reads kanji it has no word for two at a time as an unknown word, and a kanji
# after (or before) them that it knows as that word — a rare name was cut so (犍陀多 read 犍陀 + 多, 多 a noun, a な-word
# or a name by the sentence), and the cut piece became a list word. An unknown word of two kanji or more, the
# one-kanji nouns / な-words (or more unknown kanji) after it and the unknown kanji before it, no space between, are
# one word the dictionary lacks (names.one_word): never a number, a suffix, a word the tagger reads as more than one
# kanji (犍陀 + 多く), nor an honorific, a plural or a position word last (names._TERM_LAST: 犍陀 + 様). A known kanji
# before it stays its own word (今 / 父 / 王 + 犍陀多). A lone unknown kanji (奏 + 汰) is the library's to judge
# (app/names.py: a kanji name, a work's term — runs of one-kanji pieces, which skip 犍陀). Not caught: the tagger
# reading the kanji after it as a prefix of the next word (犍陀 + 多 + 今…).
_ALL_KANJI = re.compile(f"^[{HAN}]+$")
_UNKNOWN_KANJI_PIECE = frozenset(("名詞", "形状詞"))


def _unknown_kanji_word(w, least=1):
    return (w.is_unk and len(w.surface) >= least and not isinstance(w, JoinedWord)
            and _ALL_KANJI.match(w.surface) is not None)


def _unknown_kanji_piece(w):
    """May `w` stand in an unknown kanji word (§ above): another unknown kanji word, or one kanji read as a noun or a
    な-word that is no number?"""
    if _unknown_kanji_word(w):
        return True
    f = w.feature
    return (len(w.surface) == 1 and f.pos1 in _UNKNOWN_KANJI_PIECE and f.pos2 != "数詞"
            and not isinstance(w, JoinedWord) and _ALL_KANJI.match(w.surface) is not None)


def _unknown_kanji(words):
    """join_affixes' unknown kanji words (§ above): `words` with each made one word; the same list when none is."""
    out, last, k, n = [], 0, 0, len(words)
    while k < n:
        if not _unknown_kanji_word(words[k], 2):
            k += 1
            continue
        a, b = k, k + 1
        while a > last and _unknown_kanji_word(words[a - 1]) and not getattr(words[a], "white_space", ""):
            a -= 1
        while b < n and _unknown_kanji_piece(words[b]) and not getattr(words[b], "white_space", ""):
            b += 1
        while b - 1 > k and words[b - 1].surface in names._TERM_LAST:
            b -= 1
        if b - a >= 2:
            out.extend(words[last:a])
            out.append(names.one_word(words[a:b]))
            last = b
        k = b
    if not last:
        return words
    out.extend(words[last:])
    return out


# A sound word ending in っ / ッ said with と — ドキッと, ざっと, ぎゅっと. UniDic files the sound word as an
# adverb and cuts the と off as a particle, so the list counted ドキッ and a card mined as ドキッと reached its
# row only by dropping the ending. The adverb and its と are one token: the same word shown with と — UniDic's
# lemma and reading kept (どき / ドキ), so it counts on the adverb's own row, shown ドキッと where the text
# writes it so, and a known ぐっ makes ぐっと known. Only a kana adverb ending in っ directly followed by the case
# particle と: 「バシッ」と, バシッ！と and 行っとく stay as they are; ポンと and くるりと, whose と is optional,
# too.
_SOKUON_ADVERB = plan_rules._SOKUON_ADVERB      # one pattern: _display_orth reads a sound word's と by it too


def _join_sokuon_to(words, pos1s=None):
    """join_affixes' sound word + と (§ above): the same list when there is none. `pos1s`: each token's part of
    speech, when the caller has them — most lines hold no adverb, and that test stays in C."""
    if pos1s is None:
        pos1s = [w.feature.pos1 for w in words]
    if "副詞" not in pos1s:
        return words
    out, last, n = None, 0, len(words)
    for i in [i for i, pos1 in enumerate(pos1s) if pos1 == "副詞"]:
        if i < last or i + 1 >= n:
            continue
        w, following = words[i], words[i + 1]
        f = w.feature
        if (_read(following) != "と" or following.feature.pos2 != "格助詞"
                or not _SOKUON_ADVERB.match(_read(w))):
            continue
        if out is None:
            out = []
        out.extend(words[last:i])
        out.append(_joined(words[i:i + 2], (f.orthBase or _read(w)) + "と", "副詞",
                           (f.lemma or w.surface, f.lForm or f.kana or "")))
        last = i + 2
    if out is None:
        return words
    out.extend(words[last:])
    return out


# --- Words the tagger cuts at their grammar: the dictionary's words -------------------------------------------- #
# UniDic's short units read some words as a word + its grammar: くだらない 'trivial' is 下る 'descend' + the negative
# ない, つまらない 'boring' 詰まる 'be packed' + ない, 思わず 'involuntarily' 思う + ず, 知らせる 'inform' 知る + the
# causative せる — so the list counted another verb for each use; いつも 'always' is いつ 'when' + も, ちなみに 'by the
# way' 因み + に, どうにか 'somehow' どう + に + か, and a clause's opening でも 'but' two particles. JMdict lists each as
# a word of its own, and such a run is that word (app/dictionary_data.py, built by scripts/build_reference_data.py):
#   A verb + its negative or causative (ない; ず, ぬ, ん; せる, させる) — never only tense, politeness or aspect
#     (変わった, すみません), never after a light verb (される is する's passive) — where JMdict's editors list the whole
#     as a word: a priority tag of a curated list (ichi, spec). 変わらない 'constant', marked only as frequent in the
#     news, is 変わる's negative in nearly every use; 知らない and 足りない carry no tag. A word JMdict says is usually
#     written in kana counts only as written in kana: すまない 'sorry', never 済まない (済む's negative: では済まない).
#     Keyed by its dictionary form when it conjugates (くだら + なかっ is くだらない's past: くだらなかっ + た), else as
#     written (思わず, 絶えず).
#   A word + particles JMdict lists as an adverb or a conjunction (never only as an expression: those stay pieces, and
#     the phrase rows carry them) — a curated word that JPDB 2024 and Jiten each rank about as often as general text
#     holds the run — whose first word is a closed-class word: particles opening a clause (でも; never after a word, a
#     closing bracket or a quote: 『題』でも is the title + で + も), a pronoun (いつも, それとも), an adverb with more
#     than an optional と / に after it (どうにか; すぐに is すぐ's) — or a noun the lists rank rarer alone than the
#     whole (因み in ちなみに; 本当に stays 本当 + に). A run inside a longer dictionary spelling is that spelling's
#     pieces (か + どう + か is かどうか, それに + し + て + も それにしても).
# The longest match from the left wins. Each is a word of its own: it counts as itself, never as known through its
# parts (knowing それ, と and も is no knowing それとも).
_CUT_CONTENT = frozenset(("名詞", "代名詞", "副詞", "形状詞", "連体詞", "接続詞", "感動詞"))
_CLOSERS = frozenset("」』）)】〕〉》］]｝}’”〟")      # a closing bracket or quote: a quoted name takes a particle
_MEASURES = frozenset("%％‰℃°")           # a measure's sign ends its number: 50%でも is 50% + で + も
_CUT_HEADS = (None, None, frozenset(), frozenset(), frozenset())   # (aux, particles, their first words, either)


def cut_word_tables():
    """(verb + auxiliary words, word + particle words): app/dictionary_data.py's tables (§ above) — {key: [lemma,
    reading, pos1, first word as read, …]} — resolved once; ({}, {}) when the module or a table can't be read: such
    words stay in UniDic's pieces."""
    return _resolved("cut_word_tables", _cut_word_tables)


def _cut_word_tables():
    return _dictionary_table("aux_words", {}), _dictionary_table("particle_words", {})


def _cut_heads(aux, particles):
    """The first words, as read, of `aux`'s and `particles`' words, and both together — made once per tables: a line
    holding none of them holds no such word, and that test runs in C."""
    global _CUT_HEADS
    if _CUT_HEADS[0] is not aux or _CUT_HEADS[1] is not particles:
        a, p = frozenset(e[3] for e in aux.values()), frozenset(e[3] for e in particles.values())
        _CUT_HEADS = (aux, particles, a, p, a | p)
    return _CUT_HEADS[2:]


def _clause_start(words, i):
    """Nothing before words[i] on the line but punctuation that opens or separates: a case particle needs a word
    before it, so particles there open a clause (え、でも). Never after a closing bracket or quote (『題』でも)."""
    if not i:
        return True
    before = words[i - 1]
    return (before.feature.pos1 in ("補助記号", "空白")
            and not (before.surface and (before.surface[-1] in _CLOSERS or before.surface[-1] in _MEASURES)))


def _aux_word(words, i, aux):
    """(end, key) of the longest verb + auxiliaries at words[i] that `aux` holds — keyed by its dictionary form (the
    last auxiliary's) when it conjugates, else as written — or None."""
    w = words[i]
    if w.is_unk or w.feature.pos1 != "動詞":
        return None
    j, n = i + 1, len(words)
    while j < n and words[j].feature.pos1 == "助動詞" and not getattr(words[j], "white_space", ""):
        j += 1
    for end in range(j, i + 1, -1):
        written, last = "".join(map(_read, words[i:end - 1])), words[end - 1]
        key = written + _read(last)
        entry = aux.get(key)
        if entry is not None and not entry[4]:
            return end, key
        key = written + (last.feature.orthBase or _read(last))
        entry = aux.get(key)
        if entry is not None and entry[4]:
            return end, key
    return None


def _blocked(words, i, end, longer):
    """Does one of `longer` (longer dictionary spellings) hold words[i:end] here — on the tokens' bounds, reaching
    before it or after it?"""
    n = len(words)
    for a in range(max(0, i - 3), i + 1):
        for b in range(end, min(n, end + 4) + 1):
            if (a < i or b > end) and "".join(map(_read, words[a:b])) in longer:
                return True
    return False


# それに right before a verb that takes に is それ + に, no それに 'besides': それに乗る, それについて, それによると. A verb that
# can go on with either (それに言いたいことがある, それに疲れた) isn't here, and a space between them says 'besides' as often.
_NI_VERBS = frozenset(("乗る", "乗せる", "つく", "因る", "関する", "対する", "気付く", "比べる", "答える", "応える", "触る", "触れる",
                       "従う", "慣れる", "取り組む", "耐える", "続く", "応ずる", "似る", "立ち向かう", "関わる", "しがみ付く",
                       "掛かる", "掛ける", "こだわる", "備える", "合わせる", "越す", "引き替える", "向き合う", "向かい合う",
                       "加える", "加わる", "屈する", "当て嵌まる", "かまける", "伴う", "基づく", "逆らう", "反する", "値する",
                       "沿う", "適する", "打ち勝つ", "免ずる", "見合う", "頼る", "甘える", "甘んずる", "縋る", "類する",
                       "当たる", "近付く", "付き合う", "取り掛かる", "勝る", "見舞われる", "巻き込む"))


def _takes_ni(after):
    """Is `after`, the word right after それに, a verb it is the に of (§ above)?"""
    return (after.feature.pos1 == "動詞" and after.feature.lemma in _NI_VERBS
            and not getattr(after, "white_space", ""))


def _particle_word(words, i, particles):
    """(end, key) of the longest word + particles (or particles opening a clause) at words[i] that `particles`
    holds, unless a longer dictionary spelling holds it here — or None."""
    w = words[i]
    first = w.feature.pos1
    if w.is_unk or not (first in _CUT_CONTENT or (first == "助詞" and _clause_start(words, i))):
        return None
    j, n = i + 1, len(words)
    while j < n and j - i <= 3 and words[j].feature.pos1 == "助詞" and not getattr(words[j], "white_space", ""):
        j += 1
    for end in range(j, i + 1, -1):
        key = "".join(map(_read, words[i:end]))
        entry = particles.get(key)
        if entry is not None:
            if bool(entry[4]) != (first == "助詞") or (entry[5] and _blocked(words, i, end, entry[5])):
                return None
            if key == "それに" and end < n and _takes_ni(words[end]):
                return None
            return end, key
    return None


def _join_cut_words(words, aux, particles):
    """join_affixes' words the tagger cuts at their grammar (§ above): `words` with each joined into one word — the
    same list when there is none. Only a token whose text heads such a word is looked at, found in C."""
    heads_aux, heads_particles, heads = _cut_heads(aux, particles)
    hits = list(compress(range(len(words) - 1), map(heads.__contains__, map(_ORTH, words))))
    if not hits:
        return words
    out, last = None, 0
    for i in hits:
        if i < last:
            continue
        head, found, table = _ORTH(words[i]), None, None
        if head in heads_aux:
            found, table = _aux_word(words, i, aux), aux
        if found is None and head in heads_particles:
            found, table = _particle_word(words, i, particles), particles
        if found is None:
            continue
        end, key = found
        entry = table[key]
        word = _joined(words[i:end], key, entry[2], (entry[0], entry[1]))
        if entry[2] == "形容詞":
            word.feature = word.feature._replace(cType="形容詞")    # ない conjugates as an adjective does
        if out is None:
            out = []
        out.extend(words[last:i])
        out.append(word)
        last = end
    if out is None:
        return words
    out.extend(words[last:])
    return out


# --- Everyday words cut in pieces --------------------------------------------------------------------------------- #
# More words JMdict lists whole that UniDic cuts, each joined only where nothing else can be meant: `_WHOLE` names, by the
# text of its first piece, the rules that look at it. A rule gives (end, lemma, reading, part of speech) or None, and the
# first that finds a word wins. Like the words above, each counts as itself, never as known through its pieces.
#
# A conjunction made of grammar, where it opens a sentence or a clause (`_clause_start`: a mark before it, never a closing
# quote, never a mere space — 俺はコサックだから has a word before it): だから, それから, ところで, だが … Left in pieces:
#   after a pause mark with nothing following (学生…だから。), the clause before it goes on;
#   だから, ですから   before こそ, って, と言う: expressions of their own;
#   だって   as hearsay (だってよ。 だってさ。 だって思ってる) or a question (だって？);
#   では   before ない, ある (its noun stood in the subtitle before) and in ではまた, a phrase of its own;
#   それでは   but before a word one goes on with (始める, なぜ, 皆さん) or a mark — then with nothing after it that says
#              what 'with that' is or isn't (それでは、無理だ; それでは、効率が良くない);
#   それから   before の, と, だ and a verb of leaving (それから逃げる: それ is a thing);
#   ところが   before ある, 好き, 良い: the 'place' of a clause cut in two; ところがどっこい;
#   よって, したがって   before a verb, an ending or nothing (よって引き起こされた, 従ってます): によって, 従う.
# または is 'or' anywhere.
#
# A count of things, 一つ to 九つ (ひとつ, １つ: the same row) and いくつ, is one word — but not as the end of a longer number
# (三十一つ, 1/6つ, 1.5つ), nor in 真っ二つ, 五つ子. A 一日 the tagger reads ツイタチ 'the first of the month' is いちにち 'one day'
# unless a month stands before it (五月一日, 五月の一日).
#
# Everyday words (`_everyday`): 久しぶり, とんでもない, 相変わらず, 少なくとも, こちらこそ, かしこまりました; いってらっしゃい but not after
# a particle (海に行ってらっしゃい: go) or before ます; いただきます only as the whole line (はい, では, じゃ may stand before it:
# させていただきます is grammar).
#
# A question word or a pointing word with its particle (`_pronoun_word`): いつか, 誰か, いつでも, 何でも, それほど, これから, 今にも,
# 何だか; 少しも and 何も only with a negative after them. In pieces where the question or the pointing is meant:
#   'who / when / what it is' (誰か知ってる, 何だか分からない, 犯人は誰か): a word of knowing or asking next (`_asks`), or
#   が, は before it with nothing behind, かな or かね？ (完成はいつかな, 誰かね？); 前だれ + か;
#   何でも   in いくら何でも, 何が何でも, 何でもない, 何でもいい;   何も   in 何もない, 何もかも, 何もならない;
#   これから   before 先, と and a verb of leaving or of telling from it (これから分かる);   ほんの少しも; 何が何だか.
#
# 留まる is とどまる 'stay' (`_remain`), the row its kana has, never 止まる 'stop' as the tagger reads it — but とまる where an eye, an
# ear, a heart or a perch is before it (目に留まる, 枝に留まる).
_OPENERS = {"だから": "ダカラ", "ですから": "デスカラ", "だが": "ダガ", "だけど": "ダケド", "だって": "ダッテ",
            "それから": "ソレカラ", "それでは": "ソレデハ", "それなのに": "ソレナノニ", "ところで": "トコロデ",
            "ところが": "トコロガ", "では": "デハ", "しかしながら": "シカシナガラ", "したがって": "シタガッテ",
            "従って": "シタガッテ", "よって": "ヨッテ"}
_OPENER_SIZE = max(map(len, _OPENERS))
_SENTENCE_ENDS = frozenset("。．.！!？?…⋯・｡")
_EITHER_SIDE = frozenset("\"'−-＞>")    # a mark that opens or closes: glued to a word before it, it closes
_LEAVING = frozenset(("離れる", "逃げる", "逃れる", "抜け出す", "抜ける", "守る", "離す", "降りる", "学ぶ", "得る", "外す",
                      "遠ざかる", "隠れる", "出る", "脱する", "目"))
_THEN_ON = frozenset(("皆さん", "皆様", "次", "早速", "始める", "失礼", "失敬", "続ける", "参る", "御免", "さようなら", "お休み",
                      "何故", "紹介", "発表", "質問", "本日", "今日"))
_WITH_THAT = frozenset(("足りる", "意味", "困る", "駄目", "済む", "無い", "ない", "有る", "御座る", "行ける", "成る", "遅い",
                        "不十分", "十分", "無理", "同じ", "いけない", "つまらない", "不味い", "満足", "納得", "良い", "解決",
                        "仕方", "しょうが"))


def _is_mark(word):
    return word.feature.pos1 in ("補助記号", "空白")


def _ends(words, i):
    """Does the sentence end at words[i], or trail off there?"""
    return i >= len(words) or (_is_mark(words[i]) and words[i].surface[:1] in _SENTENCE_ENDS)


def _lemma_at(words, i):
    return words[i].feature.lemma if i < len(words) else None


def _opener(words, i):
    """The conjunction made of grammar that opens a clause at words[i] (§ above)."""
    if not _clause_start(words, i):
        return None
    if (i > 1 and words[i - 1].surface in _EITHER_SIDE and not getattr(words[i - 1], "white_space", "")
            and not _is_mark(words[i - 2])):
        return None                     # ("猫"だから, ニッキ−だって: the mark ends the word before it)
    written, end, found = words[i].surface, i + 1, None
    while (end < len(words) and len(written) < _OPENER_SIZE and not getattr(words[end], "white_space", "")
           and (words[end].feature.pos1 in ("助詞", "助動詞"))):
        written += words[end].surface
        end += 1
        if written in _OPENERS:
            found = end, written
    if found is None or not _goes_on(words, i, *found):
        return None
    end, written = found
    return end, "したがって" if written == "従って" else written, _OPENERS[written], "接続詞"


def _goes_on(words, i, end, written):
    """Does the clause go on after words[i:end] as the conjunction `written` takes it (§ above)?"""
    last = _ends(words, end)
    if i and last and words[i - 1].surface[-1:] not in "。！？!?｡":
        return False
    after = words[end] if end < len(words) else None
    said, lemma = (after.surface, after.feature.lemma) if after is not None else ("", None)
    if written in ("だから", "ですから"):
        return not (said in ("こそ", "って") or (said == "と" and _lemma_at(words, end + 1) == "言う"))
    if written == "だって":
        return not (said in ("？", "?") or lemma == "思う" or (said in ("よ", "さ", "ね") and _ends(words, end + 1)))
    if written == "では":
        return said != "また" and lemma not in ("ない", "無い", "有る", "御座る")
    if written == "それでは":
        if after is None or lemma in _THEN_ON:
            return True
        if not _is_mark(after):
            return False
        for k in range(end + 1, len(words)):
            if _is_mark(words[k]) and words[k].surface[-1:] in "。！？!?｡":
                break
            if words[k].feature.lemma in _WITH_THAT:
                return False
        return _lemma_at(words, end + 1) != "又"
    if written == "それから":
        if said in ("は", "も"):
            lemma = _lemma_at(words, end + 1)           # (それからは逃れられない)
        return said not in ("の", "と") and lemma not in _LEAVING and lemma not in ("だ", "です")
    if written == "ところが":
        return lemma not in ("有る", "無い", "ない", "好き", "良い") and not said.startswith("どっこい")
    if written in ("よって", "したがって", "従って"):
        return after is None or not (last or after.feature.pos1 in ("動詞", "助動詞", "助詞"))
    return True


def _or(words, i):
    """または / 又は 'or'."""
    if i + 1 < len(words) and words[i + 1].surface == "は" and not getattr(words[i + 1], "white_space", ""):
        return i + 2, "または", "マタハ", "接続詞"
    return None


_THINGS = {n: (n + "つ", reading) for n, reading in (
    ("一", "ヒトツ"), ("二", "フタツ"), ("三", "ミッツ"), ("四", "ヨッツ"), ("五", "イツツ"), ("六", "ムッツ"), ("七", "ナナツ"),
    ("八", "ヤッツ"), ("九", "ココノツ"))}
_THINGS.update({d: _THINGS[n] for digits in ("123456789", "１２３４５６７８９") for d, n in zip(digits, "一二三四五六七八九")})
_THING_HEADS = tuple(_THINGS) + ("ひと", "ふた", "みっ", "よっ", "いつ", "むっ", "なな", "やっ", "ここの")


def _counts_on(words, i):
    """Is the number at words[i] the end of a longer one (三十一, 1/6, 1.5), or 真っ二つ's?"""
    before = words[i - 1] if i else None
    if before is None or getattr(words[i], "white_space", ""):
        return False
    if before.feature.pos2 == "数詞" or _numberish(before.surface[-1:]) or before.surface in ("真っ", "まっ", "何", "数"):
        return True
    return i > 1 and before.surface in (".", "．", ",", "，", "/", "／", ":", "：") and (
        words[i - 2].feature.pos2 == "数詞" or _numberish(words[i - 2].surface[-1:]))


def _things(words, i):
    """一つ to 九つ (§ above)."""
    w = words[i]
    found = _THINGS.get(w.surface) or _THINGS.get(w.feature.lemma)
    if (found is None or w.feature.pos2 != "数詞" or i + 1 == len(words) or words[i + 1].surface != "つ"
            or getattr(words[i + 1], "white_space", "") or _counts_on(words, i) or _said_at(words, i + 2) == "子"):
        return None
    return i + 2, *found, "名詞"


def _how_many(words, i):
    """いくつ (§ above)."""
    if (i + 1 < len(words) and words[i + 1].surface == "つ" and words[i].feature.lemma == "幾"
            and not getattr(words[i + 1], "white_space", "")):
        return i + 2, "幾つ", "イクツ", "名詞"
    return None


def _one_day(words, i):
    """一日 'one day' read as the first of a month (§ above)."""
    if words[i].feature.lForm != "ツイタチ":
        return None
    k = i - 1
    if k > 0 and words[k].surface == "の":
        k -= 1
    if k >= 0 and words[k].surface[-1:] == "月":
        return None
    return i + 1, "一日", "イチニチ", "名詞"


def _said_at(words, i):
    return words[i].surface if i < len(words) else ""


_BEFORE_THE_MEAL = frozenset(("では", "それでは", "じゃ", "じゃあ", "はい", "さあ", "うん", "わあ", "わーい", "で", "は"))


def _everyday(words, i):
    """An everyday word cut in pieces (§ above)."""
    said, after, third = words[i].surface, _said_at(words, i + 1), _said_at(words, i + 2)
    if said in ("久し", "ひさし"):
        return (i + 2, "久しぶり", "ヒサシブリ", "名詞") if after in ("ぶり", "振り") else None
    if said == "とんでも":
        return (i + 2, "とんでもない", "トンデモナイ", "形容詞") if _lemma_at(words, i + 1) in ("無い", "ない") else None
    if said in ("相", "あい"):
        return ((i + 3, "相変わらず", "アイカワラズ", "副詞") if _lemma_at(words, i + 1) == "変わる" and third == "ず"
                else None)
    if said in ("少なく", "すくなく"):
        end = i + 2 if after == "とも" else i + 3 if (after, third) == ("と", "も") else None
        return (end, "少なくとも", "スクナクトモ", "副詞") if end else None
    if said in ("こちら", "此方"):
        return (i + 2, "こちらこそ", "コチラコソ", "感動詞") if after == "こそ" and third not in ("が", "は") else None
    if said in ("かしこまり", "畏まり"):
        return (i + 3, "かしこまりました", "カシコマリマシタ", "感動詞") if (after, third) == ("まし", "た") else None
    if said in ("いっ", "行っ"):
        if (after != "てらっしゃい" or (_lemma_at(words, i + 2) == "ます" and third != "ませ")
                or (i and words[i - 1].surface in ("に", "へ", "まで", "を", "と", "で", "て"))):
            return None
        return i + 2, "いってらっしゃい", "イッテラッシャイ", "感動詞"
    if after != "ます" or not _ends(words, i + 2):      # (いただき, 頂き, 戴き)
        return None
    k = i
    while k and (words[k - 1].surface in _BEFORE_THE_MEAL
                 or (_is_mark(words[k - 1]) and words[k - 1].surface[-1:] not in "。！？!?｡")):
        k -= 1
    if k and words[k - 1].surface[-1:] not in "。！？!?｡":
        return None
    return i + 2, "いただきます", "イタダキマス", "感動詞"


_KNOWING = frozenset(("知る", "分かる", "判る", "解る", "教える", "聞く", "尋ねる", "言う", "確認", "確かめる", "調べる", "思い出す", "忘れる",
                      "覚える", "問う", "問題", "なんて", "見当", "不明", "確か", "突き止める", "疑問", "説明", "想像", "決める", "存ずる",
                      "ご存じ", "御存知", "存じる", "特定", "判断", "当てる", "考える", "見極める", "名乗る", "明かす", "興味", "関係", "気",
                      "分かり", "重要", "聞こえる"))
_ON_THE_WAY = frozenset(("は", "も", "を", "、", "って", "まで", "まだ", "よく", "全く", "全然", "もう", "さっぱり", "ちっとも", "当然", "ちゃんと", "今",
                         "お", "ご", "御", "私", "俺", "僕", "さえ", "すら", "どう", "か"))
_FROM_THIS = frozenset(("分かる", "判断", "取る", "作る", "言える", "推測", "判明"))
_NOT = frozenset(("ない", "無い", "ず", "ぬ", "まい", "無し", "駄目", "無駄", "嫌", "御免"))


def _asks(words, i):
    """Is a word of knowing or asking next at words[i:] — (誰か)知ってる, (何だか)分からない: 'who it is'?"""
    while i < len(words) and (words[i].surface in _ON_THE_WAY
                              or (_is_mark(words[i]) and words[i].surface[-1:] not in "。！？!?")):
        i += 1
    return _lemma_at(words, i) in _KNOWING


def _wonders(words, i):
    """Is the か before words[i:] the end of a question said to oneself or put to another: かな, かね？"""
    if i >= len(words) or words[i].feature.pos1 != "助詞":
        return False
    said, after = words[i].surface, _said_at(words, i + 1)
    return (said in ("な", "なあ", "なぁ") and after != "の") or (said == "ね" and after in ("？", "?"))


def _denied(words, i):
    """Does the sentence say no after words[i:]?"""
    for w in words[i:]:
        if _is_mark(w) and w.surface[-1:] in "。！？!?":
            return False
        if w.feature.lemma in _NOT:
            return True
    return False


def _pronoun_word(words, i):
    """A question word or a pointing word with its particle (§ above)."""
    said, after, third = words[i].surface, _said_at(words, i + 1), _said_at(words, i + 2)
    before = words[i - 1].surface if i else ""
    two_before = words[i - 2].surface if i > 1 else ""
    if said == "いつ" and after == "か":
        if (_asks(words, i + 2) or _wonders(words, i + 2) or third in ("を", "と", "って", "も", "が", "だ", "です", "なの", "さ")
                or (third, _said_at(words, i + 3)) == ("その", "うち")
                or (before in ("が", "は", "って") and _ends(words, i + 2)) or before in ("何", "なん")):
            return None
        return i + 2, "いつか", "イツカ", "副詞"
    if said == "いつ" and (after, third) == ("で", "も"):
        return i + 3, "いつでも", "イツデモ", "副詞"
    if said in ("誰", "だれ") and after == "か":
        if (said == "だれ" and i and words[i - 1].feature.pos1 in ("名詞", "接頭辞")) or _asks(words, i + 2) or _wonders(words, i + 2):
            return None
        if third in ("も", "だ", "なんて", "って", "どう", "は") or (before in ("が", "は", "って") and (
                _ends(words, i + 2) or third not in ("が", "に", "を", "と", "の", "さん", "から", "へ", "他")
                or (third == "と" and _lemma_at(words, i + 3) == "言う"))):
            return None
        return i + 2, "誰か", "ダレカ", "代名詞"
    if said in ("何", "なん") and (after, third) == ("で", "も"):
        if (_lemma_at(words, i + 3) in ("無い", "ない", "良い", "有る", "御座る", "彼")
                or _said_at(words, i + 3) in ("かん", "か", "かでも", "あり", "ねえ", "ねぇ") or before in ("いくら", "幾ら", "でも")
                or (before == "が" and two_before in ("何", "なに")) or (before == "も" and two_before == "で")):
            return None
        return i + 3, "何でも", "ナンデモ", "副詞"
    if said == "それ" and after in ("ほど", "程"):
        return (i + 2, "それほど", "ソレホド", "副詞") if (third, _said_at(words, i + 3)) != ("で", "も") else None
    if said == "これ" and after == "から":
        lemma = _lemma_at(words, i + 2)
        if third in ("先", "と") or before in ("まだまだ", "と") or lemma in _LEAVING or lemma in _FROM_THIS:
            return None
        return i + 2, "これから", "コレカラ", "副詞"
    if said in ("少し", "すこし") and after == "も":
        return (i + 2, "少しも", "スコシモ", "副詞") if before != "ほんの" and _denied(words, i + 2) else None
    if said == "今" and (after, third) == ("に", "も"):
        return i + 3, "今にも", "イマニモ", "副詞"
    if said in ("何", "なん") and (after, third) == ("だ", "か"):
        if (_asks(words, i + 3) or before in ("が", "か", "だか", "の", "って")
                or (before in ("は", "これ", "それ") and _ends(words, i + 3))):
            return None
        return i + 3, "何だか", "ナンダカ", "副詞"
    if said in ("何", "なに") and after == "も" and words[i].feature.lForm == "ナニ":
        if (third in ("か", "かん", "の", "かも") or _lemma_at(words, i + 2) in ("無い", "出る", "成る") or before in ("も", "と", "や")
                or not _denied(words, i + 2)):
            return None
        return i + 2, "何も", "ナニモ", "副詞"
    return None


_CAUGHT = frozenset(("目", "眼", "耳", "枝", "木", "指", "肩", "心", "お目", "鳥", "歯", "胸腔", "胸", "腔", "喉", "動脈"))


def _remain(words, i):
    """留まる read トマル 'stop' (§ above)."""
    if words[i].feature.lForm != "トマル":
        return None
    if i > 1 and words[i - 1].surface in ("に", "にも", "も", "が") and any(
            w.surface in _CAUGHT for w in words[max(0, i - 3):i]):
        return None
    return i + 1, "留まる", "トドマル", "動詞"


_WHOLE = {**dict.fromkeys(_THING_HEADS, (_things,)),
          **dict.fromkeys(("だ", "です", "ところ", "で", "しかし", "したがっ", "従っ"), (_opener,)),
          "それ": (_opener, _pronoun_word),
          **dict.fromkeys(("いつ", "誰", "だれ", "何", "なん", "なに", "これ", "少し", "すこし", "今"), (_pronoun_word,)),
          "いつ": (_things, _pronoun_word), "よっ": (_opener, _things), "また": (_or,), "又": (_or,), "いく": (_how_many,),
          "幾": (_how_many,), "一日": (_one_day,),
          **dict.fromkeys(("久し", "ひさし", "とんでも", "相", "あい", "少なく", "すくなく", "こちら", "此方", "かしこまり", "畏まり", "いっ",
                           "行っ", "いただき", "頂き", "戴き"), (_everyday,)),
          **dict.fromkeys(("留まら", "留まり", "留まる", "留まれ", "留まろ", "留まろう", "留まっ"), (_remain,))}


def _whole_words(words):
    """`words` with each everyday word the tagger cuts (§ above) made one — the same list when there is none; never over
    a space (誰 か), which the word would lose. Only a word whose text can start one is looked at, found in C."""
    out, last = None, 0
    for i in list(compress(range(len(words)), map(_WHOLE.__contains__, map(_SURFACE, words)))):
        if i < last:
            continue
        found = next(filter(None, (rule(words, i) for rule in _WHOLE[words[i].surface])), None)
        if found is None or any(getattr(w, "white_space", "") for w in words[i + 1:found[0]]):
            continue
        end, lemma, reading, pos1 = found
        run = words[i:end]
        written = "".join(map(_SURFACE, run))
        if out is None:
            out = []
        out.extend(words[last:i])
        conjugates = pos1 in ("動詞", "形容詞")
        out.append(_joined(run, lemma if written[0].isdigit() or conjugates else written, pos1, (lemma, reading)))  # (１つ)
        if pos1 == "形容詞":
            out[-1].feature = out[-1].feature._replace(cType="形容詞")
        last = end
    if out is None:
        return words
    out.extend(words[last:])
    return out


# --- Words whose pieces don't give their meaning ------------------------------------------------------------------ #
# UniDic cuts four everyday words into words that aren't said there: どうして 'why' into どう + する + て, ようこそ
# 'welcome' よい + こそ, すみません 'sorry' すむ 'finish' + ます + ん, 二度と 'never again' 二 + 度 + と — so the list counted
# する, よい and すむ for them and never offered the word. JMdict lists each as a word of its own. Each is joined only
# where the pieces can't be meant; anywhere else the tagger's reading stands:
#   どうして   never before a verb or an ending that makes it 'do how' (どうしている, どうしてくれる, どうして欲しい, どうしていいか,
#              どうしてた, どうしてんだ; 来る and 見る only written in kana: どうして来たの is 'why'), nor before a particle but a
#              sentence's own (どうしても, どうしては; どうしてか, どうしてよ are the word).
#   ようこそ   always.
#   すみません (すいません) in kana alone — 済みません is as often 'isn't finished' — opening its clause, after て (遅れて),
#              本当に, a time word's は (昨日は) or 何度も; never after another は, も, が, で, に (気がすみません, ただではすみません)
#              or an adverb of 'not yet' (まだ), nor before か. After どうも and たびたび it is always the apology, 済みません
#              and すんません too.
#   二度と     never beside another number or count (二度と三度, 一度と二度と), nor before は, も, か, の, nor said of what
#              was said ("twice", he said); with no negative after it, nor of a time of so many (月に二度と決めた) or a degree
#              (気温が２度と低い).
# どうしても and なかなかどうして, set phrases of their own, keep their pieces; どうもすみません and たびたびすみません are phrases of
# すみません (app/phrases.py).
_FIXED_HEADS = frozenset(("どう", "よう", "すみ", "すい", "済み", "すん", "度"))
_DO_HOW = frozenset(("居る", "有る", "置く", "仕舞う", "行く", "行ける", "呉れる", "貰う", "遣る", "上げる", "差し上げる", "下さる",
                     "頂く", "頂ける", "参る", "いらっしゃる", "おいで", "欲しい", "良い", "宜しい", "無い", "頂戴", "御覧"))
_DO_HOW_IN_KANA = frozenset(("来る", "見る", "見せる"))
_WHY_PARTICLES = frozenset(("か", "の", "ね", "よ", "さ", "な", "って", "と", "かしら", "わ"))
_ALSO_WORDS = frozenset(("もう", "もっと", "若し"))
_NOT_FINISHED = frozenset(("未だ", "中々", "もう", "迚も", "到底", "決して"))
_MEASURED = frozenset(("気温", "温度", "体温", "水温", "室温", "熱", "角度", "傾き", "緯度", "経度"))
_PERIODS = frozenset(("日", "週", "月", "年", "一日", "一月", "一年", "一週間", "一晩"))
_NEVER = frozenset(("ない", "無い", "ず", "まい", "駄目"))


def _spells(words, i, surfaces):
    """Are words[i:] the pieces `surfaces`, with no space between them?"""
    run = words[i:i + len(surfaces)]
    return (tuple(map(_SURFACE, run)) == surfaces
            and not any(getattr(w, "white_space", "") for w in run[1:]))


def _why(words, i):
    """Is the どう + し + て at words[i] どうして 'why' (§ above)?"""
    if words[i + 1].feature.lemma != "為る" or words[i + 2].feature.pos1 != "助詞":
        return False                                        # (て read as てる: どうしてた, どうしてます)
    if i and words[i - 1].feature.lemma == "中々":
        return False
    if i + 3 >= len(words):
        return True
    after = words[i + 3]
    f = after.feature
    if after.surface[0] == "も" and f.lemma not in _ALSO_WORDS:
        return False                                        # (どうしてもって言う: the tagger reads 持って)
    if f.pos1 == "助詞":
        return after.surface in _WHY_PARTICLES
    if f.pos1 in ("助動詞", "接尾辞"):
        return f.lemma in ("だ", "です")
    return f.lemma not in _DO_HOW and not (f.lemma in _DO_HOW_IN_KANA and not _KANJI_RE.search(after.surface))


def _sorry(words, i):
    """Is the すみ + ませ + ん at words[i] すみません 'sorry' (§ above)?"""
    if i + 3 < len(words) and words[i + 3].surface == "か":
        return False
    if not i:
        return words[i].surface in ("すみ", "すい")
    f, said = words[i - 1].feature, words[i - 1].surface
    before = words[i - 2].feature if i > 1 else None
    if f.lemma in ("どうも", "度々") or (said == "も" and before is not None and before.lemma == "どう"):
        return True
    if words[i].surface not in ("すみ", "すい"):
        return False
    if said == "に" and f.pos1 in ("助詞", "助動詞"):
        return before is not None and before.lemma == "本当"
    if f.pos1 == "助詞":
        if said == "は":
            return before is not None and before.pos3 == "副詞可能"
        if said == "も":
            return before is not None and before.lemma == "度"
        if said in ("て", "で") and f.pos2 == "接続助詞":
            return not (i + 3 < len(words) and words[i + 3].surface == "よ")
        return f.pos2 in ("接続助詞", "終助詞")
    if f.pos1 == "助動詞":
        return said not in ("で", "じゃ")
    if f.pos1 == "形容詞":
        return not str(f.cForm).startswith("連用形")
    return f.lemma not in _NOT_FINISHED


def _never_again(words, i):
    """Is the 二 + 度 + と at words[i] 二度と 'never again' (§ above)?"""
    if i:
        f = words[i - 1].feature
        if (f.pos2 in ("数詞", "格助詞") and words[i - 1].surface not in ("に", "を", "へ", "で", "が", "と", "から")
                or f.pos1 in ("連体詞", "接頭辞") or words[i - 1].surface in ("や", "か")
                or (words[i - 1].surface == "と" and i > 1 and (words[i - 2].feature.lemma == "度"
                                                                or words[i - 2].feature.pos2 == "数詞"))):
            return False
    if i + 3 >= len(words):
        return True
    f = words[i + 3].feature
    if f.pos2 == "数詞" or (f.pos1 == "助詞" and words[i + 3].surface in ("は", "も", "か", "の")):
        return False
    if any(w.feature.lemma in _NEVER or (w.surface == "な" and w.feature.pos2 == "終助詞") for w in words[i + 3:]):
        return True
    if f.lemma == "言う":
        return False
    before = [w.feature for w in words[max(0, i - 2):i]]
    return not (len(before) == 2 and (before[0].lemma in _MEASURED or before[0].pos2 == "数詞"
                                      or (words[i - 1].surface == "に" and before[0].lemma in _PERIODS)))


def _fixed_words(words):
    """`words` with each word whose pieces don't give its meaning (§ above) made one — the same list when there is none."""
    out, last = None, 0
    for i in list(compress(range(len(words)), map(_FIXED_HEADS.__contains__, map(_SURFACE, words)))):
        head, start, found = words[i].surface, i, None
        if head == "どう":
            if _spells(words, i, ("どう", "し", "て")) and _why(words, i):
                found = (3, "どうして", "ドウシテ", "副詞")
        elif head == "よう":
            if _spells(words, i, ("よう", "こそ")) and words[i].feature.lemma == "良い":
                found = (2, "ようこそ", "ヨウコソ", "感動詞")
        elif head == "度":
            start = i - 1
            if (i and words[start].surface in ("二", "２", "2") and words[start].feature.pos2 == "数詞"
                    and _spells(words, start, (words[start].surface, "度", "と")) and _never_again(words, start)):
                found = (3, "二度と", "ニドト", "副詞")
        elif _spells(words, i, (head, "ませ", "ん")) and words[i].feature.lemma == "済む" and _sorry(words, i):
            found = (3, "すみません", "スミマセン", "感動詞")
        if found is None or start < last:
            continue
        size, lemma, reading, pos1 = found
        run = words[start:start + size]
        if out is None:
            out = []
        out.extend(words[last:start])
        out.append(_joined(run, "二度と" if head == "度" else "".join(map(_SURFACE, run)), pos1, (lemma, reading)))
        last = start + size
    if out is None:
        return words
    out.extend(words[last:])
    return out


# --- Kansai: the negative へん / ひん, ちゃう, and the Kansai words the tagger can't read --------------------------- #
# UniDic reads standard Japanese. It knows the Kansai negative after a verb's own form (わからへん, 行かへん, せえへん:
# the verb + へん, an ending) and the honorific はる (来はる), but not:
#   て / で + へん (やってへん 'haven't done', 読んでへん): the noun 辺 'area' — the verb + "not", へん the ending;
#   a verb's one-mora stem drawn out before it — 寝えへん, 出えへん (the interjection えへん, or え read as 得る), 見いひん,
#     似いひん (言う + ん): the verb, its vowel drawn out, + the ending (never a longer stem: ありえへん is あり得る's); しいひん (椎 + 干る) is する's; and 来る's — 来えへん, 来へん (the
#     prefix 来 ライ), 来おへん, けえへん: 来る + the ending;
#   ひん read as 干る 'dry' right after a verb (来いひん): the ending;
#   できへん 'can't' (で + 木偏 'the tree radical'): 出来る + the ending;
#   ちゃう 'it's not' (違う): UniDic's ちゃう is てしまう's (食べちゃう, 怖がっちゃう) and stands right after a word that
#     conjugates;
#     anywhere else (ちゃうちゃう, それちゃうで, 行くんちゃう, ちゃいます) it is 違う — never baby talk's ちゃい
#     (ごめんちゃい, くだちゃい);
#   the Kansai words JMdict lists that it reads as pieces it made up — あかん (あ + 彼 'he'), おかん, せやな's セヤ
#     (app/kansai_data.py, built by scripts/build_kansai_data.py from JMdict and the frequency lists): that word.
# Nothing becomes 辺, 干る or 彼 there; standard Japanese is untouched (この辺, 変な, 食べちゃう). The ending's lemma is
# UniDic's へん, ひん written as written. A line holding none of the surfaces these start from passes in C.
_KANSAI = []            # (the Kansai words, the surfaces they start with, every surface a rule starts from) once read
_KANSAI_ENDS = frozenset(("へん", "へんかっ", "えへん", "ひん", "いひ", "きへん"))
_CHAU = frozenset(("ちゃう", "ちゃい"))
# A verb the rules read: (cType, lForm, orthBase) — the dictionary's own for 来る, する and 出来る.
_KANSAI_VERBS = {"来る": ("カ行変格", "クル", "来る"), "為る": ("サ行変格", "スル", "する"),
                 "出来る": ("上一段-カ行", "デキル", "出来る")}


def _made_up(word):
    """Is `word` a piece the tagger made of what it can't read — a filler, a symbol, a proper noun, or an interjection of
    one kana (あ in あかん, ん in アホんだら)? A real interjection (いや 'no') is none: もう帰るわいや is わ + いや."""
    f = word.feature
    return (f.pos1 == "記号" or f.pos2 in ("フィラー", "固有名詞")
            or (f.pos1 == "感動詞" and len(word.surface) == 1))


def _kansai_tables():
    """(app/kansai_data.py's words, their first pieces, every surface the Kansai rules start from) — read once; no
    words when the table can't be read (the rules for the negative and ちゃう still hold)."""
    if not _KANSAI:
        try:
            from app import kansai_data
            table = kansai_data.words()
        except Exception:
            table = {}
        heads = frozenset(entry[3] for entry in table.values())
        _KANSAI.append((table, heads, heads | _KANSAI_ENDS | _CHAU))
    return _KANSAI[0]


def _kansai_as(word, surface, **fields):
    """`word` read again as `surface` with `fields` of its feature replaced — one node, as the tagger gives one."""
    return ReadNode(surface, word.feature._replace(orth=surface, **fields), False, getattr(word, "white_space", ""))


def _kansai_ending(word, surface):
    """The negative ending, written `surface` (へん, ひん), from the node the tagger read there."""
    return _kansai_as(word, surface, pos1="助動詞", pos2="*", pos3="*", pos4="*", cType="助動詞-ヘン",
                      cForm="終止形-一般", lForm="ヘン", lemma="へん", orthBase=surface, pron="ヘン", pronBase="ヘン",
                      kana="ヘン", kanaBase="ヘン", form="ヘン", formBase="ヘン")


def _kansai_verb(word, surface, lemma):
    """来る, する or 出来る (`lemma`), written `surface` (来え, けえ, しい, でき), before the negative ending."""
    ctype, reading, base = _KANSAI_VERBS[lemma]
    return _kansai_as(word, surface, pos1="動詞", pos2="非自立可能", pos3="*", pos4="*", cType=ctype,
                      cForm="未然形-一般", lForm=reading, lemma=lemma, orthBase=base, pron=reading, pronBase=reading,
                      kana=reading, kanaBase=reading, form=reading, formBase=reading)


def _kansai_drawn(word, vowel):
    """A verb's stem with its vowel drawn out before the ending (寝 + え, 見 + い): the verb, written so."""
    return _kansai_as(word, word.surface + vowel)


def _short_stem(word):
    """A verb's one-mora stem (寝, 出, 見, 似, 来 — one character, the 連用形): the stem Kansai draws its vowel out after
    (寝えへん). A longer one never: そんなんありえへん is あり + 得る."""
    f = word.feature
    return f.pos1 == "動詞" and len(word.surface) == 1 and str(f.cForm).startswith("連用形")


def _kansai(words):
    """join_affixes' Kansai forms (§ above): `words` read again — the same list when there is none. Only the tokens
    whose surface a rule starts from are looked at (found in C); the rest are copied over in slices."""
    table, heads, starts = _kansai_tables()
    if starts.isdisjoint(map(_SURFACE, words)):
        return words                    # nearly every line (88 % of the shared set's): one pass in C
    hits = list(compress(range(len(words)), map(starts.__contains__, map(_SURFACE, words))))
    out, n, last, changed = [], len(words), 0, False
    for i in hits:
        if i < last:
            continue                    # taken by the word just read
        out.extend(words[last:i])
        last = i
        w = words[i]
        s, f = w.surface, w.feature
        prev = out[-1] if out else None
        pf = prev.feature if prev is not None else None
        nxt = words[i + 1] if i + 1 < n else None
        glued = not getattr(w, "white_space", "")
        if s == "へん" and f.pos1 == "名詞" and glued and prev is not None:
            if pf.pos1 == "助詞" and pf.lemma == "て" and len(out) > 1 and out[-2].feature.pos1 in ("動詞", "助動詞"):
                out.append(_kansai_ending(w, s))                        # やってへん
            elif (pf.pos1 == "接頭辞" and prev.surface == "来") or prev.surface == "けえ":
                out[-1] = _kansai_verb(prev, prev.surface, "来る")      # 来へん; けえへん (けえ read as 濃い)
                out.append(_kansai_ending(w, s))
            elif (prev.surface in ("え", "お", "い") and pf.pos1 in ("感動詞", "接頭辞") and len(out) > 1
                  and not getattr(prev, "white_space", "") and (_short_stem(out[-2]) or (
                      out[-2].feature.pos1 == "接頭辞" and out[-2].surface == "来"))):
                verb = out[-2]          # the verb, its vowel drawn out and read as a filler or a prefix: 来えへん, 来おへん
                drawn = (_kansai_verb(verb, "来" + prev.surface, "来る") if verb.feature.pos1 == "接頭辞"
                         else _kansai_drawn(verb, prev.surface))
                out[-2:] = [drawn, _kansai_ending(w, s)]
            else:
                continue
            last = i + 1
        elif (f.pos1 == "助動詞" and f.lemma == "へん" and glued and prev is not None and prev.surface in ("え", "い")
                and pf.pos1 == "動詞" and not getattr(prev, "white_space", "") and len(out) > 1
                and _short_stem(out[-2])):
            out[-2:] = [_kansai_drawn(out[-2], prev.surface)]           # 寝えへんかった: え read as 得る
            out.append(w)
            last = i + 1
        elif (s == "きへん" and f.pos1 == "名詞" and glued and prev is not None and prev.surface == "で"
                and not getattr(prev, "white_space", "")):
            out[-1] = _kansai_verb(prev, "でき", "出来る")                # できへん: never で + 木偏
            out.append(_kansai_ending(w, "へん"))
            last = i + 1
        elif s == "えへん" and f.pos1 == "感動詞" and glued and prev is not None:
            if _short_stem(prev):
                out[-1] = _kansai_drawn(prev, "え")                      # 寝えへん, 出えへん
            elif pf.pos1 == "接頭辞" and prev.surface == "来":
                out[-1] = _kansai_verb(prev, "来え", "来る")             # 来えへん
            elif pf.pos1 == "感動詞" and prev.surface == "け":
                out[-1] = _kansai_verb(prev, "けえ", "来る")             # けえへん
            else:
                continue
            out.append(_kansai_ending(w, "へん"))
            last = i + 1
        elif (s == "いひ" and f.lemma == "言う" and glued and nxt is not None and nxt.surface == "ん"
                and not getattr(nxt, "white_space", "") and prev is not None and _short_stem(prev)):
            out[-1] = _kansai_drawn(prev, "い")                          # 見いひん, 似いひん
            out.append(_kansai_ending(w, "ひん"))
            last = i + 2
        elif s == "ひん" and f.lemma == "干る" and glued and prev is not None:
            if pf.pos1 == "動詞":
                out.append(_kansai_ending(w, s))                        # 来いひん
            elif prev.surface == "しい" and pf.lemma == "椎":
                out[-1] = _kansai_verb(prev, "しい", "為る")             # しいひん
                out.append(_kansai_ending(w, s))
            else:
                continue
            last = i + 1
        elif (s in _CHAU and f.pos1 == "助動詞" and f.lemma == "ちゃう" and (s == "ちゃう" or (
                nxt is not None and nxt.feature.lemma == "ます"))
                and (prev is None or prev.surface == "ちゃう" or not (
                    pf.pos1 in ("動詞", "助動詞", "形容詞") or str(pf.cForm).startswith("連用形")))):
            out.append(_kansai_as(w, s, pos1="動詞", pos2="一般", cType="五段-ワア行", lForm="チガウ", lemma="違う",
                                  orthBase="ちゃう", pronBase="チガウ", kanaBase="チガウ", formBase="チガウ"))
            last = i + 1                                                # ちゃうちゃう, それちゃうで
        elif s in heads:
            spelled, end = s, i + 1
            while end < n and end - i < 5 and not getattr(words[end], "white_space", ""):
                spelled += words[end].surface
                end += 1
                entry = table.get(spelled)
                if entry is not None and any(map(_made_up, words[i:end])):
                    out.append(_joined(words[i:end], spelled, entry[2], (entry[0], entry[1])))   # あかん, おかん
                    last = end
                    break
        changed = changed or last > i
    if not changed:
        return words                    # no rule fired
    out.extend(words[last:])
    return out


# --- 〜つかれた: a verb's stem + 疲れる written in kana --------------------------------------------------------------- #
# UniDic knows the つく compounds as words of their own (抱き付く, 噛み付く, 住み着く, 纏わり付く, 辿り着く), so 抱きつかれた
# is one verb + れる. A stem it leaves before a kana つか read as a verb (突く 'poke', 付く) + れる is its guess at a run it
# can't read: 歩きつかれた, 探しつかれて, 走りつかれた say 疲れる 'tired from …' (突く's passive follows a noun and を / に:
# 不意をつかれる, never a verb's stem). So that つか + れる is 疲れる — one word with the stem where the tagger reads the
# stem + 疲れる whole (歩き疲れる, 探し疲れる, as it reads them written in kanji), else the stem and 疲れる (書き + 疲れる) —
# except where the stem + つく said aloud is a verb the tagger knows (とりつく, いきつく): the letters are that verb's
# passive or honorific there too (執りつかれた is 取り憑かれた), and the tagger's reading stands. The stem is a verb's
# 連用形 or a noun UniDic also reads as one (走り, 笑い).
# With no stem before it, the tagger reads kana つかれ as 突く + れる nearly every time (もうつかれた, つかれた！). 疲れる is
# the one つかれる that stands alone — 'be tired' takes nothing — while every other one is a つく verb made passive,
# honorific or potential, and keeps what that verb takes before it: what is poked or told (不意を, 嘘を, 嘘つかれた with
# the を dropped), where (気が, 席に, 狐に), what one gets into (風呂に, 水風呂つかれます). So a kana つか + れる is 疲れる
# where the word before it, once adverbs and an adjective's 連用形 are passed over (肩をちょいとつかれて is still を's),
# can't be what a つく verb takes: nothing (the line's start), a mark, a conjunction, an interjection, a noun used as
# an adverb (今日, 夜, 五時頃: UniDic's 副詞可能), a clause's ending (て, ので, と, し), an auxiliary's ending (た, だ,
# ない, ようだ …: つかれたつかれた, 精神的に), the topic は / も, or a focus particle not right after a noun (ばかり
# after 嘘 keeps it what was told); and お + つかれ is お疲れ. A case particle (を, に, が, で, の) or a noun before it
# keeps the tagger's reading. A line holding no つか passes in C. A change here changes cached tokenization:
# SCHEMA_VERSION + ENGINE_REVISION. Decisions: STEM-TSUKARE, BARE-TSUKARE (the suite's decisions_ja_reported.py).
_TSUKA = "つか"
_ALONE_AUX = frozenset(("た", "だ", "ず", "ない", "ます", "です", "ようだ", "そうだ", "みたいだ", "らしい", "たい"))


def _verb_stem(word):
    """Is `word` a verb's stem as the tagger left it: its 連用形 (歩き, 探し — never する's), or a noun UniDic also reads
    as that 連用形 (走り, 笑い)? A word joined from pieces never is."""
    if word.is_unk or isinstance(word, JoinedWord):
        return False
    f = word.feature
    if f.pos1 == "動詞":
        return _stem(word)
    return f.pos1 == "名詞" and any(x.pos1 == "動詞" and x.cForm == "連用形-一般"
                                    for x in names._listed_as(word.surface))


def _alone(words, i):
    """Can nothing before the つか at `i` be what a つく verb takes (§ above)? The word reached once adverbs and an
    adjective's 連用形 are passed over decides: True, False, or "お" (お + つかれ is お疲れ)."""
    j = i - 1
    while j >= 0 and (words[j].feature.pos1 == "副詞"
                      or (words[j].feature.pos1 == "形容詞" and (words[j].feature.cForm or "").startswith("連用形"))):
        j -= 1
    if j < 0:
        return True
    f = words[j].feature
    pos1 = f.pos1
    if pos1 == "補助記号":
        return words[j].surface not in ("ッ", "っ")      # 取ッつかれた: a letter the tagger took for a mark
    if pos1 == "接続詞" or pos1 == "感動詞":
        return True
    if pos1 == "名詞" or pos1 == "接尾辞":
        return f.pos3 == "副詞可能"                     # 今日, 五時頃 — never 嘘, 水風呂, 二度
    if pos1 == "接頭辞":
        return "お" if j == i - 1 and f.lemma == "御" else False
    if pos1 == "助動詞":
        return f.lemma in _ALONE_AUX
    if pos1 == "助詞":
        if f.pos2 == "接続助詞" or f.pos2 == "終助詞":
            return True
        if f.pos2 == "係助詞":
            return f.lemma == "は" or f.lemma == "も"
        if f.pos2 == "副助詞":
            return j == 0 or words[j - 1].feature.pos1 not in ("名詞", "代名詞")
    return False


def _tired(w, ending):
    """The node for つか + `ending` read as 疲れる, in the ending's form, with the つか's spaces before it."""
    f = ending.feature
    return ReadNode(_TSUKA + ending.surface, f._replace(
        pos1="動詞", pos2="一般", pos3="*", pos4="*", cType="下一段-ラ行", lForm="ツカレル", lemma="疲れる",
        orth=_TSUKA + ending.surface, orthBase="疲れる", pron="ツカ" + (f.pron or ""), pronBase="ツカレル",
        kana="ツカ" + (f.kana or ""), kanaBase="ツカレル", form="ツカ" + (f.form or ""), formBase="ツカレル"),
        False, getattr(w, "white_space", ""))


def _tsukare(words):
    """join_affixes' 〜つかれた (§ above): `words` with each kana つか + れる that says 疲れる read so — the same list
    when there is none. Only the tokens written つか are looked at."""
    out, last, n = None, 0, len(words)
    for i in compress(range(n), map(_TSUKA.__eq__, map(_SURFACE, words))):
        if i >= n - 1 or i < last:
            continue
        w, ending = words[i], words[i + 1]
        if (w.feature.pos1 != "動詞" or ending.feature.lemma != "れる" or ending.feature.pos1 != "助動詞"
                or getattr(ending, "white_space", "")):
            continue
        stem = words[i - 1] if i > last else None
        if stem is not None and not getattr(w, "white_space", "") and _verb_stem(stem):
            said = names._read_whole(names._hira(stem.feature.kana or "") + "つく")
            if said is not None and said.pos1 == "動詞":
                continue                # とりつく, いきつく: the つく verb's passive is a reading too
            tired = _tired(w, ending)
            whole = names._read_whole(stem.surface + "疲れる")
            if out is None:
                out = []
            out.extend(words[last:i - 1])
            if whole is not None and whole.pos1 == "動詞" and whole.lemma.endswith("疲れる"):
                out.append(_joined([stem, tired], stem.surface + "疲れる", "動詞", (whole.lemma, whole.lForm)))
            else:
                out.extend((stem, tired))
            last = i + 2
            continue
        alone = _alone(words, i)
        if not alone:
            continue
        if alone == "お":
            entry = affix_joins().get("お疲れ") if ending.surface == "れ" else None
            if not entry or getattr(w, "white_space", ""):
                continue                # おつかれ + another ending is no word; お and つかれ apart stay apart
            if out is None:
                out = []
            out.extend(words[last:i - 1])
            out.append(_joined([words[i - 1], _tired(w, ending)], "お疲れ", "名詞", tuple(entry)))
        else:
            if out is None:
                out = []
            out.extend(words[last:i])
            out.append(_tired(w, ending))
        last = i + 2
    if out is None:
        return words
    out.extend(words[last:])
    return out


# --- A potential that is a verb of its own: 顔を近づける ------------------------------------------------------- #
# UniDic reads 近づける as 近付く's potential, "can approach" — in running text and read alone — though JMdict lists
# 近付ける 'bring near' as a transitive verb of its own, and 近付く as intransitive only. Such a potential is that verb
# where を is the nearest case particle before it (顔を近づける, 手を休めないで: an intransitive verb takes no object;
# looked for back to a verb or a mark, at most _OWN_VERB_BACK words) and where it is its line's one word in the
# dictionary form (a card's word, a known entry: 近づける). Anywhere else the tagger's reading stands
# (近づけるようになった; a command said alone, 落ちつけよ, くつろげ！ and 休めよ, is the intransitive's). The table is
# app/dictionary_data.py's own_verbs(): {"lemma|reading" UniDic gives the potential: [the transitive verb's lemma,
# reading]}, built by scripts/build_reference_data.py from JMdict for every spelling the tagger reads alone as such a
# potential (近付く / 近付ける, 休む / 休める). A line holding none of its lemmas passes in C. A change here changes
# cached tokenization: SCHEMA_VERSION + ENGINE_REVISION.
_OWN_VERB_BACK = 7
_LEMMA = attrgetter("feature.lemma")
_OWN_VERB_HEADS = [None, frozenset()]          # (the table, the lemmas it is keyed by), made once per table


def own_verb_table():
    """app/dictionary_data.py's own_verbs() (§ above), resolved once; {} when it can't be read: no potential is read
    as a verb of its own."""
    return _resolved("own_verb_table", _own_verb_table)


def _own_verb_table():
    return _dictionary_table("own_verbs", {})


def _takes_an_object(words, i):
    """Is を the nearest case particle before words[i], looking back to a verb or a mark (at most _OWN_VERB_BACK)?"""
    for j in range(i - 1, max(-1, i - 1 - _OWN_VERB_BACK), -1):
        f = words[j].feature
        if f.pos1 in ("動詞", "補助記号"):
            return False
        if f.pos2 == "格助詞":
            return words[j].surface == "を"
    return False


def _own_verbs(words, table):
    """join_affixes' potentials that are verbs of their own (§ above): `words` read again — the same list when none
    is."""
    if _OWN_VERB_HEADS[0] is not table:
        _OWN_VERB_HEADS[:] = [table, frozenset(key.split("|")[0] for key in table)]
    if _OWN_VERB_HEADS[1].isdisjoint(map(_LEMMA, words)):
        return words                    # nearly every line: one pass in C
    out = None
    for i, w in enumerate(words):
        f = w.feature
        if f.pos1 != "動詞" or isinstance(w, JoinedWord) or not str(f.cType).startswith("下一段"):
            continue
        entry = table.get(f"{f.lemma}|{f.lForm}")
        if entry is None:
            continue
        if not _takes_an_object(words, i) and not (str(f.cForm).startswith("終止形")
                                                   and sum(x.feature.pos1 not in ("補助記号", "空白") for x in words) == 1):
            continue
        if out is None:
            out = list(words)
        out[i] = ReadNode(w.surface, f._replace(lemma=entry[0], lForm=entry[1]), False, getattr(w, "white_space", ""))
    return words if out is None else out


# --- Kanji 一杯: one word, as kana いっぱい is ------------------------------------------------------------------- #
# The tagger reads kana いっぱい as one word, 一杯 イッパイ ('full; a lot; a cupful'), but kanji 一杯 as the number 一 + the
# counter 杯 ハイ: お腹一杯, 一杯飲む, 一杯の水 then count 杯 (一 is a number, never counted). So 一 + 杯 is 一杯
# イッパイ — except after a number (十一杯 is eleven cups) and before 目 (一杯目, the first cup), where 杯 counts.
# A compound the dictionary lists keeps its word (精一杯, 一杯機嫌: joined before this step). A line without 杯 passes
# in C. A change here changes cached tokenization: SCHEMA_VERSION + ENGINE_REVISION.
_CUP = "杯"
_IPPAI = ("一杯", "イッパイ")


def _ippai(words):
    """join_affixes' kanji 一杯 (§ above): `words` with each 一 + 杯 that says 一杯 one word — the same list when none
    does."""
    out, i, n = None, 0, len(words)
    while i < n:
        w = words[i]
        if (w.surface == "一" and i + 1 < n and words[i + 1].surface == _CUP and w.feature.pos2 == "数詞"
                and words[i + 1].feature.lForm == "ハイ"
                and not isinstance(w, JoinedWord) and not isinstance(words[i + 1], JoinedWord)
                and not (i and words[i - 1].feature.pos2 == "数詞")             # 十一杯: eleven cups
                and not (i + 2 < n and words[i + 2].surface[:1] == "目")):      # 一杯目: the first cup
            if out is None:
                out = list(words[:i])
            out.append(_joined(words[i:i + 2], _IPPAI[0], "名詞", _IPPAI))
            i += 2
            continue
        if out is not None:
            out.append(w)
        i += 1
    return words if out is None else out


# --- 〜たげ: the suffix, never たげる ------------------------------------------------------------------------- #
# UniDic reads the suffix たげ 'looking as if one wants to' (言いたげな, 聞きたげに; JMdict たげ suf, adj-na) as the 連用形
# of the auxiliary たげる, てあげる's casual form 'do for (someone)' (買ったげる) — so the list counted たげる and a card
# got its meaning. たげる's 連用形 only ever goes on into a word taking one (買ったげた, 買ったげます); after a verb, before
# だ / です (な, に, で), the particles に / の / さ, a mark, a space or the line's end, it is the suffix たげ: a word of its
# own, a stem + a suffix making an adjective staying apart as 読み + やすい does. A line without たげ passes in C. A
# change here changes cached tokenization: SCHEMA_VERSION + ENGINE_REVISION.
_TAGE = "たげ"
_TAGE_NEXT_LEMMAS = frozenset(("だ", "です"))
_TAGE_NEXT_PARTICLES = frozenset(("に", "の", "さ"))


def _tage_is_suffix(words, i):
    """Is words[i] a たげ the tagger read as たげる's 連用形 that is the suffix たげ (§ above)?"""
    w = words[i]
    f = w.feature
    if (isinstance(w, JoinedWord) or f.pos1 != "助動詞" or f.lemma != "たげる" or w.surface != _TAGE
            or not i or words[i - 1].feature.pos1 not in ("動詞", "助動詞")):
        return False
    if i + 1 >= len(words):
        return True
    nxt = words[i + 1]
    g = nxt.feature
    return bool(getattr(nxt, "white_space", "") or g.pos1 in _SOUND_EDGES
                or (g.pos1 == "助動詞" and g.lemma in _TAGE_NEXT_LEMMAS)
                or (g.pos1 == "助詞" and g.lemma in _TAGE_NEXT_PARTICLES))


def _tage(words):
    """join_affixes' 〜たげ (§ above): `words` with each たげ that is the suffix read so — the same list when none is."""
    out = None
    for i, w in enumerate(words):
        if w.surface == _TAGE and _tage_is_suffix(words, i):
            if out is None:
                out = list(words)
            out[i] = ReadNode(w.surface, w.feature._replace(
                pos1="接尾辞", pos2="形状詞的", pos3="*", pos4="*", cType="*", cForm="*", lemma=_TAGE, lForm="タゲ",
                orth=_TAGE, orthBase=_TAGE, kana="タゲ", kanaBase="タゲ", pron="タゲ", pronBase="タゲ", form="タゲ",
                formBase="タゲ"),
                False, getattr(w, "white_space", ""))
    return words if out is None else out


def see_through_base(lemma, reading, tagger, joins=None):
    """(lemma, reading) of the word inside a word + suffixes that make a noun — 利用 in 利用者, 可能 in 可能性,
    母 in 母さん, and 茶 in お茶: the polite お / ご the one prefix read through — else None. Never another prefix word
    (不自然: the prefix changes the meaning) and never a suffix that makes another kind of word (具体的, 子供っぽい).
    For U9 (Patterns_Quality_Spec.md §6.8): when the learner knows that word, the joined one stays on the list,
    lower, and is no unknown when choosing example sentences."""
    if joins is None:
        joins = affix_joins()
    entry = joins.get(lemma)
    if not entry or tuple(entry) != (lemma, reading):
        return None
    words = join_affixes(tagger(lemma), joins)
    if len(words) != 1 or not isinstance(words[0], JoinedWord) or words[0].feature.pos1 != "名詞":
        return None
    surface, base = words[0].parts[0]
    if base.pos1 == "接頭辞":
        # The polite お / ご is the one prefix read through: it adds politeness, not meaning — お茶 is 茶, ご苦労 苦労.
        if (base.lemma, base.lForm) not in (("御", "オ"), ("御", "ゴ")) or len(words[0].parts) < 2:
            return None
        surface, base = words[0].parts[1]
        if base.pos1 == "接頭辞":
            return None
    base_lemma = base.lemma or surface
    return (_sanitize_term(base_lemma) if SANITIZE_JA else base_lemma), base.lForm or base.kana or ""


# --- What there is to learn in a word: one rule for the list, the Rarity slider, 例文 and 順 ------------- #
# A compound is one word (上層部, 秘密結社, トランスジェンダー), and each of its parts is known to be a word of its own
# or not ("free": JPDB 2024 or Jiten meets it alone at least as often as it meets the compound; 千載 and 一遇 are
# not). Two things follow for what a learner meets:
#   * A compound none of whose parts is an unknown — each known, ignored, read through its known word (利用者), or
#     itself such a compound — is read already: it stays a list word with its own card (上層部 with 上層 and 部 known),
#     sits lower (half score, as a word read through its known word does) and is no unknown in a sentence.
#   * A compound too rare for the list (under its cut-off), which the learner neither knows nor ignores, counts
#     toward its free parts: each use is a use of 撤回 in 前言撤回 though 前言 is bound. In a sentence it is its
#     parts when all of them are free (トランスジェンダー: two words to learn), and one word when one is bound
#     (千載一遇). A rare part is taken apart in turn (経済成長期 -> 経済成長 + 期 -> 経済 + 成長 + 期).
# Which compounds are rare is fixed once, from the uses the list was cut on, before anything is credited — so a
# word never flips across the cut-off because of what its compounds gave it. A sentence is still an example only
# for the words that stand in it on their own, and a word is never taken apart against itself (a card for a rare
# compound keeps its own sentences). The run (analyzer.main), the Rarity slider (token_index / word_selection),
# the sentence dictionary and 例文 (sentence_corpus) and 順 (modules/junban) all read words through LearningView.

def library_counts(path, language=None):
    """({(lemma, reading): uses}, the list's cut-off) as the last run wrote them to library_frequency.json — every
    word the learner didn't know then, the list's and the rarer ones — or (None, None) when there is none yet, or
    when it is another language's (results/ holds one language's run at a time). Parsed once a Generate, the same dict
    each call (`word_list.library_map`): read it, never change it."""
    from app import word_list
    found = word_list.library_map(path)
    if found is None or found.floor is None or (language and found.language not in ("", language)):
        return None, None
    return found.counts, found.floor


class LearningView:
    """How the words of a sentence count for learning (§ above). `known(key)`: the learner knows or ignores the word
    (key = (lemma, reading)), by the caller's own lists. `counts` ({key: uses}) and `floor` are what the list was
    cut on — without them no compound is rare (before the first Generate): each word is itself. `parts` defaults to
    the tokenizer's table; `tagger` is made when a word is first read through its known word."""

    def __init__(self, counts=None, floor=0, known=None, parts=None, joins=None, tagger=None):
        self.parts = compound_parts() if parts is None else parts
        self.joins = affix_joins() if joins is None else joins
        self._counts, self._floor, self._known = counts, floor, known or (lambda key: False)
        self._tagger = tagger
        self._rare, self._units, self._credits, self._bases, self._cycles = {}, {}, {}, {}, {}
        self._known_when = {}

    def _on_cycle(self, key):
        """Do `key`'s parts lead back to it — a table entry holding itself (教える = 教える + 得る), or two holding each
        other? Such an entry is taken as one word: one unit, no credit, never read through its parts. Every other
        entry is taken apart as it always is, and no key is ever followed round again: one that would be is on a
        cycle, and stops there."""
        found = self._cycles.get(key)
        if found is None:
            found, seen, todo = False, set(), [key]
            while todo and not found:
                for lemma, reading, _free in self.parts.get(todo.pop(), ()):
                    part = (lemma, reading)
                    if part == key:
                        found = True
                        break
                    if part not in seen and part in self.parts:
                        seen.add(part)
                        todo.append(part)
            self._cycles[key] = found
        return found

    def rare(self, key):
        """Is `key` a compound under the list's cut-off that the learner neither knows nor ignores?"""
        found = self._rare.get(key)
        if found is None:
            found = self._rare[key] = (self._counts is not None and key in self.parts
                                       and self._counts.get(key, 0) < self._floor and not self._known(key))
        return found

    def units(self, key, keep=None):
        """The words one use of `key` is in a sentence: a rare compound whose parts are all free is its parts (a rare
        part taken apart in turn); any other word is itself (one with a part its reading doesn't say too: 毒棘).
        `keep` is never taken apart: the word a sentence is ranked for is never counted as its own parts against it."""
        if keep is not None:
            if (key == keep or not self.rare(key) or not all(free for _l, _r, free in self.parts[key])
                    or self._on_cycle(key)):
                return (key,)
            return tuple(unit for lemma, reading, _free in self.parts[key] for unit in self.units((lemma, reading), keep))
        found = self._units.get(key)
        if found is None:
            found = (key,)
            if self.rare(key) and all(free for _l, _r, free in self.parts[key]) and not self._on_cycle(key):
                found = tuple(unit for lemma, reading, _free in self.parts[key]
                              for unit in self.units((lemma, reading)))
            self._units[key] = found
        return found

    def credits(self, key):
        """The words one use of `key` also counts for on the list: a rare compound's free parts (a rare part's own
        free parts in turn; never one its reading doesn't say: 毒棘 counts for 毒, not 棘 とげ); nothing for any other
        word."""
        found = self._credits.get(key)
        if found is None:
            found = ()
            if self.rare(key) and not self._on_cycle(key):
                found = tuple(credit for lemma, reading, free in self.parts[key] if free
                              for credit in (self.credits((lemma, reading)) if self.rare((lemma, reading))
                                             else ((lemma, reading),)))
            self._credits[key] = found
        return found

    def readable(self, key, known=None):
        """Is `key` no unknown though the learner doesn't know it — a word read through its known word (利用者 with
        利用 known: see_through_base), or a compound none of whose parts is an unknown (and each of which its reading
        says: 毒棘 どくきょく is never read through 棘 とげ)? `known` defaults to the view's own; the report passes the
        words learned so far down the list."""
        if key[0] not in self.joins and key not in self.parts:
            return False                # neither kind of word: most of them, decided here
        known = known or self._known
        base = self.base(key)
        if base is not None and known(base):
            return True
        parts = self.parts.get(key)
        return bool(parts) and not self._on_cycle(key) and all(
            free is not None and (known((lemma, reading)) or self.readable((lemma, reading), known))
            for lemma, reading, free in parts)

    def base(self, key):
        """The word `key` is read through once it is known (利用者's 利用: see_through_base), or None."""
        base = self._bases.get(key, False)
        if base is False:
            base = None
            if key[0] in self.joins:
                if self._tagger is None:
                    self._tagger = Tagger()
                base = see_through_base(key[0], key[1], self._tagger, self.joins)
            self._bases[key] = base
        return base

    def known_when(self, key, atom):
        """`readable` as a formula (plan_rules' clauses: F7's shared pick): when `key` is no unknown though the
        learner doesn't know it, in terms of `atom(word)` — the clauses that make that word known (the caller's: known
        from the start, or learned with one of its list rows)."""
        if key[0] not in self.joins and key not in self.parts:
            return plan_rules.FALSE
        found = self._known_when.get(key)
        if found is None:
            self._known_when[key] = plan_rules.FALSE        # (a cycle reads no further, as `readable` stops)
            base = self.base(key)
            found = atom(base) if base is not None else plan_rules.FALSE
            parts = self.parts.get(key)
            if parts and not self._on_cycle(key) and all(free is not None for _l, _r, free in parts):
                found = plan_rules.clauses_or(found, plan_rules.clauses_and(*[
                    plan_rules.clauses_or(atom((lemma, reading)), self.known_when((lemma, reading), atom))
                    for lemma, reading, _free in parts]))
            self._known_when[key] = found
        return found


# --- One-character words: the ones the list can offer ------------------------------------------------------------ #
# About half of what a Japanese text says is words UniDic files under a one-character lemma, and most of those uses
# are grammar (の, は, た, て). With Settings -> "List one-kanji words only when they're dictionary words" on
# (exclude_single, the default), a one-character word is a list word only when the language says it is a word: a
# one-kanji word general text uses as a word of its own that JMdict lists, and that JMdict or both frequency lists call
# common — 手, 目, 顔, 私, and こと 事, もの 物, ため 為, しばしば 屡 written in kana (app/one_kanji_data.py, built by
# scripts/build_one_kanji_data.py from the language, never from a library). Each reading is its own word: (時, とき) is
# one, 中 read ちゅう and 様 read さま are suffixes and never are. And it counts only where it stands on its own
# (`bound_uses`): glued to another one-kanji piece (斬 + 魄 + 刀, 狛 + 村) or right after a number (三 + 年), a use is a
# piece of something else — not a use of the word, not an example of it, not an unknown in its sentence.
# A one-character word the list can never offer — grammar, a name the tagger reads as a common noun (スバル as 昴), a
# rare kanji (簪), a piece of a term — never keeps a sentence from i+1 either, and counts as nothing to learn in a
# file's coverage: the list, the report's examples, the progressive list, 例文, the sentence dictionary, 順 and the
# YouTube preview all count exactly what the list can offer (`single_kind`, `unoffered`). The report names those words
# per file ("Also in this file, not on your list", `not_on_list`) so a learner can still make a card for one.
# Off, every one-character word is listed and every use counts, as it always was. Chinese keeps every word: most of
# its common words are one character.

_ONE_KANJI = []         # [(words, their lemmas, pieces)] once read: app/one_kanji_data.py; empty sets when unreadable
UNLISTED_SHOWN = 12     # the one-kanji words a file names as "not on your list" (file_statistics.json), most used first


def _one_kanji():
    """(the one-kanji words the list can offer, their lemmas, the one-kanji words general text uses as grammar) —
    {(lemma, reading)}, {lemma}, {(lemma, reading)}; empty when the table can't be read."""
    if not _ONE_KANJI:
        try:
            from app import one_kanji_data
            words, pieces = one_kanji_data.words(), one_kanji_data.pieces()
        except Exception:
            words, pieces = frozenset(), frozenset()
        _ONE_KANJI.append((words, frozenset(lemma for lemma, _reading in words), pieces))
    return _ONE_KANJI[0]


def single_kind(key, rule=True):
    """How the list treats `key` (lemma, reading): 0 — any word (two characters or more, or `rule` off: Settings'
    "List one-kanji words only when they're dictionary words", whose off lists every one-character word; Chinese
    callers pass False); 1 — a one-character word the list can never offer; 2 — a one-kanji word it offers where it
    stands on its own (`bound_uses`)."""
    if not rule or len(key[0]) != 1:
        return 0
    return 2 if key in _one_kanji()[0] else 1


def not_on_list(key):
    """Does the report name `key` per file as "also in this file, not on your list" (the rule on)? A one-kanji word
    none of whose readings the list can offer, that general text never uses as grammar (a prefix, a suffix, a particle,
    an auxiliary — never お, たち, 様 さま): a name the tagger reads as a common noun (スバル, 昴), a rare word (簪), a
    term's piece standing on its own. A word the list offers in some reading (私: わたし) is on it, and grammar never
    shows. The analyzer counts its uses where it stands on its own (`bound_uses`)."""
    words, lemmas, pieces = _one_kanji()
    return (len(key[0]) == 1 and _KANJI_RE.match(key[0]) is not None and key[0] not in lemmas
            and key not in pieces)


def word_flags(key, language, known_tuples, known_lemmas, ignore, skip_singles):
    """What a run's per-token tests say of the word `key` (lemma, reading), asked once per word (main()'s `_word_state`,
    the arrival record's too). Bit 1: known (KnownWord.json) or ignored; bit 2: a lemma with no Target characters (e.g.
    SSA/ASS tags like {\\an8}, timestamps, markup, or other ASCII-only tokens) — such a token counts toward the totals,
    or as an unknown, only when its surface has some. With the one-character rule on (`skip_singles`, § above): bit 4,
    a one-character word the list never offers (bit 16: one the report names for its file); bit 8, a one-kanji word
    it offers where it stands free."""
    lemma = key[0]
    state = ((0 if has_target_language(lemma, language) else 2)
             + (1 if (lemma in ignore or key in known_tuples or lemma in known_lemmas) else 0))
    kind = single_kind(key, skip_singles)
    if kind:
        state += 8 if kind == 2 else 4 + (16 if not_on_list(key) else 0)
    return state


def _numberish(ch):
    """A character a number ends in, or a one-kanji piece is: a digit or numeral (Ⅲ, 〇), or a kanji."""
    return ch.isnumeric() or _KANJI_RE.match(ch) is not None


# A letter that labels what follows it (A棟 'building A', Ｂ組 'class B', x軸 'the x-axis'): a Latin letter, half- or
# full-width, standing alone — no letter or digit right before it (10m下's m is a unit, OK今's K ends a word).
_LETTERS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
                     "ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ")


# A one-kanji word that is a suffix of another word right after a word (研究棟, 特別棟, ホテル棟: 棟 is とう 'building'
# there — JMdict 棟 とう, suf — never the noun むね 'ridge' UniDic reads): glued after a kanji or a katakana word it is a
# piece of that word, as after a number or a letter. The one-kanji list's other words glued after a noun are the
# same word (仙台市's 市, 京都駅's 駅) and stay uses. Decision: NOUN-TOU-PIECES (the suite's decisions_ja_reported.py).
_AFTER_A_WORD = frozenset("棟")


def _after_a_word(text, at):
    """Is text[at] (one of `_AFTER_A_WORD`) right after a kanji or a katakana word (§ above)?"""
    if not at:
        return False
    ch = text[at - 1]
    return "\u30a1" <= ch <= "\u30fa" or ch == "\u30fc" or _KANJI_RE.match(ch) is not None


def _after_label(text, at):
    """Is text[at] right after a lone Latin letter (§ above)? A one-kanji word there is the label's counter or suffix,
    as after a number (A棟's 棟 is とう, never the noun むね)."""
    return (at > 0 and text[at - 1] in _LETTERS
            and (at == 1 or (text[at - 2] not in _LETTERS and not text[at - 2].isnumeric())))


def _may_be_bound(text, surface):
    """Could a one-kanji word written `surface` be bound anywhere in `text` — after a digit, a numeral, a kanji or a
    lone letter, or, written as one kanji, before a kanji? Most uses stand beside kana (手を, 私は) and are passed over without locating
    a word. Every token of a library's one-kanji words is asked as the token store indexes it, so the tests are
    written out: kana and Latin sort below U+3400, where Han begins but for 々 and 〇."""
    kanji = _KANJI_RE.match
    one = len(surface) == 1 and kanji(surface) is not None
    size, length = len(surface), len(text)
    suffix = surface in _AFTER_A_WORD
    at = text.find(surface)
    while at >= 0:
        if at:
            ch = text[at - 1]
            if ch.isnumeric() or ((ch >= "\u3400" or ch == "\u3005") and kanji(ch) is not None):
                return True
            if one and ch in _LETTERS and _after_label(text, at):
                return True
            if suffix and _after_a_word(text, at):
                return True
        end = at + size
        if one and end < length:
            ch = text[end]
            if (ch >= "\u3400" or ch in "\u3005\u3007") and kanji(ch) is not None:
                return True
        at = text.find(surface, end)
    return False


def word_spans(text, tokens, upto=None):
    """[(start, end) or None] — where each of `tokens` (in order, (lemma, reading, surface, …)) is in `text`, found by
    its surface after the one before it; None for one not found (the tokenizer drops punctuation, numbers and symbols,
    which leave gaps). `upto`: only the first that many (a paragraph read as one sentence can hold hundreds)."""
    spans, at = [], 0
    for token in (tokens if upto is None else tokens[:upto]):
        surface = token[2]
        found = text.find(surface, at) if surface else -1
        if found < 0:
            spans.append(None)
            continue
        at = found + len(surface)
        spans.append((found, at))
    return spans


def _beside(spans, i, step):
    """The span of the nearest located word before (`step` -1) or after (+1) word `i`, or None."""
    j = i + step
    while 0 <= j < len(spans):
        if spans[j] is not None:
            return spans[j]
        j += step
    return None


# A person word with its plural in kanji (俺達, 彼等, 奴等) is that word, as 俺たち and 彼ら are: the 達 / 等 after it is no
# piece it is glued to. Only a pronoun or 奴: 等 after any other word can be など 'and so on' (猫等).
# With 達 also 人, 女, 男 and 者 (人達, 女達, 男達, 者達: 人たち); with 等 those can be など too.
_PERSONS = frozenset((("俺", "オレ"), ("僕", "ボク"), ("私", "ワタクシ"), ("私", "ワタシ"), ("君", "キミ"), ("彼", "カレ"),
                      ("我", "ワレ"), ("奴", "ヤツ")))
_PEOPLE = frozenset((("人", "ヒト"), ("女", "オンナ"), ("男", "オトコ"), ("者", "モノ")))
_PLURAL_KANJI = {"達": ("タチ", "ダチ"), "等": ("ラ", "トウ")}      # (奴等's 等 is read トウ by the tagger)


def _plural_person(tokens, i):
    """Is tokens[i] a person word with its plural written in kanji right after it (§ above)?"""
    if i + 1 >= len(tokens) or tokens[i + 1][1] not in _PLURAL_KANJI.get(tokens[i + 1][2], ()):
        return False
    word = (tokens[i][0], tokens[i][1])
    return word in _PERSONS or (tokens[i + 1][2] == "達" and word in _PEOPLE)


def _bound_at(text, spans, i, plural=False):
    """Is word `i` (located at spans[i]) a piece of something else — glued to a one-kanji piece, after a number, after
    a number's counter (the 目 of ２時間目), or after a lone letter (the 棟 of A棟)? `plural`: the word after it is its
    plural (`_plural_person`), nothing it is glued to."""
    span = spans[i]
    if span is None:
        return False                    # not found: taken as standing on its own
    start, end = span
    one = end - start == 1 and _KANJI_RE.match(text[start]) is not None
    if one and _after_label(text, start):
        return True                     # a letter's counter or suffix: A棟, Ｂ組, x軸
    if text[start] in _AFTER_A_WORD and end - start == 1 and _after_a_word(text, start):
        return True                     # a word's suffix: 研究棟, ホテル棟
    if start:
        before = _beside(spans, i, -1)
        if before is not None and before[1] == start:
            # a counted word ends right before it — never a number (numbers are no words): glued when it is one kanji
            if one and before[1] - before[0] == 1 and _KANJI_RE.match(text[before[0]]) is not None:
                return True
            # ... or a counter written in kanji right after a number (時間 in ２時間目, 週間 in 三週間前): the one-kanji
            # word after it belongs to the count. A number proper (２, 二, 十, 万) — _numberish takes any kanji too — and
            # never の or つ between (三の矢 is the arrow).
            if (one and before[0] and text[before[0] - 1].isnumeric()
                    and _KANJI_RE.search(text[before[0]:before[1]]) is not None):
                return True
        elif _numberish(text[start - 1]):
            return True                 # after a number, or a kanji no word covers (a numeral, a symbol's kanji)
    if one and not plural and end < len(text):
        after = _beside(spans, i, 1)
        if after is not None and after[0] == end:
            if after[1] - after[0] == 1 and _KANJI_RE.match(text[end]) is not None:
                return True             # a word written as one kanji right after it
        elif _KANJI_RE.match(text[end]) is not None:
            return True                 # a kanji no word covers
    return False


def bound_uses(text, tokens, spans=None, only=None):
    """The indices of `tokens` — one sentence's counted words in order, (lemma, reading, surface, …) as
    tokenize_sentences yields them with its `text` — that are one-kanji words standing there as pieces of something
    else (§ above): written as one kanji right beside another one-kanji piece, right after a number, or right after a
    number's counter written in kanji (the 目 of ２時間目). A one-kanji
    piece is a word written as one kanji, or a kanji no counted word covers (a numeral, a kanji the tagger reads as a
    symbol); a number before it is a digit or such a kanji. A sentence's text holds no spaces between its words, so
    私 今 reads as 私今. `spans` (`word_spans`), when the caller has located the words already; `only`, the indices
    to judge, when the caller asks of a few. Pure: the token store counts each file's with it as it indexes, the
    analyzer each sentence it reads."""
    kanji = _KANJI_RE.match
    # A one-kanji lemma sorts at or past U+3400 (kana and grammar below it: most of a sentence's one-character words).
    risky = [i for i, token in (enumerate(tokens) if only is None else ((i, tokens[i]) for i in only))
             if len(token[0]) == 1 and token[0] >= "\u3400" and kanji(token[0]) is not None
             and token[2] and _may_be_bound(text, token[2])]
    if not risky:
        return set()
    if spans is None:
        # Located only as far as the last word asked about needs: its neighbour after it, or the next one found.
        last, upto = max(risky), max(risky) + 2
        spans = word_spans(text, tokens, upto)
        while upto < len(tokens) and all(span is None for span in spans[last + 1:]):
            upto = min(len(tokens), upto * 2)
            spans = word_spans(text, tokens, upto)
    return {i for i in risky if _bound_at(text, spans, i, _plural_person(tokens, i))}


def unoffered(text, tokens, rule=True, spans=None):
    """The indices of `tokens` (one sentence's, as tokenize_sentences yields them with `text`) whose one-character word
    the list can't offer there: one it never offers (`single_kind` 1), or a one-kanji word that is a piece of something
    else there (`bound_uses`). None of them is a use, an example or an unknown of the sentence. Empty with `rule` off
    (Settings' "List one-kanji words only when they're dictionary words"; Chinese callers pass False)."""
    if not rule:
        return set()
    out, offered = set(), []
    for i, token in enumerate(tokens):
        kind = single_kind((token[0], token[1])) if len(token[0]) == 1 else 0
        if kind == 1:
            out.add(i)
        elif kind == 2:
            offered.append(i)
    if offered:
        out |= bound_uses(text, tokens, spans, offered)
    return out


# --- Where a sentence ends: Unicode UAX #29 (Sentence Boundaries) ---------------------------------- #
# A token holding a character of the language's boundary set (settings: logic.sentence_boundaries) ends
# a sentence — character-wise, since the tokenizer glues a terminator to a symbol (➡。). Then:
#   SB8a / SB9  what closes a sentence stays with it — more terminators, closing brackets and quotes,
#               spaces: 反応は!? (the ? was cut off and dropped as debris, leaving 反応は!), 「行くぞ。」
#               (the 」 opened the next sentence and the ja tokenizer threw it away), “是黑车吗？”.
#   SB6–SB8     a full stop that is also a decimal point or an abbreviation's (．, .) ends nothing when a
#               digit or a Latin letter follows it: ３．１４, Ｎｏ．６, Ｍｒ．Ｓｍｉｔｈ.
#   SB8a        a comma, a colon or a dash after them (Unicode's SContinue) continues the sentence:
#               「はい。」、と彼は言った。 is one sentence (Japanese).
# Japanese only — a particle cannot begin a sentence:
#   a question or exclamation quoted without brackets runs on to its verb: 本当に？と聞いた is one
#   sentence. It keeps its ？ / ！ before と; a full stop before と is the conjunction and ends the
#   sentence (ドアを開けた。と、そこには… — UniDic tags both と 格助詞).
#   A quotation followed by a particle (UniDic 助詞: と / って, で, が, の …) or a verb is one sentence
#   with what follows, whatever it holds: 「今日は晴れ。明日は雨」と言った。, 『吾輩は猫である。名前は
#   まだ無い。』で始まる小説 (the user's call, 2026-09-27: the quotation is part of the sentence it stands in).
#   Quotations in a row are taken together by what follows the last: 「やめて。」「いやだ。」と言い合った。
#   Any other follower — a noun, a new subject — leaves its inner sentences apart (「行くぞ。」次だ。
#   and 「はい。」彼女は頷いた。 are two each).
# … is no boundary: it is as often a pause as an end (あの…すみません — the user's call, 2026-09-27).
# A subtitle cue that ends in one has ended on its own timing (close_cue).
_ATERMS = frozenset(".．")                                    # UAX #29 ATerm: the full stops that can be a
_ATERM_JOINS = re.compile(r"[0-9A-Za-z０-９Ａ-Ｚａ-ｚ]")         # decimal point or an abbreviation's
_QUOTE_OPENERS = frozenset("「『｢〝“")                          # Unicode's Quotation_Mark brackets
_QUOTE_CLOSERS = frozenset("」』｣〞〟”")
_QUOTED_MARKS = frozenset("！？!?")                            # what a quoted question or exclamation keeps
_SCONTINUE = frozenset(",-:" "\u3001\uff0c\uff64\uff1a\uff0d\u2013\u2014"   # UAX #29 SContinue: 、，､：－–—
                       "\ufe10\ufe11\ufe13\ufe31\ufe32\ufe50\ufe51\ufe55\ufe58\ufe63")  # and their small forms


def _terminates(surface, following, boundaries):
    """Does the token `surface` end a sentence? `following` is the next token's surface ("" at the end
    of the line): an ATerm with a digit or a Latin letter right after it is inside a number or a word."""
    for k, ch in enumerate(surface):
        if ch in boundaries and (ch not in _ATERMS or not _ATERM_JOINS.match(surface[k + 1:k + 2] or following[:1])):
            return True
    return False


def _closes(surface, boundaries):
    """Is the token part of what closes a sentence (SB8a / SB9): a terminator, a closing bracket or
    quote, a space? With an empty `boundaries`: only a closing mark or a space."""
    return all(ch in boundaries or ch.isspace() or unicodedata.category(ch) in ("Pe", "Pf") for ch in surface)


def _takes_quotation(word, bracketed=False):
    """Does `word` take what stands before it as a quotation: the quotative と / って — or, right after a
    quotation's closing bracket, any particle or a verb (『…。…。』で始まる, 「うん」頷いた)?"""
    f = word.feature
    if bracketed:
        return f.pos1 in ("助詞", "動詞")
    return f.pos1 == "助詞" and f.lemma in ("と", "って")


def _opening(surface, boundaries):
    """Where the next sentence begins inside `surface`, the token a sentence ends with: an opening bracket or quote
    after its terminator, which the tagger read as one symbol with it (｡｢, 。〝 and ｡(( are one token each) — else 0.
    An opening mark never ends a sentence (_closes): it opens the next one."""
    for k in range(1, len(surface)):
        if unicodedata.category(surface[k]) in ("Ps", "Pi") and not boundaries.isdisjoint(surface[:k]):
            return k
    return 0


def _sentence_ends(words, surfaces, boundaries):
    """The indices of the tokens of one line (fugashi nodes or JoinedWords, and their surfaces) that a
    Japanese sentence ends after (§ above). Only the tokens holding a boundary character are looked at
    one by one, and quotations only on a line that has one: for most tokens the test stays in C
    (measured: the tokenizer's pass 5% slower on prose, 6% on short subtitle-like lines)."""
    n = len(surfaces)
    runs, last = [], -1              # (a terminator's index, the index of the last token closing it)
    for i in [i for i, surface in enumerate(surfaces) if not boundaries.isdisjoint(surface)]:
        if i > last and _terminates(surfaces[i], surfaces[i + 1] if i + 1 < n else "", boundaries):
            last = i
            while last + 1 < n and _closes(surfaces[last + 1], boundaries):
                last += 1
            runs.append((i, last))
    if not runs:
        return ()
    joined = set()                   # the runs a quotation keeps inside its sentence
    line = "".join(surfaces)
    if not (_QUOTE_OPENERS.isdisjoint(line) and _QUOTE_CLOSERS.isdisjoint(line)):
        opened = []                  # the index of each quotation still open on this line
        run_of = None                # (where a run of quotations began, the index its next quotation opens at)
        for k, surface in enumerate(surfaces):
            for ch in surface:
                if ch in _QUOTE_OPENERS:
                    opened.append(k)
                elif ch in _QUOTE_CLOSERS:
                    start = opened.pop() if opened else -1      # a closer alone: opened on an earlier line
                    if run_of is not None and run_of[1] == start:
                        start = run_of[0]                       # 「…。」「…。」と: the run is taken together
                    run_of = None
                    f = k + 1
                    while f < n and _closes(surfaces[f], ()):
                        f += 1
                    if f < n and surfaces[f][:1] in _QUOTE_OPENERS:
                        run_of = (start, f)
                    elif f < n and _takes_quotation(words[f], bracketed=True):
                        joined.update(run for run in runs if start < run[0] < k)
    return {j for i, j in runs if (i, j) not in joined and not (j + 1 < n and surfaces[j + 1][:1] in _SCONTINUE)
            and not (j + 1 < n and _takes_quotation(words[j + 1])
                     and _QUOTED_MARKS.issuperset(ch for s in surfaces[i:j + 1] for ch in s if ch in boundaries))}


class JapaneseTokenizer(Tokenizer):
    def __init__(self, library=True):
        self.tagger = Tagger()   # fugashi, reading text as every caller does (§ What the tagger reads)
        # The library's name tables (app/names.py) — off only for the token store, which records their candidates
        # (`tokenize_sentences(names=…)`) and applies the tables to its cached tokens as it reads them.
        self.library = library

    def tokenize(self, text, pieces=None, clues=None):
        """Returns a list of (lemma, parsing_reading, original_surface, orth_base) tuples. `pieces`, a
        list, also receives the (lemma, reading) of each piece of every joined word (§ above)."""
        # Simple wrapper around sentences
        all_tokens = []
        for _, tokens in self.tokenize_sentences(text, pieces, clues=clues):
            all_tokens.extend(tokens)
        return all_tokens

    def tokenize_sentences(self, text, pieces=None, names=None, clues=None):
        """Yields (sentence_string, list_of_filtered_tokens).

        Fugashi consumes newlines, so '\\n' in the boundary set never fired and separate lines
        (e.g. a transcript's title / URL / '----' header) merged into one giant sentence. We
        therefore process the text line by line, treating each line break as a hard boundary.

        `names`, an app.names.Record, receives every run the library's name tables could join, with the
        sentence (as yielded) and the counted tokens it covers — how the token store keeps them for later.
        `clues`, the file's own name clues (extract_text's facts "clues"), makes each name it says it holds one
        word in this text (names § A show's own name clues); a text without them reads as before.
        """
        # Unidic-lite pos1: '補助記号' (punctuation), '空白' (spaces)
        # A frozenset + isdisjoint keeps the per-token boundary test in C. This runs millions of
        # times on a full library, and an `any(ch in ... for ch in surface)` generator here measured
        # ~11% slower across the whole tokenization pass.
        boundaries = frozenset(LOGIC.get("sentence_boundaries", {}).get("ja", "。｡．！？!?\n"))
        joins = affix_joins()
        sanitized = _SANITIZED.get      # a term met before, cleaned (_sanitize_term): looked up for every token
        yielded = 0                  # sentences yielded so far: the index of the one being built
        if clues:
            from app import names as _names
            work = _names.WorkNames(clues)
        else:
            work = None

        for line in text.split("\n"):
            current_sentence_tokens = []
            current_sentence_surface = []
            words = join_affixes(self.tagger(line), joins, library=self.library)
            if work is not None:
                words = work.words(self, line, words, joins)
            surfaces = [word.surface for word in words]
            # Where each token lands — (sentence, counted tokens before it) — for the name candidates' spans.
            cands = names.read_line(words) if names is not None else ()
            at = [] if cands else None
            # CHARACTER-wise, not whole-token: the tokenizer glues a terminator to an adjacent
            # symbol, so '➡。' and '｡。' arrive as single tokens. Testing the whole surface let
            # every one of those slip past, and a "sentence" ran on through a dozen subtitle
            # cues (measured: 409 characters on a real episode). What closes a sentence, and where
            # a quotation keeps its sentences together: _sentence_ends (UAX #29).
            ends = _sentence_ends(words, surfaces, boundaries)

            for i, word in enumerate(words):
                if pieces is not None and isinstance(word, JoinedWord):
                    for part_surface, part in word.parts:
                        part_lemma = part.lemma if part.lemma else part_surface
                        pieces.append((_sanitize_term(part_lemma) if SANITIZE_JA else part_lemma,
                                       part.lForm or part.kana or ""))
                surface = surfaces[i]

                lemma = word_lemma(word)     # None: no word — a symbol, a space, a number (§ above)
                if SANITIZE_JA and lemma is not None:
                    lemma = sanitized(lemma) or _sanitize_term(lemma)
                # The reading of the LEMMA (UniDic lForm), not of this conjugated surface (`kana`):
                # a word is keyed on (lemma, reading), so the surface reading split a verb into one
                # row per conjugation — 辿り着く sat on four rows (タドリツイ 102, タドリツク 40,
                # タドリツケ 32, タドリツキ 18) and ranked far below its true 192, and a word none of
                # whose forms cleared the floor alone (立ち入る, 31 in all) never appeared. lForm is one
                # value per word (辿り着い / 辿り着ける -> タドリツク; 仕方ねえ -> シカタナイ) yet still
                # tells real homographs apart (上手: ジョウズ / カミテ). `kanaBase` is no substitute: it
                # keeps the potential form (辿り着ける -> タドリツケル). Chinese readings stay "".
                reading = word.feature.lForm or word.feature.kana or ""
                # orthBase is the dictionary form in the spelling THIS text used, where `lemma` is
                # UniDic's canonical headword for the lexeme. They differ for ~38% of content
                # tokens: 引きずって -> lemma 引き摺る but orthBase 引きずる; 須藤 -> lemma スドウ
                # (proper nouns get a katakana lemma) but orthBase 須藤. The lemma stays the
                # identity — it is what merges いう/言う/言える into one word for counting — and the
                # orth rides along purely as the name to SHOW. Never key anything on it.
                orth = word.feature.orthBase if word.feature.orthBase else word.surface
                if SANITIZE_JA:
                    orth = sanitized(orth) or _sanitize_term(orth)

                current_sentence_surface.append(surface)
                if at is not None:
                    at.append((yielded, len(current_sentence_tokens), lemma is not None))
                if lemma is not None:
                    current_sentence_tokens.append((lemma, reading, word.surface, orth))

                if i in ends:
                    # The next sentence's bracket, glued to this end — a token of one character holds none.
                    opening = _opening(surface, boundaries) if len(surface) > 1 else 0
                    if opening:
                        current_sentence_surface[-1] = surface[:opening]
                    s_text = "".join(current_sentence_surface).lstrip("」』”'\" ").strip()
                    # A fragment with no Japanese in it is punctuation debris — a line that is
                    # only 「…………」, a list number's １． Never a usable example sentence.
                    if s_text and has_target_language(s_text, 'ja'):
                        yield s_text, current_sentence_tokens
                        yielded += 1
                    current_sentence_tokens = []
                    current_sentence_surface = [surface[opening:]] if opening else []

            # End of a line is itself a hard sentence boundary — flush any remainder.
            if current_sentence_surface:
                s_text = "".join(current_sentence_surface).lstrip("」』”'\" ").strip()
                if s_text and has_target_language(s_text, 'ja'):
                    yield s_text, current_sentence_tokens
                    yielded += 1
            # A candidate holds kana or kanji, so its sentence was yielded; no sentence end falls inside one.
            for cand in cands:
                sentence, a, _counted = at[cand.i]
                _s, before, counted = at[cand.j - 1]
                names.span(sentence, cand, a, before + counted, surfaces[cand.i:cand.j])

_LEADING_DIGITS_RE = re.compile(r"^[0-9０-９]+")
# A number written on past its first digits: a thousands separator or a decimal point, either width (20,000 /
# ２０，０００ / 1.5 / １．５). Read from the text, not the tags: UniDic tags "," a 記号 and "．" a noun.
_WRITTEN_NUMBER_RE = re.compile(r"^[0-9０-９]+[,.，．]")


def strip_verse_number(sentence, tagger):
    """A Japanese example sentence without the verse number some texts put before it — 「13そこで
    モーサヤは…」 reads 「そこでモーサヤは…」 (a scripture-style book in the library numbered every
    verse, and those numbers were landing on cards). Only a number made of digits, and only when what
    follows is not what the number counts: a counter or suffix (3人, 2つ目, 10年前, 5番目, 12月,
    1日中), another number (100万), punctuation or a symbol (2、3日, 1-2) keeps it, and so does a number
    written on with a separator or a point (20,000人, 1.5倍): it is all one number. Only the front is cut, so
    the sentence is still a verbatim piece of its file and its source anchor still finds it. A space after
    the number, either width, is read as no space (「13　そこで」 is a verse, 「3　人で」 counts people).

    `tagger` is the fugashi tagger the run already holds; the digits are not a word, so nothing the
    analysis counted changes — only the sentence shown."""
    leading = _LEADING_DIGITS_RE.match(sentence or "")
    if not leading or _WRITTEN_NUMBER_RE.match(sentence):
        return sentence
    # MeCab skips an ASCII space by itself, but tags a fullwidth one 空白 — and a counter after it is then a plain
    # noun (3　人 reads 人 'person'): the number is read with the space gone, as an ASCII one is.
    words = list(tagger(leading.group() + sentence[leading.end():].lstrip()))
    if len(words) < 2:
        return sentence
    first, following = words[0], words[1]
    if first.feature.pos2 != "数詞" or not _LEADING_DIGITS_RE.fullmatch(first.surface):
        return sentence
    feature = following.feature
    if (feature.pos1 in ("接尾辞", "補助記号", "記号") or feature.pos2 == "数詞"
            or str(feature.pos3 or "").startswith("助数詞")):
        return sentence
    return sentence[len(first.surface):].lstrip() or sentence


# --- Chinese: one cut and one word test for every caller ------------------------------------------------- #
# The tokenizer, the パターン builder and its card lookups all cut Chinese here and count a word by chinese_word, so
# a word is keyed alike everywhere (a builder that cut differently would silently miss every lookup).
_CEDICT = {}   # name -> a table of app/cedict_data.py, decoded on the first Chinese cut


def _cedict_table(name):
    """app/cedict_data.py's table `name` (CC-CEDICT, CC BY-SA 4.0 — a module of its own), decoded once, or an empty
    table when the module can't be read: the cut is then jieba's dictionary words alone, never a crash."""
    table = _CEDICT.get(name)
    if table is None:
        try:
            from app import cedict_data
            table = getattr(cedict_data, name)() or {}
        except Exception:
            table = {}
        _CEDICT[name] = table
    return table


def chinese_cut(text, cued=None):
    """The pieces of `text` — read already (tagger_text) and in Simplified, the only script jieba's dictionary
    holds — in order: together they spell the text.

    Only jieba's dictionary makes a word: its statistical guesses glue neighbours into non-words (他来, 我要, 这是),
    so they are off — but a name it guesses is kept (_guessed_names). jieba's dictionary holds phrases no dictionary
    lists as words (吃了饭, 一碗, 电影吧, 很多): an entry CC-CEDICT doesn't list whose words hold grammar is read as
    those words, and a count CC-CEDICT lists is read as its number and its measure word (一个 is 一 + 个) — the table
    scripts/build_cedict_data.py builds (app/cedict_data.py); right after a number or 这 / 那 / 哪 / 几 / 每 / 某, a
    measure word glued to its noun is cut off (三本书 is 三 + 本 + 书, `_guessed_names`). Pieces that say one word
    doubled are one piece (_join_doubled); chinese_base reads its word. `cued`, a set: receives the place of each name
    the address cue joined (`_address_names`)."""
    import jieba   # lazy (cached after first use): only a Chinese run loads jieba
    pieces = list(jieba.cut(text, cut_all=False, HMM=False))
    splits = _cedict_table("splits")
    if not splits:
        return pieces
    return _address_names(_join_doubled(_guessed_names(pieces, splits), text), cued)


_CHINESE_CHAR = {}      # one character -> whether it is Chinese (_ZH_TARGET_RE, asked once per character)


def _guessed_names(pieces, splits):
    """`pieces` — jieba's dictionary cut — with the names jieba's model would guess kept whole, and each entry of
    `splits` (the CC-CEDICT table) read as its words. Only a run of single characters the dictionary left is
    guessed at, by jieba's own model (finalseg), as its cut with the guesses on would; a guess stays whole when it is
    2-3 characters led by a character CC-CEDICT gives a surname, no word of jieba's dictionary, with no character
    jieba's tags file as grammar and, at 3, no verb last — 李明, 王芳; else its first two characters are tried (龙仁用 is
    龙仁 + 用), and any other guess stays in characters (我要 is 我 + 要). A measure word jieba glued to a noun
    (measure_nouns: 本书, 段时间) is cut off right after a number or a demonstrative (`_counts`)."""
    import jieba
    from jieba import finalseg
    freq, family = jieba.dt.FREQ, _cedict_table("surnames")
    grammar, verbs = _cedict_table("grammar_chars"), _cedict_table("verb_chars")

    def named(run):
        return (2 <= len(run) <= 3 and run[0] in family and not freq.get(run) and grammar.isdisjoint(run)
                and not (len(run) == 3 and run[-1] in verbs))

    def guessed(run):
        text = "".join(run)
        if len(run) < 2 or not family or freq.get(text):
            out.extend(run)         # jieba guesses only where the run is no word of its own
            return
        for guess in finalseg.cut(text):
            if named(guess):
                out.append(guess)
            elif len(guess) == 3 and named(guess[:2]):
                out.extend((guess[:2], guess[2]))
            else:
                out.extend(guess)

    out, run = [], []
    chinese = _CHINESE_CHAR
    nouns = _cedict_table("measure_nouns")
    for piece in pieces:
        if len(piece) == 1:
            single = chinese.get(piece)
            if single is None:
                single = chinese[piece] = bool(_ZH_TARGET_RE.match(piece))
            if single:
                run.append(piece)
                continue
        if run:
            guessed(run)
            run = []
        cuts = splits.get(piece)
        if cuts is None:
            if piece in nouns and out and _counts(out[-1]):
                out.extend((piece[0], piece[1:]))     # 三 + 本书 is 三 + 本 + 书 (ZH-CUT-1); 本书 alone stays 'this book'
            else:
                out.append(piece)
            continue
        pos = 0
        for n in cuts:
            out.append(piece[pos:pos + n])
            pos += n
    if run:
        guessed(run)
    return out


# What a measure word counts after (ZH-CUT-1, Sonic 2026-12-04): a number, or one of these demonstratives.
_COUNTERS_AFTER = frozenset("这那哪几每某")
# The round numerals an approximate count's 多 / 余 / 来 follows (三十多, 一百多, 二十余, 十来 — ZH-CUT-2): never another
# numeral (一来 'firstly', 二来 'secondly').
_ZH_ROUND = frozenset("十百千万亿萬億")


def _counts(piece):
    """Does a measure word right after `piece` count something — `piece` a number (numerals or digits) or 这 / 那 /
    哪 / 几 / 每 / 某? A word made of numerals that counts nothing is none (万一本书 is 万一 'just in case' + 本书 'this
    book': NOT_COUNTS, as `chinese_word` reads it). A count jieba writes as one piece counts as a number does (ZH-CUT-2,
    the Japanese anchor 十数冊 / 三冊目: the counter stands apart): an approximate one — numerals with 几 (十几, 几十), or
    a round number + 多 / 余 / 来 (三十多, 二十余, 十来) —, an ordinal (第三) and 半 'half'."""
    if not piece:
        return False
    if piece in _COUNTERS_AFTER or piece.isdecimal() or piece == "半":
        return True
    body = piece[1:] if piece[0] == "第" else piece
    if len(body) > 1 and body[-1] in "多余来" and body[-2] in _ZH_ROUND:
        body = body[:-1]
    return bool(body.strip("几")) and not body.strip(_ZH_COUNT_CHARS) and piece not in _cedict_table("not_counts")


def _zh_counted(before, piece):
    """Is `piece` a measure word counting after `before` (十九 + 个, 一 + 碗, 这 + 本)? Such a one never stands in a
    show's name or term (NAMES-ZH-1 15a, Sonic 2026-12-05: 十九个钱 and 一碗酒 made 个钱 and 碗酒 names), as a
    Japanese name never starts right after a number (NAMES-KANJI)."""
    return piece in _cedict_table("measure_chars") and _counts(before)


# The address terms a name stands right before (NAMES-ZH-1, Sonic 2026-12-04): 阿兹克先生, 正义小姐.
_ADDRESS = frozenset(("先生", "小姐", "女士", "太太", "夫人"))
# What a name never holds (the name before one starts after the last of them): jieba's pronoun, preposition,
# conjunction, particle, modal and interjection characters (its tags r p c u y e) and the copula 是 — never a verb's or
# an adverb's: 凡, 莫 and 倒 start names (凡森特, 莫雷蒂, 倒吊人), and trimming those cut 3 of the 4 names the cue was
# measured on. A verb right before a name stays in it (让凡森特: a known wrong).
_ADDRESS_TRIM = ("r", "p", "c", "u", "y", "e")


def _zh_grammar_char(char):
    """Is one character grammar beside a name — tagged by jieba as `_ADDRESS_TRIM` says? Not 兹: its tag rg is a
    classical pronoun morpheme that modern text writes in names (阿兹克), never as a pronoun standing beside one."""
    tag = str(_zh_tags().get(char) or "")
    return tag.startswith(_ADDRESS_TRIM) and tag != "rg"


def _address_names(pieces, cued=None):
    """`pieces` with each name the cut broke into single characters, right before an address term, one piece: the run of
    2+ Chinese characters cut one by one (no number) that ends at 先生 / 小姐 / 女士 / 太太 / 夫人, from after its last
    grammar character (`_zh_grammar_char`) or 是 (谢谢 + 阿 / 兹 / 克 + 先生 is 阿兹克; 是 + 凡 / 森 / 特 + 先生 is
    是 + 凡森特; 见 / 过 / 凯 / 茜 + 太太 is 见 / 过 / 凯茜). A
    whole word there stays the word (正义小姐: per-use names are not built), and so does a run of one (王 + 先生). Only a
    cut holding an address term is looked at (one isdisjoint, in C); jieba's tag table is read on the first such run.
    `cued`, a set: receives each joined name's place among the pieces returned (the token store records it for the
    library's names table: app/names.py § Chinese)."""
    if _ADDRESS.isdisjoint(pieces):
        return pieces
    out = []
    for piece in pieces:
        if piece in _ADDRESS:
            j = len(out)
            while j and len(out[j - 1]) == 1 and chinese_word(out[j - 1]):
                j -= 1
            if len(out) - j >= 2:
                for k in range(len(out) - 1, j - 1, -1):     # the name starts after the run's last grammar
                    if out[k] == "是" or _zh_grammar_char(out[k]):     # character: 见过凯茜 is 见 / 过 / 凯茜
                        j = k + 1
                        break
                if len(out) - j >= 2:
                    out[j:] = ["".join(out[j:])]
                    if cued is not None:
                        cued.add(j)
        out.append(piece)
    return out


_ZH_RUN = {}        # one piece of one character -> whether it may stand in a Chinese run (_zh_run_piece)


def _zh_run_piece(piece):
    """May a piece of the cut stand in a run of single characters — part of a name or a show's term the cut broke
    (app/names.py § Chinese)? One Chinese character, no number, no interjection, nothing `_ADDRESS_TRIM` takes off a
    name (a pronoun, a preposition, a conjunction, a particle, 是). Decided once per character."""
    if len(piece) != 1:
        return False
    found = _ZH_RUN.get(piece)
    if found is None:
        found = _ZH_RUN[piece] = bool(
            chinese_word(piece) and piece != "是" and piece not in _cedict_table("interjections")
            and not _zh_grammar_char(piece))
    return found


def _zh_library_join(pieces, words):
    """`pieces` with the Chinese library's names and terms joined (app/names.py § Chinese: `join_zh`) while
    logic.names_zh_terms is on and the last index left a table — live text only: the token store records the runs and
    joins as it reads its cache."""
    if not LOGIC.get("names_zh_terms", True):
        return pieces
    from app import names
    tables = names.library_tables("zh")
    if not tables or not tables.get("w"):
        return pieces
    return names.join_zh(pieces, words, tables["w"], names.zh_starts(tables))


# Where a word can be said doubled in a text: a run of one character (哈哈哈), or two said twice (休息休息).
_DOUBLINGS = re.compile(r"(.)\1\1|(..)\2")


def _join_doubled(pieces, text):
    """Pieces that touch in the text and say one word doubled are one piece, where chinese_base reads the whole as
    its word: a word of two characters said twice (休息 + 休息), a run of one character jieba cut by length (哈哈哈 +
    哈哈). Punctuation and spaces are pieces of their own, so nothing joins across them. Only the pieces where `text`
    (which they spell) doubles something are looked at."""
    windows, ends = [], None
    for found in _DOUBLINGS.finditer(text):
        if ends is None:
            ends = list(accumulate(map(len, pieces)))
        first, last = bisect.bisect_right(ends, found.start()), bisect.bisect_right(ends, found.end() - 1)
        if windows and first <= windows[-1][1] + 1:
            windows[-1][1] = max(windows[-1][1], last)
        else:
            windows.append([first, last])
    if not windows:
        return pieces
    out = []
    i, n = 0, len(pieces)
    for first, last in windows:
        if i < first:
            out.extend(pieces[i:first])
            i = first
        while i <= last and i < n:
            piece, j = pieces[i], i + 1
            if j < n and (pieces[j] == piece or pieces[j][:1] == piece[-1:]):
                if len(piece) == 2 and pieces[j] == piece and piece[0] != piece[1]:
                    j += 1
                elif piece == piece[0] * len(piece):
                    while j < n and pieces[j] == piece[0] * len(pieces[j]):
                        j += 1
                whole = "".join(pieces[i:j])
                if j > i + 1 and chinese_base(whole):
                    out.append(whole)
                    i = j
                    continue
            out.append(piece)
            i += 1
    out.extend(pieces[i:])
    return out


def chinese_base(piece, form=None):
    """The word a doubled form counts as, or None — read on chinese_cut's piece (Simplified), spelled as `form`, the
    same stretch in the text's own script (conversion is length-preserving), spells it:
      开开心心 is 开心: a doubled form whose word CC-CEDICT lists, unless the form has a meaning of its own (马马虎虎
        'so-so', 形形色色 'all kinds of' stay whole) — app/cedict_data.py's FOLDS;
      休息休息 is 休息: a word of two characters said twice;
      哈哈哈哈哈 is 哈哈: a run of one character, when the shortest run CC-CEDICT lists is a sound or a laugh (SOUNDS) —
        好好好 stays as it is cut.
    Two characters (人人, 看看, 慢慢) are never folded, nor anything with the table unreadable."""
    n = len(piece)
    if n < 3:
        return None
    folds = _cedict_table("folds")
    if not folds:
        return None
    form = form or piece
    if n == 4:
        if piece[:2] == piece[2:] and piece[0] != piece[1]:
            return form[:2] if chinese_word(piece[:2]) else None
        if piece in folds:
            return form[0] + form[2]
    if piece == piece[0] * n:
        sounds = _cedict_table("sounds")
        for size in range(2, n):
            if piece[:size] in sounds:
                return form[:size]
    return None


# The numerals of Chinese running text (GB/T 15835-2011: 〇 零 一 … 九 十 百 千 万 亿, with the Traditional 萬 億) and
# 两 / 兩, the numeral a count takes. Unicode's numeric property is no test: it numbers 拾 'pick up' and 陆 'land' (their
# financial forms) and gives 两 no value.
_ZH_NUMERALS = "〇零一二三四五六七八九十百千万亿萬億两兩"
_ZH_COUNT_CHARS = _ZH_NUMERALS + "几"      # an approximate count's characters (十几, 几十: `_counts`)


def chinese_word(word):
    """Whether a piece is a Chinese word: it holds a Chinese character (Unicode's own ranges, app/unicode_ranges.py —
    〇 and Extension A / B included), no kana letter (a Japanese line in a Chinese library is no Chinese), and is no
    number — a number said (三千五百, 二十五, 一) is never a list word nor an unknown in a sentence, as in Japanese.
    A word made only of numerals that counts nothing stays a word (千万 'by all means', 万一 'just in case' —
    app/cedict_data.py's NOT_COUNTS); with that table unreadable, no number is dropped."""
    if not _ZH_TARGET_RE.search(word) or _KANA_LETTER_RE.search(word):
        return False
    if word.strip(_ZH_NUMERALS):
        return True
    spared = _cedict_table("not_counts")
    return not spared or zh_script.to_simplified(word) in spared


def chinese_sounds(pieces):
    """The indices of `pieces` (chinese_cut's, in Simplified) that are sounds standing on their own — no word, as in
    Japanese (§ Sounds are no words): an interjection, a laugh or a modal particle said alone (啊, 嗯, 哦, 呃, 哈哈 and
    its runs, 啊啊啊: app/cedict_data.py's INTERJECTIONS) between marks, spaces or its line's edges — 啊，好痛！, 嗯嗯。
    (sounds in a row stand together) — never one glued to a word (好啊's 啊 is grammar, 哈哈大笑 a word), nor a text
    that is only the sound (a card's word, a known entry: 啊). Empty with the table unreadable."""
    table = _cedict_table("interjections")
    if not table:
        return ()
    heads = _CEDICT.get("interjection_heads")
    if heads is None:
        heads = _CEDICT["interjection_heads"] = frozenset(word[0] for word in table)
    out, run = [], []
    for i, piece in enumerate(pieces):
        if piece in table or (piece[:1] in heads and (
                (piece[0] in table and piece == piece[0] * len(piece)) or chinese_base(piece) in table)):
            run.append(i)
            continue
        if run and _zh_edge(pieces, run[0] - 1) and _zh_edge(pieces, i):
            out.extend(run)
        run = []
    if run and _zh_edge(pieces, run[0] - 1) and run[0] > 0:     # the whole text a sound: a word read alone (a card)
        out.extend(run)
    return out


def _zh_edge(pieces, j):
    """Is pieces[j] no word's neighbour — before the first, after the last, or a mark or a space (no letter, digit or
    character in it)?"""
    return j < 0 or j >= len(pieces) or not any(map(str.isalnum, pieces[j]))


_ZH_TAGS = []      # jieba's own tag table (jieba.posseg's word_tag_tab), read on the first ask


def chinese_verb(word):
    """Is `word` (in either script) a verb to jieba's own tag table — v, vn, vd, vi … (jieba.posseg's word_tag_tab,
    read once: about 0.3 s, only when a card asks)? A card's 了 / 过 / 着 comes off only after a verb
    (anki_match.one_word)."""
    return str(_zh_tags().get(zh_script.to_simplified(word)) or "").startswith("v")


def _zh_tags():
    """jieba's own tag table (jieba.posseg's word_tag_tab: {word: tag}), read once — about 0.3 s — or {} when it can't
    be read."""
    if not _ZH_TAGS:
        try:
            import jieba.posseg as posseg
            _ZH_TAGS.append(posseg.dt.word_tag_tab)
        except Exception:
            _ZH_TAGS.append({})
    return _ZH_TAGS[0]


class ChineseTokenizer(Tokenizer):
    def __init__(self, reinforce_segmentation=False, script="asis", library=True):
        # The library's names and terms (app/names.py § Chinese) — off only for the token store, which records their
        # runs (`tokenize_sentences(names=…)`) and applies the table to its cached tokens as it reads them.
        self.library = library
        # Which script every token and sentence comes out in (the `zh_script` setting): "asis" is
        # the text as written, "s" Simplified, "t" Traditional. See app/zh_script.py.
        self.script = script if script in ("s", "t") else "asis"
        if self.script != "asis":
            print(f"Configuration: Chinese read as {'Simplified' if self.script == 's' else 'Traditional'}.")
        # `reinforce_segmentation` is retired and ignored: it was a hand list of two pairs (就把, 您不) that the
        # dictionary's own cut already splits; an old settings.json or command line still passes it.

    def tokenize(self, text):
        """Returns a list of (lemma, pinyin_placeholder, original_surface, orth) tuples."""
        all_tokens = []
        for _, tokens in self.tokenize_sentences(text):
            all_tokens.extend(tokens)
        return all_tokens

    def tokenize_sentences(self, text, names=None):
        """Yields (sentence_string, list_of_filtered_tokens).

        `names`, an app.names.Record, receives every run of single characters the library's table could join (its
        sentence as yielded and the counted tokens it covers), each name the address cue joined ("c": 阿兹克先生 teaches
        the table 阿兹克) and each of their characters' uses — how the token store keeps them for later (app/names.py
        § Chinese)."""
        # The text is cut by chinese_cut, the one Chinese cut every caller reads
        # We need to manually handle sentence splitting because jieba just streams tokens
        
        # 1. Split text into blocks by punctuation (broadly) to avoid feeding massive text to jieba if needed,
        # but jieba is fast. However, we need to reconstruct sentences for context.
        
        # Simple approach: Tokenize everything, then buffer into sentences based on punctuation tokens

        # jieba reads the text as every tagger does (§ What the tagger reads): ⽅法 is 方法, and a zero-width
        # space no longer cuts a word in two. Each piece comes out as (word, surface): the word as read — the
        # dictionary form, keyed and listed — and the text's own spelling, for the sentence and the boundary
        # test. They differ only where the text was read in another form.
        read, at = tagger_text(text)
        # Segment in SIMPLIFIED whichever script is wanted: jieba's dictionary is Simplified only
        # (學習/這個 aren't in it, 学习/这个 are), so a Traditional text cut as written came out in
        # pieces (為 / 什麼, 經濟關 / 係). As-is keeps every word as the text writes it; "s" / "t" convert.
        # Every conversion is length-preserving (zh_script, I3), so each piece's offsets in `cut` are
        # its offsets in the output text too — slice there.
        cut = zh_script.to_simplified(read)
        if self.script == "asis":
            words, shown = read, text
        else:
            words = cut if self.script == "s" else zh_script.to_traditional(cut)
            shown = words if at is None else (zh_script.to_simplified(text) if self.script == "s"
                                              else zh_script.to_traditional(zh_script.to_simplified(text)))

        def _aligned(pieces, pos=0):
            for w in pieces:
                end = pos + len(w)
                yield w, words[pos:end], (shown[pos:end] if at is None else shown[at[pos]:at[end]])
                pos = end

        cued = set() if names is not None else None     # the places of the names the address cue joined
        pieces = chinese_cut(cut, cued)
        if self.library and names is None:
            pieces = _zh_library_join(pieces, words)
        sounds = set(chinese_sounds(pieces))    # sounds standing on their own: no word (§ Sounds are no words)
        yielded = 0                             # sentences yielded so far: the one being built (a run's place)
        run = []                                # the run of single characters being read: [(word, surface), ...]
        run_at = 0                              # where it starts among its sentence's counted tokens

        if names is not None:
            from app.names import Candidate

        said = []                               # the runs of the sentence being built: its line is theirs ("l")

        def close_run():
            if len(run) >= 2:
                spelling = "".join(w for w, _s in run)
                said.append(spelling)
                # Placed by its counted tokens: a sentence's runs are chosen and joined in that order.
                names.span(yielded, Candidate(run_at, run_at + len(run), "w", spelling, "c" * len(run)), run_at,
                           run_at + len(run), [s for _w, s in run])
            run.clear()
        seg_list = _aligned(pieces)
        
        current_sentence_tokens = []
        current_sentence_surface = []
        
        punctuation_str = LOGIC.get("sentence_boundaries", {}).get("zh", "。｡！？!?\n")
        punctuation = set(list(punctuation_str))
        # Common particles/punctuation to skip in "meaningful token" list might be needed,
        # but for now we include everything that isn't strict punctuation/space.
        
        ended = line_end = False
        for k, (piece, word, surface) in enumerate(seg_list):
            # What closes a sentence stays with it (UAX #29 SB8a / SB9, § above JapaneseTokenizer):
            # ？？ and ？！ end together, and a closing quote joins the sentence it closes — “是黑车吗？”
            # — where it used to open the next one. A line end ends the sentence where it stands.
            if ended and (line_end or not _closes(surface, punctuation)):
                s_text = "".join(current_sentence_surface).strip()
                # Punctuation-only debris is never a usable example sentence.
                if said:
                    _said_in(names, said, s_text)
                if s_text and has_target_language(s_text, 'zh'):
                    yield s_text, current_sentence_tokens
                    yielded += 1
                current_sentence_tokens = []
                current_sentence_surface = []
                ended = False
            line_end = surface.strip() == '' and '\n' in surface
            # Character-wise for the same reason as Japanese: a terminator can arrive glued to an
            # adjacent symbol, and comparing the whole token would miss it. isdisjoint keeps the
            # per-token test in C.
            is_boundary = not punctuation.isdisjoint(surface) or line_end
            
            # A doubled form counts as its word (chinese_base): 开开心心 is 开心, the text's own stretch its surface.
            if len(piece) > 2:
                word = chinese_base(piece, word) or word
            # Strict filtering: a Chinese word holds a Chinese character and no kana letter (chinese_word,
            # the builder's test too).
            is_skippable = not chinese_word(word) or k in sounds
            
            # For Chinese, "lemma" is just the word. "Reading" (Pinyin) requires pypinyin, 
            # but user didn't ask for Pinyin injection yet, and existing data might not have it.
            # We will use empty string for reading for now, or the word itself if that helps matching.
            # Surasura uses (lemma, reading) as unique key.
            # If we use "" for reading, we might merge homophones? 
            # Japanese relies on reading for disambiguation sometimes? 
            # Actually, (lemma, reading) tuple is the key. 
            # For Chinese, (Word, "") is fine. Distinct words are distinct characters.
            
            current_sentence_surface.append(surface)
            if names is not None:
                if k in cued and not is_skippable:
                    # A name the cue joined is the run the cut broke (阿 / 兹 / 克 + 先生): counted as one, so a name
                    # the library only meets before 先生 joins without it too (阿兹克喝了魔药). One append a join.
                    if run:
                        close_run()
                    names.c[word] += 1
                    for char in word:
                        names.q[char] += 1
                elif not is_skippable and _zh_run_piece(piece) and not (k and _zh_counted(pieces[k - 1], piece)):
                    if not run:
                        run_at = len(current_sentence_tokens)
                    run.append((word, surface))
                    names.q[word] += 1
                elif run:
                    close_run()

            if not is_skippable:
                # Jieba has no lemma/orth distinction — the word as read IS the dictionary form — so the
                # orth slot simply repeats it, keeping the tuple shape identical across languages.
                current_sentence_tokens.append((word, "", surface, word))
            
            ended = ended or is_boundary

        if run:
            close_run()
        # Flush
        if current_sentence_surface:
            s_text = "".join(current_sentence_surface).strip()
            if said:
                _said_in(names, said, s_text)
            if s_text and has_target_language(s_text, 'zh'):
                yield s_text, current_sentence_tokens


def _said_in(record, said, s_text):
    """Each run of a Chinese sentence (`said`, emptied) was said in its line: `record.l` (ZH-CUT-2: a part joins only from
    FLOOR distinct lines, app/names.py § Chinese). One line_key a sentence holding a run; a run keeps FLOOR lines at
    most — a spelling with FLOOR of them passes the count alone, so more would only grow the store."""
    key = song_lines.line_key(s_text)
    for spelling in said:
        keys = record.l.get(spelling)
        if keys is None:
            keys = record.l[spelling] = set()
        if len(keys) < names.FLOOR:
            keys.add(key)
    said.clear()


# How the aggregation ranks a word's candidate examples while it keeps the best 30: (too short, too long, cost).
_CONTEXT_RANK = itemgetter(0, 1, 2)


def rolling_context_cost(target_freq, sorted_unknown_freqs):
    """Approximate the i+1 cost of a candidate sentence for a target word.

    A candidate's true i+1 quality depends on which of its OTHER unknown words are still
    unknown once the learner reaches the target. More-common co-words are learned first
    (higher priority), so they won't make the sentence harder — only RARER co-words remain.
    Approximate that with running frequency: count the sentence's unknowns whose frequency is
    strictly below the target's. `sorted_unknown_freqs` must be ascending. O(log n).
    """
    return bisect.bisect_left(sorted_unknown_freqs, target_freq)


def _sanitize_term(term):
    """
    Strip all characters starting from the hyphen - or space in the Term field.
    Example: \"アイリス-iris\" -> \"アイリス\"
    """
    if not isinstance(term, str):
        return term
    
    # If sanitization is DISABLED and we aren't loading an external frequency list, 
    # we should just strip whitespace. 
    # Actually, let's keep _sanitize_term as a raw helper and have the CALLERS decide.
    # No, wait. The user wants the toggle to affect analysis AND loading.
    
    # A term met before is looked up: this runs for every token read, twice (its lemma and its spelling), and a
    # library's tokens are a few tens of thousands of terms (_SANITIZED).
    done = _SANITIZED.get(term)
    if done is not None:
        return done

    # First strip leading/trailing whitespace
    stripped = term.strip()

    # Everything before the first hyphen or space — what re.split(r'[-\s]', term)[0] is, from one precompiled
    # search
    cut = _TERM_CUT_RE.search(stripped)
    done = stripped if cut is None else stripped[:cut.start()]
    if len(_SANITIZED) >= _SANITIZED_KEPT:
        _SANITIZED.clear()
    _SANITIZED[term] = done
    return done


_TERM_CUT_RE = re.compile(r'[-\s]')
_SANITIZED = {}             # term -> _sanitize_term(term), for the terms met lately: the same text, looked up
_SANITIZED_KEPT = 100000    # terms, about 15 MB — a large library's lemmas and spellings; when full it starts again

def _known_term(term):
    """A KnownWord.json dictForm as a known word. Migaku writes some with a gloss after the word (アイリス-iris): cut
    off as `_sanitize_term` cuts a lemma — but only when what follows the first space or hyphen holds no Japanese. A
    sentence an Anki "Also read" field synced (そうだ　女の子だ) stays whole, so every word in it is known."""
    if not isinstance(term, str):
        return term
    cut = _sanitize_term(term)
    return term.strip() if _JA_TARGET_RE.search(term.strip()[len(cut) + 1:]) else cut


def known_term(term, said_by, japanese):
    """A KnownWord.json dictForm as every read of the known words takes it: (the term as it is read, its key in
    `Store.known_terms`, the term as `said_by` spells it, its studied kana cards' sentences or None). `said_by`:
    `token_index.kana_sentences` ({} for Chinese). One rule for `load_known_words`, which keeps the readings, and a
    look without a tokenizer, which finds them again (`token_index.preview_known`)."""
    if japanese:
        term = _known_term(term)        # a gloss cut off; a sentence kept whole
    said_as = unicodedata.normalize("NFKC", term).strip() if said_by and isinstance(term, str) else ""
    said = said_by.get(said_as) if said_as else None
    if not said:
        return term, term, said_as, None
    from app import anki_match          # (its sentences decide it too: they key it, with the rule's version)
    return term, "\x00".join((term, f"kana-card-{anki_match.KANA_CARD_RULE}") + said), said_as, said


# A speaker's label opening a known sentence (Host:当初は… , Learner：はい…; Connect's dialogue lines): a Latin name of
# three letters or more and a colon. Its words are read without it (ENGINE_REVISION 74); the row keeps its text.
# Two letters or fewer stay (Re:ゼロ is a title); so does a label with nothing in the language after it.
_SPEAKER_RE = re.compile(r"^\s*[A-Za-z]{3,20}(?: [A-Za-z]{1,20})?\s*[:：]\s*")


def _unlabelled(term):
    """`term` without a speaker's label at its start (`_SPEAKER_RE`), when what follows holds the language's script."""
    if not isinstance(term, str):
        return term
    found = _SPEAKER_RE.match(term)
    if found is None:
        return term
    rest = term[found.end():]
    return rest if _JA_TARGET_RE.search(rest) else term


# The spelling a row shows and the spellings it was met in: one rule, the analyzer's and the fast re-plan's
# (app/plan_rules.py).
from app.plan_rules import (FORMS_LIMIT, _jmdict_to_readings, _said_with_to,  # noqa: E402
                            display_orth as _display_orth, display_forms as _display_forms)

# A list line is compared with the lemma as it stands — the report's Ignore button writes lemmas (為る,
# 其れ) — so a line typed the way Japanese is mostly written, in hiragana (する, ある, それ), ignored nothing.
# Such a line also names the ONE word the tokenizer reads it as, when that word is spelled with a kanji
# and sounds as the line does (its reading, UniDic's lForm, IS the line): する -> 為る, それ -> 其れ. Only
# that: the lists hold lemmas the report wrote, and read alone 12 of the user's 105 lines are ANOTHER
# word (為る -> 成る, 書き -> 書く) and 12 split (一日 -> 一 + 日) — so a kanji or katakana line, a line read
# as another sound (どん -> 何の ドノ, よう -> 良く ヨク) or as several words stays the lemma it names, and
# the user's Blacklist 為る never ignores なる. A kana line names one homophone, as a kana known word
# does (まく -> 膜); one kana is never read (お alone is the prefix 御). On the user's three
# lists: adds nothing.
_HIRAGANA_LINE_RE = re.compile(r'^[ぁ-ゖ]{2,}$')
_KANJI_RE = re.compile(f'[{HAN}]')   # app/unicode_ranges.py


def _kana_lines_read(lines):
    """The kanji-spelled words the hiragana `lines` are typed for (する -> 為る; see above)."""
    return set(_kana_line_words(lines).values())


def _kana_line_words(lines):
    """{hiragana line: the kanji-spelled word it is typed for} over `lines` (`_kana_lines_read`'s rule, each line's
    own word: *Your word list* counts a line once, `app/word_list.py`)."""
    lines = [line for line in lines if _HIRAGANA_LINE_RE.match(line)]
    if not lines:
        return {}                                      # no tokenizer is built for a list without one
    try:
        tokenizer = JapaneseTokenizer()
        words = {}
        for line in lines:
            tokens = tokenizer.tokenize(line)
            sound = "".join(chr(ord(ch) + 0x60) for ch in line)   # the line in katakana, as lForm writes it
            if len(tokens) == 1 and _KANJI_RE.search(tokens[0][0]) and tokens[0][1] == sound:
                words[line] = tokens[0][0]
        return words
    except Exception:
        return {}                                      # no tokenizer: the lines as they are, as before


def load_simple_list(file_path, script="asis", language=None):
    if not os.path.exists(file_path):
        return set()
    # In the file's own encoding (path_utils.read_text): a list saved with a BOM, as UTF-16 or in
    # Windows' "ANSI" (CP932 / GBK) reads like any other instead of losing its first entry or
    # stopping the run.
    return _list_words(read_text(file_path, language).splitlines(), script)


def _list_entries(lines, script="asis", sanitize=None):
    """Each word a list's `lines` name as typed, once (`_list_words` without the kana lines' kanji words).
    `sanitize`: each line cut as a Japanese run cuts a term (`_sanitize_term`); None = the run's switch, SANITIZE_JA."""
    sanitize = SANITIZE_JA if sanitize is None else sanitize
    # Ignore comments starting with # and empty lines. Chinese entries are read in the library's
    # script (`zh_script`) so they still match converted tokens; the file itself is never touched.
    return set(zh_script.convert(_sanitize_term(line.strip()) if sanitize else line.strip(), script)
               for line in lines if line.strip() and not line.strip().startswith("#"))


def _list_words(lines, script="asis"):
    """The words a list's `lines` name, as every ignore set holds them (`load_simple_list`)."""
    entries = _list_entries(lines, script)
    # Japanese: a hiragana line also names the word it is typed for (する -> 為る; `_kana_lines_read`).
    return (entries | _kana_lines_read(entries)) if SANITIZE_JA else entries


def load_ignored_entries(user_files_dir, script="asis", language=None, settings=None, store=None):
    """KnownWord.json's IGNORED entries (Migaku's status: a word the user dismissed there) and, with Ignore names on,
    the library's names, as ignored words — each read as a line of the Ignore list is (`_list_words`). The one reader
    (`token_index.ignored_entries`) is the Rarity preview's too, so the slider counts what the list counts. `settings`:
    the caller's, already loaded, for the Ignore names switch (`token_index.ignored_names`); `store`: its open token
    store, read for the names."""
    from app import token_index
    return _list_words(token_index.ignored_entries(user_files_dir, language, settings, store), script)


def load_ignore_set(user_files_dir, script="asis", language=None, store=None, settings=None):
    """Every word a run ignores, as `main()` reads them: the Ignore list, the Blacklist and the Graduated list, and
    KnownWord.json's IGNORED entries (with Ignore names on, the library's names too). One reader: a Generate and the
    arrival record (`app/arrivals.py`) ignore the same words. `store`: the caller's open token store, read for the
    names (`load_ignored_entries`): a Generate opens no store for them (STORE-KEY 3). `settings`: the run's one read,
    for the Ignore names switch (ONE-READ); None reads it now — never the module's LOGIC, the import's, stale for a
    run made in-process after a settings change."""
    ignore = load_simple_list(os.path.join(user_files_dir, "IgnoreList.txt"), script, language)
    ignore.update(load_simple_list(os.path.join(user_files_dir, "Blacklist.txt"), script, language))
    ignore.update(load_simple_list(os.path.join(user_files_dir, "GraduatedList.txt"), script, language))
    ignore.update(load_ignored_entries(user_files_dir, script, language, settings, store))
    return ignore


def read_known_words(store, known_file, known_sig, tokenizer, keep=True, missed=None, settings=None):
    """(known (lemma, reading)s, known lemmas) as a run starts with them: the token store's cached normalization while
    KnownWord.json is unchanged (`known_sig`), else read and normalized here — and kept in the store for the next run
    when `keep` (a reader that writes nothing passes False). Japanese: read after the library's name tables are set.
    `missed`: the `Store.known_suffix` a caller's own `get_cached_known` just missed with — the store isn't asked again,
    and the miss's every step takes that one key (STORE-KEY: each working-out reads settings.json and the name tables).
    `settings`: the run's one read, for the key's switches (ONE-READ); None reads them now."""
    from app import token_index
    language = "ja" if isinstance(tokenizer, JapaneseTokenizer) else "zh"
    suffix = missed
    if store and suffix is None:
        suffix = store.known_suffix(settings)
        cached = store.get_cached_known(known_sig, suffix)
        if cached is not None and keep and _figure_missing(store, known_file):
            cached = None   # a store from before the figure's record (KNOWN-COUNT): read once more, its terms cached
        if cached is not None:
            print("Reused cached known-words normalization.")
            try:            # the ignore set's IGNORED entries kept beside them: the file parsed for none (ONE-READ 4)
                signature = token_index.known_signature(known_file)
                ignored = store.cached_ignored(signature)
                if ignored is not None:
                    token_index.keep_ignored_entries(known_file, language, signature, entries=ignored)
                elif keep:  # a store from before the row: the ignore set's own parse, now, kept once for the next hits
                    token_index._ignored_file_entries(os.path.dirname(known_file), language)
                    kept = token_index.kept_ignored_entries(known_file, language)
                    if kept is not None and kept[0] == signature:
                        store.set_cached_ignored(kept)
            except Exception:
                pass
            return cached
    # Changed (a sync added a word): each term read before is taken from the store's own (G8), the new ones read here.
    script = getattr(tokenizer, "script", "asis")
    terms = None
    if store:
        try:
            terms = store.known_terms(script, suffix)
        except Exception:
            terms = None
    held = set(terms) if terms is not None else None
    figure = {} if store and keep else None
    known = load_known_words(known_file, tokenizer, terms, figure=figure)
    if store and keep:
        try:
            # The per-term cache written only when its terms changed: a move that adds no term (a card Connect
            # wrote) rewrote all ~10k terms' blob for nothing (SYQF-FIX); with the signature, in one commit.
            store.set_cached_known(known_sig, *known, suffix=suffix,
                                   terms=terms if terms is not None and set(terms) != held else None, script=script,
                                   ignored=token_index.kept_ignored_entries(known_file, language),
                                   figure=(figure["signature"], figure["record"]) if "record" in figure else None)
        except Exception:
            pass
    return known


def _figure_missing(store, known_file):
    """Has the token store no figure record (`Store.cached_figure`) for KnownWord.json as it is now? A store from
    before the record, or one another file's read left: the known words are read once more for it. No file: none."""
    from app import token_index
    if not os.path.exists(known_file):
        return False
    try:
        found = store.cached_figure(token_index.known_signature(known_file))
    except Exception:
        return False
    return found is None or not found[1]


def _text_and_clues(file_path, language):
    """(text, clues): the file's text as every run reads it, and its own name clues (extract_text's facts)."""
    facts = {}
    text = extract_text(file_path, language, facts)
    return text, facts.get("clues")


def _tokenize_file(tokenizer, file_path, language):
    """A file's sentences tokenized here, as the token store tokenizes it (its own name clues applied)."""
    text, clues = _text_and_clues(file_path, language)
    if clues and isinstance(tokenizer, JapaneseTokenizer):
        return tokenizer.tokenize_sentences(text, clues=clues)
    return tokenizer.tokenize_sentences(text)


def file_sentences(store, tokenizer, file_path, language, words=None):
    """A file's tokenized sentences as a run reads them: cached in the token store (the name tables applied), else
    tokenized here. `words`, a list: its first item becomes the file's lines as the indexer counted them for the
    sentence table (`Store.file_words`), or None — the walk counts them."""
    if words is not None:
        words[0] = None
    if store is None:
        if not os.path.exists(file_path):
            return []                   # a missing item (9b) with no token store to read it from
        return _tokenize_file(tokenizer, file_path, language)
    if words is not None:
        sentences, words[0] = store.file_words(file_path)
        if not sentences:
            words[0] = None
    else:
        sentences = store.file_tokens(file_path)
    # Safety net: an empty result for a NON-empty file means the cached blob was unreadable
    # (disk damage) while its (mtime,size) still matched, so reconcile didn't refresh it.
    # Re-tokenize directly rather than silently drop the whole file's contribution.
    if not sentences:
        try:
            if os.path.getsize(file_path) > 0:
                sentences = _tokenize_file(tokenizer, file_path, language)
        except OSError:
            pass
    return sentences


# --- Songs out of the counts (ENGINE_REVISION 46; app/song_lines.py) ------------------------------------------------ #
# A show's opening and ending songs, written in its subtitles every episode, are left out of a run's counts while
# logic.count_song_lyrics is off (the default): their sentences keep their place in each file — the plan and the re-pick
# number them — with no words, as a ♪～ line reads. Spoken files only (subtitles, transcripts), grouped by work
# (`_series_name`); each file's lines are the token store's (`Store.file_lines`), else read here.
_SPOKEN = ("subtitle", "youtube", "bilibili", "netflix", "disneyplus")     # (Netflix, Disney+: 鵜 Ukai's, #474)


def songs_left_out(files):
    """{path: {sentence number, …}} of one work's song lines — `files`: [(path, lines)], `lines` as the token store
    keeps them (song_lines.file_lines). An episode is the one its file name reads (episode_names.identity: an .srt and an
    .ass of one episode are one), else its file."""
    from app import episode_names
    episodes = []
    for path, lines in files:
        name = episode_names.identity(path)
        episodes.append((path, name.key if name.episode is not None else path, lines))
    return song_lines.left_out(episodes)


def blank_songs(sentences, numbers):
    """A file's sentences with its song lines (`numbers`, sorted: `song_sentences`' answer for it) given no words, in
    their places — each blanked by its number, no set made and no line tested (G9); a number past the file's end (an
    answer kept for a longer reading) is no line. No numbers: the sentences as they are."""
    if not numbers:
        return sentences
    sentences = list(sentences)
    for no in numbers:
        if no < len(sentences):
            sentences[no] = (sentences[no][0], [])
    return sentences


def song_sentences(found_files, data_dir, store, tokenizer, language, stats=None, fingerprint=None):
    """{path: [sentence number, …] (sorted)} of every spoken file's song lines in a run's `found_files` ([(path, label,
    weight, source type)]), each work on its own (§ above) — as kept, so a kept work makes no set a file (G9). With
    the store, a work's answer is kept (`Store.keep_songs`) under a digest of its files' stamps and the rule's version,
    so a Generate after nothing changed in a work reads only its stamps; without the store, each file is read and
    tokenized here. `stats`, a dict, receives "read" (the works whose
    lines were read) and "kept" (the works whose kept answer was used). `fingerprint`, a list, receives one
    fingerprint of the answer when every work's is under its digest (the same fingerprint, the same numbers in the
    same files at the same stamps: what `Store.keep_song_counts` checks before it reads a song file), else None."""
    works = {}
    for file_path, _label, _weight, source_type in found_files:
        if source_type in _SPOKEN:
            works.setdefault(_series_name(file_path, data_dir), []).append(file_path)
    kept, keep, built = {}, {}, None
    if store is not None and works:
        try:
            from app import token_index as _token_index
            kept = store.songs_kept()
            built = store.get_meta("build_sig")   # a new tokenizer re-reads every file, its stamps unchanged
        except Exception:
            kept = {}
    out, read, used = {}, 0, 0
    for work, paths in works.items():
        digest = None
        if store is not None:
            try:
                stamps = store.file_stamps(paths)
                # what the answer depends on — the rule, the stored lines' form and tokenizer, each file's stamp —
                # never ENGINE_REVISION: a bump for another rule finds no work's songs again (RARITY-SONGS 2)
                digest = hashlib.sha1(json.dumps([song_lines.RULE, _token_index.SCHEMA_VERSION, built,
                                                  sorted((p, stamps.get(p)) for p in paths)],
                                                 ensure_ascii=False).encode("utf-8")).hexdigest()
            except Exception:
                digest = None
            held = kept.get(work)
            if digest is not None and held and held[0] == digest:
                keep[work] = held
                out.update(held[1])           # (each file's numbers as kept, sorted: no set made a file, G9)
                used += 1
                continue
        read += 1
        held = {}                                 # one work's lines held at a time (a 20k library's would be ~1 GB)
        if store is not None:
            try:
                held = store.file_lines(paths)
            except Exception as e:
                print(f"Warning: the token store's lines couldn't be read ({e}); reading the subtitles here.")
                store, digest = None, None
        files = []
        for path in paths:
            lines = held.get(path)
            if lines is None and store is None and os.path.exists(path):
                facts = {}
                lines = song_lines.file_lines(list(tokenizer.tokenize_sentences(extract_text(path, language, facts))),
                                              facts.get("song_marks") or ())
            files.append((path, lines))
        found = {path: sorted(numbers) for path, numbers in songs_left_out(files).items() if numbers}
        out.update(found)
        if digest is not None and all(path in held for path in paths):   # never kept from a file without lines
            keep[work] = [digest, found]
    if stats is not None:
        stats.update(read=read, kept=used)
    if fingerprint is not None:
        fingerprint.append(hashlib.sha1(json.dumps(sorted((work, held[0]) for work, held in keep.items()),
                                                   ensure_ascii=False).encode("utf-8")).hexdigest()
                           if works and len(keep) == len(works) else None)
    if store is not None and keep != kept:
        try:
            store.keep_songs(keep)
        except Exception as e:                    # computed again next time
            print(f"Warning: the songs found couldn't be kept in the token store ({e}).")
    return out


def discover_yomitan_frequency_lists(user_files_dir, language='ja'):
    """
    Scan User Files directory for frequency_list_{lang}_*.csv files.
    Returns a dictionary mapping frequency list name -> filepath.
    """
    freq_lists = {}
    if not os.path.exists(user_files_dir):
        return freq_lists
    
    prefix = f"frequency_list_{language}_"
    
    try:
        for filename in os.listdir(user_files_dir):
            if filename.startswith(prefix) and filename.endswith(".csv"):
                # Extract name: frequency_list_ja_Novel.csv -> Novel
                list_name = filename.replace(prefix, "").replace(".csv", "")
                filepath = os.path.join(user_files_dir, filename)
                freq_lists[list_name] = filepath
    except Exception as e:
        print(f"Warning: Error scanning frequency lists: {e}")
    
    return freq_lists

def load_yomitan_frequency_list(csv_path, script="asis", language=None):
    """
    Load a frequency list from a CSV file.
    Returns a dictionary mapping word -> rank (int).

    CSV format: Two columns: Word, Rank
    Example:
    Word,Rank
    の,1
    は,2
    ...

    Note: Multiple words can have the same rank value.
    Uses csv module for fast loading of large files.

    `script` ("s"/"t", Chinese only) reads the words in the library's script. Two spellings can then
    become one word (乾 and 幹 are both 干 in Simplified). A word met again keeps the commoner rank, in
    every list: a Japanese list names a word once per reading (方 is かた and ほう), and the sanitizer's
    cut makes repeats too (S4.0; before, a Japanese repeat kept its last row's rank).

    Read in the file's own encoding (path_utils.read_text): Excel's "CSV UTF-8" starts with a BOM,
    which glued to the "Word" header skipped every row, and its plain CSV is CP932 / GBK.
    """
    word_to_rank = {}
    
    if not os.path.exists(csv_path):
        print(f"Warning: Frequency list not found: {csv_path}")
        return word_to_rank
    
    try:
        text = read_text(csv_path, language)
        columns = _two_columns(text) if script == "asis" else None
        lines = text.splitlines() if columns is None else ()
        word_to_rank = _plain_frequency_list(lines, script, columns)
        if word_to_rank is not None:
            print(f"Loaded {len(word_to_rank)} words from {os.path.basename(csv_path)}")
            return word_to_rank
        word_to_rank = {}
        reader = list_reader(lines)
        for row in reader:
            try:
                # Sanitize to match analysis lemmas ONLY when JA term sanitization is active.
                # _sanitize_term strips from the first hyphen/space (a Japanese-only cleanup);
                # Chinese (and JA with the toggle off) must keep the raw word.
                word = _sanitize_term(row['Word']) if SANITIZE_JA else (row['Word'] or '').strip()
                rank = int(row['Rank'])
                if script != "asis":
                    word = zh_script.convert(word, script)
                if word_to_rank.get(word, rank) < rank:
                    continue  # a word met again keeps its commoner rank (S4.0)
                word_to_rank[word] = rank
            except (ValueError, KeyError):
                continue  # Skip malformed rows
    except Exception as e:
        print(f"Warning: Error loading frequency list {csv_path}: {e}")
    
    print(f"Loaded {len(word_to_rank)} words from {os.path.basename(csv_path)}")
    return word_to_rank

_CUT_IN_LINES_RE = re.compile(r'-|[^\S\n]')     # where `_sanitize_term` would cut or strip, in words joined by "\n"


def _two_columns(text):
    """(words, ranks), the two columns as lists of strings, of a list with no quote and as many fields in every row as
    in its header — split at once — or None: read by the csv reader."""
    if '"' in text:
        return None
    text = text.replace("\r\n", "\n")
    head, _, rows = text.partition("\n")
    names = head.split(",")
    if (names.count("Word") != 1 or names.count("Rank") != 1
            or len(text.splitlines()) != text.count("\n") + (not text.endswith("\n"))):
        return None                                 # (a line end only splitlines knows: \r, U+2028 …)
    fields = rows.rstrip("\n").replace("\n", ",\n,").split(",")
    wide = len(names)
    ends = fields[wide::wide + 1]
    if len(fields) % (wide + 1) != wide or ends.count("\n") != len(ends):
        return None                                 # a row of more or fewer fields, or an empty line
    return fields[names.index("Word")::wide + 1], fields[names.index("Rank")::wide + 1]


def _plain_frequency_list(lines, script="asis", columns=None):
    """`load_yomitan_frequency_list`'s answer for a list whose every row is whole and ranked, a column at a time: a
    250,000-word list is a second of a Generate read row by row, and only the listed words are looked up in it. None
    for any other list: read row by row. `columns`: its two columns when they are known (`_two_columns`)."""
    if script != "asis":
        return None
    try:
        if columns is not None:
            words, ranks = columns
        else:
            reader = list_reader(lines, header=False)
            head = next(reader, None)
            if not head or head.count("Word") != 1 or head.count("Rank") != 1:
                return None
            rows = [row for row in reader if row]   # (an empty line is no row, as csv.DictReader reads one)
            words, ranks = map(list, zip(*map(itemgetter(head.index("Word"), head.index("Rank")), rows)))
        ranks = list(map(int, ranks))
    except (IndexError, ValueError):
        return None                                 # a short row, no row at all, a rank that is no number
    joined = "\n".join(words)
    if joined.count("\n") != len(words) - 1:
        return None
    if SANITIZE_JA:
        if _CUT_IN_LINES_RE.search(joined):
            words = [_sanitize_term(w) if _CUT_IN_LINES_RE.search(w) else w for w in words]
    else:
        words = [w.strip() for w in words]
    out = dict(zip(words, ranks))
    if len(out) != len(words):                      # a word met again keeps its commoner rank (S4.0)
        out = {}
        for word, rank in zip(words, ranks):
            if out.get(word, rank) >= rank:
                out[word] = rank
    return out


def get_tier_from_rank(rank):
    """
    Determine tier from frequency rank.
    Tier ranges:
    - Tier 1: 1-2500 (most common)
    - Tier 2: 2501-5000
    - Tier 3: 5001-7500
    - Tier 4: 7501-10000
    - Tier 5: 10001+ (least common)
    """
    thresholds = LOGIC.get("tiers", {}).get("thresholds", [2500, 5000, 7500, 10000])
    
    if not isinstance(rank, int) or rank <= 0:
        return "Outside"
    
    for i, threshold in enumerate(thresholds):
        if rank <= threshold:
            return str(i + 1)
            
    return str(len(thresholds) + 1)

def load_known_words(json_path, tokenizer, terms=None, figure=None):
    """(known (lemma, reading)s, known lemmas) of KnownWord.json's known and carded entries, each term read by
    `tokenizer` (G8: what one term gives depends on the term alone — and on what `Store.known_terms` keys it on — so a
    term met before isn't tokenized again). `terms`, a dict: {term: (its (lemma, reading)s, its lemmas)} read from,
    then left holding this file's terms alone (the store keeps it); a term repeated in the file is read once.
    `figure`, a dict: given "signature" (the file's `known_signature`, taken before this read) and "record", the
    known-words figure's sentence words worked out from the lemmas read here (`anki_sync.figure_record`, KNOWN-COUNT:
    no term read twice)."""
    try:
        print(f"Loading known words from {json_path}...")
    except UnicodeEncodeError:
        print("Loading known words (path contains non-ASCII characters)...")
    if not os.path.exists(json_path):
        print("Warning: Known words file not found.")
        return set(), set()
    
    # In the file's own encoding (path_utils.read_text): saved with a BOM (Notepad's "UTF-8 with
    # BOM") or as UTF-16, json.load refused it and Generate stopped. The tokenizer says the language.
    from app import anki_match, anki_sync, token_index
    language = "ja" if isinstance(tokenizer, JapaneseTokenizer) else "zh"
    signature = token_index.known_signature(json_path)
    data = json.loads(read_text(json_path, language))
    try:                        # the ignore set's IGNORED entries from this one parse (ONE-READ 3: it parsed it again)
        token_index.keep_ignored_entries(json_path, language, signature, data)
    except Exception:
        pass
        
    all_tuples, all_lemmas = set(), set()
    met, before = {}, terms or {}
    rows = [] if figure is not None else None
    # A Chinese tokenizer reading in one script (`zh_script`) converts every term it tokenizes; the
    # raw term trusted below must be read in that same script or it can never match. Converted
    # separately from the ORIGINAL term, exactly as the tokenizer converts it, so the two can't drift.
    script = getattr(tokenizer, "script", "asis")
    # Idioms and set phrases on the list (logic.phrase_rows, Japanese): a phrase row is its words' lemmas joined
    # (気が付く), so a known phrase is known however its sentences spell it — a 気がつく card synced from Anki makes
    # the row 気が付く known. Only a set phrase's run: 努力する's words joined name nothing. A known sentence (a sentence
    # field synced from Anki: もう遅い気がする) marks the set phrases in it known too, as it marks its words — found
    # by Generate's own finder (`PhraseSet.find`, its rules), never a second one. Off, nothing is added (the
    # known-words cache is keyed on the switch, the phrases and the finder: token_index).
    # A studied card written in kana alone counts for the word its own sentence shows it to be (KANA-KNOWN, decision
    # KANA-CARD-KNOWN): the one rule Junban's known test and the ✓ chip read (`anki_match.card_word_in_sentence`), over
    # the sentences the known-words sync keeps beside this file (`token_index.kana_sentences`). Each sentence that
    # places the term counts that word (its lemma and reading) and the term itself — never what its letters read
    # alone (かなう alone is 適う; in 兄にかないません 敵う): homophones stay apart. A sentence that places none, or
    # none at all, reads the term as itself, as before. Japanese only.
    said_by = token_index.kana_sentences(json_path) if language == "ja" else {}
    phrase_set = None
    if isinstance(tokenizer, JapaneseTokenizer) and LOGIC.get("phrase_rows", True):
        try:
            from app import phrases as _phrases
            phrase_set = _phrases.load()
        except Exception:
            phrase_set = None
    # Handle both Dict (list in 'words') and List formats
    if isinstance(data, dict):
         word_list = data.get("words", [])
    elif isinstance(data, list):
         word_list = data
    else:
         word_list = []

    for entry in word_list:
        status = entry.get("knownStatus", "")
        has_card = entry.get("hasCard", 0)
        
        is_known = (status == "KNOWN") or (has_card == 1)
        
        if is_known:
            # `asked`: the term as the file gives it, the key, whatever it is read as
            term, asked, said_as, said = known_term(entry.get("dictForm", ""), said_by, SANITIZE_JA)
            held = (met.get(asked) or before.get(asked)) if asked else None
            if term and held is None:
                # Normalize using the same tokenizer: what this term gives, apart (the cache's)
                known_tuples, known_lemmas = held = set(), set()
                placed = []
                for sentence in said or ():
                    try:                    # the card as the side file spells it (NFKC: as the sync read it)
                        placed.append(anki_match.card_word_in_sentence(said_as, sentence, tokenizer.tokenize))
                    except Exception:       # a sentence the tagger can't read places nothing; the others still do
                        placed.append(None)
                for token in placed:
                    if token is not None:
                        known_tuples.add((token[0], token[1]))
                        known_lemmas.update((token[0], term))
                if not placed or None in placed:   # a sentence that places none reads the term as itself
                    try:
                        # A known joined word marks its pieces known too, as it did before words kept their
                        # affixes: 時間 is known only through the user's 時間帯 (Patterns_Quality_Spec §6.2a).
                        pieces = [] if isinstance(tokenizer, JapaneseTokenizer) else None
                        sentences = ()
                        read = _unlabelled(term)    # (a speaker's label is no word of the sentence)
                        if pieces is None:
                            tokens = tokenizer.tokenize(read)
                        else:
                            sentences = list(tokenizer.tokenize_sentences(read, pieces))
                            tokens = [token for _, s_tokens in sentences for token in s_tokens]
                        term = zh_script.convert(term, script)

                        # 0. Trust the explicit dictForm as a lemma (catches cases where tokenizer normalizes "その" -> "其の")
                        known_lemmas.add(term)

                        # 1. Add individual tokens
                        for lemma, reading, _, _ in tokens:
                            known_tuples.add((lemma, reading))
                            known_lemmas.add(lemma)
                        # (only the pieces its reading says: a known 毒棘 どくきょく makes 毒 known, never 棘 とげ; a
                        # piece another of its compounds, or the same one elsewhere, says is known all the same)
                        unsaid = set()
                        if pieces:
                            said, table = set(), compound_parts()
                            for token in tokens:
                                for lemma, reading, free in table.get(token[:2], ()):
                                    (unsaid if free is None else said).add((lemma, reading))
                            unsaid -= said
                        for lemma, reading in pieces or ():
                            if (lemma, reading) in unsaid:
                                continue
                            known_tuples.add((lemma, reading))
                            known_lemmas.add(lemma)

                        # 2. Heuristic: If multiple tokens, add the combined form too.
                        # This fixes issues like "まで" (which tokenizer might split as "Ma"+"De" in isolation, 
                        # but find as "Made" particle in context).
                        if len(tokens) > 1:
                            full_reading = "".join([t[1] for t in tokens if t[1]]) # Concat readings
                            known_tuples.add((term, full_reading))
                            known_lemmas.add(term)
                            if phrase_set is not None and phrase_set.of_word("".join(t[0] for t in tokens)) is not None:
                                known_lemmas.add("".join(t[0] for t in tokens))
                        # 3. The set phrases in each of its sentences, as Generate finds them there (above).
                        if phrase_set is not None:
                            for s_text, s_tokens in sentences:
                                for _, _, index in phrase_set.find(s_tokens, s_text):
                                    known_lemmas.add(phrase_set.entry(index).word)

                    except Exception:
                        # Fallback if tokenization fails
                        pass
                
            if held is not None:
                met[asked] = held
                all_tuples.update(held[0])
                all_lemmas.update(held[1])
                if rows is not None:        # (the figure's: the row as the count keys it, and what it made known)
                    rows.append((anki_sync._norm(entry.get("dictForm")), held[1], entry.get("created"),
                                 bool(entry.get(anki_sync.SENTENCE)), held[0]))
    if rows is not None:
        figure.update(signature=signature, record=anki_sync.figure_record(rows, language))
    known_tuples, known_lemmas = all_tuples, all_lemmas
    if terms is not None:
        terms.clear()
        terms.update(met)
    print(f"Loaded {len(known_tuples)} known word variations and {len(known_lemmas)} unique lemmas.")
    return known_tuples, known_lemmas

# Precompiled once at import \u2014 has_target_language runs per-token (millions of calls on a large
# library), so compiling these inline made re.compile the single biggest hot spot in a full run.
# The ranges are Unicode's own blocks (app/unicode_ranges.py), shared by every script test: the kanji
# range used to stop at U+9FAF, so a word or card in CJK Extension A / B, the compatibility
# ideographs or 〇 held no Japanese or Chinese at all.
_JA_TARGET_RE = re.compile(f'[{KANA}{HAN}]')    # Hiragana + Katakana + Kanji
_ZH_TARGET_RE = re.compile(f'[{HAN}]')          # any CJK ideograph
# A kana LETTER: a Chinese token holding one is Japanese. Never the kana block's ・ — Chinese writes a
# foreign name with it (约翰・列侬) — or ー.
_KANA_LETTER_RE = re.compile(f'[{KANA_LETTERS}]')


def has_target_language(text, language='ja'):
    if language == 'ja':
        pattern = _JA_TARGET_RE
    elif language == 'zh':
        # Japanese also uses Hanzi but usually mixed with Kana; pure Chinese is Hanzi + punctuation.
        # This check basically asks: "Is there any CJK character?"
        pattern = _ZH_TARGET_RE
    else:
        return False
    if pattern.search(text):
        return True
    # The language in another form is still the language: a line in half-width katakana (ｷﾐ｡), a Kangxi
    # radical (⽅) — so ask again of the text as every tagger reads it (§ What the tagger reads). The ranges
    # stay the blocks' own; only a text with no match at all pays for the second look.
    read, at = tagger_text(text)
    return at is not None and bool(pattern.search(read))

# --- Chinese lines in a Japanese file ------------------------------------------------------------------------------ #
# A fansub often shows its Chinese half beside the Japanese one, and its lines were counted as Japanese (自己, 广告, 观众).
# Such a line is skipped, its words and its example sentences with it: no kana, and a character only Chinese uses — one of
# GB 2312's that no Japanese character set holds (说, 这, 们; the sets are Python's own codecs). One such character is no
# proof by itself: Japanese typed with a Chinese font or keyboard holds it too (緊急調查 for 緊急調査), so only a file that
# clearly holds Chinese has lines skipped: _CHINESE_ROWS different kana-less lines with _CHINESE_CHARS different ones each.
# A kanji-only Japanese line (東京都知事, 緊急事態発生) holds none and always stays. Never in a Chinese library.
_CHINESE_ROWS, _CHINESE_CHARS = 3, 3
_CHINESE_ONLY = []          # the pattern of the characters, made on the first Japanese file read


def _chinese_only():
    if not _CHINESE_ONLY:
        def held(codec, lead=b""):
            table = b"".join(lead + bytes((row, cell)) + b"\n" for row in range(0xA1, 0xFF) for cell in range(0xA1, 0xFF))
            return set(table.decode(codec, "ignore"))
        japanese = held("euc_jis_2004") | held("euc_jis_2004", b"\x8f") | held("euc_jp") | held("euc_jp", b"\x8f")
        _CHINESE_ONLY.append(re.compile("[" + "".join(sorted(ch for ch in held("gb2312") - japanese
                                                             if _ZH_TARGET_RE.match(ch))) + "]"))
    return _CHINESE_ONLY[0]


def _chinese_row(row):
    """The characters only Chinese uses in `row`, a line without kana (its tags aside) — else none."""
    row = _ASS_BLOCK_RE.sub("", _SUBRIP_TAG_RE.sub("", row))     # (a tag may name a Chinese font)
    return set(_chinese_only().findall(row)) if not _KANA_LETTER_RE.search(row) else ()


def counted_rows(content, language='ja'):
    """The test of a file's lines, given its whole `content`: does a line hold the language's script — and, in a Japanese
    file that clearly holds Chinese lines, isn't one of them (§ above)? For every reader of a file's lines."""
    if language == 'ja' and _chinese_only().search(content):
        rows = set()
        for line in content.splitlines():
            for row in _ASS_BREAK_RE.split(line.split(",", 9)[-1] if line.startswith("Dialogue:") else line):
                if len(_chinese_row(row)) >= _CHINESE_CHARS:
                    rows.add(row.strip())
        if len(rows) >= _CHINESE_ROWS:
            return lambda line: has_target_language(line, language) and not _chinese_row(line)
    return lambda line: has_target_language(line, language)


# Terminators a subtitle line may already end with. Includes the HALFWIDTH ｡ / ！ / ？, which anime
# subs use throughout — treating those as "unterminated" appended a second, redundant '。' and left
# the ugly '｡。' pairs that showed up in example sentences.
_CUE_TERMINATORS = '。｡．！？!?！？'

# Continuation markers. A cue ending in one of these is explicitly saying "this sentence runs into
# the next cue", so the right move is to drop the arrow and let the two cues JOIN — rather than
# terminating there (which strands a fragment like 'our final objective is…').
#
# ― (U+2015 HORIZONTAL BAR) and — (U+2014 EM DASH) are Netflix's continuation markers, where the
# fansub convention is an arrow. Measured on 4,200 real Netflix cues: 3.4% end in a dash, and every
# one of them was being terminated mid-clause into a fragment. They are only ever consulted at the
# END of a cue, so a leading speech dash (—そうだね) is untouched. ➨ is the broadcast captions' arrow
# (a broadcast .ja.ass: 35 sentences of one episode were closed mid-clause as …のは➨。).
_CUE_CONTINUATIONS = '➡➨→⇒➔►―—'

# A comma is a pause INSIDE a sentence (UAX #29 SContinue; 逗号 / 読点): a cue ending in one runs on into
# the next, the comma kept as text — 我觉得， + 他不会来 read 我觉得，。 before. A semicolon too: it joins the clauses
# of one sentence (UAX #29 SContinue; 分号, GB/T 15834-2011) — 我买了书； + 他买了笔。 read 我买了书；。 before.
_CUE_COMMAS = '、，,､；;'

# A cue that ends in an ellipsis has ended — the subtitle's own mark of speech trailing off — but … is
# no sentence end inside running text (it is as often a pause), so the cue gains no 。: its end is marked with a
# line break, which every reader takes as the end of a sentence, and the sentence stays a verbatim piece
# of its file (12,530 .srt cues of the library read …。 before).
_CUE_ELLIPSES = '…‥'


def close_cue(block_text):
    """Finish one subtitle cue's text for concatenation with the next.

    Returns the text terminated with '。' when the cue really ends, with a line break when it ends in
    an ellipsis, or left open when it continues into the following cue (arrow removed, comma kept).
    A terminator is looked for past closing brackets and quotes: 「行くぞ。」 has ended (UAX #29 SB9)."""
    block_text = (block_text or '').strip()
    if not block_text:
        return ''
    if block_text[-1] in _CUE_CONTINUATIONS:
        return block_text.rstrip(_CUE_CONTINUATIONS).rstrip()
    if block_text[-1] in _CUE_COMMAS:
        return block_text
    last = len(block_text) - 1
    while last > 0 and unicodedata.category(block_text[last]) in ('Pe', 'Pf'):
        last -= 1
    if block_text[last] in _CUE_ELLIPSES:
        return block_text + '\n'
    if block_text[last] not in _CUE_TERMINATORS:
        return block_text + '。'
    return block_text


# Two speakers in one cue (SENTENCES-1, ENGINE 59; Sonic 2026-12-04): a streaming subtitle writes two people's lines
# in one cue, each line opening with a dialogue dash (-, ‐, －; never ― or —, the marks a line runs on with) — 2.1 % of
# one show's cues, none in the library's others. Read as one cue, the two lines were one sentence. When EVERY line of a
# cue (an .srt cue, an .ass event's \N lines) opens with a dash, each line is closed as a cue of its own: a new speaker
# starts a new sentence (one opening with a dash alone, or after a line without one, is read as before). The cue
# reader (app/cues.py) keeps the cue whole — Anki Miner's line — and closes its text the same way.
_SPEAKER_DASHES = '-‐－'


def speaker_lines(lines):
    """Whether a cue's raw `lines` (its markup still on) are two speakers' or more: two or more lines, each opening
    with a dialogue dash (§ above)."""
    if len(lines) < 2 or not any(dash in line for line in lines for dash in _SPEAKER_DASHES):
        return False                                # most cues: no dash anywhere, no markup to take off
    opened = [_SUBRIP_TAG_RE.sub('', _ASS_BLOCK_RE.sub('', line)).lstrip() for line in lines]
    opened = [line for line in opened if line]
    return len(opened) >= 2 and all(line[0] in _SPEAKER_DASHES for line in opened)


def close_caption(members, language='ja'):
    """One caption's text, closed for concatenation with the next: `members`, its cues in order — (text, lines) each:
    the cue's text as speech, and its speakers' lines (cleaned) when they are two speakers' (speaker_lines), else
    None. Without speakers: the texts joined as one cue's lines (_join_lines), then close_cue. With: each speaker's
    line closed as a cue of its own (close_cue), one that runs on (a comma, an arrow) ended by a line break — the
    caption's last line runs on into the next caption as a cue does."""
    if not any(lines for _text, lines in members):
        return close_cue(_join_lines([text for text, _lines in members], language))
    said = [line for text, lines in members for line in (lines or (text,))]
    out = []
    for line in said[:-1]:
        closed = close_cue(line)
        if closed and line.rstrip()[-1:] in _CUE_COMMAS + _CUE_CONTINUATIONS:
            closed += '\n'
        out.append(closed)
    out.append(close_cue(said[-1]))
    return ''.join(out)


# A caption's lines are read as CSS Text 3 reads a line break in running text (its segment break rules): nothing
# between two East Asian wide characters (width F, W or H, and not Hangul) — 我觉得 / 他不会来 is 我觉得他不会来, not
# 我觉得 他不会来 — and a space elsewhere (我买了 / T恤). Japanese keeps the space: the tagger reads it as the word
# boundary the subtitler broke the line at, and the sentence it shows drops it — the same text. But not between two
# lines of one character each (ENGINE_REVISION 51): no subtitler breaks a line after one character — such lines are a
# line typeset one character an event (an effect's お / 願 / い …, one timing), and a space after each made the tagger
# read every character as a word (御 + 願 for お願い).
_HANGUL_RE = re.compile('[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7ff\uffa0-\uffdc]')


def _wide(ch):
    return unicodedata.east_asian_width(ch) in ("F", "W", "H") and not _HANGUL_RE.match(ch)


def _join_lines(lines, language='ja'):
    """A caption's `lines` — cleaned, none empty — as one text (§ above)."""
    if language == 'ja' or not lines:
        if len(lines) < 2:
            return " ".join(lines)
        text = lines[0]
        for before, line in zip(lines, lines[1:]):
            text += line if len(before) == 1 == len(line) else " " + line
        return text
    text = lines[0]
    for line in lines[1:]:
        text += line if _wide(text[-1]) and _wide(line[0]) else " " + line
    return text


def _captions(events, language='ja', marks=None):
    """Each caption's text, closed (close_cue), from an .ass file's `events` — (timing, colour, text) in the
    file's order. Consecutive events with one timing — one start, one end — are on screen together: the
    lines of one caption, read as one cue like an .srt cue's two lines (a broadcast .ja.ass writes
    《門番は城への侵入者を / 厳しく取り調べた》 as two events; each was closed with 。 mid-clause) — one caption
    per colour: Japanese TV captions (字幕放送) tell speakers apart by colour, so two colours on screen at once
    are two people speaking (え…お父様を？ in yellow, うむ。 in white; in the library every pair of events with
    one timing and two colours is two speakers), each speaker's lines in the file's order. An .srt
    is not read this way: its cue IS the caption, and two cues with one timing are two captions shown
    at once — Netflix writes two speakers talking together so (two cues with one timing, each with its own
    speaker label).

    An event may carry a fourth field, whether its style is a song style (parse_ass): `marks`, a list, then receives
    one per caption yielded — True when every event of that caption is in a song style. And a fifth, its speakers'
    lines when they are two speakers' (speaker_lines), else None: the caption is closed by close_caption."""
    screen, shown = {}, None                        # colour -> (text, speakers' lines) of the events on screen together
    sung = {}                                       # colour -> whether every event in it is in a song style
    for timing, colour, text, *more in events:
        if screen and timing != shown:
            for key, members in screen.items():
                if marks is not None:
                    marks.append(sung[key])
                yield close_caption(members, language)
            screen, sung = {}, {}
        screen.setdefault(colour, []).append((text, more[1] if len(more) > 1 else None))
        sung[colour] = sung.get(colour, True) and bool(more and more[0])
        shown = timing
    for key, members in screen.items():
        if marks is not None:
            marks.append(sung[key])
        yield close_caption(members, language)


# A line shown again is one line (ENGINE_REVISION 40, SPEC card-lines rule 5): streaming subtitles show a line through
# another speaker's by writing it again — the same text as two or three cues back to back, each starting as the one
# before ends, the other speaker's line on screen beside them — and an .ass file draws a line twice (a glow layer, a
# song's two layers: one timing, often lines apart in the file). A Generate read its words two or three times. Measured
# on 2,735 subtitle files of a library: 3,283 copies, every one touching or overlapping the one before; the same text
# 11–100 ms apart is a line said twice (83 ms is a streaming subtitle's gap between two lines), so copies touch within
# _REPEAT_TOUCH_MS — one centisecond, an .ass file's step.
_REPEAT_TOUCH_MS = 10

_ASS_TIME_RE = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?$")


def ass_ms(value):
    """An ASS / SSA time ("0:00:02.42": hundredths) in milliseconds, or None."""
    match = _ASS_TIME_RE.match((value or "").strip())
    if not match:
        return None
    hours, minutes, seconds, fraction = match.groups()
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int((fraction or "0").ljust(3, "0")[:3])


def shown_again(lines):
    """For each of `lines` — (start ms, end ms, text) in the file's order, or None for a line a Generate never reads
    or whose times can't be read — the index of the line it shows again, or None (§ above): the same text, spaces
    aside, as an earlier copy, its times touching or overlapping that copy's within _REPEAT_TOUCH_MS. A third copy
    shows the first again (the copies' times taken together). The one rule for a Generate (extract_text, parse_ass)
    and the cue reader (cues.read: the copy kept, not counted). Every earlier time of a text is looked at, not only
    its last: an .ass file may list a layer's lines first (うん at 0:10 and 5:00), then the line itself (the same)."""
    out, said = [], {}                  # text, spaces out -> [[start, end, the first's index]] of each line of it
    for n, line in enumerate(lines):
        if line is None:
            out.append(None)
            continue
        start, end, text = line
        spans = said.setdefault("".join(text.split()), [])
        for span in spans:
            if start <= span[1] + _REPEAT_TOUCH_MS and end >= span[0] - _REPEAT_TOUCH_MS:
                out.append(span[2])
                span[0], span[1] = min(span[0], start), max(span[1], end)
                break
        else:
            out.append(None)
            spans.append([start, end, n])
    return out


_OPEN_BRACKETS = '(（'
_CLOSE_BRACKETS = ')）'


def _strip_bracketed(text):
    """Remove balanced parenthesised groups — ASCII or fullwidth, however deeply nested.

    Replaces a non-greedy `[\\(（].*?[\\)）]`, which cannot count and so mis-handles the single most
    common shape in Netflix subtitles: a speaker label whose name carries furigana,
    `（石崎(いしざき)）`. The lazy match stops at the INNER `)`, removes `（石崎(いしざき)` and leaves
    an orphan `）` at the head of the line — which then reached the learner in example sentences and
    in every export.

    Two deliberate asymmetries:

    * An unmatched CLOSER is dropped. It is precisely the residue this function exists to prevent,
      and a lone `）` is never content.
    * An unmatched OPENER keeps the text after it. Deleting to end-of-line would silently swallow
      real dialogue whenever a cue contains a stray `（`; the old regex left such text alone, and
      losing subtitle text is a far worse failure than keeping one stray bracket.
    """
    out = []
    starts = []                       # output offsets where each still-open group began
    for ch in text:
        if ch in _OPEN_BRACKETS:
            starts.append(len(out))
            out.append(ch)            # provisional — removed if this group turns out to close
        elif ch in _CLOSE_BRACKETS:
            if starts:
                del out[starts.pop():]    # drop the whole balanced group, innermost first
            # else: orphan closer, drop it
        else:
            out.append(ch)
    return ''.join(out)


# SubRip's markup is HTML-style tags — <b> <i> <u> <s> and <font color="#ffff00" face=… size=…>, each closed by
# its </…> — and a tag's name starts with a Latin letter, which is no Japanese or Chinese text. (The Amazon
# subtitles in the library wrap every line in <b>: 4,638 pairs, 3,050 sentences.)
_SUBRIP_TAG_RE = re.compile(r'</?[A-Za-z][^<>]*>')

# ASS's escapes in an event's text: \N a forced line break, \n a soft one, \h a hard space (the ASS / SSA spec).
_ASS_BREAK_RE = re.compile(r'\\[Nn]')
_ASS_ESCAPE_RE = re.compile(r'\\[Nnh]')

# ASS override blocks ({\pos(10,20)}, {\an8}, {\c&H00FFFF00&}) style the text around them. With \p1 — any \p
# scale above 0 — what follows a block is a vector drawing (m 0 0 l 100 0 …) until \p0: the spec's drawing mode.
_ASS_BLOCK_RE = re.compile(r'\{[^}]*\}')
_ASS_DRAWING_RE = re.compile(r'\\p(\d+)')

# Karaoke timing (\k, \K, \kf, \ko: each syllable's duration) marks an event as sung — an OP / ED the file itself
# marks as song, repeated every episode. Decided 2026-09-27: skip only what the file marks as song;
# a ♪ line is dialogue and a sign is content, so both stay. (A style's name is the subtitler's free text, not
# the format's, so an OP whose lines carry no karaoke timing still counts.)
_ASS_KARAOKE_RE = re.compile(r'\{[^}]*\\(?:kf|ko|k|K)\d')

# Captions write what is heard but not said in square brackets — [音楽] [拍手] [笑い] (YouTube's captions), [無線]
# 'over the radio', ［拍手］ — the SDH convention, as a subtitle's parentheses hold its sounds and labels.
_SOUND_CUE_RE = re.compile(r'\[[^\[\]\n]*\]|［[^［］\n]*］')

# A caption names who speaks with Name + a colon at the start of the line (アサ：…, 田中:…), or just inside the
# voice-over bracket that opens it (⸨アサ：…⸩, 《田中:…》 — Unicode's open punctuation; the bracket stays, it is
# the line's). A name holds no hiragana: Japanese grammar — particles, endings — is written in hiragana, so a colon
# after a clause (理由は簡単：…) is speech and stays. Chinese has no such tell (他说：… is speech): Japanese only.
_SPEAKER_LABEL_RE = re.compile(r'(\W?)(?:(?![\u3040-\u309F])[^\W\d_]|[・･])+[:：](?!//)\s*')


def _strip_speaker_label(line):
    label = _SPEAKER_LABEL_RE.match(line)
    if label is None or (label.group(1) and unicodedata.category(label.group(1)) != 'Ps'):
        return line
    return label.group(1) + line[label.end():]


def clean_subtitle_text(text, language='ja'):
    """One subtitle line as speech: the format's markup removed, the words kept whatever their script.

    Latin letters and digits are part of what a line says — 30階, iPhoneを買った, No.６, T恤, 我有2个苹果 —
    so only markup goes: ASS override blocks and escapes, SubRip's tags, the parenthesised groups (labels,
    readings, sounds), sound cues in square brackets, a leading dialogue dash or >, and (Japanese)
    a speaker's Name： label. What is left in Latin script is still never counted — analyzer.main (and the
    Chinese tokenizer) count a token only when it holds the language's own script — and a line with none of it
    (an English translation line) never gets here (the callers test has_target_language first). The cleaner
    used to strip every ASCII letter and digit instead (to 2026-09): 30階の中野さん read 階の中野さん,
    <i>…</i> left <>…</>, T恤 became 恤, and the number guard lost its numbers."""
    # ASS override tags like {\pos(10,20)}, and SubRip's {b} / {\an8} (players read ASS's tags in .srt too)
    text = _ASS_BLOCK_RE.sub('', text)
    text = _SUBRIP_TAG_RE.sub('', text)
    text = _ASS_ESCAPE_RE.sub(' ', text)

    # Remove speaker labels and furigana in parens (nested-aware — see _strip_bracketed)
    # Decided 2026-09-27: every group goes, a thought line with them, until a library shows one.
    text = _strip_bracketed(text)
    text = _SOUND_CUE_RE.sub('', text)

    # Strip common subtitle noise like - or > if they are alone at start
    text = re.sub(r'^[ \->]+', '', text)
    if language == 'ja':
        text = _strip_speaker_label(text)
    return text.strip()


def _ass_event_text(text):
    """An ASS event's Text field without its override blocks — and without the drawing a \\p block starts."""
    out, drawing, pos = [], False, 0
    for block in _ASS_BLOCK_RE.finditer(text):
        if not drawing:
            out.append(text[pos:block.start()])
        scales = _ASS_DRAWING_RE.findall(block.group())
        if scales:
            drawing = int(scales[-1]) > 0
        pos = block.end()
    if not drawing:
        out.append(text[pos:])
    return ''.join(out)


def ass_dialogue_text(text, language='ja'):
    """One ASS / SSA Dialogue event's Text as speech, or '' — read like an .srt cue: its lines (split at the
    \\N / \\n line breaks) each kept only when they hold the language's script and cleaned, then joined
    as extract_text joins a cue's lines (_join_lines). A sung event (karaoke timing) is no speech."""
    return _join_lines(ass_dialogue_lines(text, language)[0], language)


def ass_dialogue_lines(text, language='ja', counted=None):
    """(lines, speakers): one ASS / SSA Dialogue event's lines as speech — ass_dialogue_text's before they are joined
    (none for a sung event) — and those lines again when they are two speakers' (speaker_lines), else None. `counted`:
    the file's own test of a line (`counted_rows`)."""
    counted = counted or (lambda line: has_target_language(line, language))
    if _ASS_KARAOKE_RE.search(text):
        return [], None
    lines = _ASS_BREAK_RE.split(_ass_event_text(text))
    kept = [clean_subtitle_text(line, language) for line in lines if counted(line)]
    kept = [line for line in kept if line]
    return kept, (kept if len(kept) >= 2 and speaker_lines(lines) else None)


# The colour a Japanese TV caption tells its speaker by (_captions): an ASS event's text is drawn in its style's
# PrimaryColour — &H00BBGGRR (ASS), a decimal number (SSA) — until an override block's \c / \1c sets another or \r
# resets it to a style's.
_ASS_COLOUR_RE = re.compile(r'\\(?:1?c(&H[0-9A-Fa-f]+)|r([^\\}]*))')


def _ass_colour_value(value):
    """A colour as ASS or SSA writes it, as BBGGRR."""
    value = value.strip().rstrip('&')
    try:
        number = int(value[2:], 16) if value[:2].upper() == '&H' else int(value)
    except ValueError:
        return value
    return format(number & 0xFFFFFF, '06X')


def _ass_colour(text, colour, colours):
    """The colour an event's first visible character is drawn in: `colour` (its style's) as the override blocks
    before that character change it (§ above; `colours` holds each style's)."""
    style_colour, pos = colour, 0
    for block in _ASS_BLOCK_RE.finditer(text):
        if _ASS_ESCAPE_RE.sub('', text[pos:block.start()]).strip():
            break
        for value, reset in _ASS_COLOUR_RE.findall(block.group()):
            colour = _ass_colour_value(value) if value else colours.get(reset.strip(), style_colour)
        pos = block.end()
    return colour


def parse_ass(file_path, language='ja', facts=None):
    try:
        content = read_text(file_path, language)    # the file's own encoding (path_utils.read_text)
    except Exception as e:
        print(f"Error reading ASS/SSA {file_path}: {e}")
        return ""
    if facts is not None:
        facts["seconds"] = subtitle_seconds(content, ".ass")    # its length (HOURS-REAL): every Dialogue event
    # TV captions read as card-making reads them (ENGINE_REVISION 31): their reading rows dropped, a caption's rows
    # one event — the same lines Connect's pick and Anki Miner read. Arrows stay: close_cue reads them as "runs on"
    from app import caption_clean
    content = caption_clean.clean(content, arrows=False)
    counted = counted_rows(content, language)

    lines = content.splitlines()
    events_section = False
    format_line = None
    text_index = 9 # Default for standard ASS
    start_index, end_index, style_index = 1, 2, 3
    colours, colour_index = {}, 3   # each style's PrimaryColour (§ above), and where a Style line holds it
    
    events = []
    sung = False                    # an event in a song style (app/song_lines.py): `facts`' "song_marks"
    
    for line in lines:
        line = line.strip()
        if not line: continue
        
        if line == '[Events]':
            events_section = True
            continue
        
        if events_section:
            if line.startswith('Format:'):
                format_line = line[7:].split(',')
                format_line = [f.strip() for f in format_line]
                try:
                    text_index = format_line.index('Text')
                    start_index, end_index = format_line.index('Start'), format_line.index('End')
                    style_index = format_line.index('Style')
                except ValueError:
                    pass
                continue
            
            if line.startswith('Dialogue:'):
                # Dialogue: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
                # Split by comma but only up to text_index
                comma_parts = line.split(',', text_index)
                if len(comma_parts) > text_index:
                    kept, speakers = ass_dialogue_lines(comma_parts[text_index], language, counted)
                    cleaned = _join_lines(kept, language)
                    if cleaned:
                        colour = _ass_colour(comma_parts[text_index], colours.get(comma_parts[style_index].strip(), ''),
                                             colours)
                        song = song_lines.song_style(comma_parts[style_index].strip())
                        sung = sung or song
                        events.append(((comma_parts[start_index].strip(), comma_parts[end_index].strip()),
                                       colour, cleaned, song, speakers))
        elif line.startswith('Format:'):          # [V4+ Styles] / [V4 Styles]
            fields = [f.strip() for f in line[7:].split(',')]
            if 'PrimaryColour' in fields:
                colour_index = fields.index('PrimaryColour')
        elif line.startswith('Style:'):
            fields = line[6:].split(',')
            if len(fields) > colour_index:
                colours[fields[0].strip()] = _ass_colour_value(fields[colour_index])

    # A line shown again — drawn twice, or written again through another line — is read once (shown_again)
    again = shown_again([(start, end, text) if start is not None and end is not None else None
                         for start, end, text in ((ass_ms(timing[0]), ass_ms(timing[1]), text)
                                                  for timing, _colour, text, *_more in events)])
    events = [event for event, first in zip(events, again) if first is None]
    if not sung or facts is None:
        return " ".join(caption for caption in _captions(events, language) if caption)
    # Where the song-styled captions sit in the text: each caption's Japanese / Chinese characters, and whether it
    # is one — the sentences are matched to them by place (song_lines.file_lines), never by their words.
    marks, kept, songs = [], [], []
    captions = list(_captions(events, language, marks))
    for caption, song in zip(captions, marks):
        if caption:
            kept.append(caption)
            songs.append([song_lines.script_len(caption), 1 if song else 0])
    facts["song_marks"] = songs
    return " ".join(kept)


# --- what a text file's own format writes around its text ------------------------------------------------------ #
# The transcript downloader's output (modules/youtube_downloader/downloader.build_text): six header lines — the
# title, 'channel | date | duration', 'Captions: <language> (<kind>)', the URL, a blank line, a rule of 60 dashes
# — then the cues from the next line on, joined by spaces or, with timestamps kept, one per line as '[00:01:02]
# text' (the time as the cue's timing line wrote it: clean_vtt_cues). 93 of 原作's 160 uses came from headers.
_TRANSCRIPT_RULE = "-" * 60
_TRANSCRIPT_TIME_RE = re.compile(r'^\[(?:\d+:)?\d{2}:\d{2}\] ', re.M)
# A caption's group in parentheses — a speaker label （平野）, a name's reading （風早(かぜはや)）, a sound （足音） — is no
# speech: a transcript drops it as a subtitle's cue does (SUB-PARENS; clean_subtitle_text). A Netflix or Disney+
# episode from the browser extension arrives as a transcript, its labels on about half its lines. The downloader writes
# a YouTube transcript as ONE line (its cues joined with spaces), so a group here is one level deep at most, within one
# line, and short — at most _TRANSCRIPT_GROUP_MAX pieces inside, each a character or a nested reading of at most as many
# (a 25-episode Netflix season's longest group: 15 characters). Past that a bracket is text: a stray （ never drops the
# speech up to a ） far later. A longer group stays as written, and two levels deep leave the outer brackets. The line
# player and the report's source link leave the same groups out of their search (cues._transcript_removed,
# static_html_generator.AnchorFinder._loose).
_TRANSCRIPT_GROUP_MAX = 40
_TRANSCRIPT_GROUP_RE = re.compile(r'[(（](?:[^()（）\n]|[(（][^()（）\n]{0,%d}[)）]){0,%d}[)）]'
                                  % (_TRANSCRIPT_GROUP_MAX, _TRANSCRIPT_GROUP_MAX))
_CAPTION_KIND_RE = re.compile(r'\(([^()]*)\)$')
# The header's caption kinds that no person wrote, as the transcript downloader names them: YouTube's own speech
# recognition, and its machine translation of another language's captions. The recognizer misspells a word the same
# way every time, so its text never tells the library what a story's own words are (names.Record).
# "transcribed" (#457 by mattias, taken in by Michi-YT3): a video's words heard by Anki Miner's speech model at arrival
# — machine-made too; never heard again: mining reuses its text
TRANSCRIBED = "transcribed"
AUTO_CAPTIONS = frozenset(("native auto", "auto-translated", TRANSCRIBED))

# Markdown (CommonMark) marks structure and emphasis with ASCII punctuation — # headings, > quotes, - / 1. list
# items, **strong** / *emphasis* / _emphasis_ (not inside a word), `code`, ~~strike~~, [text](url) links and
# ![alt](src) images — markup, not text.
_MD_BLOCK_RE = re.compile(r'^[ \t]{0,3}(?:#{1,6}(?=[ \t]|$)|(?:>[ \t]?)+|(?:[-*+]|\d{1,9}[.)])(?=[ \t]))[ \t]*',
                          re.M)
_MD_LINK_RE = re.compile(r'!?\[([^\[\]\n]*)\]\([^()\n]*\)')
_MD_INLINE_RE = re.compile(r'\*+|`+|~~|(?<![^\W_])_+|_+(?![^\W_])')

# Aozora Bunko's input notation (青空文庫 注記一覧; the plain-text ruby of 小説家になろう and カクヨム too): 《…》
# right after kanji is its reading (漢字《かんじ》), ｜ marks where the ruby's base starts when it is not a run of
# kanji (｜夏目漱石《なつめそうせき》), ［＃…］ is the transcriber's note (外字, 傍点, the source edition's
# wording). A reading is kana, so 《…》 quoting a message (《直ちに着水せよ》) stays text. The file opens with a
# legend of that notation between two rules of dashes (【テキスト中に現れる記号について】《》：ルビ …) and ends with
# its colophon — 底本：, 初出：, 入力：, 校正：, the 青空文庫 notice — opening with the line 底本：.
_KANJI = '\u3005\u3006\u3007\u30f6\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003134f'
_RUBY_KANA = '\u3041-\u309f\u30a1-\u30ff'
_RUBY_BASE_RE = re.compile(rf'[|｜]([^|｜《》\n]+)《[{_RUBY_KANA}]+》')
_RUBY_RE = re.compile(rf'(?<=[{_KANJI}])《[{_RUBY_KANA}]+》')
_AOZORA_NOTE_RE = re.compile(r'［＃[^］\n]*］')
# Kana alone in parentheses right after kanji — 山田太郎(やまだ・たろう), 窮鼠（きゅうそ） — is by typographic habit that
# kanji's reading: ruby where a plain .txt has none (小説家になろう turns it into ruby in its own files). Read as text
# it is the same word counted again, often in pieces that are no word at all. A kanji's reading is written in
# hiragana; katakana after kanji is as often an aside naming who is meant or a loanword's gloss (彼（ケン）は,
# 複製（コピー）). So it is the learner's choice, settings.json logic.paren_readings: "hiragana" (the default) drops a
# hiragana group (with ・ ー) as a 《ruby》 is dropped, "any" a katakana one too, "off" keeps every group as text.
# Measured 2026-09-27 on 1,620 chapters of novels and non-fiction (.txt): 40 kana-only groups after kanji — 19
# readings, 6 glosses, 15 asides; the 16 in hiragana were 15 readings and one gloss, no aside; 4 of the 24 with
# katakana were readings.
PAREN_READINGS = {"hiragana": '\u3041-\u309f\u30fb\u30fc', "any": _RUBY_KANA, "off": ""}
_PAREN_READING_RES = {option: re.compile(rf'(?<=[{_KANJI}])[(（][{kana}]+[)）]')
                      for option, kana in PAREN_READINGS.items() if kana}
_AOZORA_LEGEND_RE = re.compile(r'^-{10,}\r?\n【テキスト中に現れる記号について】.*?^-{10,}\r?$', re.M | re.S)
_AOZORA_COLOPHON_RE = re.compile(r'^底本[：:]', re.M)

# Scripture apparatus. A cross-reference is a book's abbreviation, then chapter・verse — 1ニフ12・20－23,
# アル45・14: the citation form of Japanese scripture; a line of nothing but references is
# a chapter's footnotes (2,690 abbreviation tokens; ニフ was row #1 of the list). An abbreviation is katakana or
# kanji — a hiragana run is a clause.
_CITATION = r'\d*(?:(?![\u3040-\u309f])[^\W\d_]){1,6}\d+・\d+(?:[－\-–]\d+)?'
_CITATION_LINE_RE = re.compile(
    rf'^[ \t\u3000]*{_CITATION}(?:[ \t\u3000]*[、，,；;][ \t\u3000]*(?:{_CITATION}|\d+(?:[－\-–]\d+)?))*'
    r'[ \t\u3000\r]*$', re.M)
# Footnote marks: circled numbers (①–⑳, ㉑–㉟, ㊱–㊿ — Unicode's CIRCLED NUMBERs) tie a word to its note below the
# text, or number a list; never a word. UniDic reads ① as 一, and the mark changes the parse around it (①罪 → ザイ).
_CIRCLED_NUMBER_RE = re.compile('[①-⑳㉑-㉟㊱-㊿]')
# A verse number opens each verse's line (see _strip_verse_numbers).
_LEADING_NUMBER_RE = re.compile(r'[0-9０-９]+[ \u3000]?')

# What the reader removes from INSIDE a line. The report's source anchor lets these sit between a sentence's
# characters when it looks the sentence up in its file (static_html_generator.AnchorFinder._loose). A reading in
# parentheses is listed as any kana — what every paren_readings option removes, so a sentence is found whichever
# the learner chose (and one that kept its group simply matches it as written). Each piece must fit in one way at
# a place (end at its first closing mark), as each does: the anchor steps over them one piece at a time.
REMOVED_INLINE = '|'.join((rf'《[{_RUBY_KANA}]+》', rf'[(（][{_RUBY_KANA}]+[)）]', r'[|｜]', _AOZORA_NOTE_RE.pattern,
                           _CIRCLED_NUMBER_RE.pattern, _SOUND_CUE_RE.pattern, _SUBRIP_TAG_RE.pattern,
                           _ASS_BLOCK_RE.pattern))


def paren_readings(logic=None):
    """What kana in parentheses right after kanji is in a Japanese book, as `logic` (a settings.json logic block;
    default: this run's, LOGIC) sets it: "hiragana", "any" or "off" (see PAREN_READINGS). A missing or unknown value
    is the default."""
    default = settings_manager.DEFAULT_SETTINGS["logic"]["paren_readings"]
    option = (LOGIC if logic is None else logic).get("paren_readings", default)
    return option if option in PAREN_READINGS else default


def transcript_body(text):
    """The cues of a transcript the downloader wrote (its header gone), or None — any other text has no such
    header."""
    lines = text.split("\n", 6)
    if (len(lines) >= 6 and lines[2].startswith("Captions: ") and not lines[4].strip()
            and lines[5].strip() == _TRANSCRIPT_RULE):
        return lines[6] if len(lines) == 7 else ""
    return None


def caption_kind(text):
    """The kind of captions a transcript the downloader wrote names in its header — "manual", "native auto" or
    "auto-translated" (see AUTO_CAPTIONS) — or None: any other text has no such header."""
    if transcript_body(text) is None:
        return None
    kind = _CAPTION_KIND_RE.search(text.split("\n", 3)[2].strip())
    return kind.group(1) if kind else None


# --- a transcript's sentences where its captions carry no punctuation (SENTENCES-1, ENGINE 59 / SCHEMA 36) --------- #
# The downloader joins a YouTube video's captions with spaces (one line), and a space ends no sentence: a video whose
# captions have no 。！？ — Japanese auto captions uploaded before 2025 (YouTube punctuates the ones since), Chinese
# creators' own captions (YouTube offers no Chinese auto captions) — read as ONE sentence of thousands of words: no
# example sentence (over 150 characters), no i+1. So, in a downloaded transcript (its header names its captions'
# kind), a stretch of a line with no terminator (。｡！？!?) longer than TRANSCRIPT_GATE characters, spaces
# aside, is cut where its sentences end — each end a line break, which every reader takes as one (the sentence stays
# a verbatim piece of the file; a space at the end becomes the break). Measured on public captions cut by hand
# (SENTENCES-YT; Sonic's ruling 2026-12-04):
#   Japanese auto captions ("native auto") — by grammar: after a polite ます / です in either form the tagger gives (it
#     reads ます before a noun as attributive: 思っています｜自然な日本語), a sentence-final particle, or a final form
#     (終止形) of a verb, adjective or auxiliary — when the next word may open a sentence (no particle, auxiliary,
#     suffix or mark; です / だ + から, が, けど … may: ですから opens one); at a caption join (a space) also after an
#     attributive form (連体形), and before an interjection (はい, うん, ええ, あ …). And after the polite volitional
#     ましょう and after ください (下さる's imperative): 座りましょう｜ここから…, 見てください｜それでは… (Sonic, 2026-12-04:
#     measured as a variant first — 3 more right ends, none wrong, on the hand-cut sentences; not every volitional
#     or imperative: 行こう, 来い stay as they were).
#   any other kind (manual, auto-translated) and Chinese — at every caption join, as a subtitle's cue is closed
#     (close_cue): a caption ending in a comma or an arrow runs on.
# Below the gate a stretch is read as before: a punctuated transcript keeps its sentences.
TRANSCRIPT_GATE = 100
_TERMINATOR_RE = re.compile("[%s]" % re.escape("。｡！？!?"))
_NO_OPENER = frozenset(("助詞", "助動詞", "接尾辞", "補助記号"))
_FINAL_POS = frozenset(("助動詞", "動詞", "形容詞"))
_CONJ_OPENERS = frozenset(("から", "が", "けど", "けれど", "けれども", "し", "ので", "のに"))
_INTERJECTIONS = frozenset(("はい", "うん", "ええ", "いや", "あ", "え", "ああ", "おお", "うわ", "わ", "へえ", "あれ", "さあ",
                            "ほら", "まあ", "ま"))
_TRANSCRIPT_TAGGER = []         # the Tagger the grammar ends read with, made at the first auto-captioned stretch


def transcript_sentences(text, kind, language='ja'):
    """`text`, a downloaded transcript's body (its header gone: strip_text_conventions), with a line break where a
    sentence ends inside each stretch the gate opens (§ above). `kind`: the captions' kind its header names
    (caption_kind) — None: not a transcript, the text as given."""
    if not kind or not text:
        return text
    grammar = language == 'ja' and kind == 'native auto'
    out = []
    for line in text.split('\n'):
        if len(line) <= TRANSCRIPT_GATE:            # no stretch of it can pass the gate
            out.append(line)
            continue
        pieces, start = [], 0
        for stretch_end in [m.end() for m in _TERMINATOR_RE.finditer(line)] + [len(line)]:
            stretch = line[start:stretch_end]
            if len(stretch) - stretch.count(' ') > TRANSCRIPT_GATE:
                stretch = _cut_stretch(stretch, _grammar_ends(stretch) if grammar else _caption_ends(stretch))
            pieces.append(stretch)
            start = stretch_end
        out.append(''.join(pieces))
    return '\n'.join(out)


def _cut_stretch(stretch, ends):
    """`stretch` with a line break at each of `ends` (offsets): a space there becomes the break."""
    pieces, last = [], 0
    for end in sorted(ends):
        if end <= last or end >= len(stretch):
            continue
        pieces.append(stretch[last:end].rstrip(' '))
        last = end + 1 if stretch[end] == ' ' else end
    pieces.append(stretch[last:])
    return '\n'.join(pieces)


def _caption_ends(stretch):
    """Where each caption join (a space) closes the sentence: the space's offset, unless what it follows runs on."""
    return [i for i, ch in enumerate(stretch)
            if ch == ' ' and i and stretch[i - 1] not in _CUE_COMMAS and stretch[i - 1] not in _CUE_CONTINUATIONS
            and not stretch[i - 1].isspace()]


def _grammar_ends(stretch):
    """Where a Japanese sentence ends by its grammar (§ above): the offset after each such word."""
    if not _TRANSCRIPT_TAGGER:
        _TRANSCRIPT_TAGGER.append(Tagger(row_breaks=False))     # its cuts read as before (§ A row break)
    nodes, pos = [], 0
    for node in _TRANSCRIPT_TAGGER[0](stretch):
        at = stretch.find(node.surface, pos)
        if at < 0:
            continue
        pos = at + len(node.surface)
        nodes.append((at, pos, node.feature))
    ends = []
    for k in range(len(nodes) - 1):
        _a, b, f = nodes[k]
        f2 = nodes[k + 1][2]
        if f2.pos1 in _NO_OPENER and not (f2.lemma in ("です", "だ") and k + 2 < len(nodes)
                                           and nodes[k + 2][2].lemma in _CONJ_OPENERS):
            continue
        form = f.cForm or ""
        if (f.pos1 == "助動詞" and f.lemma in ("ます", "です") and form.startswith(("終止形", "連体形"))
                or f.pos1 == "助動詞" and f.lemma == "ます" and form.startswith("意志推量形")    # ましょう
                or f.lemma == "下さる" and form.startswith("命令形")                            # ください
                or f.pos1 == "助詞" and f.pos2 == "終助詞"
                or f.pos1 in _FINAL_POS and form.startswith("終止形")
                or nodes[k + 1][0] > b and (f.pos1 in _FINAL_POS and form.startswith("連体形")
                                            or f2.pos1 == "感動詞" or f2.lemma in _INTERJECTIONS)):
            ends.append(b)
    return ends


# --- a file's own length (HOURS-REAL): what the level's "about every N hours" adds up ------------------------------ #
# One rule, read by the reader as it reads a file (`extract_text`'s facts "seconds" / "spoken", for the token store's
# `lengths`) and by the store's one-time back-fill from the raw file (`file_length`), so the two can't drift. A
# subtitle's length is the latest moment any line is on screen, each line held at most LINE_HELD_MS (a sign timed to
# 9:59:59 can't make a 10-hour episode); one past NO_TIMES_MS reads as no times. Every cue counts, sung and English
# lines too: the video plays through them. An .ass / .ssa reads its Dialogue events only, never a Comment. Each number
# is at most 9 digits (a run past int's digit limit would raise in the reader); a fraction's first 3 are its ms.
LINE_HELD_MS = 60_000
NO_TIMES_MS = 5 * 3600 * 1000
_SRT_TIMES_RE = re.compile(r'(\d{1,9}):(\d{1,2}):(\d{1,2})[,.](\d{1,9})[ \t]*-->[ \t]*(\d{1,9}):(\d{1,2}):(\d{1,2})[,.](\d{1,9})')
_ASS_LINE_RE = re.compile(r'^[ \t]*(\[[^\]\r\n]*\]|Format:|Dialogue:)(.*)$', re.M)
_DURATION_RE = re.compile(r'^(\d{1,9})(?::(\d{1,2}))?(?::(\d{1,2}))?$')
_HEAD_CHARS = 4096          # the downloader's six header lines fit in it (a title is one line)


def _ms(hours, minutes, seconds, fraction):
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(fraction.ljust(3, "0")[:3])


def last_moment(times):
    """A timed file's length in seconds from its lines' (start ms, end ms): the latest moment a line is on screen,
    each held at most LINE_HELD_MS — or None (no lines, or past NO_TIMES_MS: read as no times)."""
    last = max((min(end, start + LINE_HELD_MS) for start, end in times), default=None)
    return last / 1000 if last is not None and 0 < last <= NO_TIMES_MS else None


def subtitle_seconds(content, ext):
    """`last_moment` of a subtitle file's text (`ext`: ".srt", ".ass", ".ssa"): an .srt's every cue; an .ass's
    Dialogue events in [Events], their Start and End where its Format line puts them."""
    if ext == ".srt":
        return last_moment((_ms(*m.groups()[:4]), _ms(*m.groups()[4:])) for m in _SRT_TIMES_RE.finditer(content))
    times, events, at = [], False, (1, 2)
    for m in _ASS_LINE_RE.finditer(content):
        kind = m.group(1)
        if kind.startswith("["):
            events = kind.lower() == "[events]"
        elif not events:
            continue
        elif kind == "Format:":
            fields = [f.strip() for f in m.group(2).split(",")]
            if "Start" in fields and "End" in fields:
                at = (fields.index("Start"), fields.index("End"))
        else:
            parts = m.group(2).split(",", max(at) + 1)
            if len(parts) > max(at):
                start, end = ass_ms(parts[at[0]]), ass_ms(parts[at[1]])
                if start is not None and end is not None:
                    times.append((start, end))
    return last_moment(times)


def _transcript_head(text):
    """The six header lines of a transcript the downloader wrote (`transcript_body`'s rule, read from its head only),
    or None."""
    lines = text[:_HEAD_CHARS].split("\n", 6)[:6]
    if (len(lines) == 6 and lines[2].startswith("Captions: ") and not lines[4].strip()
            and lines[5].strip() == _TRANSCRIPT_RULE):
        return lines
    return None


def transcript_seconds(head):
    """The length a transcript's header names ('channel | date | duration': h:mm:ss, m:ss or s), in seconds, or None —
    none named. `head`: `_transcript_head`'s lines."""
    found = _DURATION_RE.match(head[1].rsplit("|", 1)[-1].strip())
    if not found:
        return None
    seconds = 0
    for n in found.groups():
        if n is not None:
            seconds = seconds * 60 + int(n)
    return float(seconds) if 0 < seconds * 1000 <= NO_TIMES_MS else None


def _sidecar_seconds(file_path):
    """A transcript's length from its sidecar (<stem>.surasura.json's cues, [[text, whole seconds]]: the downloader's):
    its last cue's second + 5, or None — no sidecar, no cue, or one that won't read."""
    from app.path_utils import SIDECAR_SUFFIX
    try:
        with open(os.path.splitext(file_path)[0] + SIDECAR_SUFFIX, encoding="utf-8") as f:
            cues = json.load(f).get("cues") or []
        last = max((int(cue[1]) for cue in cues if isinstance(cue, (list, tuple)) and len(cue) > 1), default=None)
    except Exception:
        return None
    return float(last + 5) if last is not None and 0 <= last and (last + 5) * 1000 <= NO_TIMES_MS else None


def _transcript_length(file_path, text):
    """(spoken, seconds) of a text file: a transcript the downloader wrote is spoken, its length its header's, else
    its sidecar's; any other text is read (None: no times)."""
    head = _transcript_head(text)
    if head is None:
        return False, None
    seconds = transcript_seconds(head)
    return True, seconds if seconds is not None else _sidecar_seconds(file_path)


def file_length(file_path, language="ja"):
    """(spoken, seconds) of the file at `file_path`, read from the raw file by the rule the reader uses (§ above) — the
    token store's back-fill of rows from before `lengths`. A subtitle reads its times; a text file only its head (and
    a transcript's sidecar when its header names no length). (spoken, None) when it holds no times; OSError when it
    can't be opened now (a drive unplugged, a file held: the back-fill marks it to read again, `token_index._UNREAD`)."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext in SUBTITLE_EXTENSIONS:
        content = read_text(file_path, language)
        try:
            return True, subtitle_seconds(content, ext)
        except Exception:
            return True, None
    with open(file_path, "rb") as f:
        head = f.read(_HEAD_CHARS * 4).decode("utf-8-sig", "replace")
    return _transcript_length(file_path, head.replace("\r\n", "\n"))


def _strip_verse_numbers(text):
    """A verse-numbered book's text without its verse numbers. The numbers count up line after line (1, 2, 3 …);
    glued to the verse they change its parse — 7わが子よ reads 7わ as a count (把 'bundles'), so わが is no 我が.
    Three or more lines in a row counting up by one are the book's numbering, and their numbers go before the
    text is read. A count that opens every line of such a run (1人目 / 2人目 / 3人目 — the same character after
    each number) is the text's own and stays, as does any number outside a run (3人で主に祈った。). What is shown
    is still tidied by strip_verse_number, for a number this doesn't see."""
    lines = text.split("\n")
    runs, run, previous = [], [], None
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        number = _LEADING_NUMBER_RE.match(line)
        n = int(number.group().strip()) if number and line[number.end():].strip() else None
        if n is not None and run and n == previous + 1:
            run.append((i, number.end()))
        else:
            if len(run) >= 3:
                runs.append(run)
            run = [(i, number.end())] if n is not None else []
        previous = n
    if len(run) >= 3:
        runs.append(run)
    for run in runs:
        if len({lines[i][end] for i, end in run}) > 1:
            for i, end in run:
                lines[i] = lines[i][end:]
    return "\n".join(lines)


def strip_text_conventions(text, language='ja', ext='.txt'):
    """A text file's content without what its format writes around the text: the downloader's header, its
    timestamps, the captions' sound cues and groups in parentheses (labels, readings, sounds); Markdown's markup (.md); and in Japanese books Aozora Bunko's ruby,
    notes and colophon, a reading in parentheses (as paren_readings() says) and a scripture's apparatus
    (references, footnote marks, verse numbers). The words and punctuation of the text itself are taken as
    written."""
    body = transcript_body(text)
    if body is not None:
        return _TRANSCRIPT_GROUP_RE.sub('', _SOUND_CUE_RE.sub('', _TRANSCRIPT_TIME_RE.sub('', body)))
    if ext == '.md':
        text = _MD_LINK_RE.sub(r'\1', _SUBRIP_TAG_RE.sub('', text))
        text = _MD_INLINE_RE.sub('', _MD_BLOCK_RE.sub('', text))
    if language != 'ja':
        return text
    colophon = _AOZORA_COLOPHON_RE.search(text)
    if colophon:
        text = text[:colophon.start()]
    text = _AOZORA_LEGEND_RE.sub('', text)
    text = _RUBY_RE.sub('', _RUBY_BASE_RE.sub(r'\1', _AOZORA_NOTE_RE.sub('', text)))
    readings = _PAREN_READING_RES.get(paren_readings())
    if readings:
        text = readings.sub('', text)
    text = _CIRCLED_NUMBER_RE.sub('', _CITATION_LINE_RE.sub('', text))
    return _strip_verse_numbers(text)


def extract_text(file_path, language='ja', facts=None):
    # Every format is decoded the one way (path_utils.read_text): a BOM names the encoding, else
    # strict UTF-8, else the language's Windows encodings (CP932; GB18030, Big5) — a CP932 subtitle,
    # a UTF-16 or GBK .txt contributed nothing before, silently.
    # `facts`, a dict, receives what the file's own format says about its text — "captions": the kind a downloaded
    # transcript's header names (caption_kind), or None — for the token store (names.Record); the text is the same.
    # And "clues" (Japanese): the names the file says it holds — its speaker labels, the readings it gives — read from
    # its text as written, before any of it is taken out (names.file_clues: § A show's own name clues); absent when
    # it gives none. The tokenizer applies them to this file alone (tokenize_sentences(clues=)).
    # And its length (HOURS-REAL, `last_moment` § above): "spoken" — a subtitle or a downloaded transcript — and
    # "seconds", its own length, or None (no times; a text is read, never timed).
    ext = os.path.splitext(file_path)[1].lower()
    text = raw = ""
    srt_seconds = None
    if ext == '.srt':
        try:
            import pysrt   # lazy: only reading a .srt subtitle file pays this import
            raw = read_text(file_path, language)
            subs = pysrt.from_string(raw)
            # its length from the cues pysrt just read (`last_moment`; the back-fill's regex reads the same times)
            srt_seconds = last_moment((sub.start.ordinal, sub.end.ordinal) for sub in subs)
            said, counted = [], counted_rows(raw, language)
            for sub in subs:
                # Filter out lines without Target characters
                lines = sub.text.splitlines()
                filtered_lines = []
                for l in lines:
                    if not counted(l):
                        continue

                    cleaned = clean_subtitle_text(l, language)
                    if cleaned:
                        filtered_lines.append(cleaned)

                if filtered_lines:
                    # two speakers' lines (each opening with a dash) are closed one by one (close_caption)
                    speakers = filtered_lines if len(filtered_lines) >= 2 and speaker_lines(lines) else None
                    said.append((sub.start.ordinal, sub.end.ordinal, _join_lines(filtered_lines, language),
                                 speakers))
            # A line shown again (the same text, touching times) is read once (shown_again)
            parts = [close_caption([(line[2], line[3])], language)
                     for line, first in zip(said, shown_again([line[:3] for line in said])) if first is None]
            text = "".join(part for part in parts if part)
        except Exception as e:
            print(f"Error reading SRT {file_path}: {e}")
            srt_seconds = subtitle_seconds(raw, ext)      # (what pysrt couldn't read: the back-fill's regex)
    elif ext in ['.ass', '.ssa']:
        text = parse_ass(file_path, language, facts)
    else:
        text = raw = read_text(file_path, language)

    if ext not in SUBTITLE_EXTENSIONS:
        kind = caption_kind(text)
        if facts is not None:
            facts["captions"] = kind
            facts["spoken"], facts["seconds"] = _transcript_length(file_path, text)
        # a transcript's stretches with no punctuation cut into their sentences (transcript_sentences)
        text = strip_text_conventions(text, language, ext)
        if language == 'ja' and _chinese_only().search(text):       # (§ Chinese lines in a Japanese file)
            counted = counted_rows(text, language)
            text = "\n".join(line if not _chinese_row(line) or counted(line) else "" for line in text.split("\n"))
        text = transcript_sentences(text, kind, language)
    elif facts is not None:
        facts["spoken"] = True
        if ext == '.srt':
            facts["seconds"] = srt_seconds
        else:
            facts.setdefault("seconds", None)       # (parse_ass's, when it could read the file)
    if facts is not None and language == 'ja' and raw:
        from app import names
        clues = names.file_clues(raw, _sidecar_readings(file_path) if ext not in SUBTITLE_EXTENSIONS else None)
        if clues:
            facts["clues"] = clues
    return text


def _sidecar_readings(file_path):
    """The readings an item's sidecar keeps (<stem>.surasura.json's names.SIDECAR_READINGS: the ruby a streaming
    site's player showed), or None — no sidecar, none kept, or one that won't read."""
    from app import names
    from app.path_utils import SIDECAR_SUFFIX
    path = os.path.splitext(file_path)[0] + SIDECAR_SUFFIX
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            kept = json.load(f).get(names.SIDECAR_READINGS)
    except Exception:
        return None
    return kept if isinstance(kept, dict) else None

def find_context_sentence(full_text, target_surface):
    sentences = re.split(r'([。！？\n])', full_text)
    current_sent = ""
    for part in sentences:
        current_sent += part
        if any(d in part for d in '。！？\n'):
            if target_surface in current_sent:
                return current_sent.strip()
            current_sent = ""
            
    idx = full_text.find(target_surface)
    if idx != -1:
        search_range = LOGIC.get("context", {}).get("search_range", 20)
        start = max(0, idx - search_range)
        end = min(len(full_text), idx + search_range)
        return "..." + full_text[start:end].replace("\n", " ") + "..."
    return ""

_SIMPLIFIED_SOURCES = {}    # file name -> the name group_sources lists it under: worked out once per name, not per word


def group_sources(source_list):
    """
    Groups similar filenames.
    Less picky: Removes trailing digits, brackets, etc.
    """
    if not source_list: return ""

    simplified_sources = []
    for s in source_list:
        simple = _SIMPLIFIED_SOURCES.get(s)
        if simple is not None:
            simplified_sources.append(simple)
            continue
        base = os.path.splitext(s)[0]

        # 1. Simplify CRC/Hash like [A1B2C3D4] or (1920x1080)
        # Remove standard CRC [8 chars hex]
        base = re.sub(r'\s*\[[0-9a-fA-F]{8}\]\s*$', '', base)

        # 2. Heuristic: Remove trailing number sequence (likely episode/volume number)
        # Matches: Optional separators + Digits + Optional separators + End
        # This keeps "861" from "861_1" (removes _1)
        # But "861" -> Removes "861" -> Becomes empty -> Reverts to "861" below.
        simple = re.sub(r'[\s_\-\(\)\[\]]*\d+[\s_\-\(\)\[\]]*$', '', base)

        if not simple:
             simple = base

        _SIMPLIFIED_SOURCES[s] = simple
        simplified_sources.append(simple)
    
    groups = Counter(simplified_sources)
    result_parts = []
    # Sort groups by count desc, then name? Or just name. 
    # Counter.items() is arbitrary order. Sort for consistency.
    sorted_groups = sorted(groups.items(), key=lambda x: (-x[1], x[0]))
    
    for key, count in sorted_groups:
        if count > 1:
            result_parts.append(f"{key} ({count})")
        else:
            result_parts.append(key)
            
    return ", ".join(result_parts)

# Volume suffixes: "Honzuki v1" / "Honzuki_2" / "Honzuki - 3" are one work, not three. Same
# grouping the Immersion Architect uses to build its reading queues, so a series means the same
# thing in both places.
_VOLUME_SUFFIX_RE = re.compile(r"[_Vv\s\-]*\d+$")


_DATA_PREFIX = {}                   # {data folder: itself + a separator, as the run joins it} (`_series_name`)


def _series_name(file_path, data_dir):
    """Which WORK a content file belongs to — the folder under its tier, volumes merged.

    Used for dispersion: a word confined to one work is that story's vocabulary (a character, a
    place, a piece of jargon), while genuine reading vocabulary turns up across many. Grouping by
    file would not do — a light novel is hundreds of chapter files, so a character name looks
    beautifully "dispersed" while appearing in exactly one book.

    Loose files directly under a tier are each their own work, which is the honest reading: we
    have no evidence they belong together.

    G9: a file joined onto the data folder as the run spells it (`resolve_found_files`' and `aside_files`'
    `os.path.join(data_dir, …)`: an `H:/…` root stays `H:/…`) is cut by that prefix, made once a folder —
    `os.path.relpath` made both paths absolute and compared them part by part, for every file of a run (0.31 s at 20,000
    files, in the songs' step and again in the walk). Anything else is `relpath`'s, as before.
    """
    prefix = _DATA_PREFIX.get(data_dir)
    if prefix is None:
        prefix = _DATA_PREFIX[data_dir] = os.path.join(data_dir, "")
    rel = file_path[len(prefix):].replace("\\", "/") if prefix and file_path.startswith(prefix) else None
    if not rel or "//" in rel or "/./" in f"/{rel}/" or "/../" in f"/{rel}/":
        try:
            rel = os.path.relpath(file_path, data_dir).replace("\\", "/")
        except ValueError:      # different drive on Windows
            return os.path.basename(file_path)
    parts = [p for p in rel.split("/") if p]
    if len(parts) < 2:
        return rel                      # shouldn't happen; degrade to the path itself
    if len(parts) == 2:
        return parts[1]                 # loose file sitting directly in the tier folder
    return _VOLUME_SUFFIX_RE.sub("", parts[1]) or parts[1]


def _spelling_alias(word):
    """The spelling a frequency list is likely to store for this lemma, or None.

    Unidic gives us ORTHOGRAPHIC lemmas — 為る, 矢張り, 其れ, 呉れる — while every frequency list
    stores the ordinary spelling (する, やっぱり, それ, くれる). Nothing bridged the two, so the most
    common verb in the language reported as "Outside": 為る accounts for tens of thousands of tokens
    in a real library and matched nothing. The bridge is precomputed at build time (it depends only
    on unidic + the reference corpora, both fixed then), so this costs a dict lookup.

    Degrades to None when the generated table is absent — the app still runs, tiers just revert to
    the old behaviour.
    """
    try:
        from app import reference_data
        return reference_data.aliases().get(word)
    except Exception:
        return None


def get_tier_label(word, freq_data):
    """
    Get tier labels for a word from all frequency lists.
    Returns a list of (source_name, tier_number) tuples.
    Example: [("Novel", "1"), ("Anime", "2")]
    Empty list means word is not in any frequency list (Outside).
    """
    tiers_found = []
    alias = None   # resolved lazily: only words that MISS need the bridge

    # Check all frequency lists and collect all tiers
    for source_name in sorted(freq_data.keys()):
        rank = freq_data[source_name].get(word)
        if rank is None:
            # A direct hit always wins over the alias. 呉れる is present in some lists at its own
            # (rare) rank, and its alias くれる is far more common — crediting the alias there would
            # overstate how common the word we actually matched is.
            if alias is None:
                alias = _spelling_alias(word) or ""
            if alias:
                rank = freq_data[source_name].get(alias)
        if rank is not None:
            tier = get_tier_from_rank(rank)
            if tier != "Outside":
                tiers_found.append((source_name, tier))

    return tiers_found


# --- Content Manager sidecars (right-sized reads of word_stats.json) ----------------------------- #
# word_stats.json is large (candidate_contexts dominate) but the Content Manager only needs two tiny
# slices: which files were analyzed, and per-file its words. We derive those into small sidecars so a
# big library never freezes the GUI. Writes are ATOMIC (temp + os.replace) so a concurrent reader in
# the Content Manager process never sees a half-written file. word_stats.json is written BEFORE the
# sidecars, so a sidecar is always at least as new as it — the readers use that mtime rule to ignore a
# stale sidecar left by an interrupted run and fall back to word_stats.json.
def _write_sidecars(results_dir, stats):
    """Derive analyzed_files.json (list of basenames) + file_words.json ({basename: [lemmas]}) from a
    word_stats-shaped dict and write them atomically. Best-effort: returns True on success."""
    analyzed = set()
    file_words = {}
    for key, data in stats.items():
        lemma = key.split("|")[0]
        for src in (data.get("sources", []) if isinstance(data, dict) else []):
            analyzed.add(src)
            file_words.setdefault(src, []).append(lemma)

    def _atomic_dump(name, obj):
        final = os.path.join(results_dir, name)
        tmp = final + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(json.dumps(obj, ensure_ascii=False))
        os.replace(tmp, final)   # atomic on the same volume

    _atomic_dump("analyzed_files.json", sorted(analyzed))
    _atomic_dump("file_words.json", file_words)
    return len(analyzed)


def _backfill_sidecars(results_dir):
    """Skip-path safety net: if a completed run is being reused but the sidecars are missing or older
    than word_stats.json (e.g. first launch after updating, or an interrupted prior write), rebuild
    them from word_stats.json so the Content Manager gets the fast path without a fresh analysis.
    One-time cost (a single word_stats.json read); no-op once the sidecars are present and current."""
    ws = os.path.join(results_dir, "word_stats.json")
    if not os.path.exists(ws):
        return
    af = os.path.join(results_dir, "analyzed_files.json")
    fw = os.path.join(results_dir, "file_words.json")
    ws_m = os.path.getmtime(ws)
    fresh = (os.path.exists(af) and os.path.exists(fw)
             and os.path.getmtime(af) >= ws_m and os.path.getmtime(fw) >= ws_m)
    if fresh:
        return
    try:
        with open(ws, 'r', encoding='utf-8') as f:
            stats = json.load(f)
        n = _write_sidecars(results_dir, stats)
        print(f"Backfilled Content Manager sidecars ({n} files).")
    except Exception as e:
        print(f"Warning: could not backfill sidecars: {e}")


# --- The plan file (results/plan.json.gz; E1.1-fast-replan/01-plan-file.md) ----------------------------------------- #
# Every full Generate writes what a re-plan needs to recompute the order's columns — Score, the tier counts, first
# places, the priority order, the progressive list, Orth and Forms where spellings tie — for ANY order of the same
# files, without the tokenizer: each file's uses of each list word as the aggregation counted them, in the order first
# counted, and what the progressive pass reads of each file. Nothing reads it unless the fast re-plan's preview is on
# (E1.3, E3.1). Written last, just before the run's stamp, atomically: a run that dies between the two leaves a plan
# whose run_signature no stamp matches. Never fails a Generate.
PLAN_FILE = "plan.json.gz"
# FIRST-START (3.0.29): when a run read the known words and the lists, kept in the token store's meta as
# "<run signature>|<time.time_ns()>" — never in the plan (its bytes stay the same for the same inputs). The window's
# numbers leave out a word marked after it (`moves.Numbers._marks_since`): a ✓ made while a Generate ran no longer
# shows as new again once that Generate's list lands, until the follow-up Generate.
MARKS_READ_META = "marks_read"
PLAN_FORMAT = 5 if plan_rules.SENTENCE_TABLE >= 2 else 4
                                # 2 (E2.2, D8): every list word's spelling counts (`spell`), its phrase rows' entries;
                                # 3 (F7): the rows' example-sentence pools, so the order's re-pick is the Generate's;
                                # 4: each phrase row's entry with its dictionary spelling (`Kana` where spellings tie);
                                # 5 (release 2, `plan_engine.FORMAT`'s): the rows' sentences are the sentence table's
_PLAN_CHUNK = 2000              # table rows per line: no one line's decode holds a reader's interpreter long
_PLAN_TIERS = {"HighPriority": "now", "LowPriority": "soon", "GoalContent": "goal"}


def _plan_file(records, word_stats, phrase_spelled, phrase_stats):
    """A file's part of the plan, from the aggregation's records: ({key: its counted uses here}, the words' unusual
    spellings here, the phrases')."""
    uses, spelled = {}, {}
    for key, record in records.items():
        uses[key] = record[1]
        if record[2] is not None:
            spelled[key] = record[2]
    return (uses, _unusual_spellings(spelled, word_stats),
            _unusual_spellings(phrase_spelled, phrase_stats) if phrase_spelled else None)


def _unusual_spellings(spelled, entries):
    """`spelled` without the words met here only as they were first met anywhere (their Counters' first keys) — what
    nearly every word is: the plan file implies those (`_plan_spellings`). A value is (spelling, surface) when the word
    was met here in one, else [{spelling: None, …}, {surface: None, …}], each in the order met (main()'s word site)."""
    out = {}
    for key, met in spelled.items():
        if type(met) is tuple:
            entry = entries[key]
            if met[0] == next(iter(entry["orths"])) and met[1] == next(iter(entry["surfaces"])):
                continue
        out[key] = met
    return out


def _spelling_ties(lemma, orths, surfaces):
    """(the spellings, the surfaces) whose order of first meeting can decide `Orth` or `Forms` (K108): spellings tied
    at the top count (`_display_orth`: the first met wins a tie), and every surface of a count shared with another one
    near enough the front to reach `Forms` (`_display_forms`: equal counts keep the order met; one place more, for the
    spelling shown, which `Forms` leaves out). Both empty: the order of the files can't change either column."""
    candidates = _said_with_to(orths) or orths
    top = max([n for o, n in candidates.items() if o] or [0])
    tied_orths = [o for o, n in candidates.items() if o and n == top]
    if len(tied_orths) < 2:
        tied_orths = []
    tied_surfaces = []
    ranked = sorted(((n, s) for s, n in surfaces.items() if s and s != lemma), key=lambda ns: -ns[0])
    place = 0
    while place < len(ranked) and place <= FORMS_LIMIT:
        end = place
        while end < len(ranked) and ranked[end][0] == ranked[place][0]:
            end += 1
        if end - place > 1:
            tied_surfaces.extend(s for _n, s in ranked[place:end])
        place = end
    return tied_orths, tied_surfaces


def _plan_spellings(key, k, word_uses, unusual, entry, ties):
    """[k, the tied spellings met in this file, the tied surfaces] in the order met here, or None."""
    met = unusual.get(key) if unusual else None
    if met is None:
        met = (next(iter(entry["orths"])), next(iter(entry["surfaces"]))) if word_uses else None
        if met is None:
            return None
    tied_orths, tied_surfaces = ties
    orths = [o for o in ([met[0]] if type(met) is tuple else met[0]) if o in tied_orths]
    surfaces = [s for s in ([met[1]] if type(met) is tuple else met[1]) if s in tied_surfaces]
    return [k, orths, surfaces] if orths or surfaces else None


def plan_lines(run):
    """The plan file's lines, each one JSON text (E1.1 01 §2): the header, then the tables in chunks, then one line per
    file in the run's order. `run`: what main() still holds when every output is written (names below). Raises
    ValueError when the per-file uses don't add up to each word's `Occurrences` — then no plan is written."""
    word_stats, phrase_keys = run["word_stats"], run["phrase_keys"]
    floor, data_dir = run["floor"], run["data_dir"]
    found_files, plan_files = run["found_files"], run["plan_files"]
    phrase_set = run["phrase_set"]
    phrase_key_of = {index: key for key, index in phrase_keys.items()}     # the phrase whose entry is the row

    keys = run["keys"]
    index = {key: k for k, key in enumerate(keys)}
    # Each phrase met: (its row's k when its entry is the row's, its row's k) — once per phrase (`_phrase_rows`).
    phrase_rows = {}

    valid = run["valid_lrs"]
    listed = {(r["Word"], r["Reading"]): r for r in run["output_rows"]
              if valid is None or (r["Word"], r["Reading"]) in valid}
    n_contexts = run["context_columns"]          # the columns the run wrote (Sentences per word, or All's widest row)
    rows, ties, tied, spell = [], [], {}, []
    for k, key in enumerate(keys):
        entry = word_stats[key]
        is_phrase = key in phrase_keys
        r = listed.get(key)
        rows.append(None if r is None else [
            r["Tier"], _plan_tier(key[0], run["freq_data"]) if is_phrase else None, r["Modality"], r["Sources"],
            r["Orth"], r["Forms"],
            [r.get(f"{c} {i}", "") for i in range(1, n_contexts + 1) for c in ("Context", "Src")]])
        found = _spelling_ties(key[0], entry["orths"], entry["surfaces"])
        if found[0] or found[1]:
            tied[key] = found
            ties.append([k, dict(entry["orths"]), dict(entry["surfaces"]),
                         {o: _plan_tier(o, run["freq_data"]) for o in found[0]} if is_phrase else None])
        elif r is not None:
            # Every other listed word's spelling counts, in the order first met (format 2, E2.2 D8): an arrival meeting
            # it in a new spelling can tell whether its `Orth` or `Forms` would move, or a tie appear.
            spell.append([k, dict(entry["orths"]), dict(entry["surfaces"])])

    library = run["library"] or {}
    header = {
        "format": PLAN_FORMAT, "language": run["language"], "engine": run["engine"],
        "run_signature": run["run_signature"], "order_free_signature": run["order_free_signature"],
        "store": {name: library.get(name) for name in ("epoch", "order_version", "pins_version")},
        "weights": dict(zip(("now", "soon", "goal"), run["weights"])),
        "floor": floor, "total_tokens": run["total_tokens"], "phrase_rows": run["phrase_rows"],
        "target_coverage": run["target_coverage"], "only_i_plus_one": run["only_i_plus_one"],
        "max_contexts": run["max_contexts"], "files": len(found_files), "keys": len(keys),     # 0: All, re-picked so
        # The pick's own settings (F7): the recency window, the audio rule.
        "recency_files": run["pick"]["recency_files"], "ensure_audio": run["pick"]["ensure_audio"],
        "max_chars": run["pick"]["max_chars"], "near_files": plan_rules.NEAR_FILES,
        "shared_phrases": sorted(index[key] for key in run["shared_phrases"] if key in index),
        # [k, the phrase whose entry holds the row, its dictionary spelling] for each phrase row (format 2; the
        # spelling 4): an arrival's phrase counts for the row only when it is that phrase (`_phrase_rows`), which the
        # row's Word and Reading alone can't say; the re-plan shows the row's `Kana` from its spelling, where `Orth`
        # ties (plan_rules.display_reading).
        "phrase_entries": [[k, phrase_keys[key], phrase_set.entry(phrase_keys[key]).display]
                           for k, key in enumerate(keys) if key in phrase_keys],
        # Each part of the order-free signature on its own, so a re-plan can name what moved since (E1.3: the known
        # words, the word lists, files only removed — or anything else, a Generate first).
        "order_free_parts": plan_rules.part_digests(run["signature_parts"]),
        # The set-aside files' own digests (W-1): a re-plan can tell one that only left (removed, or a watched episode
        # moved to Finished) from one set aside, brought back or edited.
        "reference": list(run["signature_parts"].get("reference") or ()),
    }
    if run.get("word_list"):
        # *Your word list* chose the rows (WL-2), not the cut-off: the arrival gates hold the list's gate for the floor's.
        # Only then, so a level's plan is the same bytes as before.
        header["word_list"] = True
    yield _plan_json(header)
    signed = run["signature_parts"]["files"]
    if [entry[0] for entry in signed] != [f[0] for f in found_files]:
        raise ValueError("the signature's files aren't the run's")
    # [rel_path, tier, the file's own digest, its kind]: the digest tells a re-plan which files are still the same
    # (E1.3); the kind, which of its sentences can be heard (F7).
    files = [[library_path(f[0], data_dir), _PLAN_TIERS.get(f[1], "goal"), plan_rules.file_digest(entry), f[3] or ""]
             for f, entry in zip(found_files, signed)]
    pick = run["pick"]
    if pick["keys"] != keys:
        raise ValueError("the pick's rows aren't the plan's keys")
    # F7: every row's example sentences as the pick weighs them — the sentence table (its text, what Context shows
    # when that differs, its lengths, its source — a plan file, or a Finished one after them —, its unknown co-words,
    # the set phrases on the list in it, its sentence number in its file, its hash and length), each row's first
    # sentence in each file kept without its text (`firsts`, packed: plan_rules.Firsts), the co-words (each one's own row, and when it
    # is known: clauses of rows), and per listed row its first sentence, shortlist + Finished sentences and audio
    # shortlist, so a re-plan re-picks exactly as a Generate of its order (`plan_engine.Engine.result(pick=True)`).
    n_files = len(found_files)
    sources = pick["sources"]
    finished = [[sources[i]["path"], sources[i]["type"] or "", pick["place"][i][0]]
                for i in range(n_files, len(sources))]
    sentence_table = pick["sentences"]      # (tuples: JSON writes them as the lists they are read back as)
    pools = [[k, -1 if first is None else first, pool, audio]
             for k, (first, pool, audio) in sorted(pick["picked"].items()) if rows[k] is not None]
    in_table = PLAN_FORMAT >= 5         # (release 2: a row's sentences are the sentence table's, SPEC § 3.6)
    for name, table in (("files", files),
                        ("keys", [[key[0], key[1], key in phrase_keys, key in run["halved"],
                                   word_stats[key]["total_count"]] for key in keys]),
                        ("rows", rows), ("ties", ties), ("spell", spell), ("finished", finished)) + (
                        () if in_table else (("sentences", sentence_table), ("cowords", pick["cowords"]),
                                             ("pools", pools), ("firsts", [plan_rules.pack_firsts(pick["firsts"])]))):
        for start in range(0, len(table), _PLAN_CHUNK):
            yield _plan_json({name: table[start:start + _PLAN_CHUNK]})

    counted = [0] * len(keys)
    table = run.get("counts")           # J-CUT: the journey's counts, from these very lines (`plan_engine.CountsTable`)
    if table is not None:
        table.start(keys, rows, [entry[0] for entry in files])
    for f, (file_path, _label, _weight, _type) in enumerate(found_files):
        uses, unusual, phrase_unusual, row_firsts = plan_files[f]
        # [k, its first sentence here (an id in `sentences`), …] for the listed rows met here
        firsts = [x for k, s in zip(row_firsts[0::2], row_firsts[1::2]) if rows[k] is not None for x in (k, s)]
        credits = run["credit_cache"].get(file_path) or {}
        main, spellings = [], []
        for key, n in uses.items():
            k = index.get(key)
            if k is None:
                continue
            main += (k, n)
            counted[k] += n
            if key in tied:
                found = _plan_spellings(key, k, n > credits.get(key, 0), unusual, word_stats[key], tied[key])
                if found:
                    spellings.append(found)
        phrases, met = [], []           # the row's entry's uses; every phrase use on a row (the progressive pass's)
        for phrase, n in (run["phrase_cache"].get(file_path) or {}).items():
            row_of = phrase_rows.get(phrase) or _phrase_rows(phrase_rows, phrase, phrase_set, phrase_keys,
                                                             phrase_key_of, index)
            if row_of[1] is not None:
                met += (row_of[1], n)
            k = row_of[0]
            if k is None:
                continue
            key = keys[k]
            phrases += (k, n)
            counted[k] += n
            if key in tied:
                found = _plan_spellings(phrase, k, True, phrase_unusual, word_stats[key], tied[key])
                if found:
                    spellings.append(found)
        prog = _plan_progressive(run, f, file_path, index, met)
        ks = list(run["ks"][f]) if run.get("ks") is not None else None
        if table is not None:
            table.add(main, phrases, prog, ks)
        line = {"f": f, "main": main, "ph": phrases, "sp": spellings, "prog": prog, "ks": ks}
        if not in_table:
            line["fs"] = firsts
        yield _plan_json(line)
    for k, key in enumerate(keys):
        if counted[k] != word_stats[key]["total_count"]:
            raise ValueError(f"the uses of {key} add up to {counted[k]}, not {word_stats[key]['total_count']}")


def _phrase_rows(phrase_rows, phrase, phrase_set, phrase_keys, phrase_key_of, index):
    """(the row's k when this phrase's entry holds the row, else None; the k of the phrase row its words and reading
    name, else None — never a word's row of the same Word and Reading, which the progressive pass never gives a phrase's
    uses) — for `plan_lines`' cache."""
    entry = phrase_set.entry(phrase)
    key = (entry.word, entry.reading)
    row_of = phrase_rows[phrase] = (index.get(phrase_key_of.get(phrase)),
                                    index.get(key) if key in phrase_keys else None)
    return row_of


def _plan_progressive(run, f, file_path, index, phrases):
    """[Total Count, the baseline known, tokens, phrase-given, credits, phrases, siblings]: what the progressive pass
    reads of a file, in its own order. Total Count, the baseline, tokens [k, count after pieces, …] for the list words
    met here, phrase-given [k, uses given to a phrase, …] (only where any) and siblings [[lemma, n], …] — the other
    words of a list word's lemma, known here once that lemma is learned — as the pass read them (`prog`); credits
    [k, n, …] for the list words met inside a rare compound; phrases [k, n, …] per phrase on a row (`plan_lines`)."""
    total, baseline, tokens, bound, siblings = run["prog"][f]
    credits = []
    for key, n in (run["credit_cache"].get(file_path) or {}).items():
        k = index.get(key)
        if k is not None:
            credits += (k, n)
    return [total, baseline, tokens, [x for k, n in bound.items() for x in (k, n)], credits, phrases,
            [[lemma, n] for lemma, n in siblings.items()]]


def _plan_tier(text, freq_data):
    tier_labels = get_tier_label(text, freq_data)
    return ";".join([f"{source}:{tier}" for source, tier in tier_labels]) if tier_labels else "Outside"


def _plan_json(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


_PLAN_HEADER = [None]          # (key, header): one tuple, so two threads never pair one file's key with another's header


def _journey_plan(args, run_signature, results_dir=None):
    """The plan file as the v3 journey reads it — each word's count ahead and each episode's *% known*
    (`journey_render._ahead`, `_plan_pcts`): one source every piece reads (J-CUT, the lead's ruling), read after it is
    written, so a Generate, its reuse and a redraw draw the same page. results/'s plan, numbers only (`pools=False`),
    when it is whole and written by the run `run_signature` names; None without such a plan (the render then counts
    each word in its own episode). The counts table the Generate wrote beside the plan
    (`plan_engine.read_counts`: the listed rows' counts alone, the lead's ruling) when it is this run's, else only the
    plan's tables the count reads (`plan_engine.counts`, a plan from before the table: the whole plan held ~130 MB more
    at the render's peak at 20,000 files, J-CUT 3; its tables +109 MB over none). Never raises."""
    if not run_signature:
        return None
    from app import plan_engine
    results = results_dir or RESULTS_DIR
    path = os.path.join(results, PLAN_FILE)
    if os.path.exists(path):        # the table beside this run's plan (its counts, written once), else the plan's own
        table = plan_engine.read_counts(os.path.join(results, plan_engine.COUNTS_FILE), run_signature)
        if table is not None:
            return table
    try:
        plan = plan_engine.counts(path)
    except Exception:
        return None
    return plan if plan is not None and plan.header.get("run_signature") == run_signature else None


def _table_is_this_runs(results_dir, language, run_signature):
    """Whether results/ holds this run's sentence table (`plan_rules.SENTENCE_TABLE >= 1`: a run without its table is
    not reused — a library generated before the switch was on gets one at its next Generate)."""
    from app import sentence_table
    return sentence_table.open_table(os.path.join(results_dir, sentence_table.TABLE_FILE), language=language,
                                     engine=engine_id(), run_signature=run_signature) is not None


def _plan_is_this_runs(run_signature, results_dir=None):
    """Is results/'s plan file whole and written by the run `run_signature` names? The reuse gate's question (E1.2-1;
    on the 3.0 line always, 2.x while the fast re-plan's preview is on): a plan lost or damaged gets a full run."""
    from app import plan_engine
    path = os.path.join(results_dir or RESULTS_DIR, PLAN_FILE)
    try:
        st = os.stat(path)
    except OSError:
        return False
    key = (path, st.st_mtime_ns, st.st_size)
    hit = _PLAN_HEADER[0]
    if hit is None or hit[0] != key:            # read (the whole stream, for its CRC) once per version of the file
        hit = _PLAN_HEADER[0] = (key, plan_engine.read_header(path))
    header = hit[1]
    return header is not None and header.get("run_signature") == run_signature


def _redraw_from_plan(language, data_dir, found_files, sig_parts, run_sig, library, store, args, settings=None):
    """F7: the journey for this order from the last Generate's plan, when it is that Generate's library in all but the
    order (`plan_engine.check` None: the same files, known words, lists, settings and set-aside files, the run stamp
    its own) — the plan engine re-planned to the order and its re-pick (`Engine.result(pick=True)`: the Generate's
    pick, one rule). Writes what the order moves of the journey: both lists, word_stats.json's list rows, the file
    statistics in the order, the sidecars and the report; the order recorded as analysed, and the redraw marker
    (`REDRAW_FILE`: from then on the outputs are this order's, `drawn_for`). The plan, the run stamp and everything
    else stay the Generate's — library_frequency.json too: its file numbers are the plan's, which Junban reads through
    the order itself (`spaced.Job.places`); a word under the list's cut-off keeps its Score until the next Generate
    (the engine's D1).
    -> main()'s exit value once drawn (0, or 1: the report failed); None when the plan can't serve this library, before
    anything is written: then a Generate runs. `settings`: the run's one read (ONE-READ), handed on with `store`."""
    from app import plan_engine
    plan_path = os.path.join(RESULTS_DIR, PLAN_FILE)
    try:
        plan = plan_engine.load(plan_path, trusted=True)
    except plan_engine.PlanError as e:
        print(f"The journey can't be redrawn from the plan ({e}): generating.")
        return None
    verdict = plan_engine.check(plan, language, engine_id(), read_run_stamp(RESULTS_DIR), sig_parts,
                                (library or {}).get("epoch"), chunked=False)   # G3: no thread waits beside a redraw
    if verdict is not None or plan.header.get("format") != plan_engine.FORMAT:
        print(f"The journey can't be redrawn from the plan ({verdict}): generating.")
        return None
    order = [(library_path(file_path, data_dir), _PLAN_TIERS.get(label, "goal"))
             for file_path, label, _weight, _type in found_files]
    _progress("Picking sentences")
    eng = plan_engine.Engine(plan)
    chooser = None
    if plan.header.get("format", 0) >= plan_engine.PICKS_IN_TABLE:      # release 2: the one reader (SPEC § 5.2)
        chooser = ListSentences(language, plan.header.get("max_contexts") or 0,
                                bool(plan.header.get("only_i_plus_one")), settings=settings, store=store)
    try:
        result = eng.replan(order, pick=True, texts=plan_texts(language, data_dir, store), chooser=chooser)
    except plan_engine.PlanError as e:
        print(f"The journey can't be redrawn from the plan ({e}): generating.")
        return None
    if chooser is not None:
        chooser.keep()                      # the text of the lines shown now: the next redraw reads only new ones
        chooser.memo.clear()                # (its one call is over: every file's text let go before the list is drawn)
    if eng.unread:
        print(f"The journey can't be redrawn from the plan ({eng.unread} sentences' text can't be read): generating.")
        return None
    if not result.priority:
        print("The journey can't be redrawn from the plan (no list): generating.")
        return None                         # (a run with no word writes an empty list: the Generate's to write and say)
    _progress("Writing your list")

    def _columns_of(path, rows):
        """The list's header as the Generate wrote it (the redraw keeps its columns and their order)."""
        with open(path, encoding="utf-8-sig", newline="") as f:
            columns = next(list_reader(f, header=False), None)
        if not columns or (rows and set(columns) - set(rows[0])):
            raise ValueError(f"{os.path.basename(path)}'s columns aren't the plan's")
        return columns

    columns = _columns_of(OUTPUT_CSV, result.priority)
    columns_prog = _columns_of(OUTPUT_PROGRESSIVE, result.progressive)
    # From the first write on, the outputs are neither the stamp's run nor this order's until the marker says so:
    # one stopped part-way is never current (`drawn_for` None), and the next look redraws it.
    _write_redraw_marker(plan.header["run_signature"], None)
    page_priority = write_list(lambda tmp: write_rows(tmp, result.priority, columns, keep=_page_keep(args, True)),
                               OUTPUT_CSV)
    page_rows = None                        # (no progressive list written: the page reads the file, as before)
    if result.progressive:
        page_rows = write_list(lambda tmp: write_rows(tmp, result.progressive, columns_prog,
                                                      keep=_page_keep(args, False)), OUTPUT_PROGRESSIVE)

    # word_stats.json's list rows: what the order moves (Score, the tier counts, the first file, the sentences)
    # (the columns the re-plan wrote: every row has them; under All, as many as its widest row)
    n_contexts = plan_rules.context_columns(plan.header.get("max_contexts") or 0, [sum(
        1 for column in (result.priority[0] if result.priority else ()) if column.startswith("Context "))])
    word_stats_path = os.path.join(RESULTS_DIR, "word_stats.json")
    with open(word_stats_path, encoding="utf-8") as f:
        stats = json.load(f)
    sequence = result.sequence
    for row in result.priority:
        key = (row["Word"], row["Reading"])
        entry = stats.get(f"{key[0]}|{key[1]}")
        if entry is None:
            continue
        high, low, goal = result.counts[key]
        entry.update(score=result.score[key], high_count=high, low_count=low, goal_count=goal,
                     min_seq=sequence.get(result.first.get(key), entry.get("min_seq")))
        for i in range(1, n_contexts + 1):
            entry[f"final_context_{i}"] = row.get(f"Context {i}", "")
            entry[f"final_src_{i}"] = row.get(f"Src {i}", "")
    # One write, the fast encoder (no indent: the same data, every reader parses it); the sidecars hold each file's
    # words (sources), which no order moves: only their times follow word_stats.json's (the Content Manager's newer-
    # than rule), written again only when one is missing. Whole or not at all (`write_list`): a redraw killed here
    # leaves the last one, so the next look redraws — never a whole Generate for a file it can't read
    text = json.dumps(stats, ensure_ascii=False)

    def _write_stats(tmp):
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text)
    write_list(_write_stats, word_stats_path)
    try:
        sidecars = [os.path.join(RESULTS_DIR, name) for name in ("analyzed_files.json", "file_words.json")]
        if all(os.path.exists(p) for p in sidecars):
            for p in sidecars:
                os.utime(p)
        else:
            _write_sidecars(RESULTS_DIR, stats)
    except Exception as e:
        print(f"Warning: could not write Content Manager sidecars: {e}")

    # The file statistics in this order (each file's own numbers don't move)
    try:
        stats_json = os.path.join(RESULTS_DIR, "file_statistics.json")
        # In the Generate's order, the plan's: kept the first time a redraw reorders them (a second redraw starts from
        # it, never from the first one's order); a Generate removes it with the marker (`_forget_redraw`)
        as_generated = os.path.join(RESULTS_DIR, REDRAW_STATS_FILE)
        if not os.path.exists(as_generated):
            shutil.copy2(stats_json, as_generated + ".tmp")
            os.replace(as_generated + ".tmp", as_generated)
        with open(as_generated, encoding="utf-8") as f:
            file_stats = json.load(f)
        if len(file_stats) == len(plan.files):
            at = {entry[0]: i for i, entry in enumerate(plan.files)}
            moved = [at[rel] for rel, _tier in order]
            file_stats = [file_stats[i] for i in moved]
            with open(OUTPUT_STATS, encoding="utf-8") as f:
                head = f.read().split("\nFile: ", 1)[0].rstrip("\n") + "\n\n"

            def _write_text_stats(tmp):             # (both whole or not at all, as word_stats.json: `write_list`)
                with open(tmp, 'w', encoding='utf-8') as f:
                    f.write(head)
                    for stat in file_stats:
                        f.write(f"File: {stat['File']}\n")
                        f.write(f"  Total Words: {stat['Total Words']}\n")
                        f.write(f"  Known Words: {stat['Known Count']}\n")
                        f.write(f"  Coverage: {stat['Coverage (%)']}%\n")
                        f.write(f"  Known sentences: {stat.get('Known Sentences (%)', 0)}%\n")
                        f.write("\n")
            write_list(_write_text_stats, OUTPUT_STATS)
            text = json.dumps(file_stats, ensure_ascii=False)   # (the Generate's form: no indent, the C encoder)

            def _write_json_stats(tmp):
                with open(tmp, 'w', encoding='utf-8') as f:
                    f.write(text)
            write_list(_write_json_stats, stats_json)
    except Exception as e:
        print(f"Warning: could not reorder the file statistics: {e}")

    _progress("Writing the journey")
    record_analysed(language, library, data_dir)
    report_failed = False
    if args.static:
        try:
            try:
                from app import static_html_generator
            except ImportError:
                import static_html_generator
            _html = os.path.join(RESULTS_DIR, "reading_list_static.html")
            made = _made_fingerprint(language)
            rendering = time.time()
            drawn = static_html_generator.generate_static_html(        # signed with the marks it was drawn from
                app_mode=args.app_mode, open_browser=not args.no_open, language=language,
                rows=page_rows, priority=page_priority,                 # the lists just written, as read
                plan=plan_engine.read_counts(os.path.join(RESULTS_DIR, plan_engine.COUNTS_FILE),   # the Generate's
                                             plan.header.get("run_signature")) or plan,   # figures (its counts table)
                settings=settings, store=store)
            report_failed = not _report_written(_html, rendering)
            try:
                store.set_meta("last_render_sig", signed_render(args, drawn, not report_failed, made, settings))
            except Exception:
                pass
        except Exception as e:
            print(f"Error: Could not generate static HTML: {e}")
            report_failed = True
    _write_redraw_marker(plan.header["run_signature"], run_sig,
                         young=chooser.young_at if chooser is not None else None,
                         spoil=chooser.spoil_at if chooser is not None else None)
    print("Redrew the journey from the plan (only the order moved).")
    return 1 if report_failed else 0


class _LazyTagger:
    """A Japanese tagger made the first time a sentence needs one (`strip_verse_number`: a sentence led by digits)."""

    def __init__(self):
        self._tagger = None

    def __call__(self, text):
        if self._tagger is None:
            self._tagger = JapaneseTokenizer().tagger
        return self._tagger(text)


SHOWN_FILE = "shown.json.gz"    # release 2: the text of the lines the list shows, by the table's run (SPEC § 5.3)


class ListSentences:
    """The list's own sentences at release 2 (`plan_rules.SENTENCE_TABLE >= 2`; SPEC § 5.2, *Context 1…n* in the list
    and the journey): every row asked of the one reader in one pass (`sentence_score.choose(whole=True)`) at the
    moment Connect's card weighs — the library's dates and how each file is heard (`connect.sentences._dates`), the
    learner's *Length* (`sentence_corpus.length_range`) — so the list shows what a card would get (decision 6). The
    call is `plan_engine.Engine.contexts`' chooser: `(keys, order) -> {key: [Context 1, Src 1, …]}`, None with no
    table for `language` (the caller Generates). `order` {key: its place}: the list's order when it is not the last
    Generate's (None: the table's own). `max_contexts` *Sentences per word* (0: All, `plan_rules.context_limit`'s
    ceiling); `clean_only` *Only i+1* (a row with no line left is []: the Generate leaves it out). What a Context
    shows is the Generate's (`strip_verse_number`); a Src is the file's path from the data folder, as the plan's.
    The text of the lines it shows is kept in results/`SHOWN_FILE` (`keep`) and read from there before the token
    store the next time, with what Context shows of each line led by digits: one read back needs no tagger. The young
    words are the card's (E-JOURNEY): `connect.sentences.young_weights` — the young cards Connect's Anki sync keeps in
    `User Files/<lang>/anki_young.json` (`anki_sync.sync_young`), read once, into the moment; no file (never synced,
    Anki absent): none, as before. No Anki call: the file only. `young` {lemma: weight} hands them in instead (tests);
    `young_at` the stamp of the ones the last call weighed (`young_stamp`), for the redraw marker (a sync since that
    changes them owes the journey a redraw: `journey.moved_state`). Its calls share one moment, one memo
    (`sentence_score.choose`'s) and one read of `SHOWN_FILE` while the table's run is the same: *Only i+1*'s second
    round, in another order, reads no file's text, no column and no `SHOWN_FILE` again (E-L2G, E-L2G 4). The shown
    lines no audio is heard from (`Line.heard` silent: SPEC § 4.5) are kept beside them, {(Src, Context)} (`silent`):
    the journey marks them while *Ensure an audio example* is on (`journey_render.silent_lines`)."""

    def __init__(self, language, max_contexts, clean_only=False, results_dir=None, table=None, young=None,
                 tagger=None, settings=None, store=None):
        self.language, self.n, self.clean_only = language, plan_rules.context_limit(max_contexts), clean_only
        # The run's one settings read and its open token store (ONE-READ): None — read here, a reader of its own
        self.settings, self.store = settings, store
        self.results_dir, self.table, self.young = results_dir or RESULTS_DIR, table, young
        self.run, self.kept, self.read, self.forms, self.forms_read = None, {}, {}, {}, {}
        self.moment, self.length, self.memo, self.young_at, self.read_of = None, None, {}, None, None
        self.only = self.spoil_at = None
        self.silent, self.read_silent, self.read_run = set(), set(), None
        # One a chooser (*Only i+1*'s rounds share it): `tagger`, the run's own fugashi tagger when it has one (the
        # Generate's: no second one, as the journey's pitch takes it), else one made at the first digit-led sentence
        self.tagger = (tagger or _LazyTagger()) if language == "ja" else None

    def __call__(self, keys, order=None):
        from app import sentence_score, sentence_corpus, sentence_table
        from app.connect import sentences as connect_sentences
        from app.path_utils import get_data_path
        if self.moment is None:             # (one run's settings, dates and young words: the same for each of its calls)
            settings = settings_manager.loaded(self.settings)
            seen = connect_sentences.files_seen(self.language, connect_sentences.ai_voice(settings, self.language))
            _lo, _hi, low, high = sentence_corpus.length_range(settings)
            young = connect_sentences.young_weights(self.language) if self.young is None else dict(self.young)
            levels, spoken = connect_sentences.source_levels(settings, self.language)    # *Sentences from*: the card's
            self.moment = sentence_score.Moment(files=seen, young=young, root=get_data_path(self.language),
                                                levels=levels, spoken=spoken)
            self.length = (low, high)
            # *Spoilers*: the lines only of the files it lets in (`connect.sentences.spoiler_files`, from the same
            # dates); None at Allowed — every file, as before
            allowed = connect_sentences.spoiler_files(self.language, connect_sentences.ai_voice(settings, self.language),
                                                      connect_sentences.spoilers_of(settings))
            self.only = allowed             # (the score makes a set of what it is handed: never sorted for it)
            self.spoil_at = spoil_stamp(allowed)
        root = self.moment.root
        tab = self.table
        if tab is None:
            tab = sentence_table.open_table(os.path.join(self.results_dir, sentence_table.TABLE_FILE),
                                            language=self.language, engine=engine_id(),
                                            run_signature=read_run_stamp(self.results_dir))
            if tab is None:
                return None
        self.run = self.read_run = tab.head.get("run_signature")
        self.young_at = young_stamp(self.moment.young)
        if self.read_of != (self.run,):     # (the last run's shown lines, parsed once for this run's calls: *Only i+1*'s
            self.forms_read, self.read_silent = {}, set()      # rounds parsed the file at each, E-L2G 4)
            self.read = _read_shown(self.results_dir, self.run, self.forms_read, self.read_silent)
            self.read_of = (self.run,)
        got = sentence_score.choose(self.language, keys, n=self.n, length=self.length, order=order, whole=True,
                                    moment=self.moment, clean_only=self.clean_only, shown=self.read, table=tab,
                                    memo=self.memo, store=self.store, only=self.only)
        if got is None:
            return None
        base = os.path.join(root, "")
        tagger = self.tagger
        out, kept, forms, silent = {}, {}, {}, set()
        for key, lines in got.items():
            columns = []
            for line in lines:
                rel = (line.file[len(base):] if line.file.startswith(base) else line.file).replace(os.sep, "/")
                at = (rel, line.number)
                kept[at] = line.text
                shown = line.text
                if tagger is not None and line.text and _LEADING_DIGITS_RE.match(line.text):
                    # (a line led by digits shows what `strip_verse_number` makes of it, kept beside its text: read
                    # back, it asks no tagger — the redraw's child loads none, E-L2G)
                    shown = self.forms_read.get(at) if self.read.get(at) == line.text else None
                    if shown is None:
                        shown = strip_verse_number(line.text, tagger)
                    forms[at] = shown
                if line.heard is None and shown:    # (sentence_score.SILENT: no clip of its own, no AI voice)
                    silent.add((rel, shown))
                columns += (shown, rel)
            out[key] = columns
        self.kept, self.forms, self.silent = kept, forms, silent
        return out

    def keep(self):
        """results/`SHOWN_FILE`: the text of the lines the last call showed, their forms and their silent ones, by the
        table's run — written only when one of them differs from what was read, or the run was signed again since the
        read (`run` set after the call: a band Automatic chose; never fails the run)."""
        if self.run is None or (self.run == self.read_run and self.kept == self.read and self.forms == self.forms_read
                                and self.silent == self.read_silent):
            return
        try:
            _write_shown(self.results_dir, self.run, self.kept, self.forms, self.silent)
            self.read_of = None             # (the file just written: a later call reads it again)
        except Exception as e:
            print(f"Warning: could not keep the shown sentences: {e}")


SILENT_KEY = "silent"            # results/`SHOWN_FILE`'s silent lines: [[Src, Context], …] (`journey_render.silent_lines`)


def _read_shown(results_dir, run_signature, forms=None, silent=None):
    """{(rel, number): text} of results/`SHOWN_FILE` when it is `run_signature`'s; {} else (none, another run's,
    damaged). `forms`, a dict: given what Context shows of the kept lines led by digits, {(rel, number): shown} (a file
    written before them has none). `silent`, a set: given its silent lines, {(rel, Context)} (`SILENT_KEY`; none in a
    file written without them)."""
    import gzip
    try:
        with gzip.open(os.path.join(results_dir, SHOWN_FILE), "rb") as f:
            data = json.loads(f.read())
        if data.get("run_signature") != run_signature:
            return {}
        texts = {(rel, int(number)): text for rel, lines in data["lines"].items() for number, text in lines.items()}
        shown = {(rel, int(number)): form for rel, lines in (data.get("shown") or {}).items()
                 for number, form in lines.items()}
        quiet = {(rel, text) for rel, text in data.get(SILENT_KEY) or ()}
    except Exception:
        return {}
    if forms is not None:
        forms.update(shown)
    if silent is not None:
        silent.update(quiet)
    return texts


def _write_shown(results_dir, run_signature, kept, forms=None, silent=()):
    """results/`SHOWN_FILE`, whole (a temp file replaced): the same bytes for the same lines (sorted, no time);
    `forms` {(rel, number): what Context shows} of the lines led by digits, beside their text; the silent ones
    (`silent`, {(rel, Context)}) beside them when there are any (none: the file as before)."""
    import gzip
    lines, shown = {}, {}
    for (rel, number), text in sorted(kept.items()):
        lines.setdefault(rel, {})[str(number)] = text
    for (rel, number), form in sorted((forms or {}).items()):
        shown.setdefault(rel, {})[str(number)] = form
    data = {"run_signature": run_signature, "lines": lines}
    if shown:
        data["shown"] = shown
    if silent:
        data[SILENT_KEY] = [list(pair) for pair in sorted(silent)]
    path = os.path.join(results_dir, SHOWN_FILE)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6, mtime=0,
                                                   filename="") as f:
            f.write(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)                  # (no temp file left in results/)
        except OSError:
            pass
        raise


def plan_texts(language, data_dir, store):
    """The `texts` a re-pick asks for the sentences it shows that the plan keeps without their text (F7: a row's first
    sentence in each file, `plan_rules.Firsts`): {rel_path: [sentence number, …]} -> {(rel_path, number): (text, what
    Context shows)}, from the token store's cached sentences of each file (`store`: open; the numbers are the walk's,
    which reads the same cache). A file the store doesn't hold, or a number past its end, is left out."""
    tagger = _LazyTagger() if language == "ja" else None

    def texts(asked):
        out = {}
        for rel, numbers in asked.items():
            sentences = store.file_tokens(os.path.join(data_dir, rel))
            for no in numbers:
                if 0 <= no < len(sentences):
                    text = sentences[no][0].strip()
                    out[(rel, no)] = (text, strip_verse_number(text, tagger) if tagger is not None and text else text)
        return out
    return texts


_PLAN_WRITE_CHUNK = 1 << 20     # bytes of lines handed to the compressing thread at once


def _write_plan_lines(gz, lines):
    """Write `lines` to `gz`, each with its newline, compressed on a second thread while the next lines are made
    (zlib lets go of the interpreter while it compresses; F7's plan is mostly sentence tables, a second of it). The
    bytes are those of one write a line: deflate's output doesn't depend on how its input is cut. An error on either
    side is raised here, after the thread has stopped."""
    import queue
    chunks, failed = queue.Queue(maxsize=4), []

    def compress():
        while True:
            chunk = chunks.get()
            if chunk is None:
                return
            if not failed:              # (after an error, the rest is drained unwritten)
                try:
                    gz.write(chunk)
                except BaseException as e:
                    failed.append(e)

    worker = threading.Thread(target=compress, name="plan-gzip", daemon=True)
    worker.start()
    try:
        held, size = [], 0
        for line in lines:
            if failed:
                break
            data = line.encode("utf-8")
            if len(data) >= _PLAN_WRITE_CHUNK:      # a large line (the first sentences') goes as it is: never copied
                if held:
                    chunks.put(b"".join(held))
                    held, size = [], 0
                chunks.put(data)
                chunks.put(b"\n")
                continue
            held += (data, b"\n")
            size += len(data) + 1
            if size >= _PLAN_WRITE_CHUNK:
                chunks.put(b"".join(held))
                held, size = [], 0
        if held and not failed:
            chunks.put(b"".join(held))
    finally:
        chunks.put(None)
        worker.join()
    if failed:
        raise failed[0]


def write_plan_file(results_dir, lines):
    """Write the plan file atomically: a temp file, gzip level 3, flushed and fsynced, read back whole (the gzip CRC,
    and the header's JSON — every line is `json.dumps`' own), then `os.replace`. On any error the temp is removed, the
    old plan stays as it was, and the error is raised for the caller to log. Returns the bytes written."""
    import gzip
    import time
    path = os.path.join(results_dir, PLAN_FILE)
    tmp = f"{path}.{os.getpid()}.tmp"
    for name in os.listdir(results_dir):
        old = os.path.join(results_dir, name)
        if name.startswith(PLAN_FILE + ".") and name.endswith(".tmp") and old != tmp:
            try:
                if time.time() - os.path.getmtime(old) > 60:
                    os.remove(old)
            except OSError:
                pass
    try:
        with open(tmp, "wb") as raw:
            # Level 3: a quarter of level 6's time for a tenth more bytes (E1.2.3). mtime=0: the bytes are the
            # content's alone — the same run writes the same file.
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=3, mtime=0) as gz:
                _write_plan_lines(gz, lines)
            raw.flush()
            os.fsync(raw.fileno())
        with gzip.open(tmp, "rb") as gz:
            json.loads(gz.readline())
            while gz.read(1 << 20):     # to the end: the CRC and the length are checked there
                pass
        size = os.path.getsize(tmp)
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:         # Windows: a reader has the old plan open (a virus scan, the re-plan)
                if attempt == 4:
                    raise
                time.sleep(0.2)
        return size
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _build_analysis_parser():
    import argparse
    parser = argparse.ArgumentParser(description="Japanese Text Analyzer")
    parser.add_argument("--include-single-chars", action="store_true", help="Include 1-character words (overrides default skip)")
    parser.add_argument("--exclude-freq-one", action="store_true", help="Backward compat: Exclude words with frequency of 1")
    parser.add_argument("--min-freq", type=int, default=0, help="Hide words with frequency < this value (default 0)")
    parser.add_argument("--reinforce", action="store_true", help="Retired: ignored (an old command line may pass it)")
    parser.add_argument("--zh-script", choices=zh_script.SCRIPTS, default="asis", help="Read all Chinese as Simplified (s) or Traditional (t); asis = as written")
    parser.add_argument("--visualize-only", action="store_true", help="Launch visualizer server")
    parser.add_argument("--static-only", action="store_true", help="Generate static HTML")
    parser.add_argument("--visualize", action="store_true", help="Launch visualizer after analysis")
    parser.add_argument("--static", action="store_true", help="Generate static HTML after analysis")
    parser.add_argument("--app-mode", action="store_true", help="Open the static report in a dedicated app window")
    parser.add_argument("--target-coverage", type=int, default=0,
                        help="Coverage %%: list words until this percent of the sentences hold no new word (1-100)")
    parser.add_argument("--coverage-order", choices=("priority", "content"), default="priority",
                        help="Coverage %%'s order (the study order): priority = the list's Score order, one library "
                             "target; content = episode by episode, each to the target (COVERAGE-SENT)")
    parser.add_argument("--word-list", action="store_true",
                        help="List the words of this language's word list (User Files/<lang>/word_list_*) in place of "
                             "the level's; without a list file, the level")
    parser.add_argument("--language", type=str, default="ja", help="Target language code (ja, zh)")
    parser.add_argument("--only-i-plus-one", action="store_true", help="Only include words with i+1 sentences")
    parser.add_argument("--ensure-audio-example", action="store_true", help="Give the last example slot to a sentence that has audio, when none of the chosen ones do")
    parser.add_argument("--context-min", type=int, default=None, help="Ideal sentence minimum words/characters")
    parser.add_argument("--context-max", type=int, default=None, help="Ideal sentence maximum words/characters")
    parser.add_argument("--max-contexts", type=int, default=3, help="Maximum number of example sentences exported per word")
    # The dashboard's automatic Generate (after the Anki sync adds known words): write the report,
    # do not open it. Not an analysis input, so it stays out of compute_run_signature.
    parser.add_argument("--no-open", action="store_true", help="Write the report but do not open it")
    # The window's progress (W1.3): P0.3's JSON lines on stdout. Not an analysis input: out of compute_run_signature.
    parser.add_argument("--progress-json", action="store_true", help="Print progress as JSON lines (the window's)")
    # F7: the journey keeper's catch-up after a plain move — the journey redrawn from the last Generate's plan when
    # only the order moved since (`_redraw_from_plan`), else a Generate as ever. Not an analysis input.
    parser.add_argument("--from-plan", action="store_true", help="Redraw the journey from the plan when only the order moved")
    return parser


def parse_analysis_args(argv=None):
    """Parse the analyzer CLI args (argv=None -> sys.argv). Shared so the dashboard can reconstruct
    the EXACT args namespace the run-signature depends on, from the same argv it would pass to the
    analyzer subprocess — no risk of the two drifting."""
    args, _unknown = _build_analysis_parser().parse_known_args(argv)
    if args.word_list:
        args.target_coverage = 0        # one choice (WHITELIST § 3): the list, never a coverage target beside it
    return args


def word_list_file(language, args):
    """The word list a run with `args` selects by (`--word-list`, WHITELIST WL-2): `language`'s list file
    (`word_list.path`), or None — no flag, or no list file (the run is then the level's, and signs as one)."""
    if not getattr(args, "word_list", False):
        return None
    from app import word_list
    return word_list.path(language)


def _list_superset(pool, reached, language, store=None):
    """The keys of `pool` (the words a Generate counts) that a word list reaching `reached` (`word_list.reach`) may
    match: by their lemma, or — Japanese, through the token store — by a spelling the library meets them in (須藤 for
    スドウ), a kana-only one in either script. A superset of what `word_list.match` gives over the run's names: the rows
    are matched after the aggregation, within it. Without a store, or one that can't be read now: every key (correct,
    only slower)."""
    from app.word_list import _KANA_ONLY_RE, may_match
    found = {key for key in pool if may_match(key[0], reached, language)}
    if language == "ja":
        if store is None:
            return frozenset(pool)
        from app.anki_match import _katakana
        spellings = set(reached)
        spellings.update([_katakana(name) for name in reached if _KANA_ONLY_RE.match(name)])    # (a hiragana name reached by a katakana spelling)
        try:
            found.update(store.keys_spelled(spellings).intersection(pool))
        except Exception as e:
            print(f"Warning: could not read the token store's spellings ({e}); keeping every word's examples.")
            return frozenset(pool)
    return frozenset(found)


def _library_store():
    """The library store module (`app/library_store.py`), or None where it can't be loaded: every caller
    then takes the file, as before."""
    try:
        from app import library_store
        return library_store
    except Exception:
        return None


# The journey check's disk syncs, one at a time per language (Library_Store_Spec §7): a check asked while one
# runs waits for it, and the first of those waiting runs one follow-up for all of them (`_journey_sync`).
_JOURNEY_SYNC_LOCKS = {}
_JOURNEY_SYNC_STARTED = {}             # language -> how many syncs have started
_JOURNEY_SYNC_GUARD = threading.Lock()


def _journey_sync(ls, store, language):
    """`sync_for_window` for the journey check, coalesced: a sync that started after this request was made
    already covers it, so a burst of checks (focus, a language switch, Generate) costs at most two walks. Syncs are
    counted, not timed: Windows' clock ticks every ~15 ms, and a check asked in the same tick as a sync started
    must still get a walk of its own."""
    with _JOURNEY_SYNC_GUARD:
        lock = _JOURNEY_SYNC_LOCKS.setdefault(language, threading.Lock())
        asked = _JOURNEY_SYNC_STARTED.get(language, 0)
    with lock:
        if _JOURNEY_SYNC_STARTED.get(language, 0) > asked:
            return
        with _JOURNEY_SYNC_GUARD:
            _JOURNEY_SYNC_STARTED[language] = _JOURNEY_SYNC_STARTED.get(language, 0) + 1
        ls.sync_for_window(store)


def read_library_schedule(language, data_dir=None, user_files_dir=None):
    """A reader's list (Library_Store_Spec §6.2, §6.6): `(schedule, versions)` from a ready store, read in
    one transaction, else `(None, None)`. A reader never builds: with no ready store, or on any database
    error, the caller takes the file for this call."""
    ls = _library_store()
    if ls is None:
        return None, None
    data_dir = data_dir or get_data_path(language)
    user_files_dir = user_files_dir or get_user_files_path(language)
    try:
        store = ls.open_store(language, data_dir, user_files_dir, role="reader")
        if store is None:
            # Read-only mode: every reader takes the list Generate takes (§6.9), so the journey check, the indexer
            # and the report never disagree with it about a file dropped in since.
            if ls.check_mode(language, data_dir, busy_wait=0.0)[0] == "read-only":
                return ls.read_only_schedule(language, data_dir, user_files_dir, with_aside=True), None
            return None, None
        with store:
            return store.schedule(with_versions=True, with_aside=True)
    except Exception:
        return None, None


def prepare_library(language, data_dir=None, user_files_dir=None):
    """Generate's list (§7, A10): the store builds or checks itself (`maintain` steps 1–2, in-process),
    takes in what the disk holds (`sync_disk`), and the schedule and its `order_version` are read in one
    transaction; the copy is then written by the helper, which the run never waits for. Returns
    {"schedule", "order_version", "epoch", "pins_version"}: `schedule` None = no store, so the file as before (and no
    `record_analysed`). Read-only mode reads the copy, with untracked files added in memory (§6.9)."""
    out = {"schedule": None, "order_version": None, "epoch": None, "pins_version": None}
    ls = _library_store()
    if ls is None:
        return out
    data_dir = data_dir or get_data_path(language)
    user_files_dir = user_files_dir or get_user_files_path(language)
    try:
        # No manifest at all (a fresh language, the folders are the library): built from the tiers' folders, as the
        # window builds a fresh language (`chores._fresh`) — here also over the empty tables an earlier run's helper
        # wrote and stopped at, a store that never read as ready and that nothing built afterwards (ONE-READ 5). A
        # manifest there, even one that can't be read, still waits for its own build or the Content Manager.
        fresh = not os.path.exists(ls.manifest_path(user_files_dir))
        ls.maintain(language, data_dir, user_files_dir, from_folders=fresh, export=False)
        store = ls.open_store(language, data_dir, user_files_dir, role="analyzer")
        if store is None:
            mode, reason = ls.check_mode(language, data_dir)
            if mode == "read-only":
                print(f"Library store is read-only ({reason}): new files are analysed but not added to the order.")
                out["schedule"] = ls.read_only_schedule(language, data_dir, user_files_dir, with_aside=True)
            return out
    except Exception as e:
        print(f"Library store unavailable ({e}); reading the library file.")
        return out
    try:
        with store:
            store.sync_disk()
            schedule, versions = store.schedule(with_versions=True, with_aside=True)
            if store.export_due():
                ls.spawn_maintain(language)
    except Exception as e:
        print(f"Library store couldn't be read ({e}); reading the library file.")
        return out
    out.update(schedule=schedule, order_version=versions["order_version"], epoch=versions["epoch"],
               pins_version=versions["pins_version"])
    return out


def _row_path(file_path, data_dir):
    """A run's per-file row's `Source Path` / file statistics' `Path` (E-NAMES): the file's path from the data folder
    (`library_path`, the library store's rel_path); a file on another drive, its whole path with "/"."""
    try:
        return library_path(file_path, data_dir)
    except ValueError:
        return file_path.replace("\\", "/")


def _growth_figures(data_dir, found_files, file_growth):
    """Kura-GS: {rel_path: (known, counted, unknown)} of the files the run counted, from its progressive pass (the
    window's *% known* is the same count, the plan's) — what the store keeps as each item's growth snapshots. A file
    off the library's drive (no path from it) is left out, never an error at the run's end."""
    out = {}
    for f, fig in zip(found_files, file_growth):
        try:
            out[library_path(f[0], data_dir)] = fig
        except ValueError:
            continue
    return out


def record_analysed(language, library, data_dir=None, user_files_dir=None, growth=None):
    """A Generate that read the store finished (or reused results already current): the store records the
    `order_version` it read, so Junban's "journey pending" clears. Never after a JSON fallback, and never
    across a rebuild (a version means nothing outside its epoch, §6.6). Best-effort. Kura-GS: `growth`, a full
    Generate's figures per file (`_growth_figures`, a callable: worked out only when they will be kept), kept by the
    store as the items' snapshots (`record_growth`) — in a write of their own after it, so they never hold it back."""
    if not library or library.get("order_version") is None:
        return
    ls = _library_store()
    try:
        store = ls.open_store(language, data_dir or get_data_path(language),
                              user_files_dir or get_user_files_path(language), role="analyzer")
        if store is None:
            return
        with store:
            if store.versions()["epoch"] == library["epoch"]:
                store.record_analysed(library["order_version"])
                if growth is not None:
                    try:
                        store.record_growth(growth())
                    except Exception as e:
                        print(f"Warning: could not keep the growth snapshots ({e}).")
    except Exception:
        pass


def _source_typer():
    """A file's source type as a run reads it — what the importer recorded (`declared`), then a producer's directory
    marker (read ONCE per directory), then the filename: `typer(path, declared)`. One rule for the counted files
    (`resolve_found_files`) and the set-aside ones (`aside_files`), so a file signs the same either way."""
    marker_cache = {}

    def typer(path, declared=None):
        folder = os.path.dirname(path)

        def _marker():
            # Lazy + cached: a probe per DIRECTORY, and only for files the extension didn't settle.
            if folder not in marker_cache:
                marker_cache[folder] = read_source_marker(folder).get("source_type")
            return marker_cache[folder]

        return infer_source_type(path, declared=declared, marker_type=_marker)
    return typer


def resolve_found_files(language, verbose=True, schedule=None, read_store=True, missing=False):
    """Resolve the ordered [(abs_path, label, weight, source_type), ...] content files for a run —
    from the library store's schedule (phase order) when one is ready, else master_manifest.json, else a
    recursive fallback scan. Shared by main() and the dashboard's no-change pre-flight, so both compute
    the run-signature over exactly the same list. `schedule`: one already read (Generate's, the journey
    check's). `read_store=False`: with no `schedule` given, take the file without opening the store (a caller that
    has already read it read-only and found no ready store: `journey_check`). `missing`: with the list from the
    library store, keep a scheduled file gone from the disk (a missing item keeps counting until the user decides,
    9b: Generate reads it from its cached tokens) — Generate and the journey checks, so their signatures agree.

    No folder fallback when the list came from a store or from a copy the store wrote (it carries
    `surasura_library`): there an empty list is an empty run (K21) — the scan would analyse every file a
    Graduate left in its tier folder.

    source_type drives the report's per-sentence source badge (subtitle / youtube / bilibili / epub
    / text).
    It prefers what the importer recorded on the manifest entry, then a producer's directory marker
    (read ONCE per directory here), then the filename."""
    data_dir = get_data_path(language)
    user_files_dir = get_user_files_path(language)
    found_files = []
    manifest_path = os.path.join(user_files_dir, "master_manifest.json")
    if schedule is None and read_store:
        schedule, _versions = read_library_schedule(language, data_dir, user_files_dir)
    no_fallback = schedule is not None
    keep_missing = missing and no_fallback
    _stype = _source_typer()

    if no_fallback or os.path.exists(manifest_path):
        if verbose and no_fallback:
            print("Loading Sort Order from the library store")
        elif verbose:
            try:
                print(f"Loading Sort Order from Manifest: {manifest_path}")
            except UnicodeEncodeError:
                print("Loading Sort Order from Manifest (path contains non-ASCII characters)")
        try:
            if not no_fallback:
                # utf-8-sig: the same BOM tolerance as the Content Manager's load_manifest, so a
                # manifest re-saved from Notepad orders the analysis exactly as the library shows it.
                with open(manifest_path, 'r', encoding='utf-8-sig') as f:
                    manifest = json.load(f)
                no_fallback = isinstance(manifest.get("surasura_library"), dict)
                schedule = manifest.get("schedule", {})
            phases = ["PHASE_1_NOW", "PHASE_2_SOON", "PHASE_3_LATER"]  # order matters

            def _abs(item):
                rel_path = item.get("physical_path", "")
                return os.path.join(data_dir, rel_path[2:] if rel_path.startswith("./") else rel_path)
            # Which scheduled files are on the disk: one listing a folder (the library store's `_listed_stats`, R6),
            # os.path.exists for a name no listing gives — never one os.path.exists a file (20k: 20,000 at every
            # start's check, DSA-PHRASE).
            there = None
            if not keep_missing:
                folders = {}
                for phase_key in phases:
                    for item in schedule.get(phase_key, []):
                        folder, name = os.path.split(_abs(item))
                        folders.setdefault(folder, set()).add(name)
                ls = _library_store()
                there = set()
                for folder, names in folders.items():
                    listed = ls._listed_stats(folder, names) if ls is not None and folder else {}
                    there.update((folder, name) for name in names
                                 if name in listed or os.path.exists(os.path.join(folder, name)))
            seen_paths = set()
            for phase_key in phases:
                for item in schedule.get(phase_key, []):
                    abs_path = _abs(item)
                    if there is not None and os.path.split(abs_path) not in there:
                        if verbose:
                            print(f"Warning: Manifest file not found: {abs_path}")
                        continue
                    if abs_path in seen_paths:
                        continue
                    seen_paths.add(abs_path)
                    # BOTH the weight (-> Score) and the label (-> Count High/Low/Goal, which drive
                    # the report's ✦ / ⚖ markers) come from the SCHEDULE: the phase this entry is
                    # filed under.
                    #
                    # The label used to be read from `origin_source` instead — a historical note
                    # recording which FOLDER a file sat in when the Architect planned, not where it
                    # was scheduled. After a Smart-Sort the two disagree by design (re-phasing is the
                    # Architect's whole job), and the Content Manager doesn't write a tier there at
                    # all ("Manual Import"), so anything added by hand fell through to GoalContent no
                    # matter which tab it was dropped into. The markers ended up answering "which
                    # folder did this word live in?" instead of "when will I actually meet it?".
                    label, weight = "GoalContent", WEIGHT_GOAL
                    if phase_key == "PHASE_1_NOW":
                        label, weight = "HighPriority", WEIGHT_HIGH
                    elif phase_key == "PHASE_2_SOON":
                        label, weight = "LowPriority", WEIGHT_LOW
                    found_files.append((abs_path, label, weight, _stype(abs_path, item.get("source_type"))))
            if verbose:
                print(f"Manifest Loaded: {len(found_files)} files scheduled.")
        except Exception as e:
            if verbose:
                print(f"Error reading manifest: {e}. Falling back to default scan.")
            found_files = []  # Trigger fallback

    if not found_files and not no_fallback:
        if verbose:
            print("Scaning folders recursively (Default Order)...")
        scan_targets = [
            ("HighPriority", os.path.join(data_dir, "HighPriority"), WEIGHT_HIGH),
            ("LowPriority", os.path.join(data_dir, "LowPriority"), WEIGHT_LOW),
            ("GoalContent", os.path.join(data_dir, "GoalContent"), WEIGHT_GOAL),
        ]

        def get_files_recursive(directory):
            results = []
            if not os.path.exists(directory):
                return []
            for root, dirs, files in os.walk(directory):
                files.sort()
                dirs.sort()
                for file in files:
                    # .epub/.html are intentionally excluded (they must go through the content
                    # importer). CONTENT_EXTENSIONS is shared with the importer + indexer.
                    if is_content_file(file):
                        results.append(os.path.join(root, file))
            return results

        for label, folder, weight in scan_targets:
            if not os.path.exists(folder):
                continue
            for path in get_files_recursive(folder):
                found_files.append((path, label, weight, _stype(path)))

    return found_files


def resolve_sentence_files(language, with_lists=False):
    """The files that give sentences — 例文 (`sentence_corpus.best_for`) and the sentence dictionary (`build`): (counted,
    aside), absolute paths; the sentences come from counted + aside, in that order. Counted: Generate's list
    (`resolve_found_files`, a missing item too). Aside: the library store's set-aside files (`text_lists`: reference —
    Finished, W-1b, and watched episodes while *Keep studying watched episodes* is off, W-1) — off the list, still
    sentences. None when there is no library store (JSON mode) or its lists can't be read now — the token store's
    `reconcile(..., aside=None)`, its set-aside rows left as they are. `with_lists`: also the token store's other lists
    as the indexer hands them (`indexer.token_store_lists`' dict: kept, aside, elsewhere, forgotten; None when they
    can't be read now) — a reconcile with them leaves every row where the indexer would put it."""
    counted = [p for p, _label, _weight, _type in resolve_found_files(language, verbose=False, missing=True)]
    from app.indexer import token_store_lists
    _counted, more = token_store_lists(language, get_data_path(language), counted)
    aside = (more or {}).get("aside")
    return (counted, aside, more) if with_lists else (counted, aside)


def journey_is_current(args, language):
    """Would Generate compute anything new? True when the last run still describes this library, these
    known words and these analysis settings; False when it would not (or never ran); None when it cannot
    tell. The analyzer's OWN signature (`compute_run_signature` + the token store's last one + the results
    stamp), so the Generate button's state can never disagree with what Generate then does —
    `_try_open_existing_report` asks exactly this before reopening. What the page draws (the render signature) is
    not part of it: that re-renders in a moment and needs no nudge.

    With a library store (Library_Store_Spec §7): the disk is synced first (a hato drop then turns the ✓
    off), and the list and its `order_version` are read in one transaction; the signature still decides —
    the versions are never a substitute. When it matches, the store records that `order_version` as
    analysed, so a move and its reverse, or a Generate that already covered the change, clear Junban's
    "journey pending". With no ready store the helper is started to build one, and the file is read
    meanwhile. Runs on a worker, never a window's thread: it stats every library file."""
    try:
        from app import token_index as _ti
        from app.path_utils import get_user_file

        library = {"schedule": None, "order_version": None, "epoch": None}
        ls = _library_store()
        if ls is not None:
            data_dir, user_files_dir = get_data_path(language), get_user_files_path(language)
            try:
                store = ls.open_store(language, data_dir, user_files_dir, role="window")
            except Exception:
                store = None
            if store is None:
                ls.spawn_build_if_waiting(language, data_dir, user_files_dir)
            else:
                try:
                    with store:
                        _journey_sync(ls, store, language)
                        schedule, versions = store.schedule(with_versions=True, with_aside=True)
                    library.update(schedule=schedule, order_version=versions["order_version"],
                                   epoch=versions["epoch"])
                except Exception:
                    pass
        if library["schedule"] is None:
            # Read-only mode (or a store busy): the list Generate reads, with its set-aside files, read once here so
            # the files and the "reference" part are signed from the same read, as Generate signs them
            library["schedule"] = read_library_schedule(language)[0]
        found = resolve_found_files(language, verbose=False, schedule=library["schedule"], missing=True)
        if not found:
            return None
        sig = compute_run_signature(language, found, parse_analysis_args(args[1:]),
                                    aside=aside_files(language, library["schedule"]))
        if not sig:
            return None
        results_dir = get_user_file("results")
        if not all(os.path.exists(os.path.join(results_dir, name)) for name in
                   ("priority_learning_list.csv", "progressive_learning_list.csv", "word_stats.json")):
            return False
        store = _ti.open_store(language)
        try:
            stored = store.get_meta("last_run_signature")
        finally:
            store.close()
        stamp = read_run_stamp(results_dir)
        # (F7: outputs redrawn from the plan for this very order are current too — the stamp and the plan the Generate's)
        current = (stored == stamp and bool(stamp) and drawn_as_now(language, results_dir, sig)
                   and _plan_kept(language, stamp, results_dir))
        if current:
            record_analysed(language, library)
        return current
    except Exception:
        return None


def report_is_current(args, language):
    """The report half of "nothing to do": the report is there and was drawn from what it would be drawn from now (the
    token store's `last_render_sig` against `compute_render_signature`, the stones read now) — the half
    `journey_is_current` leaves out. surasura-cli's `_nothing_changed` and the journey keeper ask it (JS-1: a stone with
    *Keep studying* on moves only this half). Runs on a worker (it reads the library store's marks)."""
    if not os.path.exists(os.path.join(get_user_file("results"), "reading_list_static.html")):
        return False
    rendered = _token_store_meta(language, "last_render_sig")
    return rendered == compute_render_signature(parse_analysis_args(args[1:]))


def journey_check(args, language):
    """`journey_is_current`, for a caller that must write nothing (surasura-cli `status`, P1.2): the same question
    asked of the same signature — True, False, or None when it can't tell — with every store opened `mode=ro`, the
    disk never synced into the library store, its helper never started and nothing recorded. The window keeps its own
    call (which syncs first).

    None also while the library store holds a change from disk it hasn't synced yet (a file dropped in since): only
    a sync can tell, and this check never syncs. It stats every library file, as the window's check does."""
    try:
        from app.path_utils import get_user_file

        schedule = None
        ls = _library_store()
        if ls is not None:
            mode, schedule, _versions, pending = ls.read_only_view(language, get_data_path(language),
                                                                   get_user_files_path(language))
            if mode == "unknown" or pending:
                return None
        found = resolve_found_files(language, verbose=False, schedule=schedule, read_store=False, missing=True)
        if not found:
            return None
        sig = compute_run_signature(language, found, parse_analysis_args(args[1:]), aside=aside_files(language, schedule))
        if not sig:
            return None
        results_dir = get_user_file("results")
        if not all(os.path.exists(os.path.join(results_dir, name)) for name in
                   ("priority_learning_list.csv", "progressive_learning_list.csv", "word_stats.json")):
            return False
        stamp = read_run_stamp(results_dir)
        return (bool(stamp) and _token_store_meta(language, "last_run_signature") == stamp
                and drawn_as_now(language, results_dir, sig, read_only=True)
                and _plan_kept(language, stamp, results_dir))
    except Exception:
        return None


def _plan_kept(language, sig, results_dir):
    """The analyzer's own reuse gate, asked as the window and the command line ask it: a run is current only with its
    plan file (E1.2-1). On the 3.0 line every Generate writes the plan ("every Generate from 3.0"; E1.1 04 §5: with the
    automation off too), so this always asks; 2.x asks only while the fast re-plan's preview is on."""
    return _plan_is_this_runs(sig, results_dir)


def _token_store_meta(language, key):
    """A value the language's token store keeps in its meta table, as written (`Store.set_meta`), read through a
    `mode=ro` connection (`token_index.read_meta_text`) — None when there is no store, no such value, or a store of
    another schema (read as not built: SKEW-READERS). Never writes, never raises."""
    from app import token_index as _ti
    return _ti.read_meta_text(language, key)


def compute_run_signature(language, found_files, args, order_free=False, aside=()):
    """The run-signature: a filesystem fingerprint of everything that affects the analysis OUTPUT
    (content files + their order/weights, known words, ignore/blacklist/graduated lists, frequency
    lists, the analysis-affecting settings, the analysis-affecting args, and the engine version).
    Presentation (the page's looks / app-mode) is deliberately excluded. Returns the
    sha256 hex or None. SHARED by main() (decide the skip) and the dashboard (decide, in-process,
    whether Generate can just reopen the existing report without spawning the analyzer).

    `order_free`: the plan file's form (`signature_digest`) — the same library in any order has one. `aside`: the
    library's set-aside files (`aside_files`), the "reference" part."""
    return signature_digest(run_signature_parts(language, found_files, args, aside), order_free)


# One set-aside file (`aside_files`), read by name, never unpacked: a lane that adds a field (F7's finish rank) can't
# shift one into another's place.
AsideFile = namedtuple("AsideFile", "path source_type watched rank")


def aside_files(language, schedule):
    """W-1: the library's set-aside files (`library_store.sets_aside`) — Finished (W-1b), and watched episodes while
    *Keep studying watched episodes* is off — from a
    schedule read with them (`Store.schedule(with_aside=True)`, `read_only_schedule(with_aside=True)`, in the same
    transaction as the list), for the run signature's "reference" and "finished" parts. Never counted, their text is
    the name tables' evidence, 例文's sentences and example sentences (F7), so they are part of what a run reads. []
    with none (JSON mode, no store).

    -> [AsideFile(path, source_type, watched, rank)]: `source_type` as a run reads a counted file's (`_source_typer`),
    so a set-aside file signs as it did while it counted — its digest is the one its plan line holds (Haya-W);
    `watched`: a watched episode set aside, not Finished; `rank` (F7): its place as a sentence source, 0 first — the watched episodes set
    aside, then Finished, the newest finished first."""
    ls = _library_store()
    if ls is None or not schedule:
        return []
    data_dir = get_data_path(language)
    typer = _source_typer()
    out, finished, watched = [], [], []
    for n, entry in enumerate(schedule.get(ls.ASIDE) or ()):
        rel = str(entry.get("physical_path") or "")
        if rel.startswith("./"):
            rel = rel[2:]
        path = os.path.join(data_dir, rel)
        is_watched = "finished_at" not in entry
        out.append(AsideFile(path, typer(path, entry.get("source_type")), is_watched, None))
        if is_watched:
            watched.append((path, n))
        else:
            finished.append((str(entry["finished_at"] or ""), n))
    # F7: what the learner has watched is a sentence source, the most recent first among equally easy sentences — its
    # rank: a watched episode set aside first (the one being studied now; the store keeps no time it was watched, so
    # by path among them: Sonic 2026-11-06, the lead's ruling), then Finished, the newest finished first (a tie, one
    # finish of a whole show, the later in Finished's own order first; *Earlier* last). One rank each, 0 the first.
    ranked = [n for _path, n in sorted(watched)] + [n for _at, n in sorted(finished, reverse=True)]
    for rank, n in enumerate(ranked):
        out[n] = out[n]._replace(rank=rank)
    return out


# The run signature's digest: one encoder and one rule, the analyzer's and the fast re-plan's (app/plan_rules.py).
_SIGNATURE_ENCODER = plan_rules.SIGNATURE_ENCODER
signature_digest = plan_rules.signature_digest


def settings_signature(settings, language):
    """The run signature's `settings` part (`run_signature_parts`) for `settings` (settings.json as the run reads
    it: `settings_manager.load_settings()`): every key a run reads, as one JSON string. Pure (the dict handed in is
    never changed), so a caller can sign a settings dict that differs from the file by one key (Connect's level
    look, P3.3: which band the plan was cut at)."""
    _NON_ANALYSIS_SETTINGS = {
        "theme", "open_app_mode",
        "known_score",                  # COMPREHENSION-1: which score the window and the journey paint (both counted)
        "zen_limit",                    # Zen's size (retired with Zen, J-RETIRE): an older settings.json still holds it
        "words_per_day", "show_words_per_day",
        "open_count", "skipped_version", "failed_update_version",
        "source_display",   # badge rendering only — re-renders (see compute_render_signature)
        "word_search_enabled", "word_search_category",   # lookup button — same, re-render only
        "line_player",                  # the journey's line player: the render's work and data only
        "sentence_dictionary_source",   # the sentence dictionary export's own choice — no run
        "index_pool_workers",           # how many processes tokenize: speed only, the same tokens (W1.3)
        "use_every_core",               # K5 C4: how many cores the pools take — speed only
        "app_theme", "text_size",       # the 3.0 window's look (W2.1): no run or report reads them
        "app_motion",                   # the 3.0 window's motion (M2.1): no run or report reads it
        "journey_settle_s", "journey_settle_battery_s",   # when the background Generate starts (E3.2)
        # journey v3's page settings (J-SET): looks applied in the page, and *Meanings*, the render's (never a run's)
        "journey_pitch", "journey_word_size", "journey_sentence_size", "journey_keys", "journey_first_meeting",
        "journey_meanings", "journey_focus_desk",
        "journey_word_worth",           # *How often it comes up* (J-WORTH): a look, applied in the page
        "meaning_size",                 # *Meaning size* (DEF-SIZE): a look, applied where meanings are drawn
        # Connect's switch and the New arrivals placing rules: where an item lands, never what a run counts
        "connect_enabled", "placing_rules",
        # Anki sync config: what it WRITES (KnownWord.json) is already in known_sig; the deck
        # and field picks themselves must not force a re-analysis on every click.
        "anki_connect_url", "anki_sync_auto", "anki_sync_decks", "anki_sync_fields",
        "anki_sync_include_suspended", "anki_backlog_on_generate", "anki_auto_generate",
        # Connect's mine path: what `pick` sends Anki Miner, never what a run counts
        "connect_mine_words", "connect_send_grammar", "connect_anki_miner_path", "connect_anki_miner_profile",
        "connect_every_word",           # Cards for every new word (Kantan-MO): what Connect mines, never a run
        "connect_sentence_dial",        # the sentence dial (Kantan-SD): which line a card is cut from, never a run
        "study_order",                  # the study order (Kantan-MO): the journey's opening list — re-render only
        "connect_open_anki",            # when Surasura starts Anki for you (P2.3): never what a run counts
        "covers_download",              # Show covers (the setup wizard, G1.2-19): a cover's fetch, never a run
        "subs_with_hato",               # Michi-NS: hato finds the waiting videos' subtitles (NS-2), never a run
        "subs_with_hato_zh",            # Zh-H: the same yes for the Chinese library, never a run
        "paused",                       # Mado-PZ: the circles paused at the bar (what runs by itself), never a run
        "best_next_view",               # WL-5: *Best to mine next*'s switch (Whole show · Next 2 hours), the window's
        "open_video", "open_video_program", "open_book", "open_book_program",   # what ▶ opens a file with: never a run
        "finish_cards",                 # When you finish something: its cards' choice (D14), never a run
        "practice_keep_rounds",         # A6: the practice server keeps its rounds, never a run
        "piyo_phone",                   # Piyo on the phone: its listener, never a run
        "ukai_auto_record", "ukai_youtube_add",     # 鵜 Ukai's options, Surasura's say (UKAI-YT-AUTO): never a run
        "ukai_badge", "ukai_auto_record_at", "ukai_youtube_add_at", "ukai_badge_at",   # UKAI-SYNC-2WAY: never a run
        "ukai_short_watch_minutes",     # Y4: an auto-added YouTube video's short watch (UKAI-YT-AUTO), never a run
        "ukai_watch_first",             # UKAI-WATCH-FIRST: a ▶-studied video finished → ✓ Done + its cards first, no run
        "ukai_chosen",                  # UKAI-SETUP: *Add Ukai to your browser* pressed (the door listens), no run
        "setup_seen",                   # the setup pages seen (the setup wizard, WZ-8): never a run
        "setup_passed",                 # the setup pages saved before setup finished (IK2-2): never a run
        "hints_seen",                   # W-1: the window's one-time hints shown, each per library: never a run
        "card_sound_days",              # Card sound's due window (VOICE-SETUP): which cards get AI audio, no run
        "connect_backlog_cap",          # how many cards Connect keeps waiting (P2.4): never what a run counts
        "connect_prestudied_only",      # PRESTUDIED-MINE: which episodes Connect mines, never what a run counts
        "known_from_anki",              # P2.4: what it adds lands in KnownWord.json (known_sig), not as a key
        "known_from_anki_chosen",       # Kantan-B3: whether those states are the learner's pick, never a run
        "sentence_length_chosen",       # E-LENGTH: whether *Length* is the learner's pick; the pair is hashed
        "loop_ignore_flag",             # Mado-LT: the loop's Ignore / Swap flags: what they move is in the lists
        "loop_swap_flag",
        "swap_in_place_chosen",         # FS-2: whether *Swap gives* is the learner's pick, never a run
        "swap_in_place",                # FS-1: Swap rewrites a card in place or makes a new one, never a run
        "swap_not_ours",                # SWAP-ASK: the same for a card Surasura didn't make, never a run
        "connect_video_folders",        # P2.5: where Connect looks for a moved video, never what a run counts
        "connect_trust_timing",         # P-LF-9: whether Connect mines an episode nothing can time, never a run
        "connect_spot_every_episode",   # Michi-T1: when Connect hears a timed video's audio, never a run
        "connect_zh_word_audio",        # Zh-C: Chinese cards' word audio from Google, never what a run counts
        "connect_clip_cuts", "connect_low_priority",    # Michi-LP: how hard Anki Miner works, never a run
        "connect_card_pace",            # SETTINGS-PASS: *While cards are made*, the two above as one, never a run
        "only_i_plus_one",              # SETTINGS-PASS: *Only i+1 sentences* retired, read as off (`run_args`)
        # The sync rule's minute (E1.1 04 §3, S4; shared with Connect): when Anki is asked to sync, never a run
        "anki_sync_delay_min",
        # Optional-module switches that change what the app SHOWS, never what a run computes.
        # (`enable_youtube_preview` joined them at ENGINE_REVISION 11: every run now writes the
        # library_frequency.json it used to switch on. Retired with the YouTube preview, PREVIEW-RETIRE 3.0.28: out
        # of every default, kept here so a settings.json that still holds it — either value — signs the same run.)
        "hide_satoru", "enable_youtube_transcripts", "youtube_risk_acknowledged",
        "bilibili_cookies", "bilibili_risk_acknowledged",      # BILIBILI: the downloader's sign-in, never a run
        "youtube_hear_auto",            # Michi-YT3: a video heard before it comes in — a run reads the files, not it
        "youtube_line_sound",           # LINE-SOUND: the journey's ▶ on a YouTube line — no line of a list rests on it
        "enable_youtube_preview", "enable_koe", "enable_junban", "enable_reels", "enable_irodori",
        # The app's own and the importers': telemetry, automatic updates, the welcome guide, the
        # EPUB importer's part size and how a book is split, the Content Manager's "Add Words on 'Graduate'". No run
        # reads them.
        "telemetry_enabled", "auto_update_enabled", "update_check_enabled", "onboarding_completed", "split_length", "split_books_by",
        "update_test_versions",         # BETA-CHANNEL: 🧪 test versions offered by the update check, never a run
        "add_graduated_words",
        # Rarity or coverage: a run reads neither key, only the --target-coverage the dashboard
        # passes in coverage mode — in the args below.
        "strategy", "target_coverage",
        # A language's own choice and Coverage target (WHITELIST Q7): the same — run_args turns them into the args
        # (`settings_manager.picks`, `coverage_target`).
        "strategy_by_language", "target_coverage_by_language",
        # Coverage %'s target by sentences (COVERAGE-SENT): the args carry it (`settings_manager.sentence_target`); the
        # move's record is state the run reads only to decide the move, which its args sign (`coverage_move`)
        "sentence_target", "sentence_target_by_language", "coverage_moved",
        "whole_words_known",            # state: the words marked known once (`services.new_words`): KnownWord.json signs them
        # Retired: ChineseTokenizer ignores it. A window that saved every default kept writing it
        # back, and each such save cost a full re-analysis.
        "reinforce_segmentation",
    }
    # The optional modules' own tunables. The Junban panel saves its deck, order and touch-ups
    # on every change, and hashing them made each of those clicks cost a full re-analysis.
    _NON_ANALYSIS_PREFIXES = ("junban_", "koe_", "reels_", "irodori_")
    # The logic keys no run reads: the tooltip delay and the EPUB importer's split; and the report's
    # own — "Show 'Target Met' inline", "Hide Audio Button", the page size and the ✦ / ⚖ thresholds —
    # which compute_render_signature holds instead (a re-render, never a re-analysis).
    _NON_ANALYSIS_LOGIC = {"gui", "importer",
                           "inline_completed_files", "hide_audio_button", "chunk_size", "priority_markers",
                           "automation"}     # D29's switch (3.0): what runs by itself, never what a run reads
    _UNREAD_CONTEXT = {"search_range", "max_extra", "min_words"}   # no code reads them
    _UNREAD_SELECTION = {"chars_per_minute"}   # the level's readout alone (HOURS-REAL): no run reads it
    # Read by a Japanese run only (measured: flipping any of them leaves every output of a Chinese
    # run byte for byte the same; the one-character rule's --include-single-chars too, in the args).
    _JAPANESE_ONLY_LOGIC = {"paren_readings", "names_katakana", "names_recurring", "names_kanji",
                            "names_work_terms", "phrases_and_titles", "pronoun_bases", "phrase_rows",
                            "sentence_sources_spoken"}
    _CHINESE_ONLY_LOGIC = {"names_zh_terms"}       # (NAMES-ZH-1; ignore_names reads both languages since then)
    _sj = dict(settings)
    for _k in _NON_ANALYSIS_SETTINGS:
        _sj.pop(_k, None)
    for _k in [k for k in _sj if k.startswith(_NON_ANALYSIS_PREFIXES)]:
        _sj.pop(_k, None)
    _logic = {k: v for k, v in _sj.get("logic", {}).items() if k not in _NON_ANALYSIS_LOGIC}
    if isinstance(_logic.get("context"), dict):
        _logic["context"] = {k: v for k, v in _logic["context"].items() if k not in _UNREAD_CONTEXT}
    if isinstance(_logic.get("selection"), dict):
        _logic["selection"] = {k: v for k, v in _logic["selection"].items() if k not in _UNREAD_SELECTION}
    # Each language's own: its sentence ends, never the other's; the Chinese script only for
    # Chinese (a Japanese run's args carry no script), the Japanese-only switches only for Japanese.
    if isinstance(_logic.get("sentence_boundaries"), dict):
        _logic["sentence_boundaries"] = {language: _logic["sentence_boundaries"].get(language)}
    # *Sentences from* (SOURCE-PREF) signs only the lines that select (`sentence_score.lines_of`: a Normal or unknown
    # line changes no output), and *Spoken words count double* only while it is on beside one: at their defaults the
    # run is the one it was before either existed
    from app.sentence_score import lines_of
    _lines = lines_of(_logic.get("sentence_sources"))
    if _lines:
        _logic["sentence_sources"] = _lines
    else:
        _logic.pop("sentence_sources", None)
    if not _lines or _logic.get("sentence_sources_spoken") is not True:
        _logic.pop("sentence_sources_spoken", None)
    # *Spoilers* (SPOILER-SAFE) signs only while it filters: at Allowed (or a value it doesn't know) the run is the one
    # it was before the setting existed
    from app.connect.sentences import spoilers_of, ALLOWED
    if spoilers_of({"logic": _logic}) == ALLOWED:
        _logic.pop("spoilers", None)
    if language == "zh":
        _sj.pop("exclude_single", None)
        for _k in _JAPANESE_ONLY_LOGIC:
            _logic.pop(_k, None)
    else:
        _sj.pop("zh_script", None)
        for _k in _CHINESE_ONLY_LOGIC:
            _logic.pop(_k, None)
    _sj["logic"] = _logic
    return json.dumps(_without_comments(_sj), sort_keys=True, ensure_ascii=False)


def run_signature_parts(language, found_files, args, aside=(), settings=None):
    """What the run signature hashes (`compute_run_signature`), a dict; None when it can't be
    read. `settings`: the run's one read (`settings_manager.loaded`; None: read here, once). `aside`: the set-aside files (`aside_files`) — "reference", each file's own digest (`plan_rules.file_digest`,
    as "files" are told apart), sorted: a watched mark, its Undo, *Keep studying watched episodes* flipped or a
    set-aside file edited moves it, so Generate runs (never skips) (W-1); the fast re-plan re-plans at once a counted
    file set aside — a watched mark, a finish (Haya-W, Haya-FN: `plan_engine._only_joined`) — and asks for a Generate
    first for the rest."""
    try:
        from app import token_index as _token_index
        user_files_dir = get_user_files_path(language)
        known_file = os.path.join(user_files_dir, "KnownWord.json")
        ignore_list_file = os.path.join(user_files_dir, "IgnoreList.txt")
        black_list_file = os.path.join(user_files_dir, "Blacklist.txt")
        graduated_list_file = os.path.join(user_files_dir, "GraduatedList.txt")
        # *Your word list* (WL-2): signed only while it selects — beside the lists, and a flag in the args — so a
        # level or coverage run signs exactly as before; an edit to the list is a new run.
        selecting_list = word_list_file(language, args)
        # getattr: an args namespace built by hand (a test, an older caller) predates --zh-script,
        # and an AttributeError here would silently return None and disable the skip.
        script = zh_script.effective(language, getattr(args, "zh_script", "asis"))
        known_sig = _token_index.known_signature(known_file, script)       # stat only
        available_freq_lists = discover_yomitan_frequency_lists(user_files_dir, language)  # paths only

        # G7: a folder holding LISTED_STATS files or more gives their stats from one os.scandir listing
        # (`library_store._listed_stats`, as the store's Add and the disk sync read them), not one os.stat each; a
        # closed file's listed st_mtime and st_size are os.stat's (one still being written may lag until it closes, as
        # in the sync). Fewer files a folder (a listing costs more than a stat or two), or a path the listing doesn't
        # hold (gone, spelled otherwise, a folder that can't be listed): os.stat, as before. Listed afresh at every
        # call, never kept across checks: an edit between two checks is seen by the second. Kept per path is only the
        # [st_mtime, st_size] the signature holds anyway (handed out once); a folder's listing is let go once it's
        # read, so a big window process gains no objects for its collector to walk.
        _by_folder = {}
        for p in ([fp for (fp, _l, _w, _st) in found_files] + [ignore_list_file, black_list_file, graduated_list_file]
                  + list(available_freq_lists.values()) + [a.path for a in aside]):
            _by_folder.setdefault(os.path.dirname(p), []).append(p)
        _listed = {}
        try:
            from app.library_store import LISTED_STATS, _listed_stats
            for _folder, _paths in _by_folder.items():
                if len(_paths) >= LISTED_STATS:
                    _stats = _listed_stats(_folder, [os.path.basename(p) for p in _paths])
                    for p in _paths:
                        _st = _stats.get(os.path.basename(p))
                        if _st is not None:
                            _listed[p] = [_st.st_mtime, _st.st_size]
        except Exception:                         # no store module: every path stat'ed, as before
            _listed = {}

        def _fsig(p):
            _sig = _listed.pop(p, None)           # once: a path signed twice is stat'ed the second time
            if _sig is not None:
                return _sig
            try:
                _st = os.stat(p)
                return [_st.st_mtime, _st.st_size]
            except OSError:
                return None

        _settings_for_sig, _settings = "", {}
        try:
            # The settings as the run reads them (load_settings: the defaults filled in, a saved value
            # always winning). A key written at its default and one left out are then the same
            # settings, as they are to the run: an update's first start, which writes the new defaults
            # into the file, and a window that saves every default re-analyze nothing.
            _settings = settings_manager.loaded(settings)
            _settings_for_sig = settings_signature(_settings, language)
        except Exception:
            pass

        from app import __version__ as _app_version
        _sig_parts = {
            "files": [[fp, _fsig(fp), _l, _w, _st] for (fp, _l, _w, _st) in found_files],
            "known": known_sig,
            "lists": [_fsig(p) for p in (ignore_list_file, black_list_file, graduated_list_file)]
                     + ([_fsig(selecting_list)] if selecting_list else []),
            "freq": sorted([_fsig(p) for p in available_freq_lists.values()]),
            "settings": _settings_for_sig,
            "args": [args.language, args.min_freq, args.target_coverage, args.only_i_plus_one,
                     args.ensure_audio_example,
                     # The one-character rule is Japanese only (skip_singles in main()).
                     args.include_single_chars and language != "zh", args.exclude_freq_one, args.reinforce,
                     args.context_min, args.context_max, args.max_contexts, script]
                    + (["word_list"] if selecting_list else [])
                    # COVERAGE-SENT: Coverage %'s order, and a word target being moved over (`coverage_move`)
                    + ([getattr(args, "coverage_order", "priority"), getattr(args, "coverage_move", None)]
                       if args.target_coverage > 0 else []),
            "engine": f"{_app_version}|schema{_token_index.SCHEMA_VERSION}|rev{ENGINE_REVISION}",
            "debug_word_stats": bool(os.environ.get("SURASURA_DEBUG_WORD_STATS")),
        }
        if aside:
            # W-1: the set-aside files, a part of its own present only then, so a library with none signs as before.
            # Each as the "files" part signs it (Haya-W: `aside_files`' type), so a counted file set aside keeps its
            # digest and the plan's line for it is found again; Finished ↔ watched moves no counted file here (F7: their ranks below).
            digests = [plan_rules.file_digest([a.path, _fsig(a.path), None, None, a.source_type]) for a in aside]
            _sig_parts["reference"] = sorted(digests)
            # F7: the set-aside files in the order they rank as sentence sources (watched, then Finished newest
            # first): example sentences follow it, so another order is another run. Present only with set-aside files.
            ranked = sorted((a.rank, d) for a, d in zip(aside, digests) if a.rank is not None)
            if ranked:
                _sig_parts["finished"] = [d for _rank, d in ranked]
        # Q4-3: with Automatic rarity on, the band the library's store remembers helps pick the list (the second
        # threshold): a part of its own, present only then, so no other library's signature moves.
        try:
            _auto_on = ((_settings.get("logic") or {}).get("selection") or {}).get("auto") is True
        except Exception:
            _auto_on = False
        if _auto_on:
            try:
                from app import library_store as _library_store
                _sig_parts["auto_band"] = _library_store.read_auto_band(language, get_data_path(language))
            except Exception:                     # no store to ask (refused, a path error): nothing remembered
                _sig_parts["auto_band"] = None
        return _sig_parts
    except Exception as e:
        print(f"Warning: could not compute run signature: {e}")
        return None


def _without_comments(value):
    """`value` without its "_comment" keys, at any depth: notes to the reader of settings.json, which no code reads."""
    if isinstance(value, dict):
        return {k: _without_comments(v) for k, v in value.items() if k != "_comment"}
    return value


_READ_NOW = object()     # compute_render_signature's `made` left out: Connect's record read now


def compute_render_signature(args, marks=None, made=_READ_NOW, settings=None):
    """Fingerprint of everything that changes the RENDERED report but NOT the analysis, so those
    changes re-render instead of re-analyzing. SHARED with the dashboard's fast path so the two can
    never disagree about whether the existing report is still correct.

    Anything the journey's render reads belongs here (J-CUT: only what the v3 page's render reads; its looks are
    applied in the page and read back through the door, J-SET's LOOKS). The page is v3's for every look (J-RETIRE): no
    theme, no Zen and none of the old page's options are in it.

    `--app-mode` is deliberately excluded: it changes only HOW the browser opens the report, not a
    byte of its contents, so toggling it reopens the existing file instead of re-rendering.

    `marks`: the journey's stones as the report was drawn from them (`generate_static_html`'s return, through
    `signed_render`); None reads them now (`journey_marks`: the check before a run, the fast paths). `made`: Connect's
    record as it was read before the report was drawn (`_made_fingerprint`, F-6 — signed with that, never read again:
    a card recorded mid-draw is the next press's re-render); left out, read now. `settings`: a run's one read of
    settings.json (ONE-READ); None reads it now."""
    try:
        _s = settings_manager.loaded(settings)      # a run's one read (ONE-READ), else read now
    except Exception:
        _s = {}
    _logic = _s.get("logic") if isinstance(_s.get("logic"), dict) else {}
    _markers = _logic.get("priority_markers")
    _language = getattr(args, "language", "ja")
    # Anki's labels (WP-B8, F-6), read by both pages: the switch, and only while it is on, the backlog, Junban's answers
    # and Connect's record
    _backlog_on = bool(_s.get("anki_backlog_on_generate", True))
    _anki = [_backlog_on,
             _backlog_fingerprint(_language) if _backlog_on else None,
             _backlog_fingerprint(_language, "junban_pairs.json") if _backlog_on else None,
             (_made_fingerprint(_language) if made is _READ_NOW else made) if _backlog_on else None]
    _markers = {k: v for k, v in _markers.items() if k != "_comment"} if isinstance(_markers, dict) else _markers
    # Only what the v3 render reads — ⌕'s switch and category among them (the page's head). Its looks (the theme, the
    # source's display and J-SET's) are applied in the page and read back through the door, and the old page's options
    # (words a day, the study order's tab, Speech, the page size, its two switches) are read by no part of it, so a
    # change of one draws nothing (the Redraw rule). "journey v3" first: no older page's signature ever matches it.
    from app.services import journey_settings as _journey_settings
    _parts = ["journey v3", bool(_s.get("line_player", True)), _journey_settings.lookup_values(_s), *_anki, _markers]
    # The journey's stones (`_stones_fingerprint`): a stone with *Keep studying watched episodes* on, or a set-aside
    # episode moved between counted ones, changes no run input but the page shows it. A part only while a stone is on
    # the list, so a library with none keeps the signature it had.
    _stones = _stones_fingerprint(_language, marks)
    if _stones:
        _parts.append(_stones)
    _parts.append(_journey_fingerprint(_language, _s))
    return json.dumps(_parts)


def _journey_fingerprint(language, settings):
    """The v3 journey's render inputs no other part holds (journey v3 SPEC §7; the engine map's rule: what the report
    shows re-renders, never re-analyses): its own template folder (`templates/journey/`), *Meanings* (the one look the
    render reads: Yours is read only when it isn't English — the page's other looks are applied in the page, J-SET's
    LOOKS, and read back through the door), the learner's own dictionaries while Yours is asked (each one's id, time
    and size: `own_dicts.stamp`) and, in Japanese, their Kanjium copy (the pitch reads it first), and *Reading speed* (a
    book's hours in `journey_render.worth_table`, J-WORTH; the episode length is in the run signature), and the library's name (*Start over*: a new one). The meanings and kanji
    tables and unidic ship with the app: its version is in the run signature. Never raises."""
    try:
        from app import own_dicts
        from app.services import journey_settings
        meanings = journey_settings.page_value(settings, "journey_meanings")
        yours = [list(d) for d in own_dicts.stamp(own_dicts.chain())] if meanings != "en" else None
        kanjium = None
        if language == "ja":
            found = own_dicts.kanjium_path()
            if found:
                st = os.stat(found)
                kanjium = [st.st_size, st.st_mtime_ns]
        logic = settings.get("logic") if isinstance(settings.get("logic"), dict) else {}
        selection = logic.get("selection") if isinstance(logic.get("selection"), dict) else {}
        speed = selection.get("chars_per_minute", word_selection.DEFAULT_CHARS_PER_MINUTE)
        from app import library_store                    # (the page sends only to the library it names: `head.store`)
        name = library_store.library_name(language, get_data_path(language))
        return ["journey v3", _template_fingerprint(("journey",)), meanings, yours, kanjium, speed, name]
    except Exception:
        return "journey unreadable"


def journey_marks(language):
    """The journey's stones, read once from the library store (`library_store.read_watched_marks`): a list, None with
    no store, or `library_store.UNREAD` when it can't be read now (never raises)."""
    ls = _library_store()
    if ls is None:
        return None
    try:
        return ls.read_watched_marks(language, get_data_path(language))
    except Exception:
        return ls.UNREAD


def signed_render(args, drawn, written, made=_READ_NOW, settings=None):
    """The render signature a run records after drawing its report (`last_render_sig`): signed with the marks the
    report was drawn from (`drawn`, `generate_static_html`'s return), never read again — a mark landing mid-Generate is
    then the next press's re-render, never a report recorded as current that shows the wrong stones (S-1). "" (it
    matches no signature: the next press re-renders) when the report wasn't written or its marks couldn't be read."""
    if not written or isinstance(drawn, str):            # library_store.UNREAD
        return ""
    return compute_render_signature(args, marks=drawn, made=made, settings=settings)


def _stones_fingerprint(language, marks=None):
    """Short hash of the analysed tiers' watched items — each one's place in the library's order, path, tier, whether
    it counts, and its show and typed media (the page's shows: a part put in another show, or a show typed anew,
    re-draws them) — `marks` (`journey_marks`'; None: read now, in one
    read); None with no stone or no store, a part that matches nothing when they can't be read now (never raises)."""
    if marks is None:
        marks = journey_marks(language)
    if isinstance(marks, str):                           # library_store.UNREAD: never signed as current
        return "stones unread"
    if not marks:
        return None
    return hashlib.sha1(json.dumps([[n, rel, tier, counted, *show] for n, (rel, tier, watched, counted, *show)
                                    in enumerate(marks) if watched], ensure_ascii=False).encode("utf-8")).hexdigest()


def _backlog_fingerprint(language, name="anki_backlog.json"):
    """(mtime, size) of `User Files/<lang>/<name>` — the Anki backlog, or Junban's answers — or None
    when there is none."""
    try:
        st = os.stat(os.path.join(get_user_files_path(language), name))
        return [st.st_mtime, st.st_size]
    except (OSError, TypeError):
        return None


def _made_fingerprint(language):
    """Connect's record (`connect.library.made_fingerprint`) for Japanese, whose report labels Connect's cards on
    their rows; None for Chinese or without it (never raises)."""
    if language != "ja":
        return None
    try:
        from app.connect import library
        return library.made_fingerprint(language)
    except Exception:
        return None


def _template_fingerprint(names=("journey",)):
    """Short hash of the journey's templates — `("journey",)`: the v3 page's folder (every file in it, by name,
    sorted); a constant if they can't be read (never raises)."""
    h = hashlib.sha1()
    try:
        for name in names:
            path = get_resource(os.path.join("templates", name))
            for found in ([os.path.join(path, f) for f in sorted(os.listdir(path))] if os.path.isdir(path) else [path]):
                h.update(os.path.basename(found).encode("utf-8"))
                with open(found, "rb") as f:
                    h.update(f.read())
    except Exception:
        return "templates-unreadable"
    return h.hexdigest()[:12]


# --- Which run the files in results/ came from --------------------------------------------------- #
# results/ holds ONE set of outputs, shared by both languages, while each language keeps its own
# "last run signature" in its own token store. So after Generate in Japanese, then Chinese, then
# Japanese again with nothing changed, the Japanese signature still matched and the skip reopened
# the CHINESE results as the Japanese report. A completed run now also stamps results/ with its
# signature, and both skips (main() below, and the dashboard's in-process fast path) require the
# stamp to match too. When it doesn't, they simply run — exactly what happens today when anything
# changes. A stamp that is missing (results from before this existed) counts as a mismatch: one
# full run, then back to skipping.
RUN_STAMP_FILE = "run_signature.txt"
# F7: the journey redrawn from the plan after a plain move (`_redraw_from_plan`): {"plan": the plan's run signature,
# "run": the run signature of the order it was drawn for}. While it is there the outputs are that order's, not the
# stamp's run's: no reuse reads them as current (`redrawn_for`), and a Generate removes it before it writes.
REDRAW_FILE = "journey_redrawn.json"
REDRAW_STATS_FILE = "file_statistics.generated.json"   # the Generate's file statistics, in its order (a redraw's)


def drawn_for(results_dir):
    """The run signature the outputs in `results_dir` are now: the run stamp's, or — redrawn from the plan since (F7,
    `REDRAW_FILE`) — the order's it was redrawn for, while the marker names the stamp's plan; None when neither can be
    told (no stamp, a redraw stopped part-way, a marker of another plan). Never raises. At release 2 a Generate writes
    the marker too (its own run, its day): none is a journey Generated before that build — not today's (the lead's
    ruling, 2026-11-23), so None, and the keeper redraws it once (`journey.moved_state`)."""
    stamp = read_run_stamp(results_dir)
    marker = redrawn_for(results_dir)
    if marker is None:
        return stamp if plan_rules.SENTENCE_TABLE < 2 else None
    if plan_rules.SENTENCE_TABLE >= 2 and marker.get("day") != drawn_day():
        return None                         # release 2: drawn on an earlier day, redrawn once on a new day's first look
    return marker.get("run") if stamp and marker.get("plan") == stamp else None


def drawn_as_now(language, results_dir, run_signature, settings=None, read_only=False):
    """Are the outputs in `results_dir` what `run_signature` would draw now — its own, or redrawn from the plan for its
    order, today (`drawn_for`), and with the files *Spoilers* lets in now (`spoil_drawn`: a watched mark taken back moves
    no signature)? The one question of the window (`journey_is_current`), surasura-cli's status (`journey_check`) and
    the run's own reuse (`main`): they can't answer apart. `read_only`: as `spoil_drawn`'s. Never raises."""
    if not run_signature or drawn_for(results_dir) != run_signature:
        return False
    return plan_rules.SENTENCE_TABLE < 2 or spoil_drawn(language, redrawn_for(results_dir), settings, read_only)


def _drawn_another_day(results_dir, run_signature, language=None, settings=None):
    """Release 2: the outputs are this very run's (the stamp's, nothing moved) but drawn on an earlier day, or with no
    marker (ruling 4) — so a Generate with nothing changed redraws the journey from the plan (seconds) rather than
    reuse it as it was (SPEC § 7 rows 14, 36; decision 6); `generate --force` (SURASURA_FORCE_RUN) runs whole, as
    ever — or (`language` given) drawn with other files than *Spoilers* lets in now (`spoil_drawn`: a watched mark
    since). Never raises."""
    if (plan_rules.SENTENCE_TABLE < 2 or not run_signature or os.environ.get("SURASURA_FORCE_RUN")
            or read_run_stamp(results_dir) != run_signature):
        return False
    marker = redrawn_for(results_dir)
    return marker is None or (marker.get("plan") == run_signature and marker.get("run") == run_signature
                              and (marker.get("day") != drawn_day()
                                   or (language is not None and not spoil_drawn(language, marker, settings))))


def drawn_day():
    """Today, as the redraw marker names the day it was drawn for (release 2, SPEC § 7 row 36): the local date. A test
    run pins it (`SURASURA_TEST_DAY`, read only beside `SURASURA_TEST_ROOT`; tests/conftest.py): its Generates run in
    child processes, and one crossing midnight read a day the test's own look didn't (tests/FLAKES.md)."""
    if os.environ.get("SURASURA_TEST_ROOT") and os.environ.get("SURASURA_TEST_DAY"):
        return os.environ["SURASURA_TEST_DAY"]
    import datetime
    return datetime.date.today().isoformat()


def young_stamp(young):
    """The young words a draw weighed ({lemma: weight}, `connect.sentences.young_weights`) as the redraw marker names
    them (release 2, E-JOURNEY): a short digest of the words and their weights, order-free — None for none (no Anki,
    never synced, every card mature: the marker of before, no key). Weights to two decimals: today's come from whole
    days (twenty-firsts, all apart); one moving by the hour (a fractional day) would owe a redraw at every look."""
    rows = sorted((str(w), round(float(v), 2)) for w, v in (young or {}).items())
    if not rows:
        return None
    return hashlib.sha1(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def spoil_stamp(allowed):
    """The files *Spoilers* let a draw's lines come from (`connect.sentences.spoiler_files`) as the redraw marker names
    them (SPOILER-SAFE): a short digest, order-free — None at Allowed (every file: the marker of before, no key). A
    watched mark or un-mark moves it, so the journey drawn with the old set is owed a redraw from the plan."""
    global _SPOIL_LAST
    if allowed is None:
        return None
    last = _SPOIL_LAST
    if last[0] is allowed:          # (`spoiler_files` hands the same set while the store is unchanged: stamped once)
        return last[1]
    stamp = hashlib.sha1("\n".join(sorted(allowed)).encode("utf-8")).hexdigest()[:16]
    _SPOIL_LAST = (allowed, stamp)
    return stamp


_SPOIL_LAST = (None, None)          # (the set `spoil_stamp` stamped last, its stamp): every journey ask reads it


def spoil_drawn(language, marker, settings=None, read_only=False):
    """Was the journey (the redraw marker `marker`, or None) drawn with the files *Spoilers* lets in now? True at
    Allowed with no stamp in the marker (as before the setting); a failure to tell: False (a redraw, never a spoiler).
    `read_only`: the library store read `mode=ro` (`journey_check`: it opens none any other way)."""
    try:
        from app.connect import sentences as connect_sentences
        settings = settings_manager.loaded(settings)
        mode = connect_sentences.spoilers_of(settings)
        if mode == connect_sentences.ALLOWED:
            want = None
        elif read_only:
            from app import library_store
            with library_store.read_only_store(language, get_data_path(language), get_user_files_path(language)) as store:
                want = spoil_stamp(frozenset() if store is None else connect_sentences.spoiler_files(
                    language, connect_sentences.ai_voice(settings, language), mode, store))
        else:
            want = spoil_stamp(connect_sentences.spoiler_files(
                language, connect_sentences.ai_voice(settings, language), mode))
        return (marker or {}).get("spoil") == want
    except Exception:
        return False


def redrawn_for(results_dir):
    """The redraw marker in `results_dir` ({"plan", "run"}), or None (none, or unreadable). Never raises."""
    try:
        with open(os.path.join(results_dir, REDRAW_FILE), encoding="utf-8") as f:
            marker = json.load(f)
    except (OSError, ValueError):
        return None
    return marker if isinstance(marker, dict) else None


def _write_redraw_marker(plan_signature, run_signature, young=None, spoil=None):
    """The redraw marker, written whole (a temp file replaced): `run_signature` None while the redraw writes. `young`
    (release 2): the stamp of the young words the draw weighed (`ListSentences.young_at`), None for none; `spoil` the
    stamp of the files *Spoilers* let its lines come from (`ListSentences.spoil_at`), None at Allowed."""
    path = os.path.join(RESULTS_DIR, REDRAW_FILE)
    marker = {"plan": plan_signature, "run": run_signature}
    if plan_rules.SENTENCE_TABLE >= 2:
        marker["day"] = drawn_day()         # release 2: the remembered context fades by the day (`journey.moved_state`)
        if young is not None:
            marker["young"] = young         # ... and the young words it weighed: a sync since that changed them owes one
        if spoil is not None:
            marker["spoil"] = spoil         # ... and the files *Spoilers* let in: a watched mark since owes one
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(marker, f)
    os.replace(path + ".tmp", path)


def _forget_redraw(results_dir):
    for name in (REDRAW_FILE, REDRAW_STATS_FILE):
        try:
            os.remove(os.path.join(results_dir, name))
        except OSError:
            pass


def coverage_move(settings, language, results_dir, args):
    """COVERAGE-SENT's move (Sonic 12-09: "move over exactly"): the word target (1-100) of a learner already on Coverage
    %, when this Generate is `language`'s first by sentences — Coverage % chosen, the language's last plan a Coverage
    plan that counted words (written before `COVERAGE_SENTENCES_REV`), no sentence target of the language's own saved
    and none moved before (`settings_manager.coverage_move_open`) — else None. The run then works out the sentence %
    that word target's list gave and lists by it; `save_coverage_move` keeps it, so the move is never found again."""
    if args.target_coverage <= 0 or settings is None or settings_manager.picks(settings, language) != "coverage":
        return None
    if not settings_manager.coverage_move_open(settings, language):
        return None
    from app import plan_engine
    header = plan_engine.read_header(os.path.join(results_dir, PLAN_FILE), formats=(4, 5), whole=False)
    if not header or header.get("language") != language:
        return None
    old = header.get("target_coverage")
    found = re.search(r"\|rev(\d+)$", str(header.get("engine") or ""))
    if not (isinstance(old, (int, float)) and old > 0 and found and int(found.group(1)) < COVERAGE_SENTENCES_REV):
        return None
    return settings_manager.coverage_target(settings, language)


def moved_target(clear, total):
    """The sentence target a moved word target becomes: the % of sentences its list left clear, rounded down (62.6 →
    62: never more than the old target gave, so a met target stays met), 1-100."""
    return min(100, max(1, clear * 100 // total)) if total else None


def save_coverage_move(language, words, sentences):
    """The move kept (COVERAGE-SENT): `language`'s sentence target saved as `sentences`, and `coverage_moved` records
    [words, sentences] for the window's one-time note — each only where the file holds none for the language yet (a
    target the learner set meanwhile wins; a value that is no target is none). The settings lock's merge (`save_keys`'
    update): never over another save. True once written."""
    def update(on_file):
        own = on_file.get("sentence_target_by_language")
        own = dict(own) if isinstance(own, dict) else {}
        moved = on_file.get("coverage_moved")
        moved = dict(moved) if isinstance(moved, dict) else {}
        if not settings_manager.is_target(own.get(language)):     # (a hand-edited null or "abc" is no target)
            own[language] = sentences
        if moved.get(language) is None:
            moved[language] = [words, sentences]
        on_file["sentence_target_by_language"], on_file["coverage_moved"] = own, moved
    try:
        settings_manager.save_keys(update=update)
        if settings_manager.flush_keys(10):
            return True
        print("Warning: the moved Coverage % is still waiting to be saved: the next Generate moves it again.")
        return False
    except Exception as e:
        print(f"Warning: the moved Coverage % couldn't be saved ({e}): set it in Settings.")
        return False


def _moved_args(parts, sentences):
    """The run signature's args (`run_signature_parts`) as the run after a move signs them: the target `sentences`, no
    move (its last item, beside the order, when the target is above 0)."""
    parts = list(parts)
    parts[2], parts[-1] = sentences, None
    return parts


def cover_before(file_ks):
    """The library's share of sentences with no new word before the list (COVERAGE-SENT's readout): every file's
    *Known sentences* together, 0-1; 1 with none counted."""
    total = sum(k[0] for k in file_ks)
    return sum(k[1] for k in file_ks) / total if total else 1.0


def known_sentences_pct(ks):
    """*Known sentences* (COMPREHENSION-1) of a file's (sentences holding a counted word, those with no word left to
    learn, those one word away): the clear ones ÷ the sentences, % to two places as Coverage (%); 0 with none."""
    return round(100.0 * ks[1] / ks[0], 2) if ks and ks[0] else 0


def engine_id():
    """The running app's engine as the plan file's header names it (`"<version>|schema<N>|rev<N>"`): the plan
    writer's and the fast re-plan's check (`plan_engine.check`), one formula."""
    from app import __version__ as _app_version
    from app import token_index as _token_index
    return f"{_app_version}|schema{_token_index.SCHEMA_VERSION}|rev{ENGINE_REVISION}"


def read_run_stamp(results_dir):
    """The run signature that produced the outputs in `results_dir`, or None. Never raises."""
    try:
        with open(os.path.join(results_dir, RUN_STAMP_FILE), "r", encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def write_list(write, path):
    """a7: a list written whole or not at all — `write(temp)` writes it beside `path` (`write_rows`, a csv writer), then
    `os.replace`: a reader (New arrivals' worker, the journey's shadow compare, Connect) never reads half a list, only
    the last one or the new one. A reader holding the old one open (Windows refuses the replace) is waited for, tried
    every 50 ms for up to 10 s (a list is read in about a second); after that the temp is copied over it, as the list
    was written before. The temp never stays; one a killed run left is removed by the next write, once a minute old.
    Returns what `write` returned (`write_rows`' rows for the journey)."""
    import shutil
    tmp = f"{path}.{os.getpid()}.tmp"
    folder, name = os.path.split(path)
    for old in os.listdir(folder or "."):           # a run killed while writing left its temp: gone after a minute
        if old.startswith(name + ".") and old.endswith(".tmp") and old != os.path.basename(tmp):
            try:
                if time.time() - os.path.getmtime(os.path.join(folder, old)) > 60:
                    os.remove(os.path.join(folder, old))
            except OSError:
                pass
    try:
        wrote = write(tmp)
        deadline = time.monotonic() + 10.0
        while True:
            try:
                os.replace(tmp, path)
                return wrote
            except PermissionError:
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
        shutil.copyfile(tmp, path)
        return wrote
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _number_kind(kind):
    """"i" a whole-number type, "f" another real number's, None anything else (a bool, a str, None's)."""
    if kind is bool or not issubclass(kind, numbers.Real):
        return None
    return "i" if issubclass(kind, numbers.Integral) else "f"


def _csv_text(value):
    """A cell's text as the csv module writes it: a str as it is, None empty, a float its repr, anything else str()."""
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return repr(value) if isinstance(value, float) else str(value)


def _page_keep(args, priority):
    """`write_rows`' `keep` for a list this run's journey is drawn from (`journey_render._records`' columns: the
    priority list's words, or the progressive list's columns with its sentences), or None when no page is drawn."""
    if not getattr(args, "static", False):
        return None
    try:
        from app import journey_render
    except ImportError:
        return None                         # (the page reads the lists from the file, as before)
    return (journey_render.PRIORITY_COLUMNS, False) if priority else (journey_render.ROW_COLUMNS, True)


def write_rows(path, rows, columns=None, upto=None, keep=None):
    """E-WRITE: the one writer of the two lists (`OUTPUT_CSV`, `OUTPUT_PROGRESSIVE`) — the Generate's and the redraw's,
    with the standard library's csv: the bytes `pandas.DataFrame(rows).to_csv(path, index=False, encoding='utf-8-sig')`
    wrote (pandas was imported in both only for this, ~0.35 s a process). `columns`: the header (None: every row's keys
    in the order first met); a row's other keys are left out, a column it lacks is empty. `upto`: only the first `upto`
    rows are written (the coverage cut) — each column's kind is still read over all `rows`, as the frame was cut after
    it was made. A column of numbers with a gap or a float is pandas' float column: its whole numbers are written 3.0;
    a gap, None or NaN is empty everywhere. One pass over the cells for the kinds, one to write.
    `keep` (`_page_keep`: the journey's `(columns, contexts)`): the rows written are also handed back as the journey's
    reader would read them from this file (`journey_render._records`: each kept column's text as csv wrote it, a cell
    that repeats held once), so the page this run draws never reads back the lists it was just given. None without."""
    if columns is None:
        columns = list(dict.fromkeys(chain.from_iterable(rows)))
    floats, nans = set(), set()
    for column in columns:
        kinds = {type(row.get(column)) for row in rows}
        gap = type(None) in kinds
        kinds.discard(type(None))
        marks = {_number_kind(kind) for kind in kinds}
        if kinds and None not in marks and (gap or "f" in marks):
            floats.add(column)
        elif any(issubclass(kind, float) for kind in kinds):
            nans.add(column)                # (a NaN among a column's text is empty too)

    def _cell(column, value):
        if value is None:
            return ""
        if column in floats:
            return "" if value != value else repr(float(value))
        if column in nans and isinstance(value, float) and value != value:
            return ""
        return value                        # (csv writes str(value))

    kept = None
    if keep is not None:
        wanted, contexts = keep
        picks = [(n, name, name.startswith("Context ")) for n, name in enumerate(columns)
                 if name in wanted or (contexts and name.startswith(("Context ", "Src ")))]
        once = {}.setdefault
        kept = []
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, lineterminator=os.linesep)      # (pandas' line ends: the system's)
        writer.writerow(columns)
        for row in rows if upto is None else rows[:upto]:
            line = [_cell(column, row.get(column)) for column in columns]
            writer.writerow(line)
            if kept is not None and line:   # (an empty line is no row to the reader)
                kept.append({name: text if sentence else once(text, text)
                             for n, name, sentence in picks for text in (_csv_text(line[n]),)})
    return kept


def _set_run_stamp(results_dir, signature):
    """Record (or, with signature=None, forget) which run the outputs in `results_dir` belong to.
    Best-effort: a stamp that can't be written only costs one extra full run next time."""
    path = os.path.join(results_dir, RUN_STAMP_FILE)
    try:
        if signature:
            with open(path, "w", encoding="utf-8") as f:
                f.write(signature)
        elif os.path.exists(path):
            os.remove(path)
    except OSError as e:
        print(f"Warning: could not update the results stamp: {e}")


# results/ is written by one Generate at a time, across programs (P0.3 04 §2): the analyzer holds the `results` lock
# (`app/locks.py`) for its whole run — itself, the writer, so a parent killed meanwhile (surasura-cli's `generate`)
# never leaves a writer without the lock. Whoever starts it waits for the lock to be free first (the window on a
# worker, the command line with --wait); the analyzer waits this long more (SURASURA_RESULTS_WAIT, seconds, or
# "forever": the window's, which has already waited its turn and stops it by closing) for the moment between the two,
# then gives up with RESULTS_BUSY, nothing written. 75 (EX_TEMPFAIL), never 3: on Windows a native crash (abort) exits
# 3 too, and a crash must never read as "busy, try later".
RESULTS_WAIT = 10.0
RESULTS_BUSY = 75
LIBRARY_MISSING = 76        # an installed library that isn't there: nothing run, nothing made (S3.1 D3)


def _report_written(path, since):
    """Did the report generator write `path` (at or after `since`)? It says its own failures (a missing template, an
    unreadable list) and returns: the run's exit code reads them here."""
    try:
        if os.path.getmtime(path) >= since - 2:
            return True
    except OSError:
        pass
    print("Error: the report was not written (see the lines above).")
    return False


# --progress-json (W1.3; the window's spec 04 §4.2, P0.3 02 §2): the run's steps as JSON lines on stdout, ASCII-escaped
# and flushed — {"type":"progress","step":…,"done":…,"total":…} — then one {"type":"result",…} or {"type":"error",…},
# always last. The analyzer's own lines stay as they are; without the flag nothing here prints.
#
# A cancel: the window that started the run names a file in SURASURA_CANCEL_FILE and makes it to cancel. The run looks
# for it (a stat) at each step and before each file it tokenizes, and stops there as long as it hasn't reached *Writing
# your list* — nothing of results/ written but the stamp it dropped as it started — answering the `cancelled` error
# line (GENERATE_CANCELLED). From *Writing your list* on it finishes: each list is written whole (`write_list`, a7), but
# the outputs together are not one write, and only the run itself knows which step it is in (W1.3 adversary #6, #7). (Not stdin: on Windows a thread waiting on a pipe stalls
# the run's other calls on it.)
PROGRESS_STEPS = ("Reading your files", "Counting words", "Picking sentences", "Writing your list",
                  "Writing the journey")
WRITING_STEPS = ("Writing your list", "Writing the journey")
GENERATE_CANCELLED = 76
_PROGRESS = {"on": False, "ran": False, "drawn": False, "cancel_file": None, "writing": False}


class _GenerateCancelled(BaseException):
    """The window cancelled the run before it wrote anything (a BaseException: no `except Exception` swallows it)."""


def _progress_line(record):
    if _PROGRESS["on"]:
        print(json.dumps(record, ensure_ascii=True), flush=True)


def _cancel_point():
    """Stop here if the window asked, or has gone (its pipe closed: `child_io.parent_gone`, Haya-CL 3.0.17), and
    nothing is being written yet."""
    if _PROGRESS["writing"]:
        return
    if child_io.parent_gone() or (_PROGRESS["cancel_file"] and os.path.exists(_PROGRESS["cancel_file"])):
        raise _GenerateCancelled()


def _progress(step, done=None, total=None):
    if _PROGRESS["on"]:
        _cancel_point()
        if step in WRITING_STEPS:
            _PROGRESS["writing"] = True
        _progress_line({"type": "progress", "step": step, "done": done, "total": total})


def _cancellable(tokenize_file):
    """The reconcile's tokenizer with a cancel point before each file (--progress-json only)."""
    if not _PROGRESS["on"]:
        return tokenize_file

    def tokenize(path):
        _cancel_point()
        return tokenize_file(path)
    # A kept file, or a missing one read back from its kept text, is read through these (E2.2), each with its cancel
    # point. Never `pool_spec`: a pool's workers would pass no cancel point.
    for name in ("read_text", "tokenize_text"):
        inner = getattr(tokenize_file, name, None)
        if inner is not None:
            def step(*args, _inner=inner, **kwargs):
                _cancel_point()
                return _inner(*args, **kwargs)
            setattr(tokenize, name, step)
    return tokenize


def _reporting_progress(run):
    """The result or error line after the run, with --progress-json (outermost: the busy answer, a cancel and a crash
    too). Without the flag the run is untouched: an exception goes on as it always did."""
    import functools

    @functools.wraps(run)
    def wrapper(*args, **kwargs):
        on = "--progress-json" in sys.argv[1:]
        _PROGRESS.update(on=on, ran=False, drawn=False, writing=False,
                         cancel_file=(os.environ.get("SURASURA_CANCEL_FILE") or None) if on else None)
        if on:
            # Haya-CL 3.0.17: a window's child — a line to a window that has closed goes nowhere, never an OSError (from
            # source too: app_entry.py guards Surasura.exe's)
            child_io.guard_std_streams()
        try:
            code = run(*args, **kwargs)
        except _GenerateCancelled:
            _progress_line({"type": "error", "contract": 1, "ok": False, "code": "cancelled",
                            "message": "Generate was cancelled before your list was written."})
            return GENERATE_CANCELLED
        except BaseException as e:
            if not on:
                raise
            if isinstance(e, SystemExit):
                sys.stderr.flush()
                _progress_line({"type": "error", "contract": 1, "ok": False,
                                "code": "usage" if e.code not in (0, None) else "failed",
                                "message": "Generate's options weren't understood."})
                raise
            import traceback
            traceback.print_exc()                       # the traceback first: the error line is always last
            sys.stderr.flush()
            _progress_line({"type": "error", "contract": 1, "ok": False, "code": "failed",
                            "message": f"Generate stopped: {e}"})
            return 1
        if code == RESULTS_BUSY:
            _progress_line({"type": "error", "contract": 1, "ok": False, "code": "busy", "lock": "results",
                            "message": "Another Surasura program is writing your list; nothing was changed."})
        elif code:
            _progress_line({"type": "error", "contract": 1, "ok": False, "code": "partial",
                            "message": "Your list was written, but the report couldn't be."})
        else:
            record = {"type": "result", "contract": 1, "ok": True, "ran": _PROGRESS["ran"]}
            if not _PROGRESS["ran"]:
                record["skipped"] = "report only" if "--static-only" in sys.argv else "nothing changed"
                if _PROGRESS["drawn"]:
                    record["drawn"] = True              # (the analysis stood, the journey was drawn again)
            _progress_line(record)
        return code
    return wrapper


def _holding_results(run):
    """Run `run` holding the `results` lock; still held by another program after the wait -> RESULTS_BUSY."""
    import functools

    @functools.wraps(run)
    def wrapper(*args, **kwargs):
        from app import locks
        held = None
        if not locks.held_here("results"):
            raw = os.environ.get("SURASURA_RESULTS_WAIT", "")
            try:
                wait = None if raw == "forever" else float(raw or RESULTS_WAIT)
            except ValueError:
                wait = RESULTS_WAIT
            try:
                held = locks.take("results", "Generate", wait=wait, on_wait=lambda holder: print(
                    f"Waiting for {(holder or {}).get('verb') or 'another Generate'} to finish writing results/..."))
            except locks.Busy as e:
                verb = (e.holder or {}).get("verb") or "another Surasura program"
                print(f"Error: results/ is being written by {verb}; nothing was changed. Try again when it has finished.")
                return RESULTS_BUSY
            except Exception as e:
                print(f"Warning: the results lock can't be used ({e}); generating without it.")
        try:
            return run(*args, **kwargs)
        finally:
            if held is not None:
                held.release()
    return wrapper


def _one_library_handle(run):
    """Run `run` inside one library-store span (`library_store.held(role="analyzer")`, ONE-READ 4): the run's opens on
    its own thread — `prepare_library`, the indexer's lists, `record_analysed`, the "In Anki" fingerprint, the journey's
    render — are one handle, closed when the run ends (each opened its own: ~15 ms an open). The store's helper
    (`maintain`) and a thread the run starts (Connect's dates read ahead) keep their own. The names tables the run
    pinned (ONE-READ 5) are let go at its end: a later reader in this process looks for newer ones after
    `names.REFRESH`, as before."""
    import functools

    @functools.wraps(run)
    def wrapper(*args, **kwargs):
        try:
            ls = _library_store()
            if ls is None:
                return run(*args, **kwargs)
            with ls.held(role="analyzer"):
                return run(*args, **kwargs)
        finally:
            names.let_go_library_tables()   # the run's names tables (ONE-READ 5): kept, looked for again as before
    return wrapper


@_reporting_progress
@without_cycle_collection
@_holding_results
@_one_library_handle
def main():
    """The analyzer's run. Returns its exit code: None (0) when it finished, 1 when the report couldn't be written
    (results/ is complete; the next Generate re-renders it), RESULTS_BUSY when another program held results/,
    LIBRARY_MISSING when the installed library folder isn't there."""
    import sys

    # An installed library that isn't there (offline, unplugged, renamed) is never made again by a run (S3.1 D3): an
    # empty folder in its place would pass for the library from then on.
    if not library_available():
        print("Error: your library folder isn't available, so nothing was run. Reconnect it, or choose it again.")
        return LIBRARY_MISSING

    # --- VISUALIZER REMOVED ---
    # Legacy interactive visualizer logic removed.

    # --- STATIC ONLY MODE ---
    if "--static-only" in sys.argv:
        try:
            import static_html_generator
            print("\n---------------------------------------------------")
            print("Generating Static HTML (Skipping Analysis)...")
            static_html_generator.generate_static_html()
            return
        except ImportError:
            print("Error: static_html_generator.py not found.")
            return

    # --- ARGUMENT PARSING (shared parser so the dashboard reconstructs the identical args) ---
    args = parse_analysis_args()
    _report_failed = False      # the report couldn't be written: the run's exit code says so (1)

    global SKIP_SINGLE_CHARS, MIN_FREQ, SANITIZE_JA, ONLY_I_PLUS_ONE, ENSURE_AUDIO_EXAMPLE
    ONLY_I_PLUS_ONE = args.only_i_plus_one
    ENSURE_AUDIO_EXAMPLE = args.ensure_audio_example

    # Override logic settings if supplied
    if args.context_min is not None:
        if "context" not in LOGIC:
            LOGIC["context"] = {}
        LOGIC["context"]["min_chars"] = args.context_min
        print(f"Configuration: Context Min Length = {args.context_min}")
        
    if args.context_max is not None:
        if "context" not in LOGIC:
            LOGIC["context"] = {}
        LOGIC["context"]["preferred_max_chars"] = args.context_max
        print(f"Configuration: Context Max Length = {args.context_max}")
    
    # Logic: Default SKIP_SINGLE_CHARS is True. 
    # If --include-single-chars is present, set to False.
    if args.include_single_chars:
        SKIP_SINGLE_CHARS = False
        print("Configuration: Single character words INCLUDED.")
    else:
        SKIP_SINGLE_CHARS = True
        print("Configuration: Single character words SKIPPED (Default).")

    # Min Frequency Logic
    # NOTE: raw --min-freq is retired as the user-facing selector (replaced by density bands
    # below); it is kept ONLY as an explicit raw-count OVERRIDE for the CLI / tests / power users.
    # When passed (>0) it bypasses the bands entirely.
    if args.min_freq > 0:
        MIN_FREQ = args.min_freq
        print(f"Configuration: Raw min-freq override - words with count < {MIN_FREQ} EXCLUDED.")
    elif args.exclude_freq_one:
        # Backward compatibility
        MIN_FREQ = 1
        print("Configuration: Frequency < 1 words EXCLUDED (via flag).")
    else:
        MIN_FREQ = 0

    # Density-band selection config (used unless a raw --min-freq override or coverage mode is
    # active). Read from settings; the GUI band slider writes logic.selection.band.
    _sel = LOGIC.get("selection", {})
    SELECT_BAND = _sel.get("band", "occasional")
    SELECT_BANDS_PPM = _sel.get("bands_ppm") or word_selection.DEFAULT_BANDS_PPM
    SELECT_MIN_COUNT = _sel.get("min_count", word_selection.DEFAULT_MIN_COUNT)
    # Automatic rarity (logic.selection.auto, off by default): the band is picked at the cut below —
    # the commonest band with auto_max_words words or more — in place of SELECT_BAND.
    SELECT_AUTO = _sel.get("auto") is True
    SELECT_AUTO_MAX_WORDS = _sel.get("auto_max_words", word_selection.DEFAULT_AUTO_MAX_WORDS)

    language = args.language
    print(f"Configuration: Target Language = {language}")

    # Japanese Unidic lemmas carry a gloss suffix (e.g. テスト-test); always strip it for JA so
    # lemmas match the (clean) frequency lists and a word never splits into -suffix variants.
    SANITIZE_JA = (language == 'ja')
    print(f"Configuration: Japanese term sanitization = {SANITIZE_JA}")

    # Chinese script (`zh_script`): content, known words, lists and frequency lists are all read in
    # this ONE script. "asis" for Japanese and for anyone who never set it — today's exact behaviour.
    script = zh_script.effective(language, args.zh_script)

    # Japanese one-character words follow the dictionary rule (§ One-character words, above): only one-kanji dictionary
    # words are listed, where they stand on their own, and nothing else of one character counts. In Chinese most
    # high-frequency words ARE single characters — never skip them for zh.
    skip_singles = SKIP_SINGLE_CHARS and language == 'ja'

    def _never(lr):
        """A one-character word the list can never offer (the rule on): no use, example or unknown anywhere."""
        return skip_singles and single_kind(lr) == 1

    print(f"\nLoading resources...")
    
    # The run's settings, read once here at its start and handed to every step that reads them (ONE-READ): fresh, so a
    # change between two runs made in one process is seen — never LOGIC, the import's copy. None (unreadable): each
    # step reads them itself, as before.
    try:
        _settings = settings_manager.load_settings()
    except Exception:
        _settings = None

    # Resolve Paths based on Language
    data_dir = get_data_path(language)
    user_files_dir = get_user_files_path(language)
    known_file = os.path.join(user_files_dir, "KnownWord.json")

    # *Your word list* (WHITELIST WL-2): with --word-list and this language's list file, the list's words are the rows
    # in place of the level's (`_list_rows`, matched after the aggregation); the floor stays for the word rules alone
    # (compounds too rare, LearningView), its band the hand-picked one: Automatic doesn't apply.
    _list_entries = _list_aliases = None
    _list_path = word_list_file(language, args)
    if args.word_list and _list_path is None:
        print(f"Configuration: no word list for '{language}': the level chooses the words.")
    elif _list_path is not None:
        from app import word_list as _word_list
        try:
            _list_entries = _word_list.read(_list_path, language, script)
        except (OSError, ValueError, csv.Error) as e:      # (csv.Error: a CSV list's cell over the field limit)
            # Never the level's list under a word list's signature: nothing is run, and the next Generate tries again.
            print(f"Error: your word list couldn't be read ({e}). Nothing was run.")
            return 1
        _list_aliases = _word_list.kana_words(_list_entries, language)
        _list_reached = _word_list.reach(_list_entries, language, _list_aliases)
        print(f"Configuration: words chosen by your word list ({len(_list_entries)} entries).")

    # Open the persistent SQLite token store (known-words cache, delta reconcile, run-signature).
    from app import token_index as _token_index
    try:
        _store = _token_index.open_store(language)
    except Exception as e:
        print(f"Warning: could not open token store: {e}")
        _store = None

    # --- SIGNATURE INPUTS ONLY (cheap: file stats + paths, NO file content) ---
    # Everything the run-signature needs is a filesystem fingerprint, not file content. So the
    # signature + skip decision below happen BEFORE loading any heavy content: the tokenizer, the
    # known-words (a ~3 MB JSON), the ignore lists, or the frequency-list CSVs. A "nothing changed"
    # skip needs none of those, and on a big library that content-loading is the bulk of a skip's
    # wasted time. (They're loaded further down, only once we know a real run is happening.)
    _marks_read_ns = time.time_ns()     # FIRST-START: a mark after this is newer than this run's list (MARKS_READ_META)
    _known_sig = _token_index.known_signature(known_file, script)   # stat only (no tokenizer, no 3MB read)
    print(f"Scanning for {language} frequency lists in {user_files_dir}...")
    available_freq_lists = discover_yomitan_frequency_lists(user_files_dir, language)   # paths only
    if not available_freq_lists:
        print("Warning: No frequency lists found in User Files/")
        print("Expected format: frequency_list_{lang}_*.csv")

    word_stats = defaultdict(lambda: {
        "score": 0, "total_count": 0, "sources": set(),
        "high_count": 0, "low_count": 0, "goal_count": 0,
        # The shortlist (F7), in two parts: the best with at most plan_rules.PER_FILE from one file, and the best from
        # any (plan_rules.shortlist joins them). Each candidate: (is_too_short, is_too_long, cost, unique_lrs, s_text,
        # its source, its set phrases, the order-free key, its sentence number, the audio key).
        "candidate_contexts": [],
        "best_contexts": [],
        "first_context": None,
        "surface": "",
        # How this word is actually SPELLED in the library, counted so the commonest wins. UniDic's
        # lemma is a canonical headword that often nobody writes (有る for ある, スドウ for 須藤), and
        # it is the wrong string to put on a card or in the report. Counting rather than last-wins
        # because one stray spelling shouldn't rename the word.
        "orths": Counter(),
        # Every surface (inflected) form met, counted — becomes the report's `Forms` column so the
        # Search tab can find 食べた under 食べる. `surface` above keeps only the last one seen.
        "surfaces": Counter(),
        "min_seq": float('inf'), # Track first appearance sequence index
        # Reading-vs-listening inputs (see app/modality.py). spoken_count is how often the word
        # was met in the user's OWN subtitle/YouTube files — evidence that beats the bundled
        # estimate. series is the set of distinct works it appears in, which separates general
        # vocabulary from one story's names and jargon.
        "spoken_count": 0,
        "series": set(),
        # Best few candidates that come with audio, for the "guarantee an audio example" option.
        # Only populated when that option is on, so it costs nothing otherwise.
        "audio_contexts": [],
    })
    
    words_skipped_i_plus_one = 0 # Track skips explicitly for visibility

    # Library-wide modality inputs, accumulated during aggregation (see app/modality.py).
    library_series = set()      # every distinct work — the denominator for the dispersion check
    spoken_file_count = 0       # subtitle/YouTube files, i.e. how much listening material there is

    file_stats = []
    file_ks = []                # *Known sentences*: each file's (sentences, clear, one word away), in found_files' order
    # Coverage % (COVERAGE-SENT): the sentences with a word left to learn, kept beside that count on its runs alone
    _cover_sets = sentence_cover.Sets() if args.target_coverage > 0 else None
    
    # 3. Process Files (Aggregation Phase)

    # New Logic: Use master_manifest.json if available.
    # Fallback: Alphabetical scan (Phase 0 behavior)
    
    # The plan file (E1.1 01; the fast re-plan's, the arrivals' and the journey's) is kept and written by every
    # Generate on the 3.0 line (E1.2-1 = B, Sonic 2026-10-05: "every Generate from 3.0"; E1.1 04 §5: with the
    # automation off too). 2.x writes it only while the fast re-plan's preview is on.
    _plan_on = True

    # The library's list: the store's (built, checked and synced with the disk first), else the file.
    _library = prepare_library(language, data_dir, user_files_dir)
    found_files = resolve_found_files(language, schedule=_library["schedule"], missing=True)   # shared with the GUI
    print(f"Final Count: Found {len(found_files)} files to process.")

    # --- #2 Run-signature: skip the ENTIRE run if nothing affecting the analysis changed ---
    # Computed by the shared compute_run_signature() (the dashboard calls the same function in-process
    # to decide whether Generate can just reopen the existing report without spawning this analyzer).
    # Its parts are kept: the plan file (below) carries the same signature without the order, from this very read.
    # COVERAGE-SENT: a learner already on Coverage % by words is moved over by this run (its args say so: signed apart)
    args.coverage_move = coverage_move(_settings, language, RESULTS_DIR, args)
    _sig_parts = run_signature_parts(language, found_files, args, aside_files(language, _library["schedule"]),
                                     settings=_settings)
    _run_sig = signature_digest(_sig_parts, chunked=False)
    _auto_pick = {}                      # Q4-3: the band Automatic picks below, remembered before the stamp

    # The ANALYSIS outputs the report renders from (not the HTML itself — that's re-rendered below).
    _analysis_outputs_present = (os.path.exists(OUTPUT_CSV) and os.path.exists(OUTPUT_PROGRESSIVE)
                                 and os.path.exists(os.path.join(RESULTS_DIR, "word_stats.json")))
    if (_store is not None and _run_sig and _analysis_outputs_present
            and not os.environ.get("SURASURA_FORCE_RUN")         # surasura-cli generate --force
            and drawn_as_now(language, RESULTS_DIR, _run_sig, _settings)    # ...and results/ is THIS run's (above)
            and _store.get_meta("last_run_signature") == read_run_stamp(RESULTS_DIR)
            and (not _plan_on or _plan_is_this_runs(read_run_stamp(RESULTS_DIR)))    # its plan too (E1.2-1)
            and (plan_rules.SENTENCE_TABLE < 1 or _table_is_this_runs(RESULTS_DIR, language, read_run_stamp(RESULTS_DIR)))):
        print("Nothing affecting the analysis changed since the last run - reusing existing results.")
        _progress("Writing the journey")    # the sidecars and a re-render write results/: a cancel waits for the end
        record_analysed(language, _library, data_dir, user_files_dir)
        # A completed run is being reused; make sure the Content Manager sidecars exist and are
        # current (backfills them from word_stats.json on the first skip after an update). One-time.
        _backfill_sidecars(RESULTS_DIR)
        if args.static:
            try:
                try:
                    from app import static_html_generator
                except ImportError:
                    import static_html_generator
                _html = os.path.join(RESULTS_DIR, "reading_list_static.html")
                # Presentation fingerprint that decides whether the HTML must be RE-RENDERED (see
                # compute_render_signature — shared with the dashboard so the two can't drift). The
                # check reads the journey's stones here; a re-render is signed with the ones it drew (J-FIX 3).
                _marks = journey_marks(language)
                _made = _made_fingerprint(language)      # F-6: read once, before the report is drawn
                _render_sig = compute_render_signature(args, marks=_marks, made=_made, settings=_settings)
                # Fast "same setting" path: if the presentation is ALSO unchanged, the existing
                # report is already correct — just open it (no re-render, and pandas is never
                # imported). Otherwise re-render (still no re-analysis).
                if os.path.exists(_html) and _store.get_meta("last_render_sig") == _render_sig:
                    print("Report already up to date - opening it.")
                    if not args.no_open:
                        static_html_generator.open_report(app_mode=args.app_mode)
                else:
                    print("Re-rendering report from existing results (presentation changed)...")
                    _rendering = time.time()
                    _drawn = static_html_generator.generate_static_html(
                        app_mode=args.app_mode, open_browser=not args.no_open, language=language,
                        plan=_journey_plan(args, read_run_stamp(RESULTS_DIR)),     # the plan checked just above
                        settings=_settings, store=_store)
                    _report_failed = not _report_written(_html, _rendering)
                    _PROGRESS["drawn"] = True
                    try:
                        _store.set_meta("last_render_sig", signed_render(args, _drawn, not _report_failed, _made,
                                                                         _settings))
                    except Exception:
                        pass
            except Exception as e:
                print(f"Error: Could not generate static HTML: {e}")
                _report_failed = True
        _store.close()
        return 1 if _report_failed else None

    # numpy is only needed from here on (the sentence table and its reader), never on the "nothing changed" skip
    # path above; pandas never (E-WRITE: the two lists are `write_rows`', the csv module's).
    if plan_rules.SENTENCE_TABLE >= 1:
        from app import sentence_score
        sentence_score.numpy_one_thread()   # (its BLAS held to one thread, as the table)
    if plan_rules.SENTENCE_TABLE >= 2:
        # The library's dates the list's sentences weigh (Connect's moment, `ListSentences`), read on a thread of their
        # own from here — while numpy and the plan load — for the redraw and the Generate alike (E-FAST 6)
        from app.connect import sentences as connect_sentences
        connect_sentences.dates_ahead(language, connect_sentences.ai_voice(settings_manager.loaded(_settings), language))

    # F7: only the order moved since the last Generate, and the journey keeper asks for the journey: redrawn from that
    # Generate's plan — its re-pick is the Generate's pick — with no file read (else a Generate, below).
    if ((getattr(args, "from_plan", False) or _drawn_another_day(RESULTS_DIR, _run_sig, language, _settings))
            and _store is not None and _run_sig and _analysis_outputs_present):
        try:
            _redrawn = _redraw_from_plan(language, data_dir, found_files, _sig_parts, _run_sig, _library, _store, args,
                                         _settings)
        except Exception as e:
            print(f"Warning: the journey couldn't be redrawn from the plan ({e}); generating instead.")
            _redrawn = None
        if _redrawn is not None:
            _store.close()
            return _redrawn

    # A real run is about to replace results/. Drop the stamp first, so a run that dies part-way
    # leaves outputs that no skip will ever mistake for a finished run. Re-stamped at the end.
    os.makedirs(RESULTS_DIR, exist_ok=True)     # made here as it is written (the import makes it only where it may)
    _set_run_stamp(RESULTS_DIR, None)
    _forget_redraw(RESULTS_DIR)
    _PROGRESS["ran"] = True
    _progress("Reading your files", 0, len(found_files))

    # --- Past the skip: this is a real run, so NOW load the heavy content the skip check above
    #     deliberately avoided (tokenizer, known-words normalization, ignore lists, frequency lists). ---
    if language == 'zh':
        tokenizer = ChineseTokenizer(reinforce_segmentation=args.reinforce, script=script)
    else:
        tokenizer = JapaneseTokenizer()

    # Reconcile the token store: tokenize ONLY changed/new files (into cached sentences); the
    # aggregation below reads those cached tokens, so unchanged files are never re-tokenized. First,
    # because it also computes the library's name tables (app/names.py), which every word read from
    # here on — the known words included — is read with.
    if _store is not None:
        try:
            # The token store's lists, as the indexer hands them (W-1): a Generate before the indexer keeps every kept
            # and set-aside (watched) file's row, never dropping one the indexer would only tokenize again. A library
            # store that can't be read now: the run's list, every other row kept as it is or set aside (`run_lists`).
            from app.indexer import run_lists
            _counted, _more = run_lists(language, data_dir, [_fp for (_fp, _l, _w, _st) in found_files], _store)
            _store.reconcile(_counted,
                             _cancellable(_token_index.make_tokenizer(language, reinforce=args.reinforce,
                                                                      script=script)),
                             build_signature=_token_index.build_signature(language, args.reinforce, script,
                                                                          settings=_settings),
                             data_dir=data_dir, settings=_settings, **_more)
        except Exception as e:
            print(f"Warning: token store reconcile failed; using direct tokenization: {e}")
            try:
                _store.close()
            except Exception:
                pass
            _store = None
    if language == 'ja':
        # Without the store (locked, damaged) the run still reads with the tables the last index computed when the
        # store's file can be read, so its words are the ones the Rarity slider counted; else names split, as they
        # do before a first index. Pinned for the run (ONE-READ 5): its one reconcile is done, so these are the tables
        # its every word is read with — the 30 s re-look (`names.REFRESH`) opened the token store's file again in a
        # long run (lib20k, at the ignore set's kana lines). Let go when the run ends (`_one_library_handle`).
        names.use_library_tables(_store.names_tables() if _store is not None
                                 else _token_index.read_names_tables(language), pin=True)
    elif language == 'zh':
        # The Chinese names layer's table (app/names.py § Chinese), pinned for the run as Japanese's.
        names.use_library_tables(_store.names_tables() if _store is not None
                                 else _token_index.read_names_tables(language), pin=True, language="zh")

    # A show's opening and ending songs out of the counts (§ Songs out of the counts): their sentences read as no words
    # (`_sentences_of`), in their place — a sentence's number is the plan's and the re-pick's. The set-aside files
    # (watched, Finished) are their works' episodes too, and the example sentences read them.
    _songs = {}
    if not LOGIC.get("count_song_lyrics", False):
        _songs_t0, _songs_stats, _songs_key = time.perf_counter(), {}, []
        try:
            _songs = song_sentences(list(found_files) + [(a.path, None, None, a.source_type)
                                                         for a in aside_files(language, _library["schedule"])],
                                    data_dir, _store, tokenizer, language, _songs_stats, _songs_key)
        except Exception as e:                    # never a Generate lost to it: the songs counted, as before
            print(f"Warning: the songs couldn't be found ({e}); this run counts them.")
        else:
            # ...and out of the store's counts (the floor below, Automatic rarity, the Rarity readout): each counted
            # file's share of them kept beside them (Store.keep_song_counts), read again only where its songs moved.
            if _store is not None:
                try:
                    _store.keep_song_counts(_songs, settings=_settings, key=_songs_key[0] if _songs_key else None)
                    _store.songs_out = True
                except Exception as e:            # the store's counts hold the songs this run, as before
                    print(f"Warning: the songs couldn't be taken out of the token store's counts ({e}).")
            print(f"Songs left out: {sum(map(len, _songs.values()))} sentences in {len(_songs)} files "
                  f"({_songs_stats.get('read', 0)} works read, {_songs_stats.get('kept', 0)} kept; "
                  f"{time.perf_counter() - _songs_t0:.2f} s)")
    if _store is not None and not _store.songs_out:
        _store.songs_out = False                  # the songs count (on, or not found): so do the store's counts

    # Known-words normalization tokenizes ~10k terms — expensive. Reuse the cached result when
    # KnownWord.json is unchanged; any edit / delete / newly-added file flips _known_sig (computed
    # above) and forces a fresh normalization, so a change to your known words is always reflected.
    known_words_initial, known_lemmas_initial = read_known_words(_store, known_file, _known_sig, tokenizer,
                                                                 settings=_settings)

    # The Ignore list, the Blacklist, the Graduated list and KnownWord.json's IGNORED entries, as one set.
    ignore_list = load_ignore_set(user_files_dir, script, language, _store, _settings)   # (the run's store, settings)

    # A word + a noun-making suffix whose word the learner knows — 利用者 when 利用 is known — is still a
    # word to learn (its card, its reading), but it sits lower on the list and is no unknown when choosing
    # example sentences (the user's "halfway + lower", U9, Patterns_Quality_Spec.md §6.8). So is a compound none
    # of whose parts is an unknown (上層部 with 上層 and 部 known); and a compound too rare for the list counts
    # toward its parts — which compounds are rare is fixed with the list's cut-off, before the aggregation
    # (LearningView, above).
    _joins = affix_joins() if language == 'ja' else {}
    _parts = compound_parts() if language == 'ja' else {}
    # Idioms and set phrases on the list (logic.phrase_rows, Japanese; app/phrases.py and below). Off, the phrases are
    # never read and every output is what it was without them.
    _phrase_set = None
    if language == 'ja' and LOGIC.get("phrase_rows", True):
        try:
            from app import phrases as _phrases
            _phrase_set = _phrases.load()
        except Exception as e:
            print(f"Warning: the set phrases could not be read ({e}); the list holds words only.")

    def _known(lr):
        """Does the learner know or ignore `lr`, as this run started?"""
        return lr in known_words_initial or lr[0] in known_lemmas_initial or lr[0] in ignore_list

    def _readable(lr, known_tuples, known_lemmas):
        """Is `lr` read already with these known words — through its known word, or as a compound of them?"""
        if lr[0] not in _joins and lr not in _parts:
            return False                # neither kind of word: most of them, decided here
        return _view.readable(lr, lambda key: key in known_tuples or key[0] in known_lemmas or key[0] in ignore_list)

    # Load all yomitan frequency lists (discovered above; contents read here on a real run only).
    freq_data = {}
    for list_name, filepath in sorted(available_freq_lists.items()):
        freq_data[list_name] = load_yomitan_frequency_list(filepath, script, language)
    print(f"Found {len(freq_data)} frequency lists: {', '.join(sorted(freq_data.keys()))}")

    # Per-file (lemma, reading) counts captured during aggregation and reused by the
    # progressive pass, so the whole library is tokenized once instead of twice.
    file_token_cache = {}

    # --- Per-sentence provenance ("which file did this example come from?") --------------------- #
    # Candidate sentences carry an INDEX into these tables rather than a path string: a large library
    # holds hundreds of thousands of candidates, and interning keeps that to one int each.
    source_list = []            # idx -> {"path": <rel>, "abs": <abs>, "name": <basename>, "type": ...}
    source_index = {}           # abs_path -> idx
    src_audio_rank = []         # idx -> 0 youtube | 1 other audio | 2 text (see _source_idx)

    def _source_idx(path, stype):
        idx = source_index.get(path)
        if idx is None:
            idx = len(source_list)
            source_index[path] = idx
            source_list.append({
                "path": os.path.relpath(path, data_dir).replace("\\", "/"),
                # Absolute path so the report's badge can put something on the clipboard that
                # pastes straight into Explorer. The CSVs keep the RELATIVE path (portable, and
                # what an exported Anki card should carry).
                "abs": os.path.abspath(path),
                "name": os.path.basename(path),
                "type": stype,
            })
            # Parallel list, not a dict lookup: this is read inside sort keys over hundreds of
            # thousands of candidates, and a list index is the cheapest thing available.
            # 0 = YouTube (badge opens the video at that second), 1 = other audio (names an
            # episode you must then find — bilibili.tv too: its badge opens the episode, but there
            # is no verified way to start it at the moment), 2 = text.
            src_audio_rank.append(0 if stype == "youtube" else
                                  (1 if stype in ("subtitle", "bilibili") else 2))
        return idx

    def _sentences_of(file_path, words=None):
        """A file's tokenized sentences: cached in the store (fresh for changed files, reused otherwise), else
        tokenized here (`file_sentences`, the arrival record's reader too) — a song line's with no words
        (`song_sentences`, below). `words`: as `file_sentences`' (the sentence table's kept counts)."""
        sentences = file_sentences(_store, tokenizer, file_path, language, words)
        return blank_songs(sentences, _songs.get(file_path))

    def _floor_count(total_tokens, own_freqs):
        """The word-selection floor (replaces the retired raw min_freq default): a density band's ppm floor as a
        concrete occurrence count in a library of `total_tokens`. Precedence:
          1. explicit --min-freq override (raw count),
          2. coverage mode (only drop one-offs; target_coverage handles the rest downstream),
          3. density band (the default): max(min_count, band ppm -> count).
        `own_freqs()`: this run's own distribution, for automatic rarity when the store can't be read."""
        if MIN_FREQ > 0:
            return MIN_FREQ
        if args.target_coverage > 0:
            return SELECT_MIN_COUNT
        band, why = SELECT_BAND, ""
        if SELECT_AUTO and _list_entries is None:       # (a word list chooses: the level's Automatic doesn't apply)
            # Automatic rarity: the COMMONEST band whose list holds auto_max_words words or more
            # (word_selection.auto_band), decided on the numbers the Rarity slider shows —
            # token_index.preview_frequencies, the dashboard's own recipe, over this run's store — so
            # the band the dashboard shows is the band this run uses. It picks the band only: the list
            # itself keeps this run's own ignore set. Without the store, this run's own counts.
            freqs = None
            if _store is not None:
                try:
                    freqs = _token_index.preview_frequencies(_store, language, user_files_dir, script, lengths=False)
                except Exception as e:
                    # Open, but unreadable now (locked, an I/O error, a damaged table): the same as no
                    # store. Keeping the hand-picked band instead stamped this run current on a band
                    # the dashboard doesn't show (I3) — the band isn't in the run signature, so every
                    # later Generate skipped.
                    print(f"Warning: automatic rarity could not read the token store ({e}); "
                          f"deciding on this run's own counts.")
            remembered = (_sig_parts or {}).get("auto_band")
            try:
                if freqs is None:
                    freqs = own_freqs()
                previews = word_selection.band_previews(freqs, SELECT_BANDS_PPM, SELECT_MIN_COUNT)
                auto = word_selection.auto_band(previews, SELECT_AUTO_MAX_WORDS, remembered=remembered)
                plain = word_selection.auto_band(previews, SELECT_AUTO_MAX_WORDS)
            except Exception as e:
                print(f"Warning: automatic rarity could not pick a band ({e}); keeping '{SELECT_BAND}'.")
                auto = None
            if auto is not None:
                band, why = auto, f" (automatic: the commonest band with {SELECT_AUTO_MAX_WORDS} words or more)"
                if auto != plain:
                    why = f" (automatic: kept until a commoner band passes {word_selection.DEFAULT_AUTO_STEP_BACK_WORDS} words)"
                # AUTO-SAY: the band it moves from, and that band's words now (what *Needs you* says it was)
                _auto_pick.update(band=auto, words=previews[auto]["word_count"],
                                  was=(remembered, (previews.get(remembered) or {}).get("word_count")))
        floor = word_selection.band_floor_count(band, total_tokens, SELECT_BANDS_PPM, SELECT_MIN_COUNT)
        print(f"Configuration: Selection band '{band}'{why} -> keep count >= {floor:.2f} "
              f"(of {total_tokens} library tokens).")
        return floor

    # --- The floor, fixed BEFORE the aggregation --------------------------------------------------- #
    # The library's size and each word's uses come from the token store — its totals and per-word counts, the
    # numbers the Rarity slider shows — and decide the cut-off and which compounds are too rare for the list,
    # once: nothing a rare compound then gives its parts can move a word across it. Without the store, a first
    # pass counts the same sentences the aggregation then reads (Japanese, where there is a compound table);
    # with nothing to give back, the aggregation's own totals, as always.
    _counts, floor_count, total_tokens = None, None, 0
    _bound_counts = None        # {(lemma, reading): uses that are pieces of something else} — one-kanji words (above)
    _phrase_table = None        # the set phrases, counted as the store counts them, when the store can't be read
    _phrases_found = {}         # file path -> its set phrases as that first pass found them (Store.phrase_matches)
    if _store is not None:
        try:
            _counts, total_tokens = _store.word_counts()
            _bound_counts = _store.bound_counts()
        except Exception as e:
            print(f"Warning: could not read the token store's counts ({e}); counting the library first.")
            _counts = _bound_counts = None
    if _counts is None and _parts:
        _counts, total_tokens, _bound_counts = Counter(), 0, Counter()
        tallies = [] if _phrase_set is not None else None
        for file_path, _label, _weight, _type in found_files:
            # As the store counts them — the songs left out, as the walk leaves them out (Store.keep_song_counts) — so
            # the floor and the ranking are the same numbers with or without the store.
            sentences = _sentences_of(file_path)
            if tallies is not None:
                sentences, flat = list(sentences), []
                tallies.append(_phrases.tally(sentences, _phrase_set, flat))
                _phrases_found[file_path] = (len(sentences), flat)
            for s_text, s_tokens in sentences:
                for lemma, reading, surface, _orth in s_tokens:
                    if has_target_language(lemma, language) or has_target_language(surface, language):
                        _counts[(lemma, reading)] += 1
                        total_tokens += 1
                if language == 'ja':
                    for i in bound_uses(s_text, s_tokens):
                        _bound_counts[(s_tokens[i][0], s_tokens[i][1])] += 1
        if tallies is not None:
            _phrase_table = _phrases.table(tallies, _phrase_set)
    if _counts is not None:
        floor_count = _floor_count(total_tokens, lambda: _token_index.unknown_distribution(
            _counts, total_tokens, known_words_initial, known_lemmas_initial, ignore_list, skip_singles, language,
            _phrase_table, _bound_counts))
    _view = LearningView(_counts, floor_count or 0, _known, parts=_parts, joins=_joins,
                         tagger=tokenizer.tagger if language == 'ja' else None)
    # Every compound too rare for the list, as one set: a sentence holding none — nearly all — is passed over in C.
    _rare = frozenset(key for key in _parts if _view.rare(key)) if _counts is not None else frozenset()
    # The words each file met inside a rare compound, for the progressive pass (a word's row sits in the file
    # it is first met in — inside a compound too).
    file_credit_cache = {}
    # Each file's uses of one-kanji list words that are pieces of something else there (三年's 年), likewise: they are
    # nothing to learn in that file.
    file_piece_cache = {}
    # The unknowns read already with the known words the run started with (利用者 with 利用 known, 上層部 with its parts
    # known): those don't change during the aggregation, so each word is judged once — `_judged` — and a sentence's
    # difficulty below takes a lookup per word: its whole library's uses, or None when it is read already.
    _judged, _unknown_use = set(), {}
    # (lemma, reading) -> (what the aggregation's per-token tests say of the word, its key as first met), asked once per
    # word (below).
    _word_state = {}
    # An example sentence's lengths, the same for every sentence of the run.
    min_chars = LOGIC.get("context", {}).get("min_chars", 10)
    preferred_max_chars = LOGIC.get("context", {}).get("preferred_max_chars", 50)
    max_chars = LOGIC.get("context", {}).get("max_chars", 150)

    # --- Idioms and set phrases on the list (logic.phrase_rows, Japanese; app/phrases.py) ------------------------- #
    # The tokenizer never joins a phrase, so the dictionary's set phrases are found in each sentence's words, and one the
    # library meets as often as the cut-off asks of a word is a row of its own (気がする, 腑に落ちる, もしかしたら) — its
    # Word the lemmas joined (気が付く), its Orth the commonest spelling. Additive: every word keeps its uses, coverage
    # and the cut-off stay the tokens', and a phrase adds no unknown to another word's sentence — it only puts that
    # sentence after cleaner ones among the word's examples — except that a word living only inside its phrase (腑 in
    # 腑に落ちる) gives the phrase its uses there. A phrase is ready once every other real word in it is known
    # (phrases.waiting): one made of known words sits lower, as 利用者 does; one waiting for a new word counts that word
    # as an unknown in its own sentences, and sorts after it. Off (and for Chinese) nothing here runs (`_phrase_set`,
    # read before the cut-off).
    phrase_stats = {}           # phrase index -> its entry, shaped as a word's in word_stats
    _phrase_known = {}          # phrase index -> known or ignored as a whole (phrases.known_whole)
    _phrase_waits = {}          # phrase index -> (the words it waits for, every real word in it known)
    _phrase_bound = {}          # phrase index -> the positions of the words that live only inside it
    file_phrase_cache = {}      # file path -> {phrase index: uses}, for the progressive pass
    file_bound_cache = {}       # file path -> {(lemma, reading): uses given to a phrase}, likewise

    def _readable_now(lr):
        """Known, ignored or read already with the known words the run started with — a phrase's word, for readiness."""
        return _known(lr) or _readable(lr, known_words_initial, known_lemmas_initial)

    def _phrase_facts(index):
        """(the phrase, what it waits for, the positions of its bound words) — worked out once per phrase."""
        phrase = _phrase_set.entry(index)
        waits = _phrase_waits.get(index)
        if waits is None:
            # A one-kanji word the list offers is waited for like any word (手に入れる waits for 手); one it never offers
            # never is.
            waits = _phrase_waits[index] = _phrases.waiting(phrase, _readable_now, lambda lr: not _never(lr))
            _phrase_bound[index] = _phrases.bound_at(phrase)
        return phrase, waits, _phrase_bound[index]

    # Each file's set phrases as the token store's last index found them (or this run's first pass, above), so its
    # sentences are not searched for them again — each file's let go once read.
    _phrases_aside = None       # ... the finished shows', whose walk comes after the list's (kept apart: counted nowhere)
    if _phrase_set is not None and _store is not None and not _phrases_found:
        _phrases_aside = {a.path: None for a in aside_files(language, _library["schedule"]) if a.rank is not None}
        _phrases_found = _store.phrase_matches(dict.fromkeys(
            [file_path for file_path, _l, _w, _t in found_files] + list(_phrases_aside)))
        _listed_paths = {file_path for file_path, _l, _w, _t in found_files}
        _phrases_aside = {path: _phrases_found[path] if path in _listed_paths else _phrases_found.pop(path)
                          for path in _phrases_aside if path in _phrases_found}

    def _phrases_at(file_path, sentences):
        """{sentence number: [(start, end, index)]} — a file's set phrases as they were found before in these very
        tokens; None when they weren't or don't fit the tokens (the file changed since): they are searched for here
        (PhraseSet.find)."""
        held = _phrases_found.pop(file_path, None)
        if held is None or held[0] != len(sentences):
            return None
        at, entries, numbers = {}, _phrase_set.entries, iter(held[1])
        try:
            for number, start, end, index in zip(numbers, numbers, numbers, numbers):
                tokens, key = sentences[number][1], entries[index].key
                if not tokens:
                    continue                    # a song line left out (`_sentences_of`): no phrase there
                if end - start != len(key) or tokens[start][0] != key[0] or tokens[end - 1][0] != key[-1]:
                    return None
                found = at.get(number)
                if found is None:
                    at[number] = [(start, end, index)]
                else:
                    found.append((start, end, index))
        except (IndexError, TypeError):
            return None
        return at

    # How often each phrase is met, when every file's phrases were found before (above): one met less often than the
    # cut-off is never a row, so its sentences are never weighed as its examples.
    _phrase_uses = None
    if _phrase_set is not None and floor_count is not None and all(
            file_path in _phrases_found for file_path, _l, _w, _t in found_files):
        _phrase_uses = Counter()
        for _sentences, flat in _phrases_found.values():
            _phrase_uses.update(flat[3::4])
    # A word list in place of the cut-off (WL-2): the phrases it may reach, by their word or their dictionary spelling
    # (`word_list.may_match`: a superset — the rows are matched exactly after the aggregation, within it). None: the cut-off.
    _phrase_on = None
    if _phrase_uses is not None and _list_entries is not None:
        _phrase_on = frozenset(index for index, entry in ((i, _phrase_set.entry(i)) for i in _phrase_uses)
                               if any(name and _word_list.may_match(name, _list_reached, language)
                                      for name in (entry.word, entry.display)))

    def _unknown_counts(lrs):
        """The whole library's uses, ascending, of the words in `lrs` not read already — what a candidate example's
        cost is weighed on (rolling_context_cost; F7: never the counts so far), as a word's are below."""
        fresh = lrs.difference(_judged)
        if fresh:
            _judged.update(fresh)
            for lr in fresh:
                _unknown_use[lr] = None if _readable(lr, known_words_initial, known_lemmas_initial) else _uses(lr)
        return sorted([n for n in map(_unknown_use.__getitem__, lrs) if n is not None])

    def _could_take(entry, short, long, src_idx, file_is_spoken, is_over_hard_max):
        """Could a sentence of these lengths join a phrase's examples (`_offer_context`) at any cost? Not when both
        shortlists are full of sentences better than its best case (no rarer co-word, no unknown) — then its cost isn't
        worked out. A tie with its best case may still win on the hash (`order_free_key`): taken."""
        for candidates in (entry["candidate_contexts"], entry["best_contexts"]):
            if len(candidates) < plan_rules.POOL or (short, long, 0, 0) <= candidates[-1][7][:4]:
                return True
        if not (ENSURE_AUDIO_EXAMPLE and file_is_spoken and not is_over_hard_max):
            return False
        audio_pool = entry["audio_contexts"]
        if len(audio_pool) < plan_rules.AUDIO_POOL:
            return True
        return (src_audio_rank[src_idx], short, long, 0, 0) <= audio_pool[-1][9][:5]

    def _offer_context(entry, new_ctx, file_is_spoken, is_over_hard_max):
        """A candidate example sentence for a phrase row, kept as a word's are (below): the audio shortlist, then the
        shortlist, the phrase's first sentence as its fallback."""
        if not entry["first_context"]:
            entry["first_context"] = new_ctx
        if ENSURE_AUDIO_EXAMPLE and file_is_spoken and not is_over_hard_max:
            plan_rules.keep_best(entry["audio_contexts"], new_ctx, plan_rules.AUDIO_POOL, 9, 5,
                                 plan_rules.AUDIO_POOL, 4)
        if not is_over_hard_max:
            plan_rules.offer_spread_later(entry["candidate_contexts"], entry["best_contexts"], _offers_of(entry), new_ctx,
                                          plan_rules.POOL, 7, 5, 4)

    def _offers_of(entry):
        """A row's offers its shortlist takes in later (`plan_rules.offer_spread_later`; folded in after the walk)."""
        offers = entry.get("_offers")
        if offers is None:
            offers = entry["_offers"] = []
        return offers

    def _near_wanted(entry):
        """Is a row's first sentence in this file one of the files nearest its first meeting in this order (the walk
        has met it in at most NEAR_FILES others), so the pick needs it whole (`_near`)?"""
        near = entry.get("_near")
        return near is None or len(near) <= plan_rules.NEAR_FILES

    def _near_add(entry, ctx):
        near = entry.get("_near")
        if near is None:
            entry["_near"] = [ctx]
        else:
            near.append(ctx)

    def _candidate(short, long, cost, lrs, s_text, src_idx, marks, n_unknown, text_hash, s_no, finished=None):
        """A candidate example as the shortlists keep it: (too short, too long, cost, its unknowns, the text, its
        source, its set phrases, the order-free key, its sentence number in its file, the audio key or None). A
        Finished sentence (`finished`: its file's finish rank) is kept by ease, then the newest finished first."""
        key = plan_rules.order_free_key(short, long, cost, n_unknown, s_text, source_list[src_idx]["path"], text_hash)
        if finished is not None:
            key = key[:4] + (finished,) + key[4:]
        return (short, long, cost, lrs, s_text, src_idx, marks, key, s_no,
                (src_audio_rank[src_idx],) + key if ENSURE_AUDIO_EXAMPLE else None)

    # The plan file's (written at the end): per file, in order, its uses of each word as counted below — credits too —
    # in the order first counted, and the spellings each word and phrase was met in there, in the order met, where they
    # aren't simply the ones it was first met in anywhere (`_unusual_spellings`). Kept for the words that can reach the
    # list only (`_plan_keys`): those whose uses can reach the cut-off — the store's count less its one-kanji pieces,
    # plus the uses of every rare compound that counts toward it, bound a word's counted uses. Nearly every word met is
    # in the long tail below the cut-off; the writer checks every list word's uses add up. None: the cut-off is fixed
    # only after the aggregation — every word.
    plan_files = []
    _plan_keys = None if _plan_on else frozenset()      # off: no word is kept, so nothing is recorded per use
    _pieces, _room = {}, Counter()
    if _counts is not None:
        _pieces = (_bound_counts or {}) if skip_singles else {}     # pieces count when the one-kanji rule is off
        for compound in _rare:
            n = _counts.get(compound)
            if n:                       # (most of the table's compounds aren't in the library at all)
                for part in _view.credits(compound):
                    _room[part] += n
    # The words whose uses can reach the cut-off (above): the only ones that can be rows — so the only ones whose
    # example sentences are kept (F7: the shortlists of every other word were work and memory for nothing).
    _reachable = None
    if _counts is not None and floor_count is not None and _list_entries is None:
        _reachable = frozenset(key for key in set(_counts).union(_room)
                               if _counts.get(key, 0) - _pieces.get(key, 0) + _room.get(key, 0) >= floor_count)
    elif _counts is not None and floor_count is not None:
        # A word list (WL-2): the words it may reach — by their lemma, or (Japanese) a spelling the token store holds
        # them in, one statement — a superset of the rows it matches after the aggregation (`_list_rows`, within it).
        _reachable = _list_superset(set(_counts).union(_room), _list_reached, language, _store)
    if _plan_on and _reachable is not None:
        _plan_keys = _reachable

    # --- The shortlist's counts (F7) --------------------------------------------------------------------------- #
    # A word's candidate sentences are ranked by the whole library's counts, never the counts so far (which made the
    # shortlist depend on the order): the store's — less a one-kanji word's uses as a piece, plus the uses of the rare
    # compounds that count toward it — and a phrase's, as its first pass found them (`_phrase_uses`). Without the
    # store, one quick count of the same sentences first — for the shortlists alone: release 2 keeps none, so it splits
    # no file twice. Only the ranking reads them: every count the list shows is still the walk's own.
    _whole = _counts
    if _whole is None:
        _whole = Counter()
        for file_path, _label, _weight, _type in found_files if plan_rules.SENTENCE_TABLE < 2 else ():
            for _s_text, s_tokens in _sentences_of(file_path):     # as the store counts: the songs left out
                for lemma, reading, surface, _orth in s_tokens:
                    if has_target_language(lemma, language) or has_target_language(surface, language):
                        _whole[(lemma, reading)] += 1
    _whole_get, _pieces_get, _room_get = _whole.get, _pieces.get, _room.get

    def _uses(key):
        """A word's uses in the whole library, as the shortlist ranks its sentences by (above)."""
        return _whole_get(key, 0) - _pieces_get(key, 0) + _room_get(key, 0)

    def _phrase_uses_of(index):
        return _phrase_uses[index] if _phrase_uses is not None else 0


    # The sentence table (plan_rules.SENTENCE_TABLE >= 1; app/sentence_table.py): every candidate line of every word
    # and phrase, as numbers, appended where the shortlists below are offered one — off (0), None: nothing changes.
    # Release 2 (2) keeps the table alone (SPEC § 3.6): no shortlist and no first sentence a file are kept — the list's
    # sentences are the one reader's over it (`ListSentences`, after the list below).
    _table = _cores = None
    _by_batches = False
    _shortlists = plan_rules.SENTENCE_TABLE < 2
    if plan_rules.SENTENCE_TABLE >= 1 and _plan_on:
        from app import sentence_table
        _table = sentence_table.Packer()
        _people = frozenset()       # the library's people's names, as Ignore names reads them (arrivals: the same meta)
        if language == "ja" and _store is not None:
            try:
                _people = frozenset(json.loads(_store.get_meta("names_words") or "[]"))
            except Exception:
                pass
        _held_words = [None, None]
        _file_words = [None]        # the file's lines as the indexer counted them (Store.file_words), or None
        _counted = [0, 0]           # lines read from those counts · lines counted here
        # The lines' two numbers on other cores (E-CORES: sentence_table.Cores; one process on one core, a small
        # library or no store): the walk offers the same lines in the same order, the numbers written in at the end.
        # A batch of files at a time (walk_core), where everything it reads was fixed before the walk: the token store,
        # the cut-off, every file's set phrases and whole-number weights. The loops below run where it wasn't.
        _by_batches = (walk_core.ON and not _shortlists and _store is not None and _reachable is not None
                       and (_phrase_set is None or _phrase_uses is not None)
                       and all(type(weight) is int for _f, _l, weight, _t in found_files))
        _cores = None if _by_batches else sentence_table.Cores.start(len(found_files), _store, language, _people,
                                                                     settings=_settings)
        if _cores is not None:
            _file_words = None      # the workers read the kept counts themselves

            def _read_again(path):  # a file no worker answered: read as the walk reads it
                words = [None]
                return _sentences_of(path, words), words[0]
            _cores.reads(_read_again, language, _people)

        def _line_words(s_text, s_tokens, s_no):
            """The line's words for the table's two numbers: as the indexer counted them (sentence_table.KeptWords,
            E-INDEX), else counted here (sentence_table.LineWords) — the same numbers. Made once a line. A line it
            can't count reads as none (0, 0): the table never fails the run. With workers: `_cores` keeps the
            question."""
            if _cores is not None:
                return _cores.line(s_text, s_tokens, s_no)
            if _held_words[0] is not s_tokens:
                _held_words[0], _held_words[1] = s_tokens, sentence_table.line_words(
                    _file_words[0], s_no, s_tokens, s_text, language, _people, _counted)
            return _held_words[1]

    # --- The walk on ids (G1, DSA-WALK; token_index.Walk) ---------------------------------------------------------- #
    # Each token store type's class — what the walk's per-token tests say of it, below — is decided once (`_class_of`),
    # with the word's key as first met (`_word_state`, which every file's counts and sentences then share), and a file's
    # totals, known count and multiset are array lookups over its type ids. Only a sentence holding something to do —
    # an unknown, a one-kanji word that may be a piece of something else, a one-character word the report names, a set
    # phrase — is walked in Python, its text and tokens built for it alone: most sentences are examples for no word.
    def _class_of(token):
        """A type's class for the walk (token_index.W_*). The word's bits (`word_flags`, asked once a word): 1 known
        (KnownWord.json) or ignored; 2 a lemma with no Target characters (SSA/ASS tags like {\\an8}, timestamps,
        markup, other ASCII-only tokens) — such a token counts toward the totals, or as an unknown, only when its
        surface has some. With the one-character rule on (§ One-character words): 4 a one-character word the list never
        offers (16: one the report names for its file); 8 a one-kanji word it offers where it stands free."""
        lemma, reading, surface, _orth = token
        known = _word_state.get((lemma, reading))
        if known is None:
            key = (lemma, reading)
            known = _word_state[key] = (word_flags(key, language, known_words_initial, known_lemmas_initial,
                                                   ignore_list, skip_singles), key)
        state, key = known
        if state & 2 and not has_target_language(surface, language):
            return _token_index.W_SKIP, key
        if state & 1:
            return _token_index.W_KNOWN, key
        if state & 4:
            return (_token_index.W_NAMED if state & 16 else _token_index.W_ONE), key
        return (_token_index.W_BOUND if state & 8 else _token_index.W_UNKNOWN), key
    _walk = _token_index.Walk(_store, _class_of, words=_table is not None and _file_words is not None)
    _W_NAMED, _W_BOUND = _token_index.W_NAMED, _token_index.W_BOUND
    file_id_cache = {}          # file path -> its multiset as the walk's arrays (key numbers, uses), for the pass (G5)

    def _walked(file_path):
        """A file on ids as the walk reads it (`token_index.WalkFile`): the store's (its song lines with no words), else
        read as tokens (`_sentences_of`). The sentence table's kept counts go to `_file_words`, as `_sentences_of`
        gives them."""
        try:
            walked = _walk.file(file_path, _songs.get(file_path))
        except Exception:
            walked = None               # read as tokens: the store's own error, if any, raised there
        if walked is None:
            return _walk.read(_sentences_of(file_path, _file_words if _table is not None else None))
        if _table is not None and _file_words is not None:
            _file_words[0] = walked.words
        return walked

    # The grammar table's part (YARDSTICK; option D): each counted file's clear lines, one bit a sentence
    # (`jlpt.ClearLines`, written beside the list); the table is folded from them off the Generate (`jlpt.refresh`:
    # the window's background step) — a Generate reads no kept grammar and finds none. Japanese, on the token store.
    _grammar = None
    if language == 'ja' and _store is not None:
        from app import jlpt as _jlpt
        _grammar = _jlpt.ClearLines()

    def _starting_file(seq_idx, file_path):
        _progress("Reading your files", seq_idx - 1, len(found_files))
        try:
            print(f"Processing {os.path.basename(file_path)}...")
        except UnicodeEncodeError:
            print(f"Processing file {seq_idx}...")

    def _file_said(seq_idx, file_path, total, known, ks, sentences, counted_at, unclear_at, unlisted):
        """A file walked: its line in the report's file table, and its part of the grammar's and Coverage %'s."""
        coverage = (known / total * 100) if total > 0 else 0
        file_ks.append(ks)
        file_row = _row_path(file_path, data_dir)
        if _grammar is not None:
            _grammar.file(file_path, file_row, seq_idx, sentences, counted_at, unclear_at)
        file_stats.append({
            "File": os.path.basename(file_path),
            "Path": file_row,
            "Total Words": total,
            "Known Count": known,
            "Coverage (%)": round(coverage, 2),
            "Known Sentences (%)": known_sentences_pct(file_ks[-1])
        })
        if unlisted:
            # The one-kanji words here the list can't offer (§ One-character words) — a name read as a common noun
            # (スバル), a rare word (簪) — for the report to name, most used first: [spelling, lemma, uses where it stands
            # on its own], by lemma.
            by_lemma = {}
            for (lemma, _reading), spelled in unlisted.items():
                found = by_lemma.get(lemma)
                if found is None:
                    found = by_lemma[lemma] = Counter()
                found.update(spelled)
            file_stats[-1]["Not On List"] = sorted(
                ([max(spelled.items(), key=lambda item: (item[1], item[0]))[0], lemma, sum(spelled.values())]
                 for lemma, spelled in by_lemma.items()), key=lambda row: (-row[2], row[1]))[:UNLISTED_SHOWN]

    # --- The walk, a batch of files at a time (GENERATE-5X; app/walk_core.py) ---------------------------------------- #
    # The same numbers as the loop below makes, from arrays over a batch of files: the walk's rules are this loop's.
    _core = None
    if _by_batches:
        def _word_bits(key):
            known = _word_state.get(key)
            if known is None:
                known = _word_state[key] = (word_flags(key, language, known_words_initial, known_lemmas_initial,
                                                       ignore_list, skip_singles), key)
            return known[0]
        try:                            # the words the list's sentences are weighed by (`ListSentences`)
            from app.connect.sentences import young_weights
            _young_words = young_weights(language)
        except Exception:
            _young_words = {}
        _core = walk_core.Core(
            _walk, _store, _table, sentences_of=_sentences_of, songs=_songs, state_of=_word_bits, people=_people,
            rare=_rare, units=_view.units, credits=_view.credits, known=_known,
            skipped=lambda key: _known(key) or _never(key), reachable=_reachable, max_chars=max_chars,
            phrase_set=_phrase_set, found=_phrases_found, facts=_phrase_facts, phrase_known=_phrase_known,
            known_whole=lambda phrase, spelled: _phrases.known_whole(phrase, spelled, known_words_initial,
                                                                     known_lemmas_initial, ignore_list),
            phrase_can=lambda index: (_phrase_uses[index] >= floor_count if _phrase_on is None
                                      else index in _phrase_on),
            spellings=_phrases.spellings if _phrase_set is not None else None, bound_uses=bound_uses,
            line_words=lambda kept, no, tokens, text: sentence_table.line_words(kept, no, tokens, text, language,
                                                                                _people),
            counted=_counted, cover=_cover_sets, young=_young_words,
            name_rules=sentence_table.name_rules(language), language=language)
        for _batch in _core.batches([(n, f[0]) for n, f in enumerate(found_files, 1)], _starting_file):
            _srcs = _walk.np.array([_source_idx(path, found_files[n - 1][3]) for n, path in _batch.files])
            for (seq_idx, file_path), said in zip(_batch.files, _core.walk_batch(_batch, _srcs)):
                file_id_cache[file_path] = said.first
                for held, cache in ((said.credits, file_credit_cache), (said.phrases, file_phrase_cache),
                                    (said.bound, file_bound_cache), (said.pieces, file_piece_cache)):
                    if held:
                        cache[file_path] = held
                _file_said(seq_idx, file_path, said.total, said.known,
                           (said.lines, said.lines - said.unclear, said.one), said.sentences, said.counted_at,
                           said.unclear_at, said.unlisted)
        _file_series = [_series_name(f[0], data_dir) for f in found_files]
        library_series.update(_file_series)
        spoken_file_count = sum(f[3] in _SPOKEN for f in found_files)
        # Every word's and phrase's totals, from the uses the walk kept
        _of_file = {"names": [""] + [os.path.basename(f[0]) for f in found_files], "series": [""] + _file_series,
                    "spoken": [False] + [f[3] in _SPOKEN for f in found_files],
                    "tiers": [3] + [("HighPriority", "LowPriority", "GoalContent").index(f[1]) for f in found_files],
                    "weights": [0] + [f[2] for f in found_files]}

        def _type_said(t):
            return _walk.token(t)[2:][::-1]
        _core.uses.close(len(_walk.keys))
        for k, entry in _core.uses.entries(word_stats.default_factory, _type_said, **_of_file):
            word_stats[_walk.keys[k]] = entry
        _core.phrase_uses.close(len(_phrase_set.entries) if _phrase_set is not None else 0)
        for index, entry in _core.phrase_uses.entries(word_stats.default_factory, lambda n: _core.spelling[n][1:],
                                                      **_of_file):
            phrase_stats[index] = entry
        if _plan_on:
            for n, (kids, uses) in enumerate(_core.uses.per_file(_core.can_be_rows(), len(found_files))):
                if n:
                    plan_files.append((dict(zip(map(_walk.keys.__getitem__, kids), uses)),
                                       walk_core.Unusual(_core.uses, n, _walk._kids.get, _type_said),
                                       walk_core.Unusual(_core.phrase_uses, n, lambda index: index,
                                                         lambda s: _core.spelling[s][1:]), {}, {}))

    # --- AGGREGATION PASS ---
    for seq_idx, (file_path, label, weight, source_type) in enumerate(() if _by_batches else found_files, 1):
        _starting_file(seq_idx, file_path)
        src_idx = _source_idx(file_path, source_type)

        # Its sentences on ids (`_walked`, above): the totals, the known count and the multiset of every (lemma,
        # reading) it yields — mirrors tokenizer.tokenize() exactly, in first-appearance order, for the progressive pass
        # to reuse — by array lookups.
        walked = _walked(file_path)
        if _table is not None and _cores is not None:
            _cores.file(file_path, _table)

        file_total_words, file_known_words = walked.counted()
        # *Known sentences*: its sentences holding a counted word (COMPREHENSION-1) — their numbers too for the grammar
        file_counted_at = walked.counted_lines() if _grammar is not None else None
        file_lines = walked.lines() if file_counted_at is None else len(file_counted_at)
        file_unclear = file_one = 0   # ... and of those, the ones with a word left to learn, and with exactly one
        file_unclear_at = [] if _grammar is not None else None  # (those numbers, for the grammar table)
        file_counter = walked.counter()
        file_credits = Counter()                      # the words this file meets inside a rare compound
        file_phrases, file_bound = Counter(), Counter()   # its set phrases, and the uses its bound words give them
        file_pieces = Counter()     # one-kanji list words' uses here that are pieces of something else (三年's 年)
        file_unlisted = {}          # (lemma, reading) -> {spelling: uses}: one-kanji words the list can't offer
        file_uses = {}              # (lemma, reading) -> [this file, its counted uses here, spellings]: the plan file's
        file_phrase_spelled = {}    # phrase index -> (spelling, surface) met here, or the dicts of them (the plan file)
        file_firsts = {}            # (lemma, reading) -> its first sentence here (the plan file's: F7, Context 1)
        file_phrase_firsts = {}     # phrase index -> its first sentence here, likewise
        file_basename = os.path.basename(file_path)   # constant per file — hoisted out of the token loop
        # Modality inputs, also constant per file (see app/modality.py).
        file_is_spoken = source_type in _SPOKEN
        file_series = _series_name(file_path, data_dir)
        library_series.add(file_series)
        if file_is_spoken:
            spoken_file_count += 1
        # The set phrases of each sentence, as they were found before (above) — else searched for in every sentence.
        found_at = None
        if _phrase_set is not None:
            found_at = _phrases_at(file_path, walked)
        # The tokens with something to do (from W_NAMED up), by sentence: every other sentence holds no unknown and no
        # word to name — with no set phrase either, nothing to do at all.
        hot = walked.where(walked.cls >= _W_NAMED)
        if found_at is None and _phrase_set is not None:
            numbers = range(len(walked))
        elif found_at:
            numbers = sorted(hot.keys() | found_at.keys())
        else:
            numbers = hot

        for s_no in numbers:
            s_text, s_tokens = walked[s_no]
            # 1. Identify unknowns and calculate cost (relative to constant initial knowns)
            sentence_unknowns = []
            unknown_keys = []
            named = None        # [(token number, key, spelling)]: this sentence's words for the file's line (below)
            for t_no, cls, key in hot.get(s_no, ()):
                lemma, reading, surface, orth = s_tokens[t_no]
                if cls == _W_NAMED:
                    # A one-character word the list never offers, known to the file's coverage (`counted`), named for
                    # the file where it stands on its own (never 卍 in a term's run, 条 after 第一) — once this
                    # sentence's set phrases are known (below).
                    if not bound_uses(s_text, s_tokens, only=(t_no,)):
                        if named is None:
                            named = []
                        named.append((t_no, key, orth))
                    continue
                if cls == _W_BOUND and bound_uses(s_text, s_tokens, only=(t_no,)):     # asked of this word alone
                    # A one-kanji word standing as a piece of something else: never a use, an example or an unknown
                    # here — nothing to learn, so known to the file's coverage, as in the progressive pass.
                    file_known_words += 1
                    file_pieces[key] += 1
                    continue

                # It's an unknown word!
                sentence_unknowns.append((lemma, reading, surface, orth))
                unknown_keys.append(key)

            # Unique unknowns in this sentence.
            unique_lrs = set(unknown_keys)
            # The words the sentence can be an example FOR: those that stand in it on their own. A compound too
            # rare for the list gets none (it is never listed), and nor do the parts it counts toward. How hard the
            # sentence is: such a compound is its parts when all of them are free (LearningView.units).
            targets = unique_lrs
            rare = None if _rare.isdisjoint(unique_lrs) else [lr for lr in unique_lrs if lr in _rare]
            if rare:
                targets = unique_lrs.difference(rare)
                unique_lrs = {unit for lr in unique_lrs for unit in _view.units(lr)
                              if not (_known(unit) or _never(unit))}
            # *Known sentences* (COMPREHENSION-1): a sentence never walked here holds no word left to learn; one walked
            # with an empty set (a name the switch left out, a piece, a phrase alone) is clear too.
            if unique_lrs:
                file_unclear += 1
                if file_unclear_at is not None:
                    file_unclear_at.append(s_no)
                if len(unique_lrs) == 1:
                    file_one += 1
                if _cover_sets is not None:
                    _cover_sets.add(unique_lrs)     # Coverage % counts these (COVERAGE-SENT): kept on its runs only

            # The set phrases here (above): each one counted for its row as a word is; a word living only inside its
            # phrase gives the phrase that use (no count, score or example of its own from it — it still makes the
            # sentence harder), so a sentence holding it only there is no example for it either.
            if found_at is not None:
                found = found_at.get(s_no, ())
            else:
                found = _phrase_set.find(s_tokens, s_text) if _phrase_set is not None else ()
            taken = None
            if found:
                for start, end, index in found:
                    phrase, _waits, bound = _phrase_facts(index)
                    if bound:
                        if taken is None:
                            taken, given = Counter(), set()
                        for k in bound:
                            if start + k not in given:      # once, however many phrases stand over it (an inner one)
                                given.add(start + k)
                                taken[(s_tokens[start + k][0], s_tokens[start + k][1])] += 1
                    orth, written = _phrases.spellings(s_tokens, start, end, phrase)
                    entry = phrase_stats.get(index)
                    if entry is None:
                        entry = phrase_stats[index] = word_stats.default_factory()
                    entry["score"] += weight
                    entry["total_count"] += 1
                    entry["sources"].add(file_basename)
                    entry["surface"] = written
                    orths, surfaces = entry["orths"], entry["surfaces"]
                    spelled_anew = orth not in orths or written not in surfaces
                    orths[orth] += 1
                    surfaces[written] += 1
                    if label == "HighPriority": entry["high_count"] += 1
                    elif label == "LowPriority": entry["low_count"] += 1
                    elif label == "GoalContent": entry["goal_count"] += 1
                    if file_is_spoken: entry["spoken_count"] += 1
                    entry["series"].add(file_series)
                    if seq_idx < entry["min_seq"]:
                        entry["min_seq"] = seq_idx
                    file_phrases[index] += 1
                    # The plan file's spellings, for a phrase met as often as a row needs (`_phrase_uses`, as words'
                    # `_plan_keys` below).
                    if _plan_on and (_phrase_uses is None or (_phrase_uses[index] >= floor_count if _phrase_on is None
                                                                  else index in _phrase_on)):
                        met = file_phrase_spelled.get(index)
                        if met is None:
                            file_phrase_spelled[index] = (orth, written)
                        elif met.__class__ is tuple:
                            if met[0] != orth or met[1] != written:
                                file_phrase_spelled[index] = [{met[0]: None, orth: None}, {met[1]: None, written: None}]
                        else:
                            met[0][orth] = None
                            met[1][written] = None
                    # Known as a whole? Asked again only for a spelling not met before.
                    if spelled_anew and not _phrase_known.get(index):
                        _phrase_known[index] = _phrases.known_whole(phrase, (orth, written), known_words_initial,
                                                                    known_lemmas_initial, ignore_list)
                if taken:
                    file_bound.update(taken)
                    uses = Counter((t[0], t[1]) for t in sentence_unknowns if (t[0], t[1]) in taken)
                    gone = {key for key, n in uses.items() if n <= taken[key]}
                    if gone:
                        targets = targets - gone
            if named:
                # The file's line names a word the list can't offer — never where it lives only inside a set phrase
                # that takes the use (腑 in 腑に落ちる): it is learned with the phrase, as on the list.
                inside = {start + k for start, _end, index in found for k in _phrase_facts(index)[2]} if found else ()
                for t_no, key, orth in named:
                    if t_no in inside:
                        continue
                    spelled = file_unlisted.get(key)
                    if spelled is None:
                        spelled = file_unlisted[key] = Counter()
                    spelled[orth] += 1

            # 2. Update Stats for all unknown tokens in this sentence (a one-character word only where the list can
            # offer it — above)
            for key, (lemma, reading, surface, orth) in zip(unknown_keys, sentence_unknowns):
                if taken and taken.get(key):
                    taken[key] -= 1      # a use its phrase has taken (above)
                    continue

                entry = word_stats[key]
                entry["score"] += weight
                entry["total_count"] += 1
                entry["sources"].add(file_basename)
                entry["surface"] = surface
                entry["orths"][orth] += 1
                entry["surfaces"][surface] += 1
                if label == "HighPriority": entry["high_count"] += 1
                elif label == "LowPriority": entry["low_count"] += 1
                elif label == "GoalContent": entry["goal_count"] += 1
                if file_is_spoken: entry["spoken_count"] += 1
                entry["series"].add(file_series)
                
                # Track first appearance sequence
                if seq_idx < entry["min_seq"]:
                    entry["min_seq"] = seq_idx
                # The plan file's (below): the word's uses here and the spellings met here, on a record its entry
                # holds for the file it was last met in (no lookup by key per use; taken off after the pass). False:
                # a word that can't reach the list (`_plan_keys`), decided once.
                plan = entry.get("_plan")
                if plan is not False:
                    if plan is None or plan[0] != seq_idx:
                        if plan is None and _plan_keys is not None and key not in _plan_keys:
                            entry["_plan"] = False
                        else:
                            file_uses[key] = entry["_plan"] = [seq_idx, 1, (orth, surface)]
                    else:
                        plan[1] += 1
                        met = plan[2]
                        if met is None:                     # met here as a credit first (below)
                            plan[2] = (orth, surface)
                        elif met.__class__ is tuple:
                            if met[0] != orth or met[1] != surface:
                                plan[2] = [{met[0]: None, orth: None}, {met[1]: None, surface: None}]
                        else:                               # spellings met here, in order (a dict keeps the first)
                            met[0][orth] = None
                            met[1][surface] = None

            if rare:
                # Each use of a rare compound is also a use of its free parts on the list — their count, score,
                # tiers, sources and the file they are first met in; never an example sentence (above).
                rare = set(rare)
                for lemma, reading, _surface, _orth in sentence_unknowns:
                    if (lemma, reading) not in rare:
                        continue
                    for part in _view.credits((lemma, reading)):
                        file_credits[part] += 1
                        if _known(part) or _never(part):
                            continue
                        entry = word_stats[part]
                        entry["score"] += weight
                        entry["total_count"] += 1
                        entry["sources"].add(file_basename)
                        if label == "HighPriority": entry["high_count"] += 1
                        elif label == "LowPriority": entry["low_count"] += 1
                        elif label == "GoalContent": entry["goal_count"] += 1
                        if file_is_spoken: entry["spoken_count"] += 1
                        entry["series"].add(file_series)
                        if seq_idx < entry["min_seq"]:
                            entry["min_seq"] = seq_idx
                        plan = entry.get("_plan")
                        if plan is not False:
                            if plan is None or plan[0] != seq_idx:
                                if plan is None and _plan_keys is not None and part not in _plan_keys:
                                    entry["_plan"] = False
                                else:
                                    file_uses[part] = entry["_plan"] = [seq_idx, 1, None]
                            else:
                                plan[1] += 1

            # Each phrase the learner doesn't know as a whole takes the sentence as a candidate example. Its unknowns
            # are the sentence's unknown words outside it, and the words it waits for (never the i+1 of a phrase whose
            # own word is still new: 本題に入る while 本題 is); a word's examples keep their own unknowns (above).
            marks = unk_freqs = s_hash = lrs_t = None
            if found:
                marks = tuple(index for _start, _end, index in found)
                unknown_uses = None         # the sentence's unknown words, each with its uses here
                is_too_short = 1 if len(s_text) < min_chars else 0
                is_too_long = 1 if len(s_text) > preferred_max_chars else 0
                is_over_hard_max = len(s_text) > max_chars
                for start, end, index in found:
                    if _phrase_known.get(index) or (_phrase_uses is not None and (
                            _phrase_uses[index] < floor_count if _phrase_on is None else index not in _phrase_on)):
                        continue
                    entry = phrase_stats[index]
                    first_here = entry.get("_fsq") != seq_idx
                    if first_here:
                        entry["_fsq"] = seq_idx     # its first sentence in this file: below, whatever the shortlists
                    elif _table is None and not _could_take(entry, is_too_short, is_too_long, src_idx, file_is_spoken,
                                                            is_over_hard_max):
                        continue
                    if unknown_uses is None:
                        unknown_uses = Counter(unknown_keys)
                    waits = _phrase_waits[index][0]
                    inside = [(t[0], t[1]) for t in s_tokens[start:end]]
                    if not waits and unknown_uses.keys().isdisjoint(inside):
                        # No new word inside it and none waited for: the sentence's unknowns are its words' own (3.).
                        if unk_freqs is None and _shortlists:
                            unk_freqs = _unknown_counts(unique_lrs)
                        lrs, freqs = unique_lrs, unk_freqs
                    else:
                        # The unknowns outside the phrase: a word met only inside it is the phrase's own.
                        lrs = set(unknown_uses)
                        for lr in inside:
                            if lr in lrs and unknown_uses[lr] <= inside.count(lr):
                                lrs.discard(lr)
                        lrs.update(waits)
                        if rare:
                            lrs = ((lrs - rare)
                                   | {unit for lr in lrs & rare for unit in _view.units(lr) if not _known(unit)})
                        freqs = _unknown_counts(lrs) if _shortlists else None
                    if s_hash is None:
                        s_hash = plan_rules.text_hash_of(s_text)
                    if _shortlists:
                        new_ctx = _candidate(is_too_short, is_too_long,
                                             rolling_context_cost(_phrase_uses_of(index), freqs),
                                             lrs, s_text, src_idx, marks, len(freqs), s_hash, s_no)
                    if _table is not None and (first_here or not is_over_hard_max):
                        _table.add(index, src_idx, s_no, len(s_text), s_hash, lrs, marks,
                                   *_line_words(s_text, s_tokens, s_no).of_span(start, end), over=is_over_hard_max)
                    if not _shortlists:
                        continue                    # (release 2: the table alone)
                    if first_here:
                        # its first sentence in this file: the plan's (Context 1 and a near candidate wherever the file
                        # goes) kept compact, and whole while it is one of the files nearest its first meeting here
                        if _plan_on:
                            file_phrase_firsts[index] = (s_no, is_too_short, is_too_long, tuple(lrs), marks, s_hash,
                                                         len(s_text))
                        if _near_wanted(entry):
                            _near_add(entry, new_ctx)
                    _offer_context(entry, new_ctx, file_is_spoken, is_over_hard_max)

            # 3. Update Best Contexts (once per unique unknown per sentence)
            if not targets:
                continue        # an example for no word (most sentences, once most words are known)
            is_too_short = 1 if len(s_text) < min_chars else 0
            
            is_too_long = 1 if len(s_text) > preferred_max_chars else 0
            # Hard cap: sentences longer than this are excluded from the candidate pool (they
            # make poor examples); a word's own/original sentence is still kept as a fallback.
            is_over_hard_max = len(s_text) > max_chars

            # The whole library's uses of each of this sentence's unknowns (ascending) — used to score
            # each candidate by its rarer-than-target co-words (see rolling_context_cost). A word the
            # learner can read through its known word (利用者) is not one of them (U9, above).
            if unk_freqs is None and _shortlists:   # (worked out already when a set phrase here needed it, above)
                unk_freqs = _unknown_counts(unique_lrs)
            if s_hash is None:
                s_hash = plan_rules.text_hash_of(s_text)
            n_unknown = len(unk_freqs) if _shortlists else 0
            audio_too = ENSURE_AUDIO_EXAMPLE and file_is_spoken and not is_over_hard_max

            for key in targets:
                if _reachable is not None and key not in _reachable:
                    continue                # never a row: no example sentence of its is ever shown
                entry = word_stats[key]
                near_too = False
                if _table is not None and (not is_over_hard_max or entry.get("_fsq") != seq_idx):
                    _table.add(key, src_idx, s_no, len(s_text), s_hash, unique_lrs, marks or (),
                               *_line_words(s_text, s_tokens, s_no).of_word(key), over=is_over_hard_max)
                if not _shortlists:
                    entry["_fsq"] = seq_idx         # (release 2: the table alone — its first line here, kept above)
                    continue
                if entry.get("_fsq") != seq_idx:
                    # Its first sentence in this file: the plan's (Context 1 and a near candidate wherever the file
                    # goes) kept compact; whole while it is one of the files nearest its first meeting in this order
                    entry["_fsq"] = seq_idx
                    if _plan_on:
                        if lrs_t is None:
                            lrs_t = tuple(unique_lrs)
                        file_firsts[key] = (s_no, is_too_short, is_too_long, lrs_t, marks, s_hash, len(s_text))
                    near_too = _near_wanted(entry)

                # Rank this candidate by how many of the sentence's OTHER unknown words are
                # rarer than this word — a proxy for how many stay unknown when the learner
                # reaches it (common co-words are learned first) — by the whole library's counts, then
                # (F7) the unknowns, the text's hash: the same shortlist in any order (order_free_key).
                cost = rolling_context_cost(_uses(key), unk_freqs)
                candidates, best = entry["candidate_contexts"], entry["best_contexts"]
                first = entry["first_context"]
                if (not near_too and not audio_too and len(candidates) >= plan_rules.POOL
                        and len(best) >= plan_rules.POOL):
                    head = (is_too_short, is_too_long, cost, n_unknown, s_hash)
                    if head > candidates[-1][7][:5] and head > best[-1][7][:5]:
                        # no chance of the shortlist: worse than either part's worst (each part is full), on its key's
                        # first five parts already — its key isn't made
                        continue
                new_ctx = _candidate(is_too_short, is_too_long, cost, unique_lrs, s_text, src_idx, marks, n_unknown,
                                     s_hash, s_no)
                if near_too:
                    _near_add(entry, new_ctx)
                if not first:
                    entry["first_context"] = new_ctx

                # The audio shortlist is filled FIRST, apart from the main one: gating it behind the
                # main pool's decisions would make it silently useless for exactly the book-heavy
                # words that need it. YouTube first (its badge opens the video at the line), then the
                # same order-free key; roomier than it needs to be on purpose — the real i+1 cost isn't
                # known until selection, which re-weighs every entry.
                if audio_too:
                    plan_rules.keep_best(entry["audio_contexts"], new_ctx, plan_rules.AUDIO_POOL, 9, 5,
                                         plan_rules.AUDIO_POOL, 4)

                # Very long sentences make poor secondary examples — keep them only as the
                # word's own/original fallback (first_context above), not in the candidate pool.
                if is_over_hard_max:
                    continue
                plan_rules.offer_spread_later(candidates, best, _offers_of(entry), new_ctx, plan_rules.POOL, 7, 5, 4)

        
        file_token_cache[file_path] = file_counter
        file_id_cache[file_path] = walked.first
        if _plan_on:
            plan_files.append(_plan_file(file_uses, word_stats, file_phrase_spelled, phrase_stats)
                              + (file_firsts, file_phrase_firsts))
        if file_credits:
            file_credit_cache[file_path] = file_credits
        if file_phrases:
            file_phrase_cache[file_path] = file_phrases
        if file_bound:
            file_bound_cache[file_path] = file_bound
        if file_pieces:
            file_piece_cache[file_path] = file_pieces
        if _cover_sets is not None:
            _cover_sets.end_file()
        _file_said(seq_idx, file_path, file_total_words, file_known_words,
                   (file_lines, file_lines - file_unclear, file_one), len(walked), file_counted_at, file_unclear_at,
                   file_unlisted)

    # (The token store stays open until the end of the run so we can record the run-signature.)
    _progress("Reading your files", len(found_files), len(found_files))
    _progress("Counting words")

    for entry in word_stats.values():
        entry.pop("_plan", None)        # the plan file's per-file records (above): no output carries them
        entry.pop("_fsq", None)         # (the file a word's first sentence there was last recorded for)
        offers = entry.pop("_offers", None)     # the offers its shortlist hasn't taken in yet
        if offers:
            plan_rules.fold_spread(entry["candidate_contexts"], entry["best_contexts"], offers, plan_rules.POOL, 7, 5, 4)
    for entry in phrase_stats.values():
        entry.pop("_fsq", None)
        offers = entry.pop("_offers", None)
        if offers:
            plan_rules.fold_spread(entry["candidate_contexts"], entry["best_contexts"], offers, plan_rules.POOL, 7, 5, 4)
    # (`_near`, the first sentences of the files nearest each row's first meeting, stays for the pick: popped there)

    # U9's "lower": a word the learner can read through its known word (利用者) scores half — as does a compound
    # none of whose parts is an unknown (上層部).
    _halved = set()             # the keys scored half (the plan file's)
    for lr, entry in word_stats.items():
        if _readable(lr, known_words_initial, known_lemmas_initial):
            entry["score"] //= 2
            _halved.add(lr)

    # The set phrases met join the words, keyed as a word is — (Word, Reading): their lemmas and readings joined — so
    # every output below lists them the same way. No row for a phrase known or ignored as a whole, nor for one whose
    # lemmas joined are a word the library holds (the word keeps its row). A ready phrase whose real words are all
    # known scores half, as a word read through its known word does (利用者).
    phrase_keys = {}                # (Word, Reading) -> phrase index: the phrases this run may list
    # Rows two phrases share (甘い物好き spelled two ways): the one met last in the run holds it — an order the plan
    # file can't replay, so it names them.
    _shared_phrases = set()
    if phrase_stats:
        lemmas = ({key[0] for key in _counts} if _counts is not None
                  else {key[0] for counts in file_token_cache.values() for key in counts})
        for index, entry in phrase_stats.items():
            phrase = _phrase_set.entry(index)
            if _phrase_known.get(index) or phrase.word in lemmas:
                continue
            key = (phrase.word, phrase.reading)
            if key in phrase_keys:
                _shared_phrases.add(key)
            if _phrase_waits[index][1]:
                entry["score"] //= 2
                _halved.add(key)
            else:
                _halved.discard(key)        # the entry stored last holds the row (below), and its own half
            phrase_keys[key] = index
            word_stats[(phrase.word, phrase.reading)] = entry

    def _shown_kana(key, orth):
        """`Kana`: the reading shown beside a phrase row's spelling — its spelling's own (plan_rules.display_reading:
        いい感じ イイカンジ, not the dictionary's ヨイカンジ) or a word's own (plan_rules.word_reading: 信じる シンジル, 明日
        アシタ); "" wherever it is the row's Reading.
        Display only: the row stays (Word, Reading) everywhere."""
        index = phrase_keys.get(key)
        if index is None:
            kana = plan_rules.word_reading(key[0], key[1], orth) if language == "ja" else key[1]
            return "" if kana == key[1] else kana
        kana = plan_rules.display_reading(orth, _phrase_set.entry(index).display, key[1])
        return "" if kana == key[1] else kana

    # --- The word-selection floor, when it could not be fixed before the aggregation ---
    # No store and no compound table (Chinese; Japanese before the table): nothing is given back, so the
    # aggregation's own totals and counts decide it, as they always did.
    if floor_count is None:
        total_tokens = sum(s['Total Words'] for s in file_stats)
        floor_count = _floor_count(total_tokens, lambda: {
            "total_tokens": total_tokens,
            "unknown": [(_token_index.make_key(l, r), e["total_count"]) for (l, r), e in word_stats.items()]})

    # --- Your word list (WHITELIST WL-2): the rows are the list's words the library holds, not known --------------- #
    # Matched as `word_list.keys` will match this run's library map (each word's lemma and the spelling the content
    # uses: the map's own names), within the superset the walk kept examples and plan uses for (`_reachable`,
    # `_phrase_on`). None: the cut-off chooses, as always. Every selection below asks this or the cut-off, one or the other.
    _list_rows = None
    if _list_entries is not None:
        _names = _word_list.run_names({key: _display_orth(key[0], entry.get("orths"))
                                       for key, entry in word_stats.items()}, language)
        _list_rows = frozenset(
            key for key in _word_list.match(_list_entries, _names, language, _list_aliases)
            if key in word_stats and ((_phrase_on is None or phrase_keys[key] in _phrase_on) if key in phrase_keys
                                      else (_reachable is None or key in _reachable)))
        print(f"Configuration: your word list holds {len(_list_rows)} words of the library you don't know yet.")

    # --- Finished content: example sentences, never counts (F7; Sonic 2026-11-06) ------------------------------ #
    # A line the learner has already watched or read is a good example ("finished would be more valuable. Then
    # recent."; Sonic, 2026-11-06: a watched episode "as if finished"): each list row keeps up to FINISHED_POOL of its
    # sentences from what was watched — the set-aside watched episodes and Finished content, ranked by `aside_files`
    # — the easiest first, then the higher ranked, beside its shortlist, and the pick takes them first among sentences
    # of equal ease. Read as the walk reads a sentence (the same word states, rare compounds as their parts, a word
    # living inside its set phrase no example of it), sentences over the hard cap left out; never a count, a score, a
    # tier, a first sentence or a plan use.
    # Each sentence's place: (its finish rank — NOT_FINISHED for counted content —, the study place of its file).
    src_place = [(plan_rules.NOT_FINISHED, i + 1) for i in range(len(source_list))]
    _listed_rows = (set(_list_rows) if _list_rows is not None else
                    {key for key, entry in word_stats.items() if entry["total_count"] >= floor_count})
    _phrase_row_of = {index: key for key, index in phrase_keys.items() if key in _listed_rows}
    _finished = sorted((a.rank, a.path, a.source_type) for a in aside_files(language, _library["schedule"])
                       if a.rank is not None)
    if _grammar is not None:
        _grammar.met = [_row_path(path, data_dir) for _rank, path, _type in _finished]  # the grammar met in what was watched
    _listed_held = [None]

    def _listed_kids():
        """Each of the walk's key numbers: a list row's word, not a phrase's row (`_listed_rows`, below) — as an array,
        made for the keys met so far (a finished file meets new ones: added)."""
        held, keys = _listed_held[0], _walk.keys
        if held is None or len(held) < len(keys):
            at = 0 if held is None else len(held)
            more = _walk.np.fromiter((key in _listed_rows and key not in phrase_keys for key in keys[at:]), bool,
                                     len(keys) - at)
            held = _listed_held[0] = more if held is None else _walk.np.concatenate([held, more])
        return held

    if _finished and _listed_rows:
        if _phrase_set is not None and _store is not None:
            try:
                _phrases_found.update(_phrases_aside if _phrases_aside is not None else
                                      _store.phrase_matches([path for _rank, path, _type in _finished]))
            except Exception:
                pass                        # searched for below, sentence by sentence
        def _place_finished(rank, file_path, source_type):
            src_idx = _source_idx(file_path, source_type)
            while len(src_place) < len(source_list):
                src_place.append((plan_rules.NOT_FINISHED, 0))
            src_place[src_idx] = (rank, 0)
            return src_idx
        if _by_batches:
            for _batch in _core.batches(
                    [(n, f[1]) for n, f in enumerate(_finished)], lambda n, _path: _place_finished(*_finished[n]),
                    lambda e: print(f"Warning: a finished file couldn't be read for example sentences ({e}).")):
                _core.walk_batch(_batch, _walk.np.array([_source_idx(path, None) for _n, path in _batch.files]),
                                 (_listed_kids, _phrase_row_of.__contains__))
        for rank, file_path, source_type in () if _by_batches else _finished:
            src_idx = _place_finished(rank, file_path, source_type)
            try:
                walked = _walked(file_path)
                if _table is not None and _cores is not None:
                    _cores.file(file_path, _table)
            except Exception as e:
                print(f"Warning: a finished file couldn't be read for example sentences ({e}).")
                continue
            found_at = _phrases_at(file_path, walked) if _phrase_set is not None else None
            # Only a sentence holding a list row's word that may be an unknown there, or a set phrase, can be an example
            # (below): every other one is passed over on ids (the walk, above).
            if found_at is None and _phrase_set is not None:
                numbers = range(len(walked))
            else:
                numbers = walked.sentences((walked.cls >= _W_BOUND) & _listed_kids()[walked.kid])
                if found_at:
                    numbers = sorted(found_at.keys() | set(numbers))
            for s_no in numbers:
                s_text, s_tokens = walked[s_no]
                if len(s_text) > max_chars:
                    continue
                unknown_keys = []
                for t_no, (lemma, reading, surface, orth) in enumerate(s_tokens):
                    known = _word_state.get((lemma, reading))
                    if known is None:
                        key = (lemma, reading)
                        known = _word_state[key] = (word_flags(key, language, known_words_initial,
                                                               known_lemmas_initial, ignore_list, skip_singles), key)
                    state, key = known
                    if state & 2 and not has_target_language(surface, language):
                        continue
                    if state & 1:
                        continue
                    if state & 12 and (state & 4 or bound_uses(s_text, s_tokens, only=(t_no,))):
                        continue
                    unknown_keys.append(key)
                unique_lrs = set(unknown_keys)
                targets = unique_lrs
                rare = None if _rare.isdisjoint(unique_lrs) else [lr for lr in unique_lrs if lr in _rare]
                if rare:
                    targets = unique_lrs.difference(rare)
                    unique_lrs = {unit for lr in unique_lrs for unit in _view.units(lr)
                                  if not (_known(unit) or _never(unit))}
                if found_at is not None:
                    found = found_at.get(s_no, ())
                else:
                    found = _phrase_set.find(s_tokens, s_text) if _phrase_set is not None else ()
                if found:
                    taken = Counter((s_tokens[at][0], s_tokens[at][1]) for at in {
                        start + k for start, _end, index in found for k in _phrase_facts(index)[2]})
                    if taken:
                        uses = Counter(key for key in unknown_keys if key in taken)
                        targets = targets - {key for key, n in uses.items() if n <= taken[key]}
                targets = [key for key in targets if key in _listed_rows and key not in phrase_keys]
                rows_here = [(start, end, index) for start, end, index in found if index in _phrase_row_of]
                if not targets and not rows_here:
                    continue
                short = 1 if len(s_text) < min_chars else 0
                long = 1 if len(s_text) > preferred_max_chars else 0
                marks = tuple(index for _start, _end, index in found) if found else None
                s_hash = plan_rules.text_hash_of(s_text)
                for start, end, index in rows_here:
                    unknown_uses = Counter(unknown_keys)
                    waits = _phrase_waits[index][0]
                    inside = [(t[0], t[1]) for t in s_tokens[start:end]]
                    if not waits and unknown_uses.keys().isdisjoint(inside):
                        lrs = unique_lrs
                    else:
                        lrs = set(unknown_uses)
                        for lr in inside:
                            if lr in lrs and unknown_uses[lr] <= inside.count(lr):
                                lrs.discard(lr)
                        lrs.update(waits)
                        if rare:
                            rare_set = set(rare)
                            lrs = ((lrs - rare_set)
                                   | {unit for lr in lrs & rare_set for unit in _view.units(lr) if not _known(unit)})
                    freqs = _unknown_counts(lrs) if _shortlists else None
                    if _table is not None:
                        _table.add(index, src_idx, s_no, len(s_text), s_hash, lrs, marks or (),
                                   *_line_words(s_text, s_tokens, s_no).of_span(start, end))
                    if not _shortlists:
                        continue                    # (release 2: the table alone)
                    entry = word_stats[_phrase_row_of[index]]
                    plan_rules.keep_best(entry.setdefault("finished_contexts", []),
                                         _candidate(short, long, rolling_context_cost(_phrase_uses_of(index), freqs),
                                                    lrs, s_text, src_idx, marks, len(freqs), s_hash, s_no, rank),
                                         plan_rules.FINISHED_POOL, 7, 5, per_file=plan_rules.FINISHED_POOL,
                                         text_at=4)
                if targets:
                    unk_freqs = _unknown_counts(unique_lrs) if _shortlists else None
                    for key in targets:
                        if _table is not None:
                            _table.add(key, src_idx, s_no, len(s_text), s_hash, unique_lrs, marks or (),
                                       *_line_words(s_text, s_tokens, s_no).of_word(key))
                        if not _shortlists:
                            continue                # (release 2: the table alone)
                        plan_rules.keep_best(word_stats[key].setdefault("finished_contexts", []),
                                             _candidate(short, long, rolling_context_cost(_uses(key), unk_freqs),
                                                        unique_lrs, s_text, src_idx, marks, len(unk_freqs), s_hash,
                                                        s_no, rank),
                                             plan_rules.FINISHED_POOL, 7, 5, per_file=plan_rules.FINISHED_POOL,
                                             text_at=4)

    # Output Priority CSV

    # --- Recency reinforcement -------------------------------------------------------------- #
    # All else equal (same i+1 cost, same length, Finished first), prefer the example sentence whose
    # OTHER words you met recently — the one that reinforces what you just studied instead of
    # vocabulary from months ago. "Recently" is measured in FILES: a co-word counts when it was first
    # met in this word's own file, or up to `recency_files` files earlier (plan_rules.ContextPicker).
    # Only words learned during THIS journey count, so long-known vocabulary never does. Strictly a
    # tiebreaker: it can never promote a worse-i+1 or worse-length sentence.
    RECENCY_FILES = LOGIC.get("context", {}).get("recency_files", 1)

    # --- Reading-vs-listening ------------------------------------------------------------------ #
    # The spoken-rank table is precomputed at build time (it depends only on unidic + the reference
    # corpora, both fixed then), so all that happens here is a dict lookup and a division per word.
    # Loaded once, lazily: a library with no matching words still pays nothing beyond the decode.
    _MODALITY_CFG = LOGIC.get("modality", {})
    _minutes_per_file = LOGIC.get("selection", {}).get("minutes_per_file",
                                                       word_selection.MINUTES_PER_FILE)
    _listening_hours = modality.listening_hours(spoken_file_count, _minutes_per_file)
    _library_series = len(library_series)
    try:
        from app import reference_data as _reference_data
        # The ranks are Japanese words' (spoken Japanese, through unidic): a Chinese word written like one
        # (描写, 研究) would take a Japanese word's rank and its 文 badge, so a Chinese run has none.
        _spoken_ranks = _reference_data.spoken_ranks() if language == 'ja' else {}
    except Exception as e:
        # Missing/corrupt generated data must never break a run — the column just stays blank.
        print(f"Warning: reading/listening reference data unavailable ({e}).")
        _spoken_ranks = {}

    # Roll the evidence up BY LEMMA before judging. word_stats is keyed by (lemma, reading), and
    # unidic hands the same word more than one reading — 差し伸べる arrives as both サシノベ and
    # サシノベル. Judged per entry, each sees only a share of the times you actually heard the word,
    # so a word you meet every 23 hours can look unheard twice over and get flagged twice. The
    # reference rank is per-lemma anyway, so the library evidence has to be too.
    _lemma_evidence = defaultdict(lambda: {"total": 0, "spoken": 0, "series": set()})
    for (_lemma, _rdg), _d in word_stats.items():
        _e = _lemma_evidence[_lemma]
        _e["total"] += _d.get("total_count", 0)
        _e["spoken"] += _d.get("spoken_count", 0)
        _e["series"].update(_d.get("series", ()))

    def _modality_of(lemma):
        """"reading" when a word is worth a reading-first card, else None. See app/modality.py.

        Takes the LEMMA only — every input now comes from the per-lemma roll-up above, so there is
        no per-(lemma, reading) entry left for a caller to pass in. Judging one entry's share of
        the evidence is the bug this replaced."""
        if not _spoken_ranks:
            return None
        ev = _lemma_evidence.get(lemma)
        if ev is None:
            return None
        return modality.classify(
            _spoken_ranks.get(lemma),
            ev["total"],
            spoken_count=ev["spoken"],
            series_count=len(ev["series"]),
            library_series=_library_series,
            listening_hours_total=_listening_hours,
            config=_MODALITY_CFG,
        )

    preliminary_rows = []
    for (lemma, reading), data in word_stats.items():
        if _list_rows is None:
            if data["total_count"] < floor_count:
                continue
        elif (lemma, reading) not in _list_rows:
            continue

        # A phrase is looked up in the frequency lists as it is written (気がする), not as its lemmas joined.
        tier_labels = get_tier_label(_display_orth(lemma, data["orths"]) if (lemma, reading) in phrase_keys else lemma,
                                     freq_data)
        # Format tiers as "Source1:Tier1;Source2:Tier2" or "Outside" if not in any list
        tier_str = ";".join([f"{source}:{tier}" for source, tier in tier_labels]) if tier_labels else "Outside"
        source_display = group_sources(data["sources"])
        orth = _display_orth(lemma, data["orths"], data["surfaces"])

        row = {
            "Word": lemma,
            "Orth": orth,
            "Forms": _display_forms(lemma, data["orths"], data["surfaces"]),
            "Reading": reading,
            "Kana": _shown_kana((lemma, reading), orth),
            "Tier": tier_str,
            "Score": data["score"],
            "Occurrences": data["total_count"],
            "Count (High)": data["high_count"],
            "Count (Low)": data["low_count"],
            "Count (Goal)": data["goal_count"],
            # "reading" = you'll meet this in text but essentially never hear it, so it wants a
            # reading-first card. Blank means hearable OR not enough evidence — deliberately not
            # a claim. NOT named "Context ..." : both report templates collect example sentences
            # with startsWith('Context '), and such a column would render as a bogus example.
            "Modality": _modality_of(lemma) or "",
            "Sources": source_display, # Moved to end
            "_MinSeq": data["min_seq"], # Helper for sorting
            "_CandidateContexts": plan_rules.shortlist(data["candidate_contexts"], data["best_contexts"],
                                                       plan_rules.POOL, 7, 4),
            "_FirstContext": data["first_context"]
        }
        preliminary_rows.append(row)
        
    # Sort Logic: Primary = Score (Desc), Secondary = First Appearance (Asc) — and a phrase after the words it ties
    # with, so one waiting for a word never comes before it.
    preliminary_rows.sort(key=lambda x: (-x["Score"], x["_MinSeq"], (x["Word"], x["Reading"]) in phrase_keys))


    # --- The pick (F7): one rule, the plan engine's too (plan_rules.ContextPicker) ---------------------------------- #
    # Each row's shortlists are order-free (above); which of their sentences it shows is the order's — down the list,
    # against the words learned above it. Every sentence a row could show is weighed by what the picker needs: its
    # unknown co-words as formulas over the list's rows (known from the start, or learned with one of its rows, or —
    # 利用者, 上層部 — read through ones that are: LearningView.known_when), the set phrases on the list in it, its
    # lengths, its source; the plan file carries the same tables, so a re-pick after a move is this pick.
    row_keys = ([key for key in word_stats if key in _list_rows] if _list_rows is not None else
                [key for key, entry in word_stats.items() if entry["total_count"] >= floor_count])
    row_of = {key: k for k, key in enumerate(row_keys)}
    rows_of_lemma = defaultdict(list)                   # lemma -> the word rows that teach it (never a phrase row)
    for key, k in row_of.items():
        if key not in phrase_keys:
            rows_of_lemma[key[0]].append(k)

    def _atom(lr):
        """When `lr` is known: from the start (KnownWord.json, ignored), or once a word row of its lemma is learned."""
        if lr in known_words_initial or lr[0] in known_lemmas_initial or lr[0] in ignore_list:
            return plan_rules.TRUE
        return tuple((k,) for k in rows_of_lemma.get(lr[0], ()))

    coword_of, cowords = {}, []                         # (lemma, reading) -> its id; [(its row or -1, clauses)]
    coword_lrs = []                                     # id -> its (lemma, reading)

    def _coword(lr):
        c = coword_of.get(lr)
        if c is None:
            clauses = plan_rules.clauses_or(_atom(lr), _view.known_when(lr, _atom))
            c = coword_of[lr] = -1 if clauses == plan_rules.TRUE else len(cowords)
            if c >= 0:
                own = row_of.get(lr, -1)
                cowords.append((own if lr not in phrase_keys else -1, clauses))
                coword_lrs.append(lr)
        return c

    def _ids(lrs):
        """A sentence's co-word ids, ascending (one known from the start, -1, left out)."""
        try:
            ids = sorted(map(coword_of.__getitem__, lrs))   # (each one numbered by key before the table: below)
        except KeyError:
            ids = sorted(map(_coword, lrs))
        return tuple(ids[bisect.bisect_left(ids, 0):])

    phrase_row_ids = {index: row_of[key] for index, key in _phrase_row_of.items() if key in row_of}
    sentence_of, sentences = {}, []                     # a candidate -> its id; the picker's table (with texts)
    _tagger = tokenizer.tagger if language == "ja" else None

    def _sentence(ctx):
        """The id of candidate `ctx` in the picker's table (one per sentence and unknowns: a phrase's unknowns are
        its own)."""
        found = (ctx[4], ctx[5], id(ctx[3]))
        s = sentence_of.get(found)
        if s is None:
            text = ctx[4].strip()
            shown = strip_verse_number(text, _tagger) if _tagger is not None and text else text
            ids = _ids(ctx[3])
            crowd = tuple(sorted({phrase_row_ids[i] for i in ctx[6] if i in phrase_row_ids})) if ctx[6] else ()
            s = sentence_of[found] = len(sentences)
            sentences.append((text, None if shown == text else shown, ctx[0], ctx[1], ctx[5], ids, crowd, ctx[8],
                              plan_rules.text_hash_of(ctx[4]), len(ctx[4])))
            _keep[found] = ctx                  # (the candidate stays alive while its id is: id(ctx[3]) is its key)
        return s

    # Every listed row's first sentence in each file (the plan's per-file "fs"), by row — never the order the walk met
    # them in (packed below, after the table)
    phrase_row_key = {index: key for key, index in phrase_keys.items()}
    held_of = []                                        # per file: [(row, record)]
    for record in plan_files:
        held = []
        for key, rec in record[3].items():
            k = row_of.get(key)
            if k is not None and key not in phrase_keys:
                held.append((k, rec))
        for index, rec in record[4].items():
            k = row_of.get(phrase_row_key.get(index))
            if k is not None and phrase_keys.get(phrase_row_key.get(index)) == index:
                held.append((k, rec))
        held.sort(key=lambda kr: kr[0])
        held_of.append(held)

    # The co-words numbered by their key before any sentence names one, each sentence's in that order: they arrive in
    # the order a set gives them (a sentence's unknowns), which moves with the process's hash seed — the plan must be
    # the same bytes run to run. Every co-word the table and the first sentences below will name: each row's first
    # sentence, shortlist, Finished, audio and near sentences', and each listed row's first sentence in each file's.
    def _coword_key(lr):
        return str(lr[0]), lr[1] is None, str(lr[1])

    named = set()
    lrs_of = itemgetter(3)
    for r in preliminary_rows:
        data = word_stats[(r["Word"], r["Reading"])]
        if data["first_context"] is not None:
            named.update(data["first_context"][3])
        for part in (r["_CandidateContexts"], data.get("finished_contexts") or (), (data.get("_near") or ())[1:],
                     data["audio_contexts"] if ENSURE_AUDIO_EXAMPLE else ()):
            named.update(chain.from_iterable(map(lrs_of, part)))
    for held in held_of:
        named.update(chain.from_iterable(rec[3] for _k, rec in held))
    for lr in sorted(named, key=_coword_key):
        _coword(lr)
    del named

    _keep = {}
    picked = {}                                         # row -> (first, shortlist + Finished, audio): the plan file's
    nearby = {}                                         # row -> its first sentences in the next files holding it
    for r in preliminary_rows:
        target_lr = (r["Word"], r["Reading"])
        data = word_stats[target_lr]
        first = data["first_context"]
        finished = data.get("finished_contexts") or ()
        near = [s for s in map(_sentence, (data.pop("_near", None) or ())[1:]) if len(sentences[s][0]) <= max_chars]
        pool = [_sentence(c) for c in r["_CandidateContexts"]] + [_sentence(c) for c in finished]
        audio = ([_sentence(c) for c in data["audio_contexts"]]
                 + [_sentence(c) for c in finished if src_audio_rank[c[5]] < 2]) if ENSURE_AUDIO_EXAMPLE else []
        picked[row_of[target_lr]] = (None if first is None else _sentence(first), pool, audio)
        nearby[row_of[target_lr]] = near             # (the order's: never the plan's pools)
    sentence_of.clear()                                 # (the table is whole: its lookup is done with)
    _keep.clear()

    # Every listed row's first sentence in each file (the plan's per-file "fs"): kept without its text (`Firsts`),
    # their ids after the table's, the compact records let go as they are packed
    first_rows = []

    def _slim(f, rec):
        s_no, short, long, lrs, marks, text_hash, chars = rec
        ids = _ids(lrs)
        crowd = tuple(sorted({phrase_row_ids[i] for i in marks if i in phrase_row_ids})) if marks else ()
        first_rows.append((f, s_no, short, long, ids, crowd, text_hash, chars))
        return len(sentences) + len(first_rows) - 1

    for f, record in enumerate(plan_files):
        ids = []
        for k, rec in held_of[f]:
            ids += (k, _slim(f, rec))
        held_of[f] = None                               # (its records let go with the file's old line)
        plan_files[f] = record[:3] + (ids,)
    del held_of

    # (Numbered by key above; a co-word named nowhere there would come after them: put back in order.)
    order = sorted(range(len(cowords)), key=lambda c: _coword_key(coword_lrs[c]))
    if order != list(range(len(cowords))):
        renumber = [0] * len(cowords)
        for new_id, c in enumerate(order):
            renumber[c] = new_id
        cowords[:] = [cowords[c] for c in order]
        sentences[:] = [row[:5] + (tuple(sorted(renumber[c] for c in row[5])),) + row[6:] for row in sentences]
        first_rows[:] = [row[:4] + (tuple(sorted(renumber[c] for c in row[4])),) + row[5:] for row in first_rows]
        del renumber

    while len(src_place) < len(source_list):
        src_place.append((plan_rules.NOT_FINISHED, 0))
    picker = plan_rules.ContextPicker(sentences, cowords, plan_rules.context_limit(args.max_contexts), src_place.__getitem__,
                                      src_audio_rank.__getitem__, only_i_plus_one=ONLY_I_PLUS_ONE,
                                      ensure_audio=ENSURE_AUDIO_EXAMPLE,
                                      recency_files=RECENCY_FILES) if _shortlists else None

    _progress("Picking sentences")
    output_rows = []
    chosen_rows = []                    # (row, its word_stats entry, its sentences): their columns once all are picked
    for r in preliminary_rows:
        target_lr = (r["Word"], r["Reading"])
        target_seq = r["_MinSeq"]       # the file where the learner first meets THIS word
        k = row_of[target_lr]
        first, pool, audio = picked[k]
        if picker is None:
            chosen = ()                 # release 2: the one reader's, once the list's order is known (below)
        else:
            chosen = picker.pick(k, target_seq, first, pool + nearby[k], audio)
        if chosen is None:
            words_skipped_i_plus_one += 1
            continue                    # Only i+1 and no i+1 sentence: skip this word entirely

        chosen_rows.append((r, word_stats[target_lr], chosen))
        # Learned here: later rows count it as known, and prefer sentences that reuse it (recency)
        if picker is not None:
            picker.learn(k, target_lr in phrase_keys, target_seq)

        del r["_CandidateContexts"] # Cleanup
        if "_FirstContext" in r:
            del r["_FirstContext"]
        output_rows.append(r)

    # The progressive pass's inputs (the pass itself runs after the list is written, below), made here: at release 2
    # the list's sentences weigh what is taught before each word in the order it is studied, which the pass gives.
    # Work with a COPY of known words so we don't pollute the global set if we re-run logic, 
    # but here we just have one run.
    # We need a new set tracking "Learned in this session" to exclude from later files.
    
    # Start with initial known
    session_known = set(known_words_initial)
    session_lemmas = set(known_lemmas_initial)
    word_state = _word_state.get
    # The plan file's: every list key (in word_stats' order) and, per file, what this pass reads of the words a list
    # word's lemma names — (Total Count, the baseline known, [k, count, …], {k: uses a phrase took}, {lemma: count}).
    plan_keys = row_keys if _plan_on else []        # (the pick's rows: the same keys, in word_stats' order)
    plan_index = {key: k for k, key in enumerate(plan_keys)}
    plan_lemmas = {key[0] for key in plan_keys if key not in phrase_keys}
    plan_prog = []
    file_growth = []        # Kura-GS: each file's (known before any file, counted, the words not known) — the store's
    
    _known_held = [None]

    def _known_kids():
        """Each of the walk's key numbers: known before any file, or a one-character word the list never offers
        (`_word_state`'s bits 1 and 4) — as an array, made for the keys met so far."""
        held, keys = _known_held[0], _walk.keys
        if held is None or len(held) < len(keys):
            at = 0 if held is None else len(held)
            more = _walk.np.fromiter((_word_state[key][0] & 5 != 0 for key in keys[at:]), bool, len(keys) - at)
            held = _known_held[0] = more if held is None else _walk.np.concatenate([held, more])
        return held

    def _progressive_files():
        """Each file as the progressive pass reads it (`plan_rules.progressive_pass`), and the plan file's record of
        it: the words not known before any file, in the file's order (their uses after pieces, and those a phrase
        took), and the rare compounds' and the set phrases' credits. The plan's records (`plan_prog`, `file_growth`)
        are made by the first pass only (release 2 asks the pass again with fewer words listed: the same records)."""
        record = not plan_prog and not file_growth
        for file_path, _label, _weight, _source_type in found_files:
            # Reuse the (lemma, reading) multiset captured during the aggregation pass instead of
            # re-tokenizing. Deterministic: same tokenizer + same text => same tokens. The rare
            # cache-miss branch reads the file again as the walk reads it (its songs left out too), so behaviour is
            # never wrong, only slower.
            file_total_tokens = 0
            file_baseline_known_count = 0     # Strictly initial known (JSON + Ignore)
            held = file_id_cache.get(file_path)
            if held is not None:
                # On the walk's arrays (G5): the words known before any file — and the one-character words the list
                # never offers, nothing to learn either (§ One-character words) — summed at once; only the others,
                # in the file's order, walked below.
                ids, uses = held
                known = _known_kids()[ids]
                file_total_tokens = int(uses.sum())
                file_baseline_known_count = int(uses[known].sum())
                fresh = zip([_walk.keys[k] for k in ids[~known].tolist()], uses[~known].tolist())
            else:
                file_counter = Counter((l, r) for _s_text, s_tokens in _sentences_of(file_path)
                                       for (l, r, s, o) in s_tokens)
                fresh = []
                for key, count in file_counter.items():
                    lemma = key[0]
                    file_total_tokens += count
                    # Check strictly against initial known list — known then in the session too (it starts from that
                    # list) — and a one-character word the list never offers: nothing to learn either. The
                    # aggregation asked both of every word it met (`_word_state`: bits 1 and 4); a file read here
                    # again asks.
                    known = word_state(key)
                    if known is None:
                        state = ((1 if (lemma in ignore_list or key in known_words_initial
                                        or lemma in known_lemmas_initial) else 0) + (4 if _never(key) else 0))
                    else:
                        state = known[0]
                    if state & 5:
                        file_baseline_known_count += count
                    else:
                        fresh.append((key, count))

            # A word whose every use here went to its phrase (it lives only inside it) is not met here on its own.
            file_bound = file_bound_cache.get(file_path)
            # A one-kanji list word's uses here as a piece of something else (三年's 年) are nothing to learn here.
            file_pieces = file_piece_cache.get(file_path)
            plan_tokens, plan_bound, plan_siblings = [], {}, {}
            keys, counts, bounds = [], [], []

            for key, count in fresh:
                lemma = key[0]
                if file_pieces and key in file_pieces:
                    file_baseline_known_count += file_pieces[key]
                    count -= file_pieces[key]
                    if count <= 0:
                        continue
                bound = file_bound.get(key, 0) if file_bound else 0
                if lemma in plan_lemmas:
                    k = plan_index.get(key)
                    if k is None:
                        plan_siblings[lemma] = plan_siblings.get(lemma, 0) + count
                    else:
                        plan_tokens += (k, count)
                        if file_bound and key in file_bound:
                            plan_bound[k] = file_bound[key]
                keys.append(key)
                counts.append(count)
                bounds.append(bound)

            if record:
                plan_prog.append((file_total_tokens, file_baseline_known_count, plan_tokens, plan_bound,
                                  plan_siblings))
                file_growth.append((file_baseline_known_count, file_total_tokens, len(keys)))

            # A word met in this file only inside a rarer compound is met here too — its row sits here — but learning
            # it makes none of this file's tokens known: coverage stays in the tokenizer's words.
            credits = [(key, count) for key, count in file_credit_cache.get(file_path, {}).items()
                       if not (key[0] in ignore_list or _never(key))]
            # So is a set phrase met here — a row of its own, in the file it is first met in — which makes none of the
            # file's tokens known either: learning 気がする adds nothing to what 気 and する already cover.
            phrases = []
            if phrase_keys:
                for index, count in file_phrase_cache.get(file_path, {}).items():
                    phrase = _phrase_set.entry(index)
                    key = (phrase.word, phrase.reading)
                    if key in phrase_keys:
                        phrases.append((key, count))
            yield file_total_tokens, file_baseline_known_count, (keys, counts, bounds), (), credits, phrases

    _no_stats = {"score": 0, "total_count": 0, "high_count": 0, "low_count": 0, "goal_count": 0,
                 "final_context_1": "", "final_context_2": "", "final_context_3": ""}

    def _rank_of(key):
        stats = word_stats.get(key, _no_stats)
        return stats["score"], stats["total_count"]

    if floor_count > 0 or _list_rows is not None:
        # The pass's `keep` and `rank` (G5), asked once a word not known in each file: the words listed — on the
        # list's rows (`valid_lrs`, made anew each round) and met as often as the cut-off asks — one set, and each
        # one's rank (Score, then Occurrences, highest first) one integer, ties sharing it so the pass's stable sort
        # keeps the order met: made once a round, never a lookup and a compare a word a file. (A cut-off of 0 lists a
        # word no file counted too, which no set made of the counted holds: asked word by word, below.)
        _listing = [object(), None, None]   # (made for no round yet)

        def _listed(key):
            if _listing[0] is not valid_lrs:
                listed = frozenset(k for k in (word_stats if valid_lrs is None else valid_lrs)
                                   if (word_stats.get(k, _no_stats)["total_count"] >= floor_count if _list_rows is None
                                       else k in _list_rows))
                at = {rank: n for n, rank in enumerate(sorted({_rank_of(k) for k in listed}))}
                _listing[:] = valid_lrs, listed, {k: at[_rank_of(k)] for k in listed}
            return key in _listing[1]

        def _rank(key):
            return _listing[2][key]

        def _listing_now():
            _listed(None)
            return _listing[1], _listing[2]
    else:
        _listing_now = None
        def _listed(key):
            if valid_lrs is not None and key not in valid_lrs:
                return False
            return word_stats.get(key, _no_stats)["total_count"] >= floor_count
        _rank = _rank_of

    _read_files = [None]            # the pass's files on the walk's arrays (walk_core.FilesRead), read once

    def _progressive_passes():
        """The progressive pass over every file, for the words listed now, on the walk's arrays; None where it can't be
        (a file the walk didn't number, a word that waits for its file: Coverage % by episode)."""
        if not _by_batches or _listing_now is None or _cover_learn_at is not None or (
                _read_files[0] is None and (plan_prog or file_growth)):
            return None
        files = _read_files[0]
        if files is None:
            files = _read_files[0] = walk_core.FilesRead(_walk, _known_kids(), plan_index, plan_lemmas)
            row_of_phrase, asked = {}, []
            for file_path, _label, _weight, _source_type in found_files:
                phrases = []
                for index, count in file_phrase_cache.get(file_path, {}).items() if phrase_keys else ():
                    key = row_of_phrase.get(index)
                    if key is None:
                        phrase = _phrase_set.entry(index)
                        key = (phrase.word, phrase.reading)
                        key = row_of_phrase[index] = key if key in phrase_keys else ()
                    if key:
                        phrases.append((key, count))
                asked.append((
                    file_id_cache[file_path], file_piece_cache.get(file_path), file_bound_cache.get(file_path),
                    [(key, count) for key, count in file_credit_cache.get(file_path, {}).items()
                     if not (key[0] in ignore_list or _never(key))], phrases))
            for said, growth in files.read(asked):
                plan_prog.append(said)
                file_growth.append((said[1], said[0], growth))
        return files.rounds(known_words_initial, known_lemmas_initial, *_listing_now())

    def _finish_table():
        """The sentence table this walk packed (`Packer.finish`), on the plan's rows, sources and co-words' rule (one
        rule, numbered by key as the plan's are); its places and run signature are set as it is written (below)."""
        if _cores is not None:
            _cores.settle(_table)
            _counted[:] = _cores.counted
        signed = {os.path.abspath(entry[0]): entry for entry in (_sig_parts or {}).get("files") or ()}

        def _source_digest(source):
            """A source's own digest (`sentence_table.source_digest`: its path in one spelling, its stat and kind)
            from its run-signature entry; a Finished file's as a set-aside file's is made (run_signature_parts'
            "reference")."""
            entry = signed.get(source["abs"])
            if entry is None:
                try:
                    st = os.stat(source["abs"])
                    stat = [st.st_mtime, st.st_size]
                except OSError:
                    stat = None
                entry = [source["abs"], stat, None, None, source["type"]]
            return sentence_table.source_digest(entry[0], entry[1], entry[4])
        return _table.finish(
            row_keys, lambda w: row_of.get(_phrase_row_of.get(w) if isinstance(w, int) else w),
            lambda lr: plan_rules.clauses_or(_atom(lr), _view.known_when(lr, _atom)),
            lambda lr: row_of.get(lr, -1) if lr not in phrase_keys else -1, _coword_key,
            lambda index: row_of.get(_phrase_row_of.get(index)),
            [[s["path"], s["type"], _source_digest(s)] for s in source_list],
            {"engine": engine_id(), "run_signature": _run_sig, "language": language})

    # The Context / Src columns, once every row is picked: Sentences per word's own number, or under All (0) as many as
    # the row given the most has (`plan_rules.context_columns`). Still the last keys of each row, as before.
    # Coverage % (COVERAGE-SENT; app/sentence_cover.py): the rows the list keeps — one answer for the list's sentences
    # (release 2, below) and the list's write, kept for the rows it was asked of. Returns (the kept keys, ascending row
    # numbers kept, the Cut); a learner moved over (`coverage_move`) first gets the sentence % the old word cut gave.
    _cover_memo, _cover_learn_at, _cover_moved = [None, None], None, []

    def _word_cut(rows, target):
        """The retired word cut's rows (the move only): the list's first rows until `target` % of the tokens are known
        (a phrase row adds none), 0 when met already, every row when never."""
        total = sum(s['Total Words'] for s in file_stats)
        known = sum(s['Known Count'] for s in file_stats)
        if total <= 0:
            return len(rows)
        if known * 100 >= target * total:
            return 0
        for n, r in enumerate(rows, 1):
            if (r["Word"], r["Reading"]) not in phrase_keys:
                known += r['Occurrences']
            if known * 100 >= target * total:
                return n
        return len(rows)

    def _cover_cut(rows):
        nonlocal _cover_learn_at
        if _cover_memo[0] is rows:
            return _cover_memo[1]
        import numpy as np
        keys = [(r["Word"], r["Reading"]) for r in rows]
        phrase = [key in phrase_keys for key in keys]
        cover = sentence_cover.Cover(_cover_sets or sentence_cover.Sets(), file_ks, keys, phrase, np)
        if args.coverage_move and not _cover_moved and cover.total:
            sentences = moved_target(cover.clear_after(_word_cut(rows, args.coverage_move)), cover.total)
            _cover_moved.append((args.coverage_move, sentences))
            print(f"Coverage % now counts sentences: {args.coverage_move}% of words was {sentences}% of sentences.")
            args.target_coverage = sentences
        if args.coverage_order == sentence_cover.CONTENT:
            cut = cover.by_episode(args.target_coverage)
            last = cut.rows[-1] if cut.rows else -1     # a phrase row is kept above the last word kept, as by Score
            kept_rows = sorted(set(cut.rows) | {i for i in range(last) if phrase[i]})
            _cover_learn_at = {keys[r]: f for r, f in cut.at.items()}
        else:
            cut = cover.by_score(args.target_coverage)
            kept_rows, _cover_learn_at = cut.rows, None
        _cover_memo[:] = rows, ({keys[i] for i in kept_rows}, kept_rows, cut)
        return _cover_memo[1]

    def _cover_keep(listed):
        """The progressive pass's `keep` (and its files) under Coverage % by episode: a word waits for the file it is
        learned in (`Cut.at`), so the journey shows it where the cut took it; else `listed` and the files as they are."""
        if _cover_learn_at is None:
            return listed, lambda files: files
        at, learn_at = [0], _cover_learn_at

        def files_of(files):
            for at[0], file in enumerate(files):
                yield file
        return (lambda key: listed(key) and learn_at.get(key, 0) <= at[0]), files_of

    _passes = None                  # release 2: the progressive pass the list's sentences were weighed by (below)
    _finished = _chooser = None     # release 2: the table, finished before the list is written, and its one reader
    if picker is None:
        # Release 2 (SPEC § 10.3, § 5.2): no shortlist was kept — the list's own sentences are the one reader's over
        # the table this walk packed (`ListSentences`: the redraw's call too, so a Generate and a redraw show the
        # same), weighed by what is taught before each word in the order it is studied (the progressive list: the
        # table's `places`). *Only i+1*: a word the reader gives no clean line is left off and the order asked again
        # without it, until every word left has one (the lead's ruling: by the study order, PROVISIONAL).
        def _covered(rows):
            """The listed words once the coverage target cuts `rows` (as the list is cut below); None: no list."""
            if not rows:
                return None
            if args.target_coverage > 0:
                return _cover_cut(rows)[0]
            return {(r["Word"], r["Reading"]) for r in rows}

        try:
            _finished = _finish_table()
            _chooser = ListSentences(language, args.max_contexts, bool(ONLY_I_PLUS_ONE), table=_finished,
                                     tagger=tokenizer.tagger if language == "ja" else None, settings=_settings,
                                     store=_store)
        except Exception as e:
            print(f"Warning: could not make the sentence table ({e}); the list shows no sentences this time.")
        _left_off, _got, _files_read = set(), {}, None
        while True:
            _rows = [r for r in output_rows if (r["Word"], r["Reading"]) not in _left_off]
            valid_lrs = _covered(_rows)
            _passes = _progressive_passes()
            if _passes is None and _files_read is None and ONLY_I_PLUS_ONE and _chooser is not None:
                # (each file as the pass reads it: the same at every round, only the words listed change — *Only
                # i+1*'s rounds built them all again, E-L2G 4; kept for the rounds alone)
                _files_read = list(_progressive_files())
            # (Coverage % counts sentences: no file stops at a share of its tokens; by episode, a word waits for its file)
            _keep, _files_of = _cover_keep(_listed)
            _passes = _passes if _passes is not None else list(plan_rules.progressive_pass(
                _files_of(_files_read if _files_read is not None else _progressive_files()),
                set(known_words_initial), set(known_lemmas_initial), itemgetter(0), _keep, _rank))
            if _chooser is None:
                break
            _order, _at = {}, 0
            for _file_rows, _baseline, _total in _passes:
                for _row in _file_rows:
                    _order.setdefault(_row[0], _at)
                    _at += 1
            _asked = [(r["Word"], r["Reading"]) for r in _rows]
            if valid_lrs is not None:
                _asked = [key for key in _asked if key in valid_lrs]
            try:
                _got = _chooser(_asked, _order)
            except Exception as e:
                print(f"Warning: could not read the sentence table ({e}).")
                _got = None
            if _got is None:
                # The reader could not answer (a table damaged inside, a moment it can't read): the list shows no
                # sentences this time, and no word is left off for want of one — the list again with every word.
                print("Warning: the list shows no sentences this time.")
                _chooser, _got = None, {}
                if _left_off:
                    _left_off = set()
                    continue
                break
            _empty = {key for key in _asked if not _got.get(key)} if ONLY_I_PLUS_ONE else None
            if not _empty:
                break
            _left_off |= _empty
        _files_read = _read_files[0] = None     # (the rounds are over: each file as the pass read it, let go)
        if _chooser is not None:
            _chooser.memo.clear()           # (the rounds are over: what they shared — every file's text — let go)
        output_rows, _l2_valid = _rows, valid_lrs
        words_skipped_i_plus_one = len(_left_off)
        n_columns = plan_rules.context_columns(args.max_contexts, (len(cols) // 2 for cols in _got.values()))
        for r in output_rows:
            data = word_stats[(r["Word"], r["Reading"])]
            cols = _got.get((r["Word"], r["Reading"])) or ()
            for i in range(n_columns):
                context_val, src_val = (cols[2 * i], cols[2 * i + 1]) if len(cols) > 2 * i else ("", "")
                r[f"Context {i+1}"], r[f"Src {i+1}"] = context_val, src_val
                data[f"final_context_{i+1}"], data[f"final_src_{i+1}"] = context_val, src_val
        chosen_rows = []
    else:
        n_columns = plan_rules.context_columns(args.max_contexts, (len(chosen) for _r, _d, chosen in chosen_rows))
    for r, data, chosen in chosen_rows:
        for i in range(n_columns):
            has_ctx = len(chosen) > i
            context_val = picker.shown(chosen[i]) if has_ctx else ""
            r[f"Context {i+1}"] = context_val
            # Where that sentence came from. Deliberately NOT named "Context Source N": both report
            # templates collect extra examples with startsWith('Context '), so such a column would
            # be rendered as another example sentence.
            src_val = ""
            if has_ctx:
                _si = sentences[chosen[i]][4]
                if _si is not None and _si < len(source_list):
                    src_val = source_list[_si]["path"]
            r[f"Src {i+1}"] = src_val
            # Save back to data dictionary for progressive report and json dumping
            data[f"final_context_{i+1}"] = context_val
            data[f"final_src_{i+1}"] = src_val
    del chosen_rows

    _progress("Writing your list")          # results/ is written from here on: a cancel waits for the end (W1.3)
    # The listed words, once the list is written; None: no list, so nothing below is held back. Bound here rather
    # than tested with `in locals()`, which copies every local of this function on each test (a word, per file).
    valid_lrs = None
    _page_priority = _page_rows = None      # the two lists as the journey reads them, when this run wrote them
    if output_rows:
        n_listed = len(output_rows)         # (the rows the list keeps: the coverage target cuts it below)

        # TARGET COVERAGE LOGIC — Coverage % counts sentences (COVERAGE-SENT): the rows `_cover_cut` keeps, written first
        # in the list's order (by Score they are its first rows; by episode they need not be)
        _written = output_rows
        if args.target_coverage > 0:
            valid_lrs, kept_rows, cut = _cover_cut(output_rows)
            n_listed = len(kept_rows)
            if len(kept_rows) != (kept_rows[-1] + 1 if kept_rows else 0):
                _written = [output_rows[i] for i in kept_rows] + [r for r in output_rows
                                                                  if (r["Word"], r["Reading"]) not in valid_lrs]
            words = sum(1 for i in kept_rows if (output_rows[i]["Word"], output_rows[i]["Reading"]) not in phrase_keys)
            pct = 100.0 * cut.clear / cut.total if cut.total else 100.0
            print(f"Sentences with no new word: {100.0 * cover_before(file_ks):.2f}% now "
                  f"(Target: {args.target_coverage}%, {args.coverage_order} order)")
            if not words and cut.reached:
                print(f"Goal Achieved: {args.target_coverage}% of sentences already hold no new word ({pct:.2f}%).")
            elif cut.reached:
                print(f"Successfully reached {pct:.2f}% of sentences with no new word by adding {words} words.")
            else:
                print(f"Note: Could only reach {pct:.2f}% of sentences with no new word after adding {words} words.")
                print("  (The other sentences hold a word said too rarely to be listed.)")
        else:
            valid_lrs = {(r["Word"], r["Reading"]) for r in output_rows[:n_listed]}
        _columns = [c for c in dict.fromkeys(chain.from_iterable(output_rows)) if c != "_MinSeq"]   # (a helper key)
        _page_priority = write_list(lambda tmp: write_rows(tmp, _written, _columns, n_listed,
                                                           _page_keep(args, True)), OUTPUT_CSV)
        try:
            print(f"Saved priority list to {OUTPUT_CSV}")
        except UnicodeEncodeError:
            print("Saved priority list to CSV.")
    else:
        # Written empty (its header alone), never left as it was: an export, New arrivals, Connect and surasura-cli read
        # this run's list — none — never an earlier Generate's, or the other language's
        _page_priority = write_list(lambda tmp: write_rows(tmp, [], list(PRIORITY_HEAD), keep=_page_keep(args, True)),
                                    OUTPUT_CSV)
        print("No unknown words found!")
    if _cover_moved and save_coverage_move(language, *_cover_moved[0]):
        # COVERAGE-SENT: the move kept, once — and the run signed as the run after it (its target the moved one, no
        # move), the args the window's next Generate passes, so that Generate reuses this one (as the auto band's)
        _sig_parts = dict(_sig_parts, args=_moved_args(_sig_parts["args"], _cover_moved[0][1]))
        _run_sig = signature_digest(_sig_parts, chunked=False)

    OUTPUT_STATS_JSON = os.path.join(RESULTS_DIR, "file_statistics.json")
    with open(OUTPUT_STATS, 'w', encoding='utf-8') as f:
        f.write("--- File Statistics ---\n")
        f.write(f"Configuration: Skip Single Chars = {skip_singles}\n")
        if ONLY_I_PLUS_ONE:
             f.write(f"i+1 Constraint: {words_skipped_i_plus_one} Words Evaluated & Skipped\n")
        f.write("\n")
        for stat in file_stats:
            f.write(f"File: {stat['File']}\n")
            f.write(f"  Total Words: {stat['Total Words']}\n")
            f.write(f"  Known Words: {stat['Known Count']}\n")
            f.write(f"  Coverage: {stat['Coverage (%)']}%\n")
            f.write(f"  Known sentences: {stat.get('Known Sentences (%)', 0)}%\n")
            f.write("\n")
        try:
            print(f"Saved stats to {OUTPUT_STATS}")
        except UnicodeEncodeError:
            print("Saved stats to file.")
    
    with open(OUTPUT_STATS_JSON, 'w', encoding='utf-8') as f:
        f.write(json.dumps(file_stats, ensure_ascii=False))       # (no indent: the C encoder; every reader parses it)
    try:
        print(f"Saved JSON stats to {OUTPUT_STATS_JSON}")
    except UnicodeEncodeError:
        print("Saved JSON stats.")

    # Output Raw Word Stats for GUI
    OUTPUT_WORD_STATS = os.path.join(RESULTS_DIR, "word_stats.json")
    # Convert word_stats to JSON-serializable format
    # Keys are (lemma, reading) tuples -> Convert to string "lemma|reading"
    # Values have sets -> Convert to lists
    # By default word_stats.json is LEAN: it drops the raw sentence-selection INPUTS — the up-to-30
    # `candidate_contexts` pool and the word's own `first_context` — which are ~99% of the file's size
    # on a large library and which NOTHING reads back (selection happens in-memory; the CHOSEN sentences
    # live in the CSV and in final_context_N below). Set SURASURA_DEBUG_WORD_STATS=1 to include the full
    # pool when debugging why a word got the example sentences it did. All stats + final_context_N are
    # always kept, so the Content Manager fallback and any inspection of the chosen sentences still work.
    _debug_word_stats = bool(os.environ.get("SURASURA_DEBUG_WORD_STATS"))
    serializable_stats = {}
    for (lemma, reading), data in word_stats.items():
        if valid_lrs is not None and (lemma, reading) not in valid_lrs:
            continue

        key = f"{lemma}|{reading}"
        serializable_data = data.copy()
        serializable_data.pop("_near", None)    # (F7: the pick's working list, never an output)
        serializable_data["sources"] = list(data["sources"])
        # `series` is a set like `sources`; JSON has no set type. Kept as a COUNT rather than the
        # names — nothing reads the names back, and on a large library storing them would inflate
        # word_stats.json for no purpose (the file was deliberately slimmed for exactly this reason).
        serializable_data["series"] = len(data.get("series", ()))

        if _debug_word_stats:
            # Full dump: keep the raw selection inputs, converting their unique_lrs sets to lists.
            if "candidate_contexts" in serializable_data:
                serializable_data["candidate_contexts"] = [
                    (ctx[0], ctx[1], ctx[2], list(ctx[3]), ctx[4], ctx[5])
                    for ctx in serializable_data["candidate_contexts"]
                ]
            if serializable_data.get("first_context"):
                ctx = serializable_data["first_context"]
                serializable_data["first_context"] = (ctx[0], ctx[1], ctx[2], list(ctx[3]), ctx[4], ctx[5])
            # Same treatment for the audio pool — its entries carry the same unique_lrs SET, and
            # json.dump would raise on it, taking the whole run down in debug mode.
            for pool in ("audio_contexts", "finished_contexts", "best_contexts"):
                if serializable_data.get(pool):
                    serializable_data[pool] = [(c[0], c[1], c[2], list(c[3]), c[4], c[5])
                                               for c in serializable_data[pool]]
        else:
            # Lean default: drop the heavy, unread selection inputs (from the COPY only — the in-memory
            # word_stats keeps them for the progressive pass that runs after this).
            serializable_data.pop("candidate_contexts", None)
            serializable_data.pop("first_context", None)
            serializable_data.pop("audio_contexts", None)
            serializable_data.pop("finished_contexts", None)
            serializable_data.pop("best_contexts", None)
            # Emitted as the CSVs' `Forms` column; nothing reads it back from here.
            serializable_data.pop("surfaces", None)

        serializable_stats[key] = serializable_data

    with open(OUTPUT_WORD_STATS, 'w', encoding='utf-8') as f:
        # One write of the whole text: json.dump writes it piece by piece (about a million writes here), and only
        # json.dumps with no indent uses the fast (C) encoder — as the redraw writes it; every reader parses it (G11).
        f.write(json.dumps(serializable_stats, ensure_ascii=False))
    try:
        print(f"Saved {'FULL' if _debug_word_stats else 'lean'} word stats to {OUTPUT_WORD_STATS}")
    except UnicodeEncodeError:
        print("Saved word stats.")

    # Source table for the report's per-sentence badge: relative path -> {name, type}. Kept OUT of
    # the CSVs (which carry the readable path, so exports stay human-readable) and out of word_stats;
    # the renderer joins on the path. Small — one row per content FILE, not per sentence.
    try:
        OUTPUT_SOURCES = os.path.join(RESULTS_DIR, "sources.json")
        with open(OUTPUT_SOURCES, 'w', encoding='utf-8') as f:
            f.write(json.dumps({s["path"]: {"name": s["name"], "type": s["type"], "abs": s["abs"]}
                                for s in source_list}, ensure_ascii=False))
        print(f"Saved source table ({len(source_list)} files).")
    except Exception as e:
        print(f"Warning: could not write source table: {e}")

    # Content Manager sidecars: derived from the SAME serializable_stats we just wrote (identical
    # semantics), written atomically AFTER word_stats.json. See _write_sidecars. Wrapped so a failure
    # never breaks a run — the readers fall back to word_stats.json (and the mtime rule ignores any
    # stale sidecar left behind).
    try:
        n = _write_sidecars(RESULTS_DIR, serializable_stats)
        try:
            print(f"Saved Content Manager sidecars ({n} files).")
        except UnicodeEncodeError:
            print("Saved Content Manager sidecars.")
    except Exception as e:
        print(f"Warning: could not write Content Manager sidecars: {e}")

    # --- Reading-words sidecar (feeds the "Export Reading Words" Yomitan list) ------------------ #
    # Written from word_stats rather than the CSV on purpose: the CSV is cut at the selection
    # band's floor, and a word you meet five times is exactly the case where a mining decision
    # benefits most from knowing "you'll never hear this". Keeping the verdict here also means the
    # exporter never re-derives it — one implementation of the rule, in app/modality.py.
    # Written as a CSV with the SAME column names as the priority list, so every existing exporter
    # (Migaku / Yomitan / plain text) reads it without a single format-specific branch — the export
    # dialog just points at a different file.
    try:
        # One row per WORD, not per (word, reading): unidic gives some words several readings, and
        # a dictionary listing 差し伸べる twice with two different ranks is just noise to whoever
        # loads it. Occurrences are summed and the reading of the commonest variant is kept.
        _best = {}
        for (lemma, reading_kana), data in word_stats.items():
            if _modality_of(lemma) != "reading":
                continue
            n = data["total_count"]
            prev = _best.get(lemma)
            if prev is None:
                # reading, count-of-that-reading, total, spellings-seen
                _best[lemma] = [reading_kana, n, n, Counter(data["orths"]), Counter(data["surfaces"])]
            else:
                prev[2] += n
                # Spellings are pooled across every reading of the word, for the same reason the
                # counts are: they are all one word, and splitting the evidence per reading would
                # let a rare variant win the name.
                prev[3].update(data["orths"])
                prev[4].update(data["surfaces"])
                if n > prev[1]:
                    prev[0], prev[1] = reading_kana, n
        _reading = sorted(((w, _display_orth(w, v[3], v[4]), v[0], v[2]) for w, v in _best.items()),
                          key=lambda r: (-r[3], r[0]))
        with open(os.path.join(RESULTS_DIR, "reading_words.csv"), 'w', encoding='utf-8-sig',
                  newline='') as f:
            _w = csv.writer(f)
            _w.writerow(["Word", "Orth", "Reading", "Occurrences"])
            _w.writerows(_reading)
        print(f"Saved reading-words list ({len(_reading)} words).")
    except Exception as e:
        print(f"Warning: could not write reading-words list: {e}")

    # --- The full library frequency map: every word, including the sub-threshold ones the other
    # outputs drop ---
    # Read by the YouTube Preview (counts) and by Junban (Junban_Backlog_Spec §11.1), which places a
    # mined word below the list's cut-off exactly where the journey would meet it: its first file in
    # study order and its score, plus the spelling the content uses — anki_miner writes that
    # spelling, not the lemma. Written on EVERY run since ENGINE_REVISION 11 (it used to wait for the
    # preview toggle): it reuses the in-memory word_stats and measured ~30 ms on a 25k-word library.
    # A separate file; it never modifies word_stats.json or any other output, and is wrapped so a
    # failure can't break a run. Entries: [total, high, low, goal, first_file, score, spelling].
    try:
        OUTPUT_LIB_FREQ = os.path.join(RESULTS_DIR, "library_frequency.json")
        _weights = LOGIC.get("weights", {})
        _lib_words = {}
        for (lemma, reading), data in word_stats.items():
            _first = data.get("min_seq", 0)
            _lib_words[f"{lemma}|{reading}"] = [
                data.get("total_count", 0), data.get("high_count", 0),
                data.get("low_count", 0), data.get("goal_count", 0),
                _first if _first != float('inf') else 0, data.get("score", 0),
                _display_orth(lemma, data.get("orths")),
            ]
        _lib_payload = {
            "settings": {
                # The active selection's effective count floor (was 'min_freq'). The YouTube
                # preview keeps a word if library+in-video counts meet this. total_tokens lets
                # the preview reason in density terms. 'min_freq' kept for older-cache readers.
                "min_count": floor_count,
                "min_freq": MIN_FREQ,
                # Whose run this is: results/ holds one language's at a time (library_counts).
                "language": language,
                "total_tokens": total_tokens,
                "weights": {
                    "high": _weights.get("high", 10),
                    "low": _weights.get("low", 5),
                    "goal": _weights.get("goal", 2),
                },
            },
            "words": _lib_words,
        }
        with open(OUTPUT_LIB_FREQ, 'w', encoding='utf-8') as f:
            f.write(json.dumps(_lib_payload, ensure_ascii=False))
        try:
            print(f"Saved library frequency map to {OUTPUT_LIB_FREQ} ({len(_lib_words)} words)")
        except UnicodeEncodeError:
            print("Saved library frequency map.")
    except Exception as e:
        # Never let this map interfere with a normal run.
        print(f"Warning: Could not write library frequency map: {e}")

    # --- The grammar table's part (YARDSTICK; SPEC § 2.2, option D): each counted file's clear lines (where a grammar
    # point would be the one new thing) and the set-aside files, for the table the window folds after this run (the
    # Stats page's Grammar view: `jlpt.refresh` / `jlpt.grammar_now`). A separate file, never fatal. ---
    if _grammar is not None:
        try:
            _grammar.write(os.path.join(RESULTS_DIR, _jlpt.CLEAR_FILE))
        except Exception as e:
            print(f"Warning: could not write the grammar table's lines: {e}")

    # --- Persist the token index (seed-for-free) so the word-selection preview is instant and
    # always fresh without re-tokenizing. Built from the per-file counts already computed this
    # run (target-language tokens only, matching coverage accounting). Best-effort; never fatal. ---
    # (The token store was already reconciled at the start of the run, before aggregation.)

    # --- PROGRESSIVE REPORT PASS ---
    print("Generating Progressive Report...")
    progressive_rows = []
    if _passes is not None and valid_lrs != _l2_valid:
        _passes = None                  # (release 2: the list cut otherwise than its sentences were weighed by: anew)
    _keep, _files_of = _cover_keep(_listed)
    for seq_idx, ((file_path, _label, _weight, _source_type), (file_rows, baseline_pct, total)) in enumerate(zip(
            found_files, _passes if _passes is not None else plan_rules.progressive_pass(
                _files_of(_progressive_files()), session_known, session_lemmas, itemgetter(0), _keep, _rank)), 1):
        filename = report_name(file_path)
        source_path = _row_path(file_path, data_dir)
        for (lemma, reading), count, known_count, start_pct, end_pct in file_rows:
            tier_labels = get_tier_label(lemma, freq_data)
            tier_str = ";".join([f"{source}:{tier}" for source, tier in tier_labels]) if tier_labels else "Outside"
            stats = word_stats.get((lemma, reading), _no_stats)
            row = {
                "Sequence": seq_idx,
                "Source File": filename,
                "Source Path": source_path,      # what tells two files of one name apart (E-NAMES): the store's rel_path
                "Word": lemma,
                # Same spelling the priority list shows, in the same position relative to Word.
                # Both files are read by the same consumers (the exporters, and junban's content
                # ordering), and a word named 須藤 in one and スドウ in the other would match in one
                # place and not the other.
                # .get: `stats` can be the bare fallback above, which has no spelling counters.
                "Orth": _display_orth(lemma, stats.get("orths"), stats.get("surfaces")),
                "Forms": _display_forms(lemma, stats.get("orths"), stats.get("surfaces")),
                "Reading": reading,
                "Kana": _shown_kana((lemma, reading), _display_orth(lemma, stats.get("orths"), stats.get("surfaces"))),
                "Tier": tier_str,
                "Score": stats["score"],
                "Occurrences (Global)": stats["total_count"],
                "Occurrences (File)": count,
                "Count (High)": stats.get("high_count", 0),
                "Count (Low)": stats.get("low_count", 0),
                "Count (Goal)": stats.get("goal_count", 0),
                "Modality": _modality_of(lemma) or "",
            }
            # Dynamically attach all context strings currently tracked
            for k, v in stats.items():
                if k.startswith("final_context_"):
                    # Map final_context_N -> Context N
                    row[f"Context {k.replace('final_context_', '')}"] = v
                elif k.startswith("final_src_"):
                    # Map final_src_N -> Src N (the source file behind that example sentence)
                    row[f"Src {k.replace('final_src_', '')}"] = v
            row["Baseline %"] = baseline_pct
            row["Current %"] = start_pct
            row["New %"] = end_pct
            row["Known Count"] = known_count
            row["Total Count"] = total
            progressive_rows.append(row)
        
    if progressive_rows:
        _page_rows = write_list(lambda tmp: write_rows(tmp, progressive_rows, keep=_page_keep(args, False)),
                                OUTPUT_PROGRESSIVE)
        print(f"Saved progressive report to {OUTPUT_PROGRESSIVE}")
    else:
        # Written empty (its header alone), never left as it was: the journey drawn below and every reader of the file
        # (Junban, Connect, surasura-cli) read this run's list — none — never an earlier Generate's (COVERAGE-SPEED D)
        _page_rows = write_list(lambda tmp: write_rows(tmp, [], list(PROGRESSIVE_HEAD), keep=_page_keep(args, False)),
                                OUTPUT_PROGRESSIVE)
        print("No progressive words found (all known).")

    # --- VISUALIZER REMOVED ---
            
    # --- STATIC GENERATION ---
    _progress("Writing the journey")
    # The order analysed and each file's growth snapshot (Kura-GS), before the journey is drawn — as the redraw and the
    # reuse path record it — so the journey's *% known* (the store's 'last' snapshot: `journey_render.store_facts`) is
    # this Generate's (J-CUT). Past this step a cancel waits for the run's end.
    record_analysed(language, _library, data_dir, user_files_dir,
                    growth=lambda: _growth_figures(data_dir, found_files, file_growth))
    # The plan file (E1.1 01): every output but the journey exists (it is drawn from the plan, below), and the stamp
    # comes only after both. Never fails the run.
    # Q4-3: a band Automatic chose that differs from the one remembered is remembered now, and the run is stamped (and
    # its plan written) with it — the parts the next check will read — so a band change never costs a second Generate.
    try:
        from app import library_store as _library_store
        if _auto_pick and _sig_parts is not None and "auto_band" in _sig_parts:
            if _auto_pick["band"] != _sig_parts["auto_band"] and _library_store.record_auto_band(
                    language, data_dir, user_files_dir, _auto_pick["band"], _auto_pick["words"],
                    was=_auto_pick.get("was")):      # AUTO-SAY: a move from a remembered band, said once
                _sig_parts = dict(_sig_parts, auto_band=_auto_pick["band"])
                _run_sig = signature_digest(_sig_parts, chunked=False)
        elif not SELECT_AUTO:
            _library_store.forget_auto_band(language, data_dir, user_files_dir)   # off: switched on again, it starts fresh
    except Exception as e:
        print(f"Warning: automatic rarity could not remember its band ({e}); the next run decides afresh.")

    # No run signature, no plan: nothing could tell which run it describes. Off, no plan at all (E1.2-1).
    if _plan_on:
        try:
            if not _run_sig:
                raise ValueError("the run has no signature")
            from app import plan_engine as _plan_engine
            _counts_table = _plan_engine.CountsTable()
            _plan_size = write_plan_file(RESULTS_DIR, plan_lines({
                "language": language,
                "engine": engine_id(),
                "run_signature": _run_sig, "order_free_signature": signature_digest(_sig_parts, order_free=True,
                                                                                             chunked=False),
                "signature_parts": _sig_parts,
                "library": _library, "weights": (WEIGHT_HIGH, WEIGHT_LOW, WEIGHT_GOAL), "floor": floor_count,
                "word_list": _list_rows is not None,
                "total_tokens": total_tokens, "phrase_rows": _phrase_set is not None,
                "target_coverage": args.target_coverage, "only_i_plus_one": bool(ONLY_I_PLUS_ONE),
                "max_contexts": args.max_contexts, "context_columns": n_columns, "data_dir": data_dir, "found_files": found_files,
                "plan_files": plan_files, "word_stats": word_stats, "phrase_keys": phrase_keys, "halved": _halved,
                "shared_phrases": _shared_phrases, "output_rows": output_rows, "valid_lrs": valid_lrs,
                "freq_data": freq_data, "phrase_set": _phrase_set, "word_state": _word_state,
                "token_cache": file_token_cache, "credit_cache": file_credit_cache, "phrase_cache": file_phrase_cache,
                "bound_cache": file_bound_cache, "piece_cache": file_piece_cache, "keys": plan_keys,
                "prog": plan_prog, "ks": file_ks,
                "pick": {"keys": row_keys, "sentences": sentences, "firsts": first_rows, "cowords": cowords,
                         "picked": picked, "place": src_place, "sources": source_list,
                         "recency_files": RECENCY_FILES, "ensure_audio": bool(ENSURE_AUDIO_EXAMPLE),
                         "max_chars": max_chars},
                "counts": _counts_table}))
            print(f"Saved the plan file ({_plan_size:,} bytes).")
            # J-CUT: the journey's counts beside it, from the same lines (the render and the redraw read them)
            if not _counts_table.write(RESULTS_DIR, _run_sig):
                print("Warning: could not write the journey's counts; the journey reads the plan.")
        except Exception as e:
            print(f"Warning: could not write the plan file ({e}); the last one is left as it was.")
        if _table is not None and _run_sig:
            # The sentence table beside the plan (`_finish_table`; release 2 finished it before the list was written).
            # Never fails the run: without it a reader takes today's path.
            try:
                if _finished is None and _shortlists:
                    _finished = _finish_table()
                if _finished is not None:
                    _listed_at = {}         # each row's place in the list just written (progressive_rows' order)
                    for _place, _row in enumerate(progressive_rows):
                        _listed_at.setdefault((_row["Word"], _row["Reading"]), _place)
                    _finished.head["places"] = [int(_listed_at.get(key, -1)) for key in row_keys]
                    _finished.head["run_signature"] = _run_sig      # (the band Automatic chose may re-sign the run)
                    _table_size = _finished.write(os.path.join(RESULTS_DIR, sentence_table.TABLE_FILE))
                    print(f"Saved the sentence table ({_table_size:,} bytes, {len(_table):,} lines offered; their "
                          f"words counted when indexed: {_counted[0]:,} lines, here: {_counted[1]:,}).")
            except Exception as e:
                print(f"Warning: could not write the sentence table ({e}); cards take today's path.")
            if _chooser is not None:
                _chooser.run = _run_sig
                _chooser.keep()             # release 2: the text of the lines the list shows (SPEC § 5.3)
        if _cores is not None:
            _cores.close()
        del _table

    _drawn = None               # the journey's stones the report was drawn from (`signed_render`)
    _made = None                # Connect's record as read before it was drawn (F-6; a report not written signs "")
    # The journey, after the plan file (J-CUT, the lead's ruling): it reads its figures from the plan just written
    # (`_journey_plan`), as the redraw and the reuse path read the same file
    if args.static:
        try:
            try:
                from app import static_html_generator
            except ImportError:
                import static_html_generator

            print("\n---------------------------------------------------")
            print("Generating Static HTML...")
            _rendering = time.time()
            _made = _made_fingerprint(language)          # F-6: read before the report is drawn, signed with it
            _drawn = static_html_generator.generate_static_html(
                app_mode=args.app_mode, open_browser=not args.no_open, language=language,
                tagger=tokenizer.tagger if language == "ja" else None,     # J-CUT: the journey's pitch, no 2nd tagger
                rows=_page_rows, priority=_page_priority,                   # the lists just written, as read
                plan=_journey_plan(args, _run_sig),      # the plan written just above, if it was
                known=known_lemmas_initial,              # the run's known words: the page opens no store for them
                settings=_settings, store=_store)        # the run's one settings read and its store (ONE-READ)
            _report_failed = not _report_written(os.path.join(RESULTS_DIR, "reading_list_static.html"), _rendering)
        except Exception as e:
            print(f"Error: Could not generate static HTML: {e}")
            _report_failed = True
        _page_rows = _page_priority = None      # (drawn: not held to the run's end)

    # All outputs are now written — record the run-signature so an identical re-run can skip
    # entirely next time (and the presentation fingerprint, signed with the stones the report was
    # drawn from, so a same-setting re-run can open the report without re-rendering), then close
    # the store.
    if _run_sig and plan_rules.SENTENCE_TABLE >= 2:
        try:
            # release 2: this run's journey is today's (`drawn_for`), with the young words its list weighed (the
            # chooser's own stamp: a sync since that moves them owes one redraw, `journey.moved_state`)
            _write_redraw_marker(_run_sig, _run_sig, young=_chooser.young_at if _chooser is not None else None,
                                 spoil=_chooser.spoil_at if _chooser is not None else None)
        except OSError as e:                # never fails a finished Generate: with none it is redrawn once
            print(f"Warning: could not mark the journey as today's: {e}")
    _set_run_stamp(RESULTS_DIR, _run_sig)
    if _store is not None:
        try:
            if _run_sig:
                _store.set_meta("last_run_signature", _run_sig)
                _store.set_meta(MARKS_READ_META, f"{_run_sig}|{_marks_read_ns}")
            if args.static:
                _store.set_meta("last_render_sig", signed_render(args, _drawn, not _report_failed, _made, _settings))
        except Exception:
            pass
        _store.close()

    if "--visualize" not in sys.argv and "--static" not in sys.argv:
        print("\nAnalysis complete.")
        print("Use '--visualize' to run the interactive server.")
        print("Use '--static' to generate a standalone HTML file.")
    return 1 if _report_failed else None
