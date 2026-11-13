"""The generator (ingestion/generator/): the code checks, the one rewrite, the safe reply and the model chain.
Gemini and Groq are faked with httpx.MockTransport, so no network and no quota."""
import json
from types import SimpleNamespace

import httpx
import pytest

from ingestion.generator.generated_answer_checks import check_generated_answer, numbers_in, sentences
from ingestion.generator.generate_answer import Source, build_sources, generate_answer

FEE_TEXT = ("Fee Structure Fall 2026, Karachi Campus\n"
            "BS (CS): Admission Fee 25,000; Tuition Fee per semester 1,85,000\n"
            "Details: https://www.bahria.edu.pk/fee-structure")


def hit(chunk_id="page:1#1", text=FEE_TEXT, url="https://www.bahria.edu.pk/fee-structure"):
    return SimpleNamespace(chunk_id=chunk_id, text=text, title="Fee Structure", url=url, campus="KHI",
                           page_type="fee_structure", last_checked=None)


def source(number=1, text=FEE_TEXT):
    return Source(number, f"page:1#{number}", "Fee Structure", "https://www.bahria.edu.pk/fee-structure",
                  "KHI", "fee_structure", None, text)


# --- checks -----------------------------------------------------------------------------------

def test_cited_answer_with_copied_numbers_passes():
    answer = "The admission fee for BS (CS) at Karachi is 25,000 [S1]. Tuition is 1,85,000 per semester [S1]."
    assert check_generated_answer(answer, True, [source()]) == []


def test_sentence_without_citation_fails():
    problems = check_generated_answer("The admission fee for BS (CS) is 25,000.", True, [source()])
    assert any("no citation" in p for p in problems)


def test_citation_after_the_full_stop_counts():
    assert sentences("The admission fee is 25,000. [S1]") == ["The admission fee is 25,000. [S1]"]
    assert check_generated_answer("The admission fee is 25,000. [S1]", True, [source()]) == []


def test_number_not_in_the_cited_source_fails():
    other = source(2, "Hostel rules: no visitors after 9 pm")
    problems = check_generated_answer("The admission fee is 25,000 [S2].", True, [source(), other])
    assert any("25000" in p and "not in the source it cites" in p for p in problems)


def test_numbers_are_compared_without_commas_and_a_changed_number_fails():
    problems = check_generated_answer("Tuition is about 185,000 per semester [S1].", True, [source()])
    assert problems == []          # same digits once commas are removed
    problems = check_generated_answer("Tuition is about 190,000 per semester [S1].", True, [source()])
    assert any("190000" in p for p in problems)


def test_citing_a_missing_source_fails():
    problems = check_generated_answer("The admission fee is 25,000 [S4].", True, [source()])
    assert any("S4" in p and "not a source" in p for p in problems)


def test_urdu_digits_and_leading_zeros_are_read_as_numbers():
    assert numbers_in("فیس ۲۵۰۰۰ ہے") == {"25000"}
    assert numbers_in("03-Feb-26 [S3]") == {"3", "26"}


def test_link_must_be_a_bu_link_from_the_sources():
    ok = "Details are on https://www.bahria.edu.pk/fee-structure [S1]."
    assert check_generated_answer(ok, True, [source()]) == []
    bad = "Details are on https://www.bahria.edu.pk/somewhere-else [S1]."
    assert any("not a Bahria University link" in p for p in check_generated_answer(bad, True, [source()]))
    assert any("example.com" in p for p in check_generated_answer("See https://example.com/x [S1].", True, [source()]))


def test_not_found_answer_needs_no_citation():
    answer = "The pages I found do not say this. Please see https://www.bahria.edu.pk/"
    assert check_generated_answer(answer, False, [source()]) == []


# --- sources ----------------------------------------------------------------------------------

