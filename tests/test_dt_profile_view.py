"""The error-profile detail view (services/dual_translation/profile_view.py) and its
route: written content checks, the learner's own mistakes with corrections, the word
list, written examples and sentences from the learner's tests."""

import json
import os

import pytest

from services.dual_translation import profile_view as pv

LANG_ID = {"zh": 1, "en": 2, "ja": 3}


# ---------------------------------------------------------------------------
# Written content
# ---------------------------------------------------------------------------

def _content(name):
    with open(os.path.join(pv.CONTENT_DIR, name), encoding="utf-8") as f:
        return json.load(f)


def _taxonomy_subtypes():
    from services.dual_translation.single_call_prompts import TYPE_IDS
    return TYPE_IDS


class TestWrittenContent:
    def test_every_type_has_a_plain_name_in_three_languages(self):
        ex = pv.explainers()
        every = set().union(*(_taxonomy_subtypes()[l2] for l2 in pv.L2_CODES))
        assert every <= set(ex), every - set(ex)
        for slug, entry in ex.items():
            for code in pv.L1_CODES:
                assert entry[code]["title"] and entry[code]["what"] and entry[code]["tip"], (slug, code)

    @pytest.mark.parametrize("l2", pv.L2_CODES)
    def test_every_type_of_a_language_has_examples_whose_marks_are_in_the_text(self, l2):
        data = _content(f"examples_{l2}.json")
        assert data["l2"] == l2
        subtypes = data["subtypes"]
        assert set(subtypes) == set(_taxonomy_subtypes()[l2])
        for slug, items in subtypes.items():
            assert len(items) >= 2, slug
            for ex in items:
                marks = ex["mark"] if isinstance(ex["mark"], list) else [ex["mark"]]
                for m in marks:
                    assert m in ex["text"], (slug, m)
                assert ex.get("not") != ex["text"], slug
                assert set(ex["gloss"]) == set(pv.L1_CODES) - {l2}, slug

    def test_explainer_falls_back_to_english_then_to_the_bare_name(self):
        assert pv.explainer("tam", "es")["lang"] == "en"
        assert pv.explainer("tam", "ja")["title"] == "時制・「ている」"
        assert pv.explainer("no_such_type", "en") == {"title": "No such type", "what": None, "tip": None,
                                                      "lang": "en"}

    def test_examples_are_glossed_in_the_learners_language(self):
        ex = pv.correct_examples("connective", "zh", "ja")
        assert ex[0]["gloss_lang"] == "ja" and ex[0]["gloss"].startswith("天気")
        text = ex[0]["text"]
        assert [text[a:b] for a, b in ex[0]["marks"]] == ["虽然", "但是"]
        assert pv.correct_examples("connective", "zh", "es")[0]["gloss_lang"] == "en"


# ---------------------------------------------------------------------------
# A filtering fake of the Supabase query builder
# ---------------------------------------------------------------------------

class _Q:
    def __init__(self, rows, log):
        self.rows, self.log, self.lim, self.rng = list(rows), log, None, None

    def select(self, *_a, **_k):
        return self

    def eq(self, col, val):
        self.rows = [r for r in self.rows if r.get(col) == val]
        return self

    def in_(self, col, vals):
        vals = set(vals)
        self.rows = [r for r in self.rows if r.get(col) in vals]
        return self

    def ilike(self, col, pattern):
        needle = pattern.strip("%").casefold()
        self.rows = [r for r in self.rows if needle in (r.get(col) or "").casefold()]
        self.log.append(("ilike", pattern))
        return self

    def order(self, col, desc=False):
        self.rows.sort(key=lambda r: r.get(col), reverse=desc)
        return self

    def limit(self, n):
        self.lim = n
        return self

    def range(self, a, b):
        self.rng = (a, b)
        return self

    def execute(self):
        rows = self.rows
        if self.rng:
            rows = rows[self.rng[0]:self.rng[1] + 1]
        if self.lim is not None:
            rows = rows[:self.lim]

        class R:
            data = rows
        return R()


class FakeDB:
    def __init__(self, tables):
        self.tables, self.log = tables, []

    def table(self, name):
        self.log.append(("table", name))
        return _Q(self.tables.get(name, []), self.log)


USER = "u1"
GOLD = "我昨天没去上班。你去过北京吗？"


