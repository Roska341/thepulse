"""The judge system prompt encodes the debut definition."""

from pulse.judge.prompts import SYSTEM_PROMPT


def test_prompt_defines_debut_judgment():
    p = SYSTEM_PROMPT.lower()
    assert "is_new_company" in p
    assert "is_new_company_reason" in p
    assert "debut" in p
    assert "seed" in p          # pre-seed/seed of a brand-new company counts
    assert "established" in p    # established companies are excluded
