import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from hotradar.analyze import build_topics
from hotradar.normalize import clean_title, normalize_rows
from hotradar.publish import write_products


def make_item(source, title, rank, hot, key=None):
    return {
        "item_id": f"{source}{rank}",
        "source": source,
        "source_label": source,
        "rank": rank,
        "title": title,
        "topic_key": key or clean_title(title).lower(),
        "hot_value": hot,
        "url": "u",
        "label": "",
        "fetched_at": "t",
        "date": "2026-12-14",
    }


class NormalizeTest(unittest.TestCase):
    def test_clean_and_dedupe(self):
        rows = [
            {"title": "＃比亚迪 发布新车＃", "hot_value": "100"},
            {"title": "比亚迪 发布新车", "hot_value": 90},
            {"title": "广告", "is_ad": True},
            {"title": "AB", "hot_value": 1},
        ]
        out = normalize_rows("weibo", "微博", rows, limit=10, fetched_at="t", date="d")
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["title"], "比亚迪 发布新车")
        self.assertEqual(out[0]["rank"], 1)
        self.assertEqual(out[0]["hot_value"], 100)

    def test_topic_key_strips_punctuation(self):
        self.assertEqual(clean_title("#A B#"), "A B")


class AnalyzeTest(unittest.TestCase):
    def test_cross_platform_and_delta(self):
        items = [
            make_item("weibo", "比亚迪发布新车", 1, 100),
            make_item("baidu", "比亚迪发布新车", 2, 80),
            make_item("douyin", "完全无关的话题", 1, 50),
        ]
        prev = {"比亚迪发布新车": {"rank": 5, "hot_value": 10, "platforms": {"weibo"}}}
        topics, summary = build_topics(
            items,
            prev,
            source_weights={"weibo": 1, "baidu": 1, "douyin": 1},
            history_fn=lambda k, d: [1, 2],
            dataset_limit=10,
        )
        top = topics[0]
        self.assertEqual(top["platform_count"], 2)
        self.assertEqual(top["rank_delta"], 4)
        self.assertTrue(top["hot_delta"] > 0)
        self.assertEqual(summary["cross_platform_topics"], 1)

    def test_new_topic(self):
        items = [make_item("weibo", "全新话题", 1, 100)]
        topics, _ = build_topics(
            items, {}, source_weights={}, history_fn=lambda k, d: [], dataset_limit=10
        )
        self.assertTrue(topics[0]["is_new"])


class PublishTest(unittest.TestCase):
    def test_tiers_and_checksums(self):
        cfg = SimpleNamespace(
            output_dir=Path(tempfile.mkdtemp()),
            api={"free_preview": 1},
            product={"name": "P", "vendor": "V", "schema_version": "1", "license": "L"},
            enabled_sources=lambda: {"weibo": {}},
        )
        topics = [
            {
                **make_item("weibo", f"话题{i}", i, 100 - i),
                "topic_id": str(i),
                "platforms": [],
                "platform_count": 1,
                "best_rank": i,
                "total_hot": 100,
                "heat_index": 50,
                "rank_delta": None,
                "hot_delta": None,
                "is_new": True,
                "history_7d": [],
            }
            for i in range(1, 5)
        ]
        out = write_products(
            cfg,
            "2026-12-14",
            "r1",
            "t",
            [],
            topics,
            {"topics": 4, "items": 0, "sources": [], "cross_platform_topics": 0},
        )
        import json

        self.assertEqual(
            len(json.loads((out / "preview.json").read_text("utf-8"))["topics"]), 1
        )
        self.assertEqual(
            len(json.loads((out / "dataset.json").read_text("utf-8"))["topics"]), 4
        )
        self.assertTrue((out / "checksums.sha256").exists())
        self.assertTrue((cfg.output_dir / "latest" / "report.html").exists())


if __name__ == "__main__":
    unittest.main()
