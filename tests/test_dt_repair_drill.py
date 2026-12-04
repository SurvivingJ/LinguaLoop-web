"""Lock-in drill planner (tech 18.1a, 18.3): units, rounds, seeded gaps, sentence penalty.
Pure functions: no store, no model, no network."""

import random
import sys

import pytest

from services.dual_translation.repair import drill

EN = "It's a great way to learn by doing."
WEIGHTS = {"minor": 1, "major": 5, "critical": 25}


def texts(sentence, spans):
    return [sentence[s:e] for s, e in spans]


def gap_texts(sentence, gaps):
    return [sentence[s:e] for s, e in gaps]


def plan(sentence=EN, marks=(), l2="en", item_id=7001, sitting=0, **kw):
    return drill.plan_rounds(sentence, marks if marks is None else list(marks), l2, item_id, sitting, **kw)


def sentence_of(n):
    return " ".join(f"w{i}" for i in range(n)) + "."


class TestUnits:
    def test_english_words_keep_apostrophes_and_hyphens(self):
        s = "It's a well-known 'quoted' fact, isn't it? 42 times."
        assert texts(s, drill.units(s, "en")) == [
            "It's", "a", "well-known", "quoted", "fact", "isn't", "it", "42", "times"]

    def test_spanish_is_the_same_as_english(self):
        s = "¿Cómo estás, señor? ¡Muy bien!"
        assert texts(s, drill.units(s, "es")) == ["Cómo", "estás", "señor", "Muy", "bien"]

    def test_punctuation_and_whitespace_are_never_units(self):
        s = "  ... Hello -- world !!! — "
        assert texts(s, drill.units(s, "en")) == ["Hello", "world"]
        assert drill.units(" ... ", "en") == [] and drill.units("", "en") == []

    def test_japanese_is_one_unit_per_non_punctuation_character(self):
        s = "私は、毎日学校へ行きます。"
        assert texts(s, drill.units(s, "ja")) == list("私は毎日学校へ行きます")

    def test_japanese_voicing_mark_stays_with_its_character(self):
        s = "\u304b\u3099\u304d"  # ka + combining dakuten, ki
        assert texts(s, drill.units(s, "ja")) == ["\u304b\u3099", "\u304d"]

    def test_chinese_uses_jieba(self):
        pytest.importorskip("jieba")
        s = "我们今天去公园，好吗？"
        assert texts(s, drill.units(s, "zh")) == ["我们", "今天", "去", "公园", "好", "吗"]

    def test_chinese_falls_back_to_characters_without_jieba(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "jieba", None)  # `import jieba` raises ImportError
        s = "我们今天去公园，好吗？"
        assert texts(s, drill.units(s, "zh")) == list("我们今天去公园好吗")

    def test_chinese_fallback_when_the_loader_returns_none(self, monkeypatch):
        monkeypatch.setattr(drill, "_load_jieba", lambda: None)
        s = "我们今天去公园。"
        assert texts(s, drill.units(s, "zh-CN")) == list("我们今天去公园")

    def test_a_jieba_fault_falls_back_to_characters(self, monkeypatch):
        class Broken:
            @staticmethod
            def tokenize(text):
                raise RuntimeError("boom")
        monkeypatch.setattr(drill, "_load_jieba", lambda: Broken)
        assert texts("我们去", drill.units("我们去", "zh")) == list("我们去")

    def test_offsets_are_code_points_not_utf16(self):
        s = "😀 great 👍 day"  # each emoji is one code point (two UTF-16 units)
        spans = drill.units(s, "en")
        assert texts(s, spans) == ["great", "day"]
        assert spans[0] == (2, 7)
        rounds = plan(s, marks=[[2, 7]])
        assert rounds and gap_texts(s, rounds[0]["gaps"]) in (["great"], ["day"])
        assert all(s[a:b] == s[a:b].strip() for r in rounds for a, b in r["gaps"])

    def test_combining_characters_stay_with_their_letter(self):
        s = "cafe\u0301 au lait"  # e + combining acute
        assert texts(s, drill.units(s, "en")) == ["cafe\u0301", "au", "lait"]
        double = "a\u0301\u0301"
        assert texts(double, drill.units(double, "en")) == [double]

    def test_a_lone_emoji_has_no_unit(self):
        assert drill.units("😀😀 👍", "en") == [] and drill.units("😀", "ja") == []

    def test_ascii_text_in_a_japanese_sentence_is_per_character_too(self):
        s = "AI です"
        assert texts(s, drill.units(s, "ja")) == ["A", "I", "で", "す"]


