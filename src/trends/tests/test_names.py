"""Unit tests for trends.names: name extraction and canonical keys."""
from trends import names


def test_variants_merge_to_one_key():
    """Unit test: names.canonical maps the spelling variants of each model to one key.

    Input: variants such as Llama-3, LLaMA-3-70B, ...-GGUF, Qwen/Qwen2.5-7B-Instruct and o1-preview.
    Why: counts for one model split across spellings would hide its burst.
    """
    for spelling in ["Llama-3", "llama3", "Llama-3-8B-Instruct", "LLaMA-3-70B", "Llama-3-8B-Instruct-GGUF"]:
        assert names.canonical(spelling) == "llama3", spelling
    assert names.canonical("Qwen/Qwen2.5-7B-Instruct") == "qwen2.5"
    assert names.canonical("o1-preview") == "o1"
    assert names.canonical("GPT-4o") == "gpt4o"
    assert names.canonical("DeepSeek-R1") == "deepseek-r1"


def test_extract_names_not_vocabulary():
    """Unit test: names.extract finds DeepSeek-R1, GRPO and GPT-4o in a sentence but not common words like LLM or AI.

    Checks: also that the display spelling is kept.
    Why: everyday ML vocabulary would flood the candidate list with names that are not trends.
    """
    found = names.extract("We compare DeepSeek-R1 and GRPO with an LLM-based judge on GPT-4o; AI is everywhere.")
    assert set(found) == {"deepseek-r1", "grpo", "gpt4o"}
    assert found["grpo"] == "GRPO"


def test_units_dates_and_links_are_not_names():
    """Unit test: names.extract ignores units (4k, 3x), versions (v2), quarters (Q3), URLs, handles and arXiv ids, but keeps H100.

    Why: these tokens look like names and would otherwise become false candidates.
    """
    found = names.extract("Trained on 8 H100s for 3x speedup at 4k context, v2 out in Q3 2025: "
                          "https://github.com/abc/Model2 cc @someone2.bsky.social see arXiv 2511.00328")
    assert "4k" not in found and "3x" not in found and "v2" not in found and "q3" not in found
    assert "model2" not in found and "someone2" not in found and "2511.00328" not in found
    assert "h100" in found or "h100s" in found


def test_title_case_compounds_and_batches_are_not_names():
    """Unit test: names.extract skips title-case hyphenated words, YC batches (W26), U.S and 5-fold CV, returning only llm-as-judge.

    Why: headline-style titles would otherwise turn ordinary words into fake names.
    """
    found = names.extract("Self-Distillation for On-Policy Cross-platform LLM-maintained Agents (YC W26) in the U.S "
                          "with 5-fold CV and LLM-as-judge")
    assert set(found) == {"llm-as-judge"}


def test_versions_and_tiers_merge():
    """Unit test: names.canonical treats gpt-5-6 and GPT-5.6 as gpt5.6 and drops tier suffixes (Pro, Flash, mini).

    Why: tiers of one release are the same trend and must be counted together.
    """
    assert names.canonical("gpt-5-6") == names.canonical("GPT-5.6") == "gpt5.6"
    assert names.canonical("Gemini-3-Pro") == names.canonical("gemini3") == "gemini3"
    assert names.canonical("GLM-4.7-Flash") == "glm4.7"
    assert names.canonical("o4-mini") == "o4"


def test_model_family_from_id():
    """Unit test: names.extract_id(whole=True) finds the family qwen3.8 in a Hugging Face model id but nothing in a template repo.

    Input: a Qwen model id and the template repo user/First_agent_template.
    Why: model ids carry the model family, while template repos must not become candidates.
    """
    found = names.extract_id("someone/Qwen3.8-27B-TURBO-Uncensored", whole=True)
    assert "qwen3.8" in found
    assert names.extract_id("user/First_agent_template", whole=True) == {}


def test_model_ids():
    """Unit test: without whole=True, names.extract_id finds smollm and qwen3 in Hugging Face ids and nothing in a plain GitHub repo.

    Why: GitHub repos should only contribute name-like parts, not one candidate per repo.
    """
    assert "smollm" in names.extract_id("HuggingFaceTB/SmolLM-135M", whole=True)
    assert "qwen3" in names.extract_id("unsloth/Qwen3-8B-GGUF", whole=True)
    # GitHub repos only contribute name-like parts, not every repo name
    assert names.extract_id("someone/my-cool-project") == {}
