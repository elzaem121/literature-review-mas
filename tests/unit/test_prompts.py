import pytest

from src.llm.prompts import extraction, screening, search


@pytest.mark.parametrize(
    ("module", "expected"),
    [(search, "v1"), (screening, "v1"), (extraction, "v2")],
)
def test_every_role_prompt_is_versioned(module, expected):
    assert module.PROMPT_VERSION == expected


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


def test_extraction_messages_render_block_ids_pages_json_template_and_separators():
    blocks = [
        {"block_id": "B1", "section": "method", "rank": 1, "page": 1, "ordinal": 0, "text": "m1"},
        {"block_id": "B2", "section": "method", "rank": 2, "page": 3, "ordinal": 1, "text": "m2"},
    ]
    messages = extraction.build_messages("RQ", "Title", blocks)

    assert messages[0] == {"role": "system", "content": extraction.SYSTEM_PROMPT}
    user = messages[1]["content"]
    assert '"paper_type": "...",' in user
    assert '"status": "found" or "not_found",' in user
    assert '"block_id": "Bn" or null,' in user
    assert "[B1 p.1]\nm1\n\n--- METHOD CHUNK ---\n\n[B2 p.3]\nm2" in user