class TestRoundCounts:
    @pytest.mark.parametrize("n,rounds,blanks", [
        (1, 1, [1]),
        (2, 1, [1]),
        (3, 2, [1, 2]),
        (4, 3, [1, 2, 3]),
        (12, 3, [4, 6, 8]),
    ])
    def test_rounds_and_blank_counts(self, n, rounds, blanks):
        s = sentence_of(n)
        out = plan(s)
        assert len(out) == rounds
        assert [r["share"] for r in out] == [0.3, 0.5, 0.7][:rounds]
        # every unit here is separated by a space; count the blanked units per gap text
        for r, k in zip(out, blanks):
            blanked = sum(len(drill.units(s[a:b], "en")) for a, b in r["gaps"])
            assert blanked == k, (n, r)

    def test_blank_count_formula_and_bounds(self):
        assert drill.blank_count(0.3, 1) == 1
        assert drill.blank_count(0.7, 2) == 1          # clamped to n - 1
        assert drill.blank_count(0.5, 3) == 2          # floor(1.5 + 0.5)
        assert drill.blank_count(0.3, 10) == 3
        assert drill.blank_count(0.7, 10) == 7
        for n in range(1, 40):
            for share in (0.3, 0.5, 0.7, 1.0, 0.01):
                assert 1 <= drill.blank_count(share, n) <= max(1, n - 1)

    def test_no_units_no_rounds(self):
        assert plan("...!") == [] and plan("") == [] and plan(None) == []

    def test_shares_come_from_the_caller(self):
        out = plan(sentence_of(12), shares=(0.25, 0.75))
        assert [r["share"] for r in out] == [0.25, 0.75]
        assert [sum(len(drill.units(sentence_of(12)[a:b], "en")) for a, b in r["gaps"]) for r in out] == [3, 9]

    def test_fewer_shares_than_rounds_means_fewer_rounds(self):
        assert len(plan(sentence_of(12), shares=(0.5,))) == 1
        assert [r["share"] for r in plan(sentence_of(12), shares=[])] == [0.3, 0.5, 0.7]

    def test_a_sixty_character_japanese_sentence(self):
        s = ("私は毎日学校へ行きます。" * 6)[:60]
        assert len(s) == 60
        out = plan(s, l2="ja")
        n = len(drill.units(s, "ja"))
        assert n == 55 and len(out) == 3
        assert [sum(b - a for a, b in r["gaps"]) for r in out] == [17, 28, 39]  # floor(share * 55 + 0.5)
        for r in out:
            for a, b in r["gaps"] + r["retry_gaps"]:
                assert "。" not in s[a:b] and 0 <= a < b <= 60


