"""Where each setting belongs (W1.3; the window's spec 04 §4.2): `analysis` — a run reads it, so the run signature
moves (in both languages, or only in the one named: "analysis:ja"); `report` — only the report shows it, so the render
signature moves and the run's doesn't; `neither` — no run and no report reads it.

Moved here from tests/test_settings_signatures.py, which still proves every entry by flipping it and fails on a setting
nobody placed: place a new setting when you add it. Until it is placed, compute_run_signature hashes it — a needless
run at worst, never a stale list — so `kind()` answers "analysis" for it. The settings service (`app/services/
settings.py`) asks `kind()` whether a change makes the journey stale.

Pure: no Tk, no Qt, no pandas.
"""
import importlib.util

# Since the journey v3 cut-over (J-CUT) a "report" setting is one the v3 render reads (`compute_render_signature`'s v3
# list; ⌕'s word_search_* among them). The old page's looks and options — theme, source_display, words_per_day,
# show_words_per_day, study_order, Speech's two, logic.inline_completed_files / hide_audio_button / chunk_size — are
# "neither": the v3 page applies its looks itself and reads none of the rest. Zen (and its `zen_limit`) is retired whole
# (J-RETIRE): a saved Zen look is one more look.
PLACED = {
    "exclude_single": "analysis:ja", "open_app_mode": "neither", "theme": "neither", "strategy": "analysis",
    "strategy_by_language": "analysis",      # *Choose words by*, a language's own (WHITELIST Q7): the args carry it
    # Coverage %'s target, by sentences (COVERAGE-SENT): the args carry it, the language's own and every language's
    "sentence_target_by_language": "analysis", "sentence_target": "analysis",
    # retired (COVERAGE-SENT): the old word target and the move's record — read only by the move, which its own args
    # sign (`coverage_move`), so no signature reads them
    "target_coverage": "neither", "target_coverage_by_language": "neither", "coverage_moved": "neither",
    "whole_words_known": "neither",
    "split_length": "neither", "split_books_by": "neither", "known_score": "neither",
    "target_language": "analysis",
    "zh_script": "analysis:zh", "telemetry_enabled": "neither", "words_per_day": "neither",
    "show_words_per_day": "neither", "onboarding_completed": "neither", "open_count": "neither",
    "only_i_plus_one": "neither",            # retired (SETTINGS-PASS, 3.0.22): no run reads it (`run_args`)
    "ensure_audio_example": "analysis",
    "add_graduated_words": "neither", "auto_update_enabled": "neither", "update_check_enabled": "neither", "skipped_version": "neither",
    "update_test_versions": "neither",       # 🧪 Test versions (BETA-CHANNEL): the update check reads it
"source_display": "neither", "word_search_enabled": "report", "line_player": "report",
    "word_search_category": "report", "sentence_dictionary_source": "neither", "index_pool_workers": "neither",
    "use_every_core": "neither",
    "app_theme": "neither", "text_size": "neither", "app_motion": "neither",
    "journey_settle_s": "neither", "journey_settle_battery_s": "neither",
    # Journey v3's page (J-SET): looks, applied in the page; *Meanings* is read by the render (J-CUT: the render
    # signature's `_journey_fingerprint`), so it re-renders and never re-analyses
    "journey_pitch": "neither", "journey_word_size": "neither", "journey_sentence_size": "neither",
    "journey_keys": "neither", "journey_first_meeting": "neither", "journey_meanings": "report",
    "journey_focus_desk": "neither",
    "journey_word_worth": "neither",         # *How often it comes up* (J-WORTH): a look, the page holds both figures
    "meaning_size": "neither",               # *Meaning size* (DEF-SIZE): a look, drawn where meanings show
    "anki_connect_url": "neither",
    "connect_enabled": "neither", "placing_rules": "neither", "connect_mine_words": "neither",
    "connect_every_word": "neither",         # Cards for every new word (Kantan-MO): what Connect mines, never a run
    "connect_sentence_dial": "neither",      # the sentence dial (Kantan-SD): which line a card is cut from
    "study_order": "analysis",               # the study order (Kantan-MO); under Coverage % it picks the words (the
                                             # args' --coverage-order, COVERAGE-SENT): no run signs it otherwise
    "connect_send_grammar": "neither", "connect_anki_miner_path": "neither", "connect_anki_miner_profile": "neither",
    "connect_trust_timing": "neither",       # Trust my subtitles' timing (P-LF-9): what Connect mines, never a run
    "connect_spot_every_episode": "neither",     # Michi-T1: when Connect hears a video's audio, never a run
    "connect_zh_word_audio": "neither",      # Word audio from Google (Zh-C): a Chinese card's word audio, never a run
    "connect_card_pace": "neither",          # While cards are made (SETTINGS-PASS): how hard Anki Miner works
    "connect_clip_cuts": "neither",          # retired Clips cut at once (Michi-LP), read while the pace is unset
    "connect_low_priority": "neither",       # retired Beta, Run Anki Miner at low priority (Michi-LP): the same
    "connect_open_anki": "neither",          # Open Anki for me (P2.3): when Anki is started, never a run
    "covers_download": "neither",            # Show covers (the setup wizard, G1.2-19): a cover's fetch, never a run
    "subs_with_hato": "neither",             # Michi-NS: hato finds the waiting videos' subtitles, never a run
    "subs_with_hato_zh": "neither",          # Zh-H: the same for the Chinese library's videos, never a run
    "paused": "neither",                     # Mado-PZ: the circles paused at the bar, never a run
    "best_next_view": "neither",             # WL-5: *Best to mine next*'s switch, the window's look, never a run
    "open_video": "neither", "open_video_program": "neither",   # what ▶ opens a video with (Content): never a run
    "open_book": "neither", "open_book_program": "neither",     # what ▶ opens an EPUB with (Content): never a run
    "finish_cards": "neither",               # When you finish something (Content): its cards' choice, never a run
    "practice_keep_rounds": "neither",       # A6: the practice server keeps its rounds, never a run
    "piyo_phone": "neither", "piyo_phone_claude": "neither",     # Piyo on the phone: its listener and packs, never a run
    "ukai_auto_record": "neither", "ukai_youtube_add": "neither",   # 鵜 Ukai's options, Surasura's say: never a run
    "ukai_badge": "neither", "ukai_auto_record_at": "neither", "ukai_youtube_add_at": "neither",
    "ukai_badge_at": "neither",              # UKAI-SYNC-2WAY: the icon's %, each option's change time: never a run
    "ukai_short_watch_minutes": "neither",   # Y4: an auto-added YouTube video's short watch, never a run
    "ukai_watch_first": "neither",           # UKAI-WATCH-FIRST: a studied video finished → ✓ Done + pin, never a run
    "ukai_chosen": "neither",                # UKAI-SETUP: *Add Ukai to your browser* pressed (the door listens), no run
    "setup_seen": "neither",                 # the setup pages seen (the setup wizard, WZ-8): never a run
    "hints_seen": "neither",                 # W-1: the one-time hints shown, each per library: never a run
    "setup_passed": "neither",               # the setup pages saved before setup finished (IK2-2): never a run
    "card_sound_days": "neither",            # VOICE-SETUP: Card sound's due window (the AI voice's), never a run
    "connect_backlog_cap": "neither",        # P2.4: how many of Connect's cards wait in Anki, never a run
    "connect_prestudied_only": "neither",    # PRESTUDIED-MINE: which episodes Connect mines, never a run
    "known_from_anki": "neither",            # P2.4: its words reach KnownWord.json (known_sig), never as a key
    "known_from_anki_chosen": "neither",     # Kantan-B3: whether its states are the learner's pick, never a run
    "sentence_length_chosen": "neither",     # E-LENGTH: whether *Length* is the learner's pick, never a run
    "loop_ignore_flag": "neither",           # Mado-LT: the loop's Ignore move; what it moves is in the word lists
    "loop_swap_flag": "neither",             # Mado-LT: the loop's Swap move; what it queues is Connect's
    "swap_in_place_chosen": "neither",       # FS-2: whether *Swap gives* is the learner's pick, never a run
    "swap_in_place": "neither",              # FS-1: how Swap writes a card (in place or a new one), never what runs count
    "swap_not_ours": "neither",              # SWAP-ASK: the same for a card Surasura didn't make (or ask), never a run
    "connect_video_folders": "neither",      # P2.5: where Connect looks for a moved video, never a run
    "anki_sync_delay_min": "neither",       # the sync rule's minute (E1.1 04 §3): when Anki syncs, never a run
    "anki_sync_auto": "neither", "anki_sync_decks": "neither", "anki_sync_fields": "neither",
    "anki_sync_include_suspended": "neither", "anki_backlog_on_generate": "report", "anki_auto_generate": "neither",
    "logic.automation": "neither",           # D29 (3.0, W3.5 row 7): what runs by itself, never what a run reads
    "logic.inline_completed_files": "neither", "logic.hide_audio_button": "neither", "logic.chunk_size": "neither",
    "logic.paren_readings": "analysis:ja", "logic.names_katakana": "analysis:ja",
    "logic.names_recurring": "analysis:ja", "logic.names_kanji": "analysis:ja", "logic.names_work_terms": "analysis:ja",
    "logic.phrases_and_titles": "analysis:ja", "logic.pronoun_bases": "analysis:ja", "logic.phrase_rows": "analysis:ja",
    "logic.ignore_names": "analysis", "logic.names_zh_terms": "analysis:zh",     # NAMES-ZH-1
    "logic.count_song_lyrics": "analysis",      # Kotoba-OP: a show's opening and ending songs in the counts, or out
    # SOURCE-PREF: *Sentences from* and *Spoken words count double* — which lines a level-2 Generate's journey shows
    "logic.sentence_sources": "analysis", "logic.sentence_sources_spoken": "analysis:ja",
    "logic.spoilers": "analysis",               # SPOILER-SAFE: which files a level-2 Generate's journey lines come from
    "logic.weights.high": "analysis", "logic.weights.low": "analysis", "logic.weights.goal": "analysis",
    "logic.tiers.thresholds": "analysis",
    "logic.context.search_range": "neither", "logic.context.min_chars": "analysis", "logic.context.max_extra": "neither",
    "logic.context.preferred_max_chars": "analysis", "logic.context.max_contexts": "analysis",
    "logic.context.max_chars": "analysis", "logic.context.recency_files": "analysis",
    "logic.sentence_boundaries.ja": "analysis:ja", "logic.sentence_boundaries.zh": "analysis:zh",
    "logic.gui.tooltip_delay": "neither",
    "logic.priority_markers.priority_threshold": "report", "logic.priority_markers.priority_min": "report",
    "logic.priority_markers.lopsided_threshold": "report",
    "logic.selection.band": "analysis", "logic.selection.auto": "analysis", "logic.selection.auto_max_words": "analysis",
    "logic.selection.min_count": "analysis", "logic.selection.minutes_per_file": "analysis",
    "logic.selection.chars_per_minute": "report",       # HOURS-REAL: the level's readout and setup; the journey's hours (J-WORTH)
    "logic.selection.bands_ppm": "analysis",
    "logic.modality.target_hours": "analysis", "logic.modality.min_series": "analysis",
    "logic.modality.min_lib_count": "analysis", "logic.modality.min_library_series": "analysis",
    "logic.importer.split_overflow": "neither",
    # The optional modules' switches and their own tunables (each module's SETTINGS_DEFAULTS).
    "enable_youtube_transcripts": "neither", "youtube_risk_acknowledged": "neither",
    "bilibili_cookies": "neither", "bilibili_risk_acknowledged": "neither", "youtube_hear_auto": "neither",
    "youtube_line_sound": "neither",
    "enable_koe": "neither", "koe_port": "neither", "koe_voice": "neither", "koe_model": "neither", "koe_style": "neither",
    "koe_temperature": "neither", "koe_daily_cap": "neither",
    "enable_reels": "neither", "reels_context_cues": "neither", "reels_exclude_numerals": "neither",
    "reels_exclude_proper_nouns": "neither", "reels_ffmpeg_dir": "neither", "reels_gap_seconds": "neither",
    "reels_max_folder_gb": "neither", "reels_max_unknown": "neither", "reels_open_player": "neither",
    "reels_output_dir": "neither", "reels_subsync_path": "neither", "reels_words_per_part": "neither",
    "enable_junban": "neither", "junban_auto_actions": "neither", "junban_auto_backfill": "neither",
    "junban_auto_reorder": "neither", "junban_backfill_cards": "neither", "junban_backfill_deck": "neither",
    "junban_backfill_fields": "neither", "junban_backfill_fills": "neither", "junban_backfill_note_languages": "neither",
    "junban_backfill_replace": "neither", "junban_sentence_pitch": "neither",
    "junban_chunk_size": "neither", "junban_deck": "neither",
    "junban_frequency_field": "neither", "junban_later_flag": "neither", "junban_later_suspend": "neither",
    "junban_own_tag": "neither", "junban_order_all": "neither",      # P1.4-1: Junban reads them, no run does
    "junban_later_tag": "neither", "junban_only_markers": "neither", "junban_order": "neither",
    "junban_phrases": "neither", "junban_scope": "neither", "junban_tag": "neither",
    "junban_tag_markers": "neither", "junban_show_tags": "neither", "junban_unlisted": "neither", "junban_off_list": "neither",
    "junban_replan_preview": "neither", "junban_replan_language": "neither", "junban_replan_deck": "neither",
                                            # the fast re-plan's preview (E1.1 04 §1): 2.x's runs read it for the plan
                                            # file (3.0 writes the plan always), which no output and no signature holds
    "junban_word_fields": "neither", "junban_write_freqsort": "neither", "junban_write_frequency": "neither",
    "enable_irodori": "neither", "irodori_voice": "neither",      # Iro-AA: the AI voice's beta writes Anki, no run
    "irodori_card_voice": "neither", "irodori_default_voice": "neither",       # Iro-P: which voice reads a card's line
}
# Which optional module a setting belongs to: without the module (a checkout without modules/) it doesn't exist.
OWNERS = (("junban_", "modules.junban"), ("enable_junban", "modules.junban"), ("koe_", "modules.koe"),
          ("enable_koe", "modules.koe"), ("reels_", "modules.reels"), ("enable_reels", "modules.reels"),
          ("enable_youtube_", "modules.youtube_downloader"), ("youtube_", "modules.youtube_downloader"),
          ("irodori_", "modules.irodori"), ("enable_irodori", "modules.irodori"))


def _installed(path):
    """Whether the optional module `path` belongs to is installed — a core setting always is."""
    owner = next((module for prefix, module in OWNERS if path.startswith(prefix)), None)
    try:
        return owner is None or importlib.util.find_spec(owner) is not None
    except ImportError:
        return False


def kind(key, language):
    """What changing `key` (a top-level key, or a dotted `logic.…` path) means for `language`: "analysis", "report"
    or "neither". A key under a placed one is the placed one's (`logic.selection.bands_ppm.rare`); "_comment" notes are
    neither; an unplaced key is "analysis", as the run signature counts it."""
    if key.endswith("._comment") or key == "_comment":
        return "neither"
    path = key
    while path not in PLACED and "." in path:
        path = path.rsplit(".", 1)[0]
    place = PLACED.get(path)
    if place is None:
        return "analysis"
    if place.startswith("analysis:"):
        return "analysis" if place.split(":", 1)[1] == language else "neither"
    return place