def _db(errors, *, repro="我昨天不去上班。你去北京吗？", extra_sub=None, tables=None):
    subs = [{"id": 10, "user_id": USER, "passage_id": 5, "reproduction": repro, "created_at": "2026-12-01"}]
    if extra_sub:
        subs.append(extra_sub)
    t = {
        "dt_submission": subs,
        "dt_passage": [{"id": 5, "l2_language_id": LANG_ID["zh"], "l2_text": GOLD, "source_ref_id": "t1",
                        "sentence_start": 0, "sentence_end": 2},
                       {"id": 6, "l2_language_id": LANG_ID["ja"], "l2_text": "x", "source_ref_id": "t2",
                        "sentence_start": 0, "sentence_end": 1}],
        "dt_error_instance": errors,
    }
    t.update(tables or {})
    return FakeDB(t)


def _err(id_, sub, idx, span, ref_span, learner, corrected, subtype="aspect_negation", **kw):
    row = {"id": id_, "submission_id": sub, "sentence_index": idx, "span_reproduction": span,
           "span_reference": ref_span, "learner_form": learner, "corrected_form": corrected,
           "explanation": "用“没”否定过去的事。", "model_note": None, "explanation_source": "template",
           "span_source": "exact", "correction_source": "model_quote", "is_mistake": False,
           "created_at": f"2026-12-0{id_ % 9 + 1}", "subtype": subtype}
    row.update(kw)
    return row


def _detail(db, subtype="aspect_negation", l1="en"):
    return pv.detail(db, user_id=USER, subtype=subtype, l2_code="zh", l2_language_id=LANG_ID["zh"],
                     l1_code=l1, l1_language_id=LANG_ID[l1] if l1 in LANG_ID else 2)


# ---------------------------------------------------------------------------
# The learner's own mistakes
# ---------------------------------------------------------------------------

class TestMistakes:
    def test_sentence_with_the_wrong_part_and_the_same_sentence_corrected(self):
        db = _db([_err(1, 10, 0, [3, 4], [3, 4], "不", "没")])
        d = _detail(db)
        assert d["title"] == "了, 过, 着 and 不 / 没" and d["lang"] == "en" and d["word_level"] is False
        m = d["mistakes"][0]
        assert m["learner_sentence"] == "我昨天不去上班。"
        assert [m["learner_sentence"][a:b] for a, b in m["learner_marks"]] == ["不"]
        assert m["corrected_sentence"] == "我昨天没去上班。"
        assert [m["corrected_sentence"][a:b] for a, b in m["corrected_marks"]] == ["没"]
        assert m["times"] == 1 and m["missing"] is False and m["explanation"]
        assert not any(k.startswith("_") for k in m)
        assert len(d["examples"]) == 2 and d["words"] == [] and d["from_your_tests"] == []

    def test_whole_sentence_correction_shows_the_model_sentence(self):
        db = _db([_err(1, 10, 1, [8, 14], [8, 15], "你去北京吗？", "你去过北京吗？",
                       correction_source="reference_sentence")])
        m = _detail(db)["mistakes"][0]
        assert m["corrected_sentence"] == "你去过北京吗？" and m["corrected_marks"] == []
        assert m["learner_marks"] == []

    def test_identical_mistakes_are_merged_and_counted_newest_first(self):
        other = {"id": 11, "user_id": USER, "passage_id": 5, "reproduction": "我昨天不去上班。你去北京吗？",
                 "created_at": "2026-12-02"}
        db = _db([_err(1, 10, 0, [3, 4], [3, 4], "不", "没"),
                  _err(2, 11, 0, [3, 4], [3, 4], "不", "没"),
                  _err(3, 11, 1, [10, 10], [10, 11], "", "过")], extra_sub=other)
        ms = _detail(db)["mistakes"]
        assert [(m["corrected_form"], m["times"]) for m in ms] == [("过", 1), ("没", 2)]

    def test_self_corrected_slips_other_types_and_other_languages_are_left_out(self):
        ja_sub = {"id": 12, "user_id": USER, "passage_id": 6, "reproduction": "x", "created_at": "2026-12-03"}
        someone = {"id": 13, "user_id": "u2", "passage_id": 5, "reproduction": "我昨天不去上班。",
                   "created_at": "2026-12-03"}
        db = _db([_err(1, 10, 0, [3, 4], [3, 4], "不", "没", is_mistake=True),
                  _err(2, 10, 0, [3, 4], [3, 4], "不", "没", subtype="word_choice"),
                  _err(3, 12, 0, [0, 1], [0, 1], "x", "y"),
                  _err(4, 13, 0, [3, 4], [3, 4], "不", "没")])
        db.tables["dt_submission"] += [ja_sub, someone]
        assert _detail(db)["mistakes"] == []

    def test_no_submissions_still_returns_the_written_content(self):
        d = _detail(FakeDB({}), l1="ja")
        assert d["mistakes"] == [] and d["examples"] and d["lang"] == "ja"