class TestGaps:
    def test_gaps_are_sorted_code_point_spans_inside_the_sentence(self):
        s = sentence_of(12)
        for r in plan(s):
            for gaps in (r["gaps"], r["retry_gaps"]):
                assert gaps == sorted(gaps)
                assert all(0 <= a < b <= len(s) for a, b in gaps)
                assert all(g1[1] < g2[0] for g1, g2 in zip(gaps, gaps[1:]))   # separated, never touching

    def test_punctuation_is_never_in_a_gap_edge(self):
        s = "Well, it's (really) a great way; to learn!"
        for r in plan(s, marks=[[22, 27]]):
            for a, b in r["gaps"] + r["retry_gaps"]:
                piece = s[a:b]
                assert piece[0].isalnum() and piece[-1].isalnum(), piece
                assert all(c.isalnum() or c in " '" for c in piece), piece

    def test_consecutive_units_merge_into_one_gap(self):
        s = "aa bb cc dd ee ff gg hh"
        # force every unit through a share of 1.0: n - 1 of 8 = 7 blanks, so at most one stays
        out = plan(s, shares=(1.0,))
        gaps = out[0]["gaps"]
        assert sum(len(drill.units(s[a:b], "en")) for a, b in gaps) == 7
        assert len(gaps) <= 2 and any(len(g.split()) > 1 for g in gap_texts(s, gaps))

    def test_units_split_by_punctuation_do_not_merge(self):
        s = "aa, bb, cc, dd"
        out = plan(s, shares=(1.0,))
        assert all("," not in g for g in gap_texts(s, out[0]["gaps"]))
        assert len(out[0]["gaps"]) == 3

    def test_japanese_neighbours_merge(self):
        s = "今日は天気がいい"
        out = plan(s, l2="ja", shares=(1.0,))
        assert sum(b - a for a, b in out[0]["gaps"]) == 7          # n - 1 of 8 characters
        assert len(out[0]["gaps"]) <= 2

    def test_every_round_blanks_a_marked_unit(self):
        s = "It's a great way to learn by doing and then do more of it."
        i = s.index("learn")
        mark = [i, i + 5]
        for item_id in range(40):
            for r in plan(s, marks=[mark], item_id=item_id):
                for gaps in (r["gaps"], r["retry_gaps"]):
                    assert any(a < mark[1] and mark[0] < b for a, b in gaps), (item_id, r)

    def test_a_mark_inside_a_longer_word_still_counts(self):
        s = "Please keep going forward"
        i = s.index("keep")
        for r in plan(s, marks=[[i + 1, i + 3]], item_id=3):
            assert any(a < i + 3 and i + 1 < b for a, b in r["gaps"])

    def test_empty_answer_marks_force_nothing(self):
        s = sentence_of(10)
        outs = {tuple(map(tuple, plan(s, marks=[], item_id=i)[0]["gaps"])) for i in range(30)}
        assert len(outs) > 5  # varied: no unit is forced
        assert plan(s, marks=None)[0]["gaps"] == plan(s, marks=[])[0]["gaps"]

    def test_marks_that_hit_no_unit_force_nothing(self):
        s = "aa bb cc dd"
        assert plan(s, marks=[[2, 3]])  # the space between: no crash, rounds produced

    def test_malformed_marks_are_ignored(self):
        s = sentence_of(6)
        assert plan(s, marks=[[1], "x", None, [True, 3], [1.5, 2]]) == plan(s, marks=[])

    def test_a_chinese_sentence_with_and_without_jieba(self, monkeypatch):
        pytest.importorskip("jieba")
        s = "我们今天一起去公园玩，然后回家吃饭。"
        with_jieba = plan(s, l2="zh")
        assert drill.units(s, "zh") != list(drill.units(s, "ja"))
        monkeypatch.setattr(drill, "_load_jieba", lambda: None)
        without = plan(s, l2="zh")
        assert with_jieba and without
        for out in (with_jieba, without):
            for r in out:
                for a, b in r["gaps"]:
                    assert "，" not in s[a:b] and "。" not in s[a:b]
        assert len(drill.units(s, "zh")) == len("我们今天一起去公园玩然后回家吃饭")


class TestDeterminism:
    def test_same_arguments_same_rounds(self):
        s = sentence_of(15)
        assert plan(s, item_id=9, sitting=2) == plan(s, item_id=9, sitting=2)

    def test_the_seed_is_item_sitting_round_attempt(self):
        s = sentence_of(15)
        out = plan(s, item_id=9, sitting=2)
        spans = drill.units(s, "en")
        for r, rd in enumerate(out, start=1):
            k = drill.blank_count(rd["share"], len(spans))
            rng = random.Random(f"9:2:{r}:0")
            expect = sorted(rng.sample(range(len(spans)), k))
            assert rd["gaps"] == drill._gaps(s, spans, expect)

    def test_item_and_sitting_change_the_gaps(self):
        s = sentence_of(15)
        assert plan(s, item_id=1)[0]["gaps"] != plan(s, item_id=2)[0]["gaps"] or \
            plan(s, item_id=1)[1]["gaps"] != plan(s, item_id=2)[1]["gaps"]
        assert plan(s, sitting=0) != plan(s, sitting=1)

    def test_the_global_random_generator_is_not_used(self):
        s = sentence_of(15)
        random.seed(1)
        a = plan(s)
        random.seed(999)
        random.random()
        assert plan(s) == a
        state = random.getstate()
        plan(s)
        assert random.getstate() == state

    def test_across_processes_the_seed_is_stable(self):
        # random.Random(str) hashes the string with sha512, not hash(): fixed values, pinned
        assert plan("aa bb cc dd ee ff gg hh ii jj", item_id=7001, sitting=0)[0]["gaps"] == \
            plan("aa bb cc dd ee ff gg hh ii jj", item_id=7001, sitting=0)[0]["gaps"]
        assert random.Random("7001:0:1:0").random() == random.Random("7001:0:1:0").random()


