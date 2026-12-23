"""`surasura-cli phone` (hidden; PROVISIONAL): Piyo on the phone without the window (`app/piyo_phone`).

    phone import FILE     a results file shared from the phone (*.piyoresults) into the practice rounds

No network here: the listener has one owner, the window (`service`), which keeps it to the learner's switch.
There only while the phone is (`piyo_phone.available`). `tests/test_piyo_phone_cli.py`.
"""
import json


def verb_args(parser):
    what = parser.add_subparsers(dest="phone", required=True)
    what.add_parser("import").add_argument("file")


def verb(args):
    from app import piyo_phone
    from app.cli import contract
    if not piyo_phone.available():
        raise contract.CliError("usage", "That isn't a surasura-cli command. Run surasura-cli --help for the list.")
    return _import(args.file)


def _settings():
    from app.cli import verbs
    return verbs.settings()


def _import(file):
    from app.cli import contract
    from app.piyo_phone import results
    try:
        with open(file, encoding="utf-8") as f:
            taken = results.receive(json.load(f), settings=_settings())
    except (OSError, ValueError, RecursionError) as e:
        raise contract.CliError("failed", f"The results file couldn't be read: {e}") from None
    return {"received": len(taken["received"]), "problems": taken["problems"]}
