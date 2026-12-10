"""One flexible Talk mode: Cheeti understands any kind of reply (Telugu, English, a mix;
details, yes/no, that's all, I don't know, repeat, help, a bare correction) and asks again
with an example when it doesn't. Gemini helps only when the rules found nothing (mocked)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import llm, pipeline, talk
from app.main import app


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 12, 10))
    talk.reset()


@pytest.fixture
def web() -> TestClient:
    return TestClient(app)


def talk_to(web: TestClient, *lines: str) -> list[dict]:
    sid = web.post("/api/talk/start", json={"kind": "listing"}).json()["session_id"]
    outs = []
    for text in lines:
        res = web.post("/api/talk/turn", json={"session_id": sid, "text": text})
        assert res.status_code == 200, res.text
        outs.append(res.json())
    return outs


def te(out: dict) -> str:
    return out["say"]["te"]


def en(out: dict) -> str:
    return out["say"]["en"]


def test_greeting_first_gets_an_example_then_works(web: TestClient) -> None:
    hello, listing = talk_to(web, "hello anna", "Kondapur lo 2BHK undi")
    assert hello["asking"] == "start" and hello["draft"] == []
    assert te(hello) == ("Ardham kaaledu Anna. Cheppandi Anna, e property? "
                         "Udaharanaki: Kondapur lo 2BHK, rent 28 velu.")
    assert listing["asking"] == "rent"


def test_repeat_and_help_say_the_question_again_for_free(web: TestClient) -> None:
    first, again, helped = talk_to(web, "Kondapur lo 2BHK undi", "emi?", "help")
    assert te(again) == "Rent enta?" and again["turns"] == first["turns"]
    assert te(helped) == "Rent enta? Udaharanaki: 25 velu."


def test_mixed_reply_fills_many_fields(web: TestClient) -> None:
    *_, confirm, saved = talk_to(web, "Kondapur lo 2BHK undi", "rent 25k",
                                 "advance 2 months, family ki matrame", "avunu save chey")
    assert te(confirm) == ("Kondapur lo 2BHK, rent 25 velu, advance 50 velu, family ki matrame. "
                           "Save cheyyana?")
    listing = saved["result"]["listing"]
    assert (listing["rent"], listing["deposit"], listing["tenant"]) == (25000, 50000, "family")


def test_cant_say_now_skips(web: TestClient) -> None:
    out = talk_to(web, "Naaku oka flat undi Madhapur lo", "3", "ippudu cheppalenu")[-1]
    assert out["asking"] == "extras" and te(out).startswith("Sare Anna, tarvata cheppandi.")


def test_unknown_area_is_named(web: TestClient) -> None:
    first, second, ok = talk_to(web, "I have a 2BHK in Xyzpuram", "Xyzpuram", "Kondapur")
    assert en(first) == "I don't know that area. Which area?"
    assert en(second) == ("I don't know that area. Which area? For example: Kondapur. "
                          "If you don't know, just say 'skip'.")
    assert ok["asking"] == "rent"


def test_second_miss_adds_example_and_skip_hint(web: TestClient) -> None:
    *_, first, second = talk_to(web, "Kondapur lo 2BHK undi", "hmm", "hmm")
    assert en(first) == "Sorry, I didn't catch that. What's the rent?"
    assert en(second) == ("Sorry, I didn't catch that. What's the rent? For example: 25 thousand. "
                          "If you don't know, just say 'skip'.")


def test_bare_correction_at_readback(web: TestClient) -> None:
    *_, fixed, saved = talk_to(web, "Kondapur lo 2BHK undi", "28000", "ledu", "kaadu 32 velu", "s")
    assert te(fixed) == "Kondapur lo 2BHK, rent 32 velu. Save cheyyana?"
    assert saved["state"] == "saved" and saved["result"]["listing"]["rent"] == 32000


def test_yes_to_anything_else_means_go_on(web: TestClient) -> None:
    *_, go_on, extra = talk_to(web, "2BHK Kondapur rent 28k", "yes", "car parking undi")
    assert en(go_on) == "Go ahead." and go_on["asking"] == "extras"
    assert extra["asking"] == "confirm"


def test_nothing_to_change_goes_back_to_readback(web: TestClient) -> None:
    *_, change, back, saved = talk_to(web, "2BHK Kondapur rent 28k", "anthe", "kaadu",
                                      "nothing", "correct")
    assert change["asking"] == "change" and back["asking"] == "confirm"
    assert saved["state"] == "saved"


def test_what_repeats_without_sorry(web: TestClient) -> None:
    *_, unclear, repeat = talk_to(web, "2BHK Kondapur rent 28k", "anthe", "hmm", "what")
    assert en(unclear).startswith("Sorry, I didn't catch that.")
    assert en(repeat) == "2BHK for rent in Kondapur, rent 28,000. Shall I save it?"


def test_saved_one_client_is_singular(web: TestClient) -> None:
    saved = talk_to(web, "Naaku oka flat undi Madhapur lo", "3", "32 velu", "anthe", "haan")[-1]
    assert "okka client ki saripotundi" in te(saved)


# ---------------------------------------------------------------- Gemini helps (mocked)


def test_gemini_reads_what_the_rules_cannot(web: TestClient, monkeypatch) -> None:
    calls = []

    def fake(question, answer, today):
        calls.append((question, answer))
        return {"intent": "details", "fields": {"rent": 30000}}
    monkeypatch.setattr(llm, "talk_understand", fake)
    out = talk_to(web, "Kondapur lo 2BHK undi", "owner tho matladi final chesanu")[-1]
    assert out["asking"] == "extras"
    assert {f["name"]: f["value"] for f in out["draft"]}["rent"] == 30000
    assert calls == [("What's the rent?", "owner tho matladi final chesanu")]


def test_gemini_intent_is_used(web: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(llm, "talk_understand",
                        lambda *a: {"intent": "dont_know", "fields": {}})
    out = talk_to(web, "Kondapur lo 2BHK undi", "owner inka decide cheyyaledu")[-1]
    assert out["asking"] == "extras" and te(out).startswith("Sare Anna, tarvata cheppandi.")


def test_gemini_not_called_when_rules_understand(web: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(llm, "talk_understand", lambda *a: pytest.fail("Gemini was called"))
    talk_to(web, "Kondapur lo 2BHK undi", "28000", "anthe", "haan")


def test_talk_understand_checks_gemini_output(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("GEMINI_MODEL", "m")
    monkeypatch.setattr(llm, "_post", lambda body: {"intent": "details",
                                                     "fields": {"rent": 5, "parking": "car",
                                                                "locality": "Mars"}})
    got = llm.talk_understand("What's the rent?", "x", date(2026, 12, 10))
    assert got == {"intent": "details", "fields": {"parking": "car"}}   # bad values dropped
    monkeypatch.setattr(llm, "_post", lambda body: {"intent": "dance"})
    assert llm.talk_understand("q", "x", date(2026, 12, 10)) == {}
    monkeypatch.delenv("GEMINI_API_KEY")
    assert llm.talk_understand("q", "x", date(2026, 12, 10)) == {}