# ---------------------------------------------------------------------------
# Word-level types: the word list and sentences from the learner's tests
# ---------------------------------------------------------------------------

class TestWordLevel:
    def _db(self):
        repro = "这个问题很厉害。我想知道一下历史。"
        gold = "这个问题很严重。我想了解一下历史。"
        tables = {
            "test_attempts": [{"id": 1, "user_id": USER, "test_id": "t1", "language_id": 1},
                              {"id": 2, "user_id": USER, "test_id": "t9", "language_id": 3},
                              {"id": 3, "user_id": "u2", "test_id": "t7", "language_id": 1}],
            "test_sentences": [
                {"id": 100, "test_id": "t1", "l2_text": "这个问题很严重。"},           # the mistake's own model
                {"id": 101, "test_id": "t1", "l2_text": "情况越来越严重了。"},
                {"id": 102, "test_id": "t9", "l2_text": "严重な問題"},                 # a Japanese test
                {"id": 103, "test_id": "t7", "l2_text": "后果很严重。"},               # someone else's test
                {"id": 104, "test_id": "t1", "l2_text": "我想了解你的想法。"},
            ],
            "test_sentence_references": [
                {"sentence_id": 101, "l1_language_id": 2, "is_active": True, "l1_text": "It is getting more serious."},
                {"sentence_id": 104, "l1_language_id": 2, "is_active": False, "l1_text": "old"},
            ],
        }
        db = _db([_err(1, 10, 0, [5, 7], [5, 7], "厉害", "严重", subtype="word_choice"),
                  _err(2, 10, 1, [11, 13], [11, 13], "知道", "了解", subtype="word_choice")],
                 repro=repro, tables=tables)
        db.tables["dt_passage"][0]["l2_text"] = gold
        return db

    def test_word_list_and_sentences_from_the_learners_tests(self):
        d = _detail(self._db(), subtype="word_choice")
        assert d["word_level"] is True
        assert d["words"] == [
            {"wrote": "知道", "use": "了解", "times": 1, "error_ids": [2], "group": "new"},
            {"wrote": "厉害", "use": "严重", "times": 1, "error_ids": [1], "group": "new"}]
        found = {f["text"]: f for f in d["from_your_tests"]}
        assert set(found) == {"我想了解你的想法。", "情况越来越严重了。"}
        assert found["情况越来越严重了。"]["gloss"] == "It is getting more serious."
        assert found["我想了解你的想法。"]["gloss"] is None            # only an inactive translation
        f = found["情况越来越严重了。"]
        assert [f["text"][a:b] for a, b in f["marks"]] == ["严重"]

    def test_words_that_would_break_the_filter_are_not_searched(self):
        db = FakeDB({"test_attempts": [{"id": 1, "user_id": USER, "test_id": "t1", "language_id": 1}]})
        assert pv._test_sentences(db, USER, 1, 2, ["a,b", "x", "50%", "(的)"], set()) == []
        assert not any(e[0] == "ilike" for e in db.log)


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------

class TestRoute:
    def test_unknown_language_or_type_is_400(self, client, auth_headers):
        assert client.get("/api/dual-translation/profile/fr/tam", headers=auth_headers).status_code == 400
        assert client.get("/api/dual-translation/profile/ja/nope", headers=auth_headers).status_code == 400

    def test_200_calls_the_view_with_the_learners_languages(self, client, app, auth_headers, monkeypatch):
        from routes import dual_translation as dt_routes
        DimensionService = dt_routes.DimensionService   # conftest swaps the module attribute only
        seen = {}
        app.supabase_service = object()
        monkeypatch.setattr(dt_routes, "_resolve_l1_language_id", lambda db, uid: 1)
        # plain functions work whether DimensionService is the class or conftest's mock
        monkeypatch.setattr(DimensionService, "get_language_id", lambda *a, **k: 3)
        monkeypatch.setattr(DimensionService, "get_language_code", lambda *a: {1: "zh"}[a[-1]])
        monkeypatch.setattr(pv, "detail", lambda db, **kw: seen.update(kw) or {"subtype": kw["subtype"]})
        r = client.get("/api/dual-translation/profile/ja/wa_ga", headers=auth_headers)
        assert r.status_code == 200
        assert seen["l2_code"] == "ja" and seen["l2_language_id"] == 3 and seen["l1_code"] == "zh"
        assert seen["l1_language_id"] == 1

    def test_requires_auth(self, client):
        assert client.get("/api/dual-translation/profile/ja/wa_ga").status_code == 401
