"""What Connect's messages call a book's part: its title and part, never the file's raw name nor *episode* (a ⇄ on a
book said *世界の終りと… (z-library.sk, 1lib.sk, z-lib.s_300 (46-2) 40 世界の終り.txt … another episode is tried next*)."""
import pytest

from app.connect import library, runner
from tests.connect.test_add_audio import book  # noqa: F401 (the fixture)


def test_a_books_part_is_named_by_its_title_and_part(book):  # noqa: F811
    steps = book["steps"]
    job = {"item_id": steps.first_part("ja", book["book"]), "id": 1}
    title = steps.made_before("ja", book["book"])[0]
    assert runner._place_name(steps, "ja", job) == f"{title} · Part 1"


@pytest.mark.parametrize("raw, said", [
    ("世界の終りとハードボイルド・ワンダーランド (z-library.sk, 1lib.sk, z-lib.s_300 (46-2)", "世界の終りとハードボイルド・ワンダーランド"),
    ("三体 (z-lib.org)", "三体"), ("コンビニ人間 (文春文庫)", "コンビニ人間 (文春文庫)"), ("(z-lib.org)", "(z-lib.org)")])
def test_a_download_sites_words_are_no_part_of_a_title(monkeypatch, raw, said):
    class Store:
        def item(self, _i):
            return {"rel_path": f"Library/{raw}/40 世界の終り.txt"}
    monkeypatch.setattr(library, "waits_for", lambda *_a: "books")
    monkeypatch.setattr(library, "show_title", lambda *_a: raw)
    monkeypatch.setattr(library, "pairing_of", lambda *_a: None)
    monkeypatch.setattr(library, "part_of", lambda *_a: (1, 40))
    assert library.book_part(Store(), 7) == f"{said} · Part 40"