def test_sources_are_cut_to_the_budget(monkeypatch):
    monkeypatch.setattr("ingestion.settings.GENERATOR_SOURCES_MAX_CHARS", 500)
    monkeypatch.setattr("ingestion.settings.GENERATOR_SOURCE_MIN_CHARS", 100)
    long_text = "\n".join(f"row {i}: something long enough to fill" for i in range(40))
    sources, notes = build_sources([hit("a", long_text), hit("b", long_text)])
    assert [s.chunk_id for s in sources] == ["a"] and sources[0].cut and len(sources[0].text) <= 500
    assert notes and "b left out" in notes[0]


# --- writing with faked models ----------------------------------------------------------------

def gemini_reply(answer, found=True):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps({"answer": answer, "found_answer": found})}]}}]}


def groq_reply(answer, found=True):
    return {"choices": [{"message": {"content": json.dumps({"answer": answer, "found_answer": found})}}]}


def fake_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("GROQ_API_KEY", "q")


def test_good_first_draft_is_returned(keys):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=gemini_reply("BS (CS) ki admission fee 25,000 hai [S1]."))

    answer = generate_answer("bscs ki fee kitni hai karachi", [hit()], client=fake_client(handler))
    assert not answer.fallback and answer.attempts == 1 and answer.model == "gemini-3.5-flash-lite"
    assert [s.number for s in answer.cited] == [1]
    sent = seen[0]["contents"][0]["parts"][0]["text"]
    assert '<source id="S1"' in sent and "bscs ki fee kitni hai karachi" in sent


def test_failed_draft_is_rewritten_once(keys):
    drafts = iter(["The admission fee is 30,000 [S1].", "The admission fee is 25,000 [S1]."])
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=gemini_reply(next(drafts)))

    answer = generate_answer("bscs admission fee?", [hit()], client=fake_client(handler))
    assert not answer.fallback and answer.attempts == 2 and answer.text.endswith("25,000 [S1].")
    rewrite_turn = bodies[1]["contents"][-1]["parts"][0]["text"]
    assert "30000" in rewrite_turn and bodies[1]["contents"][1]["role"] == "model"


def test_two_failed_drafts_give_the_safe_reply(keys):
    def handler(request):
        return httpx.Response(200, json=gemini_reply("The admission fee is 30,000 [S1]."))

    answer = generate_answer("bscs admission fee?", [hit()], client=fake_client(handler))
    assert answer.fallback and answer.attempts == 2 and answer.problems
    assert "https://www.bahria.edu.pk/fee-structure" in answer.text


def test_quota_error_moves_to_the_groq_backup(keys):
    def handler(request):
        if "googleapis" in str(request.url):
            return httpx.Response(429, json={"error": "quota"})
        body = json.loads(request.content)
        assert body["model"] == "qwen/qwen3.8-27b" and body["reasoning_effort"] == "none"
        return httpx.Response(200, json=groq_reply("The admission fee is 25,000 [S1]."))

    answer = generate_answer("bscs admission fee?", [hit()], client=fake_client(handler))
    assert answer.model == "qwen/qwen3.8-27b" and not answer.fallback
    assert answer.notes == ["gemini-3.5-flash-lite: HTTP 429"]


def test_broken_json_moves_to_the_next_model(keys):
    def handler(request):
        if "googleapis" in str(request.url):
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "not json"}]}}]})
        reply = json.dumps({"answer": "The admission fee is 25,000 [S1].", "found_answer": True})
        return httpx.Response(200, json={"choices": [{"message": {"content": "<think>x</think>" + reply}}]})

    answer = generate_answer("bscs admission fee?", [hit()], client=fake_client(handler))
    assert answer.model == "qwen/qwen3.8-27b"


