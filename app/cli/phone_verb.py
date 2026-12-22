"""`surasura-cli phone` (hidden; PROVISIONAL): Piyo on the phone without the window (`app/piyo_phone`).

    phone import FILE     a results file shared from the phone (*.piyoresults) into the practice rounds
    phone serve           the listener, until its stdin closes or Ctrl+C; with --progress it prints the link

There only while the phone is (`piyo_phone.available`). `tests/test_piyo_phone_cli.py`.
"""
import argparse
import json
import sys

HOST = "0.0.0.0"


def verb_args(parser):
    what = parser.add_subparsers(dest="phone", required=True)
    what.add_parser("import").add_argument("file")
    # (--progress after the last word too, as every verb takes it)
    what.add_parser("serve").add_argument("--progress", action="store_true", default=argparse.SUPPRESS)


def verb(args):
    from app import piyo_phone
    from app.cli import contract
    if not piyo_phone.available():
        raise contract.CliError("usage", "That isn't a surasura-cli command. Run surasura-cli --help for the list.")
    return _import(args.file) if args.phone == "import" else _serve()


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


def _serve():
    from app.cli import contract
    from app.piyo_phone import link as linking
    from app.piyo_phone import prepare, server
    address = server.local_address()
    if address is None:
        raise contract.CliError("failed", "This computer isn't on a local network, so no phone can reach it.")
    link, packs = linking.Link(), prepare.Prepare(_settings)
    try:
        listening = server.Server(link, host=HOST, ports=server.PORTS, settings=_settings,
                                  on_call=contract.log.info, prepare=packs).start()
    except OSError as e:
        raise contract.CliError("failed", f"Surasura couldn't listen for the phone: {e}") from None
    try:
        contract.emit_progress(linking.link_text(address, listening.port, link.code()["code"], link.certificate_pin()), 0)
        _until_done()
    finally:
        packs.close()
        listening.stop()
    return {"port": listening.port, "phones": len(link.phones())}


def _until_done():
    try:
        while sys.stdin is not None and sys.stdin.read(1):
            pass
    except KeyboardInterrupt:
        pass
