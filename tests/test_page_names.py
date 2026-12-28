"""Which folders of pictures are a manga volume (`app/page_names.py`): two folders of a program's pictures, `clear` and
`default`, were offered to be read as manga. The cases are names as they lie on real computers (`page_name_cases.py`)."""
import pytest

from app import page_names
from tests.page_name_cases import CASES


@pytest.mark.parametrize("what, above, names, volume", CASES, ids=[c[0] for c in CASES])
def test_a_volume_is_told_from_other_pictures_by_names_and_counts(what, above, names, volume):
    assert page_names.is_volume(names, above) is volume


def test_the_order_the_names_come_in_is_no_matter():
    """Why: a share or an archive lists them in any order."""
    pages = [f"{n:03}.jpg" for n in range(1, 181)]
    assert page_names.is_volume(pages[::-1], ["Yotsubato", "Books"])


def test_no_folder_name_at_all_and_names_with_no_number_are_answered():
    assert page_names.is_volume([f"{n:03}.jpg" for n in range(1, 13)], []) is False
    assert page_names.is_volume(["a.png", "b.png"] * 6, ["灯"]) is False
