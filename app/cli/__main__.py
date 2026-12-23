"""surasura-cli's entry (02-contract §1): `python -m app.cli <verb> …` from source, surasura-cli.exe frozen.

Every verb answers with JSON lines on stdout and an exit code (app/cli/contract.py). Verbs come from VERBS below.
"""
import argparse
import os
import sys

from app import tools_entry
from app.cli import connect_verbs, contract, phone_verb, verbs


class _Parser(argparse.ArgumentParser):
    """A wrong command is an `error` line and exit 2, never argparse's text on stderr (02 §4)."""

    def error(self, message):
        if "invalid choice" in message:
            message = "That isn't a surasura-cli command. Run surasura-cli --help for the list."
        raise contract.CliError("usage", message)


# --------------------------------------------------------------------------- #
# Verbs
# --------------------------------------------------------------------------- #
def _version(args):
    from app import __version__, analyzer, library_store, token_index
    return {"app": __version__, "engine": analyzer.ENGINE_REVISION, "schema": token_index.SCHEMA_VERSION,
            "store": library_store.STORE_SCHEMA}      # the library store's schema (2.5)


def _selftest_args(parser):
    parser.add_argument("outcome", choices=("ok", "fail", "raise"))
    parser.add_argument("--echo", default=None, help="text to hand back in the result")


def _selftest(args):
    """Hidden: proves the contract end to end — exit 0 and 1, the events file, no dialog (P1.1's smoke run)."""
    if args.outcome == "raise":
        raise RuntimeError("self-test: an exception, as asked")
    if args.outcome == "fail":
        raise contract.CliError("failed", "Self-test: a failure, as asked.")
    contract.emit_progress("self-test", 1, 1)
    return {"verb": "_selftest", "echo": args.echo}


def _listen_args(parser):
    from app import listening
    listening.verb_args(parser)


def _listen(args):
    """Hidden: a listening round's maker (app/listening.py), started by Piyo's surasura_listening_round."""
    from app import listening
    return listening.verb(args)


# name: (add its arguments, run it, shown in --help)
VERBS = {
    "_selftest": (_selftest_args, _selftest, False),
    "_listen": (_listen_args, _listen, False),            # Piyo-LR: a listening round's maker
    "phone": (phone_verb.verb_args, phone_verb.verb, False),   # Piyo on the phone, without the window
    "status": (verbs.status_args, verbs.status, True),
    "list": (verbs.list_args, verbs.list_words, True),
    "known": (verbs.known_args, verbs.known, True),
    "known-sync": (verbs.known_sync_args, verbs.known_sync, True),
    "generate": (verbs.generate_args, verbs.generate, True),
    "junban": (verbs.junban_args, verbs.junban, True),
    "resort": (verbs.resort_args, verbs.resort, True),          # P2.2
    "backfill": (verbs.backfill_args, verbs.backfill, True),
    "pick": (verbs.pick_args, verbs.pick, True),
    # P2.1: the library verbs for Connect and hato (app/cli/connect_verbs.py)
    "register": (connect_verbs.register_args, connect_verbs.register, True),
    "place": (connect_verbs.place_args, connect_verbs.place, True),
    "finish": (connect_verbs.finish_args, connect_verbs.finish, True),
    "connect": (connect_verbs.connect_args, connect_verbs.connect, True),
    # P2.3: the setup checks
    "setup": (connect_verbs.setup_args, connect_verbs.setup, True),
    "undo": (connect_verbs.undo_args, connect_verbs.undo, True),               # P2.5
    "add-audio": (connect_verbs.add_audio_args, connect_verbs.add_audio, True),   # Kura-AB3
    "add-sound": (connect_verbs.add_sound_args, connect_verbs.add_sound, True),   # AUDIO-FILL: Card sound
    "logs": (connect_verbs.logs_args, connect_verbs.logs, True),               # P2.5
}

# The verbs that answer while an update is staged: `status` writes nothing and says so (`update_staged`); `--version`
# writes nothing and reads no store, and the swapper proves a swap by it while its marker exists (S3.1 D9). Every other
# verb answers `update-staged` (02 §7).
ANSWER_WHILE_UPDATING = {"status", "logs", "--version"}

# The verbs that write nothing in the library: no write check first (3.0.1, Controlled folder access; `blocked`).
READS_ONLY = {"status", "list", "logs", "_selftest", "--version"}

# The verbs that open no token store: no store's schema looked at first (`_store_languages`).
NO_TOKEN_STORE = {"logs"}


def _parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--progress", action="store_true", default=argparse.SUPPRESS,
                        help="also print progress lines before the result")
    common.add_argument("--root", default=argparse.SUPPRESS, help=argparse.SUPPRESS)    # tests only (02 §6)
    parser = _Parser(prog="surasura-cli", parents=[common],
                     description="Surasura's command line: one JSON line on stdout, and an exit code "
                                 "(0 done, 1 failed, 2 wrong command, 3 try later: busy, Anki closed, settings.json "
                                 "being saved or an update waiting, 4 needs you).")
    parser.add_argument("--version", action="store_true", help="the versions of the app, its engine and its stores")
    shown = [name for name, (_add, _run, public) in VERBS.items() if public]
    verbs = parser.add_subparsers(dest="verb", metavar="<verb>", parser_class=_Parser,
                                  help=", ".join(shown) or argparse.SUPPRESS)
    for name, (add, _run, _public) in VERBS.items():
        add(verbs.add_parser(name, parents=[common]))
    return parser


def _root_option(argv):
    for i, arg in enumerate(argv):
        if arg == "--root" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--root="):
            return arg[len("--root="):]
    return None


