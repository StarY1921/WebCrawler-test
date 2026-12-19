"""本地全文检索测试：索引、排序、查询语法与 CLI，全部离线。"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from crawler import cli
from crawler.llm_client import LlmConfig
from crawler.search import (
    SearchIndex,
    build_match_query,
    make_snippet,
    parse_query,
)
from crawler.textutil import token_list


ROWS = [
    {
        "url": "https://x/1",
        "title": "高级 Python 工程师",
        "company": "ACME",
        "city": "北京",
        "desc": "负责后端开发与支付系统",
    },
    {
        "url": "https://x/2",
        "title": "Java 后端开发",
        "company": "Beta",
        "city": "上海",
        "desc": "负责电商系统",
    },
    {
        "url": "https://x/3",
        "title": "Python 数据分析",
        "company": "ACME",
        "city": "北京",
        "desc": "外包岗位，负责报表",
    },
    {
        "url": "https://x/4",
        "title": "招聘信息",
        "company": "Gamma",
        "city": "深圳",
        "desc": "需要 Python 开发经验",
    },
]


def write_jsonl(path: Path, rows) -> None:
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )


class QueryParseTest(unittest.TestCase):
    def test_operators(self):
        parsed = parse_query('"python 工程师" -外包 company:ACME')
        self.assertEqual(parsed.positive, [("python 工程师", True)])
        self.assertEqual(parsed.negative, ["外包"])
        self.assertEqual(parsed.filters, {"company": "ACME"})

    def test_url_is_not_treated_as_filter(self):
        parsed = parse_query("https://example.com/a")
        self.assertEqual(parsed.filters, {})
        self.assertEqual(parsed.positive, [("https://example.com/a", False)])

    def test_match_query_uses_and_not(self):
        match = build_match_query(parse_query("python 工程师 -外包"))
        self.assertIn("AND", match)
        self.assertIn("NOT", match)

    def test_relaxed_switches_to_or(self):
        parsed = parse_query("python 工程师")
        self.assertIn("AND", build_match_query(parsed))
        self.assertIn("OR", build_match_query(parsed, relaxed=True))

    def test_snippet_marks_term(self):
        snippet = make_snippet("我们负责支付系统与结算", ["支付"], width=20)
        self.assertIn("«支付»", snippet)


class SearchIndexTest(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.source = self.dir / "items.jsonl"
        write_jsonl(self.source, ROWS)
        self.index = SearchIndex(self.dir / "items.search.sqlite")
        self.assertEqual(self.index.build(self.source, ROWS), len(ROWS))

    def test_chinese_bigram_search(self):
        outcome = self.index.search(parse_query("工程"))
        self.assertEqual(outcome.total, 1)
        self.assertEqual(outcome.hits[0].key, "https://x/1")

    def test_title_hit_ranks_above_body_only(self):
        outcome = self.index.search(parse_query("python"))
        keys = [hit.key for hit in outcome.hits]
        self.assertIn("https://x/4", keys)
        self.assertLess(keys.index("https://x/1"), keys.index("https://x/4"))
        self.assertLess(keys.index("https://x/3"), keys.index("https://x/4"))

    def test_phrase_query(self):
        outcome = self.index.search(parse_query('"Python 工程师"'))
        self.assertEqual(outcome.total, 1)
        self.assertEqual(outcome.hits[0].key, "https://x/1")

    def test_negative_term(self):
        outcome = self.index.search(parse_query("python -外包"))
        keys = [hit.key for hit in outcome.hits]
        self.assertNotIn("https://x/3", keys)
        self.assertIn("https://x/1", keys)

    def test_field_filter(self):
        outcome = self.index.search(parse_query("python company:ACME"))
        self.assertEqual(outcome.total, 2)
        self.assertEqual({hit.key for hit in outcome.hits}, {"https://x/1", "https://x/3"})

    def test_and_falls_back_to_or(self):
        outcome = self.index.search(parse_query("python 区块链"))
        self.assertTrue(outcome.relaxed)
        self.assertGreaterEqual(outcome.total, 2)

    def test_index_freshness_and_rebuild(self):
        self.assertTrue(self.index.is_fresh(self.source, []))
        write_jsonl(
            self.source,
            ROWS + [{"url": "https://x/5", "title": "新增 Golang 岗位", "desc": "Golang"}],
        )
        self.assertFalse(self.index.is_fresh(self.source, []))
        self.assertEqual(self.index.build(self.source, ROWS + [ROWS[0]]), len(ROWS) + 1)

    def test_missing_positive_term_raises(self):
        with self.assertRaises(ValueError):
            self.index.search(parse_query("-外包"))

    def test_english_words_are_split(self):
        """英文按词切分：整句不能粘成一个 token，否则单词检索必然 0 命中。"""
        self.assertEqual(
            token_list("The world as we have created it"),
            ["the", "world", "as", "we", "have", "created", "it"],
        )
        rows = [
            {"url": "https://en/1", "title": "Quote", "text": "The world as we have created it"},
            {"url": "https://en/2", "title": "Quote", "text": "It is our choices"},
        ]
        source = self.dir / "english.jsonl"
        write_jsonl(source, rows)
        index = SearchIndex(self.dir / "english.search.sqlite")
        index.build(source, rows)
        outcome = index.search(parse_query("world"))
        self.assertEqual(outcome.total, 1)
        self.assertEqual(outcome.hits[0].key, "https://en/1")


class FakeClient:
    def __init__(self, scores):
        self.config = LlmConfig(enabled=True, cache="off", batch_size=10)
        self.scores = scores

    def structured(self, messages, *, schema_name, schema, **kwargs):
        if schema_name != "score_relevance_batch":
            return {}
        return {
            "results": [
                {"id": index, "score": score}
                for index, score in enumerate(self.scores)
            ]
        }


class RerankTest(unittest.TestCase):
    def test_rerank_reorders_top_hits(self):
        from crawler.search import SearchHit

        hits = [
            SearchHit(key="a", title="a", snippet="", score=1.0, record={}),
            SearchHit(key="b", title="b", snippet="", score=0.9, record={}),
        ]
        client = FakeClient([0.1, 0.9])
        ranked = cli._rerank_hits(client, "python", hits, 2)
        self.assertEqual([hit.key for hit in ranked], ["b", "a"])
        self.assertAlmostEqual(ranked[0].llm_score, 0.9)


class SearchCommandTest(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.source = self.dir / "items.jsonl"
        write_jsonl(self.source, ROWS)

    def _args(self, **overrides):
        values = {
            "path": str(self.source),
            "query": "python",
            "index": str(self.dir / "items.search.sqlite"),
            "rebuild": False,
            "limit": 5,
            "fields": None,
            "llm_rerank": 0,
            "profile": None,
            "json": True,
            "verbose": False,
        }
        values.update(overrides)
        return argparse.Namespace(**values)

    def test_json_output(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(io.StringIO()):
            code = cli._cmd_search(self._args())
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload["query"], "python")
        self.assertGreaterEqual(payload["total"], 2)
        self.assertTrue(payload["hits"][0]["record"])

    def test_missing_file_returns_two(self):
        args = self._args(path=str(self.dir / "nope.jsonl"))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli._cmd_search(args), 2)

    def test_only_negative_query_returns_two(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli._cmd_search(self._args(query="-外包")), 2)


if __name__ == "__main__":
    unittest.main()