def test_no_keys_give_the_safe_reply(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    def handler(request):
        raise AssertionError("no request should be made")

    answer = generate_answer("bscs admission fee?", [hit()], client=fake_client(handler))
    assert answer.fallback and answer.model is None
    assert any("GEMINI_API_KEY not set" in n for n in answer.notes)


def test_no_chunks_give_the_help_link():
    answer = generate_answer("anything", [])
    assert answer.fallback and "https://www.bahria.edu.pk/" in answer.text


# --- full stops that do not end a sentence ----------------------------------------------------

@pytest.mark.parametrize("text", [
    "The research group at H-11 is led by Dr. Aansa Rukya Saleem [S1].",
    "You can contact Dr. Adil Ali Raja at adilali.buic@bahria.edu.pk [S1].",
    "The head is Prof. Dr. Ahmed Khan [S1].",
    "Call the office on Ext. 3215 [S1].",
    "The coordinator is M. Ali [S1].",
    "Fees differ, e.g. by campus [S1].",
])
def test_a_full_stop_after_a_title_or_initial_does_not_end_the_sentence(text):
    assert sentences(text) == [text]
    assert check_generated_answer(text, True, [source(1, text.replace(" [S1]", ""))]) == []


def test_sentences_are_still_cut_at_real_sentence_ends():
    assert sentences("The fee is 25,000 [S1]. Hostel is open [S2]. Dr. Ahmed leads it [S3].") == [
        "The fee is 25,000 [S1].", "Hostel is open [S2].", "Dr. Ahmed leads it [S3]."]
    assert sentences("Yes, it does. See Plan B. Next steps follow [S1].")[0] == "Yes, it does."


def test_a_title_at_the_end_of_a_line_is_not_joined_to_the_next_line():
    assert sentences("Contact Dr.\nThe fee is 25,000 [S1].") == ["Contact Dr.", "The fee is 25,000 [S1]."]


def test_the_dr_answer_passes_the_whole_generator(keys):
    text = "The group is led by Dr. Aansa Rukya Saleem [S1]."
    evidence = hit("c1", "Group Head: 1. Dr. Aansa Rukya Saleem, Senior Associate Professor")

    def handler(request):
        return httpx.Response(200, json=gemini_reply(text))

    answer = generate_answer("who leads the group", [evidence], client=fake_client(handler))
    assert not answer.fallback and answer.attempts == 1 and answer.text == text


# --- eval/run_generator.py --redo-safe-replies --------------------------------------------------

def test_redo_safe_replies_answers_only_those_questions_again(tmp_path, monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
    import run_generator
    from ingestion.generator import generate_answer as module

    golden = [{"id": f"g_{n}", "question": f"q{n}", "question_type": "factual", "status": "approved",
               "golden_context": [f"context {n}"]} for n in (1, 2)]
    golden_file = tmp_path / "golden.json"
    golden_file.write_text(json.dumps(golden), encoding="utf-8")
    monkeypatch.setattr(run_generator, "GOLDEN", golden_file)
    monkeypatch.setattr(run_generator, "RESULTS", tmp_path)
    monkeypatch.setattr(run_generator.time, "sleep", lambda s: None)
    asked = []

    def fake_generate(question, hits, *args, **kwargs):
        asked.append(question)
        return module.GeneratedAnswer(f"new answer to {question} [S1].", True, [], [], "gemini-3.5-flash-lite", 1)

    monkeypatch.setattr(module, "generate_answer", fake_generate)
    saved = tmp_path / "generator-answers-test.json"

    def row(qid, fallback):
        return {"id": qid, "question": "x", "question_type": "factual", "status": "approved", "golden_context": ["c"],
                "context_chunks": 1, "answer": f"old {qid}", "found_answer": not fallback,
                "model": "gemini-3.5-flash-lite", "attempts": 2 if fallback else 1, "fallback": fallback,
                "problems": [], "notes": [], "cited": [], "sources_cut": [], "seconds": 1.0}

    from ingestion import settings
    models = [m[1] for m in settings.GENERATOR_MODELS]
    saved.write_text(json.dumps({"run": {"models": models, "questions": 2},
                                 "answers": [row("g_1", False), row("g_2", True)]}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["run_generator.py", "--resume", str(saved), "--redo-safe-replies"])
    assert run_generator.main() == 0
    assert asked == ["q2"]
    data = json.loads(saved.read_text(encoding="utf-8"))["answers"]
    assert [r["answer"] for r in data] == ["old g_1", "new answer to q2 [S1]."]

    asked.clear()
    monkeypatch.setattr(sys, "argv", ["run_generator.py", "--resume", str(saved)])
    assert run_generator.main() == 0 and asked == []          # without the option nothing is answered again
