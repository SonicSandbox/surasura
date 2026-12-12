import pytest
import os
from app.anki_utils import load_anki_data, extract_field_text, cleanup_temp_dir
from app.analyzer import JapaneseTokenizer

def test_anki_to_knownwords_ja(ja_resources_dir, tmp_path):
    """
    Test extraction of known words from a Japanese Anki deck.
    """
    apkg_path = os.path.join(ja_resources_dir, "testAnki.apkg")
    if not os.path.exists(apkg_path):
        pytest.skip("testAnki.apkg not found")

    # 1. Load and Extract
    all_fields, notes, model_field_map, temp_dir = load_anki_data(apkg_path)
    try:
        # Use 'Expression' or first field
        field = "Expression" if "Expression" in all_fields else all_fields[0]
        text = extract_field_text(notes[:10], model_field_map, field) # Small sample for speed
        
        assert len(text) > 0
        
        # 2. Tokenize
        tokenizer = JapaneseTokenizer()
        tokens = tokenizer.tokenize(text)
        assert len(tokens) > 0
        
        # 3. Verify unique lemmas
        lemmas = set(t[0] for t in tokens if t[0].strip())
        assert len(lemmas) > 0
        
        # Verify specific words if we know what's in the deck
        # For testAnki.apkg, it usually contains some basic JA words.
        
    finally:
        cleanup_temp_dir(temp_dir)


def test_extract_field_text_strips_furigana_reading():
    """Anki cards commonly embed furigana as ruby markup. The kana reading inside <rt> must NOT
    survive into the extracted text, or it fuses onto the word (漢字かんじ) and pollutes the
    known-words list (finding anki-epub-04)."""
    from app.anki_utils import extract_field_text

    mid = 1
    # A single 'Expression' field containing furigana ruby.
    notes = [(mid, "<ruby>漢字<rt>かんじ</rt></ruby>を勉強する")]
    model_field_map = {mid: ["Expression"]}

    text = extract_field_text(notes, model_field_map, "Expression")

    assert "かんじ" not in text, "furigana reading must be stripped"
    assert "漢字" in text and "勉強" in text, "the actual word text must be preserved"