def _refresh_tools_entry(verb):
    """surasura.json in the shared tools folder, at every call (09-hato-layer §3): after the update and build checks,
    before the verb — except while an update is staged, when `status`, `logs` and `--version` answer but write nothing
    (02 §7; the swapper proves a swap by --version, and hato retries once the entry's `version` changes). A failure is
    only logged: it never changes a verb's answer or exit code. A source checkout without SURASURA_TOOLS_CLI returns
    before reading anything."""
    try:
        if verb in ANSWER_WHILE_UPDATING:
            from app.library_store import PROBE_LOOKS, update_staged
            if update_staged(looks=PROBE_LOOKS):
                return
        tools_entry.refresh()
    except Exception:
        contract.log.exception("surasura.json (the shared tools file) wasn't refreshed")


def _store_languages(args):
    """The languages whose token store the verb may open, for `contract.check_token_stores`: its `--lang`, else the
    language Surasura is set to (`verbs.language`, as the verb reads it); every language for a verb without one
    (Connect runs each set-up language) and for `register` without one (its record names the language); none for a
    verb that opens no store."""
    if args.verb in NO_TOKEN_STORE:
        return ()
    if not hasattr(args, "lang") or (args.verb == "register" and not args.lang):
        return verbs.LANGUAGES
    if args.lang:
        return (args.lang,)
    return (verbs.language(args, verbs.settings()),)


def _hold_running(kind):
    """The call's running mark (Fresh library, P13: what *Start over completely* waits for) -> True when held. A Start
    over or Put back running: waited for, then `busy` (nothing of the profile is read while it moves). A mark that
    can't be taken is only logged."""
    from app import locks
    try:
        return locks.hold_running(kind)
    except locks.MoveRunning:
        raise contract.CliError("busy", locks.MOVE_RUNNING) from None
    except Exception:
        contract.log.exception("the running mark wasn't taken")
        return False


def _check_folder_access(verb):
    """3.0.1 (Controlled folder access, app/cfa.py): a verb that writes the library, an installed library inside a
    folder Windows protects while its ransomware protection is on — one write check there first; refused ->
    `needs-you` (exit 4), the two ways out in words. Off, outside a protected folder, a source run: nothing is
    written or checked. A check that fails for another reason is only logged: the verb says what went wrong itself."""
    if verb in READS_ONLY:
        return
    from app import cfa, path_utils
    try:
        library = path_utils.installed_library()
        if not library or not os.path.isdir(library) or not cfa.at_risk(library):
            return
        refused = cfa.probe(library)
    except Exception:
        contract.log.exception("the folder-access check didn't run")
        return
    if refused:
        raise contract.blocked_by_windows(refused)


def main(argv=None, out=None):
    """Run one call; returns its exit code. `out` replaces stdout (tests)."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["piyo-hook"]:
        # Piyo's Claude Code hooks (app/piyo_hooks.py, PIYO-FLUENT s3): stdin and stdout are the hook's, never the
        # JSON channel; no running mark (a hook is a moment, and never waits on Surasura).
        from app import piyo_hooks
        return piyo_hooks.main(argv[1:])
    if argv[:1] == ["mcp"]:
        # The MCP server (app/cli/mcp_server.py) owns stdout as its wire: no JSON channel, no swapped stdout. Its
        # running mark is held while it serves.
        from app import locks
        from app.cli import mcp_server
        try:
            marked = _hold_running("mcp")
        except contract.CliError as e:
            sys.stderr.write(f"surasura-cli mcp: {e.message}\n")
            return contract.EXIT_CODES["busy"]
        try:
            return mcp_server.main(argv[1:])
        finally:
            if marked:
                locks.release_running()
    contract.open_channel(out)
    saved = sys.stdout, sys.stderr
    marked = []
    try:
        root = _root_option(argv)        # before parsing: a usage error under --root logs into that root too
        if root:
            os.environ["SURASURA_TEST_ROOT"] = os.path.abspath(root)
        try:
            args, usage = _parser().parse_args(argv), None
        except contract.CliError as e:
            args, usage = None, e
        contract.open_log()
        sys.stdout = sys.stderr = contract._ToLog()

        if usage is None and not args.version and not args.verb:
            usage = contract.CliError("usage", "Say what to do: a command, or --version. Run surasura-cli --help.")
        verb = "--version" if usage is None and args.version else (args.verb if usage is None else "?")

        def call():
            if usage is not None:
                raise usage
            if not args.version:        # Connect's own kind: Start over stops it first, never waits it out (START-OVER)
                marked.append(_hold_running("connect" if verb == "connect" else "cli"))
            if verb not in ANSWER_WHILE_UPDATING:
                contract.check_update()
            contract.check_build(store=not args.version)    # a mixed program folder is refused, --version too
            _refresh_tools_entry(verb)
            if args.version:
                return _version(args)
            contract.check_token_stores(_store_languages(args))
            _check_folder_access(verb)
            return VERBS[args.verb][1](args)

        return contract.run(verb, call, argv, progress=getattr(args, "progress", False))
    finally:
        if any(marked):
            from app import locks
            locks.release_running()
        sys.stdout, sys.stderr = saved
        contract.close_log()


if __name__ == "__main__":
    from app import build_info, child_io, path_utils
    path_utils.refuse_real_profile()    # a lane copy never runs on the real profile (TOOLS-1205)
    child_io.guard_std_streams()        # Haya-CL 3.0.17: a caller that has gone never makes a JSON line raise
    build_info.hold_running_mutex()     # frozen: <data name>.Running while it runs (the installer waits for it)
    sys.exit(main())