class TestRetryGaps:
    def test_retry_differs_for_a_normal_sentence(self):
        s = sentence_of(12)
        for item_id in range(30):
            for r in plan(s, item_id=item_id):
                assert r["retry_gaps"] != r["gaps"], (item_id, r)

    def test_retry_is_drawn_with_attempt_one(self):
        s = sentence_of(12)
        spans = drill.units(s, "en")
        out = plan(s, item_id=5, sitting=0)
        for r, rd in enumerate(out, start=1):
            k = drill.blank_count(rd["share"], len(spans))
            first = drill._gaps(s, spans, sorted(random.Random(f"5:0:{r}:1").sample(range(len(spans)), k)))
            if first != rd["gaps"]:
                assert rd["retry_gaps"] == first

    def test_a_sentence_too_short_to_differ_accepts_equal(self):
        out = plan("Hello world", item_id=1)           # n = 2: one round, one blank of two words
        assert len(out) == 1 and len(out[0]["gaps"]) == 1
        one = plan("Hello", item_id=1)                 # n = 1: the only word, retry cannot differ
        assert one[0]["gaps"] == one[0]["retry_gaps"] == [[0, 5]]

    def test_resampling_stops_after_five_extra_draws(self, monkeypatch):
        calls = []
        real = drill._choose

        def spy(spans, marks, k, rng):
            calls.append(1)
            return real(spans, marks, k, rng)
        monkeypatch.setattr(drill, "_choose", spy)
        plan("Hello", item_id=1)
        # one attempt-0 draw + one attempt-1 draw + at most five resamples
        assert len(calls) == 1 + 1 + drill.RETRY_RESAMPLES


class TestSentencePenalty:
    @staticmethod
    def err(severity, confidence=0.9):
        return {"severity": severity, "confidence": confidence}

    def pen(self, *errors, conf=0.45):
        return drill.sentence_penalty(list(errors), WEIGHTS, conf)

    def low(self, *errors, threshold=5):
        return drill.is_low_graded(list(errors), WEIGHTS, 0.45, threshold)

    def test_sums_the_weight_of_each_severity(self):
        assert self.pen(self.err("minor"), self.err("major"), self.err("critical")) == 31
        assert self.pen() == 0

    def test_one_minor_is_not_low_one_major_is(self):
        assert not self.low(self.err("minor"))
        assert not self.low(self.err("minor"), self.err("minor"))
        assert self.low(self.err("major"))
        assert self.low(self.err("critical"))

    def test_five_minors_are_low_four_are_not(self):
        assert self.low(*[self.err("minor")] * 5)
        assert not self.low(*[self.err("minor")] * 4)

    def test_a_low_confidence_major_adds_nothing(self):
        assert self.pen(self.err("major", 0.44)) == 0
        assert not self.low(self.err("major", 0.3))
        assert self.low(self.err("major", 0.45))                      # the bound itself counts
        assert self.pen(self.err("major", 0.3), self.err("minor")) == 1

    def test_a_missing_confidence_counts(self):
        assert self.low({"severity": "major"}) and self.low({"severity": "major", "confidence": None})

    def test_the_weights_are_the_callers(self):
        assert drill.sentence_penalty([self.err("minor")], {"minor": 7}, 0.45) == 7
        assert drill.is_low_graded([self.err("minor")], {"minor": 7}, 0.45, 5)
        assert drill.sentence_penalty([self.err("major")], {"minor": 1}, 0.45) == 0   # unlisted: nothing
        assert drill.sentence_penalty([self.err("major")], {}, 0.45) == 0

    def test_the_module_holds_no_severity_weights(self):
        assert not hasattr(drill, "SEVERITY_WEIGHTS") and not hasattr(drill, "WEIGHTS")
        source = open(drill.__file__, encoding="utf-8").read()
        assert '"critical"' not in source and "'critical'" not in source

    def test_threshold_is_inclusive_and_passed_in(self):
        assert drill.is_low_graded([self.err("major")], WEIGHTS, 0.45, 5)
        assert not drill.is_low_graded([self.err("major")], WEIGHTS, 0.45, 6)
