import pytest

from src.llm.prompts import extraction, screening, search


@pytest.mark.parametrize("module", [search, screening, extraction])
def test_every_role_prompt_is_versioned(module):
    assert module.PROMPT_VERSION == "v1"


def test_screening_system_prompt_appends_additional_instructions():
    base = screening.render_system_prompt(None)
    extended = screening.render_system_prompt("Be strict {x}")

    assert base == screening.SYSTEM_PROMPT
    assert extended == base + "\nAdditional review instructions:\nBe strict {x}\n"


def test_screening_user_prompt_uses_v1_fallbacks_for_missing_fields():
    prompt = screening.render_user_prompt("RQ", "- i", "- e", "Title", None, [], None, None, "")

    assert "Authors: Unknown" in prompt
    assert "DOI: No DOI" in prompt
    assert "URL: No URL" in prompt
    assert "Abstract: No abstract available." in prompt


def test_extraction_messages_keep_the_json_template_braces_and_section_separators():
    blocks = [
        {"block_id": "B1", "section": "method", "rank": 1, "page": 1, "ordinal": 0, "text": "m1"},
        {"block_id": "B2", "section": "method", "rank": 2, "page": 1, "ordinal": 1, "text": "m2"},
    ]
    messages = extraction.build_messages("RQ", "Title", blocks)

    assert messages[0] == {"role": "system", "content": extraction.SYSTEM_PROMPT}
    assert '"paper_type": "...",' in messages[1]["content"]
    assert "m1\n\n--- METHOD CHUNK ---\n\nm2" in messages[1]["content"]
