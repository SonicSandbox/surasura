"""Generate's analyzer arguments, from the settings: one builder for the window and the command line (P0.3 03, P1.2).

The dashboard reads its widgets into the settings' shape and calls `analyzer_args`; `surasura-cli generate` calls it
with settings.json as it is. Same settings, same argv, so a headless Generate and the window's hash to the same run
signature (`analyzer.compute_run_signature` reads these args) and skip each other's finished run.

Light by rule (02 §5): the standard library and `app.zh_script` only — no Tk, no pandas.
"""

from app.zh_script import effective as _effective_zh_script

def analyzer_args(settings, language=None, headless=False, opens=True):
    """The analyzer's argv (`['analyzer.py', ...]`) for Generate with `settings` (settings.json's shape).

    `language`: the one to generate (default: the settings' `target_language`). `headless`: started by another
    program (`surasura-cli generate`). `opens` False: the 3.0 window's Generate — the journey is written, never opened
    (laptop fixes row 12: its *Journey ↗* opens it). Either way the one rule: a run that opens nothing passes
    `--no-open` and never `--app-mode`, so nothing opens on the desktop. Neither is in the run signature: the report
    such a run writes is the one the window would reopen."""
    settings = settings or {}
    language = language or settings.get("target_language") or "ja"
    context = ((settings.get("logic") or {}).get("context") or {})
    args = ['analyzer.py']
    if not settings.get("exclude_single", True):
        args.append('--include-single-chars')

    from app.settings_manager import picks, sentence_target, study_order    # *Choose words by*, this language's (Q7)
    chosen = picks(settings, language)
    if chosen == "coverage":
        # COVERAGE-SENT: the share of sentences with no new word, and the study order that picks the words for it (only
        # here: under Level and Word list the order stays the journey's alone, never a run's)
        args.append(f'--target-coverage={sentence_target(settings, language)}')
        args.append(f'--coverage-order={study_order(settings)}')
    elif chosen == "list":
        # *Your word list*: the analyzer finds this language's list itself (`word_list.path`); its contents sign the
        # run with the other lists. Without a list file `picks` reads the level, so the args are the level's.
        args.append('--word-list')
    # else: density-band selection. The analyzer reads logic.selection (band + ppm floors)
    # from settings, which are saved before this run. Raw --min-freq is retired from the UI
    # (kept only as a CLI override); the band slider writes logic.selection.band.

    args.append('--static')
    args.append(f'--language={language}')

    # Chinese script: only when one is chosen, so an as-is run passes exactly the old args.
    zh_mode = _effective_zh_script(language, settings.get("zh_script", "asis"))
    if zh_mode != "asis":
        args.append(f'--zh-script={zh_mode}')

    if settings.get("ensure_audio_example", False):
        args.append('--ensure-audio-example')

    # *Only i+1 sentences* is retired (SETTINGS-PASS, 3.0.22): a saved `only_i_plus_one` reads as off — the sentence
    # score puts an i+1 line first wherever there is one, and no word leaves the list for want of one. The analyzer's
    # `--only-i-plus-one` stays a command-line flag only

    from app.settings_manager import sentence_length_default     # *Length*'s one default (E-LENGTH)
    low, high = sentence_length_default()
    args.append(f'--context-min={context.get("min_chars", low)}')
    args.append(f'--context-max={context.get("preferred_max_chars", high)}')

    max_c = context.get("max_contexts", 3)
    if max_c != 3:
        args.append(f'--max-contexts={max_c}')

    # No --theme (J-RETIRE): the journey's look is applied in its page (J-SET), Zen and the old page are retired

    opens = opens and not headless
    if settings.get("open_app_mode", False) and opens:
        args.append('--app-mode')
    if not opens:
        args.append('--no-open')
    return args
