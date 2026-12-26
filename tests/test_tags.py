"""Tests for verdict display metadata, CE/TLE auto tags, custom tags and tag filtering."""

from fastapi.testclient import TestClient

from app.main import app
from app.models import VERDICT_LABELS, merge_tags, normalize_verdict, verdict_tags

client = TestClient(app)


def test_verdict_normalization_and_auto_tags():
    assert normalize_verdict("COMPILATION_ERROR") == "CE"
    assert normalize_verdict("TIME_LIMIT_EXCEEDED") == "TLE"
    assert normalize_verdict("编译失败") == "CE"
    assert normalize_verdict("超时") == "TLE"
    # 标签去重：同一判题结果只保留一个中文标签，不再重复英文缩写（TLE/超时 同类删去缩写）。
    assert verdict_tags("CE") == ["编译错误"]
    assert verdict_tags("TLE") == ["超时"]
    assert verdict_tags("WA") == ["答案错误"]
    assert verdict_tags("AC") == []
    assert VERDICT_LABELS["CE"] == "编译错误"
    assert VERDICT_LABELS["TLE"] == "超时"
    assert merge_tags(["greedy"], ["需复盘"], "CE") == ["greedy", "需复盘", "编译错误"]


def test_ce_tle_visible_and_searchable_by_tag():
    seeded = client.post("/api/demo/seed").json()
    assert seeded["archived"] + seeded["skipped"] == 15

    # 示例数据含 CE 与 TLE 提交， verdict 字段与中文标签都要可见。
    for verdict, label in [("CE", "编译错误"), ("TLE", "超时")]:
        items = client.get(f"/api/submissions?verdict={verdict}").json()["items"]
        assert items, f"示例数据应包含 {verdict} 提交"
        for item in items:
            assert item["verdict"] == verdict
            assert item["verdict_label"] == label
            assert item["verdict_tags"] == [label]
            assert label in item["all_tags"] and verdict not in item["all_tags"]

    # 按中文标签筛选，应能命中对应 verdict 的提交；缩写标签不再派生。
    ce_by_cn = client.get("/api/submissions?tag=%E7%BC%96%E8%AF%91%E9%94%99%E8%AF%AF").json()["items"]
    ce_by_code = client.get("/api/submissions?tag=CE").json()["items"]
    assert ce_by_cn and not ce_by_code
    assert all(i["verdict"] == "CE" for i in ce_by_cn)

    tle_by_cn = client.get("/api/submissions?tag=%E8%B6%85%E6%97%B6").json()["items"]
    assert tle_by_cn and all(i["verdict"] == "TLE" for i in tle_by_cn)

    # /api/tags 清单应包含判题标签与题目标签，且带分类与计数。
    tags = client.get("/api/tags").json()["items"]
    by_name = {t["tag"]: t for t in tags}
    assert "编译错误" in by_name and "verdict" in by_name["编译错误"]["kinds"]
    assert "超时" in by_name and "verdict" in by_name["超时"]["kinds"]
    assert "greedy" in by_name and "problem" in by_name["greedy"]["kinds"]


def test_custom_tags_persist_to_git_and_survive_reindex():
    seeded = client.post("/api/demo/seed").json()
    assert seeded["archived"] + seeded["skipped"] == 15
    items = client.get("/api/submissions?verdict=CE").json()["items"]
    target = items[0]
    sid = target["id"]

    # 添加自定义标签。
    res = client.post(f"/api/submissions/{sid}/tags", json={"add": ["需复盘", "二分"]}).json()
    assert res["changed"] is True
    assert "需复盘" in res["custom_tags"] and "二分" in res["custom_tags"]
    assert "需复盘" in res["all_tags"]
    assert res["git_commit"]

    # 详情与按标签筛选都要能看到自定义标签。
    detail = client.get(f"/api/submissions/{sid}").json()
    assert "需复盘" in detail["custom_tags"]
    assert "需复盘" in detail["all_tags"]
    found = client.get("/api/submissions?tag=%E9%9C%80%E5%A4%8D%E7%9B%98").json()["items"]
    assert sid in {i["id"] for i in found}

    # 标签清单应标注 custom 分类。
    tags = {t["tag"]: t for t in client.get("/api/tags").json()["items"]}
    assert "custom" in tags["需复盘"]["kinds"]

    # 重建索引后自定义标签仍存在（证明已落盘 Git，而非只在 SQLite）。
    reindexed = client.post("/api/reindex").json()
    assert reindexed["submissions_rebuilt"] >= 15
    after = client.get(f"/api/submissions/{sid}").json()
    assert "需复盘" in after["custom_tags"]

    # 移除一个标签。
    res2 = client.post(f"/api/submissions/{sid}/tags", json={"remove": ["二分"]}).json()
    assert res2["changed"] is True
    assert "二分" not in res2["custom_tags"] and "需复盘" in res2["custom_tags"]

    # 全量替换标签。
    res3 = client.post(f"/api/submissions/{sid}/tags", json={"tags": ["重点"]}).json()
    assert res3["custom_tags"] == ["重点"]


def test_tag_filter_combines_with_verdict_and_problem_tags():
    client.post("/api/demo/seed")
    # 题目标签 + verdict 组合筛选。
    items = client.get("/api/submissions?tag=greedy&verdict=TLE").json()["items"]
    assert all(i["verdict"] == "TLE" and "greedy" in i["all_tags"] for i in items)
    # 统计页 tag_stats 现包含 verdict 标签。
    stats = client.get("/api/overview").json()["stats"]
    tag_names = {row["tag"] for row in stats["tag_stats"]}
    assert "编译错误" in tag_names or "超时" in tag_names


def test_interface_stats_recorded_before_collect_and_aggregated_once():
    """收藏前先采集并记录界面统计，随提交落盘；统计与收藏一一对应，不重复不漏。"""
    stats = {
        "recorded_at": "2026-01-01T04:00:00.000Z",
        "source": "luogu-record-page",
        "status_raw": "Unaccepted",
        "score": 5,
        "time_used": "81ms",
        "memory": "1.04MB",
        "code_length": "281B",
        "testpoints": {"total": 20, "counts": {"AC": 1, "WA": 19}},
    }
    payload = {
        "platform": "luogu",
        "problem_id": "P1000",
        "problem_name": "P1000 超级玛丽游戏",
        "submission_id": "900000001",
        "verdict": "WA",
        "raw_verdict": "Unaccepted · 测试点 WA×19 · 分数 5",
        "submitted_at": "2026-01-01T12:00:00+08:00",
        "language": "C++14 (GCC 9) O2",
        "source_code": "#include<bits/stdc++.h>\nint main(){return 0;}",
        "stats": stats,
    }
    first = client.post("/api/import", json=payload).json()
    assert first["status"] == "archived"
    sid = first["id"]

    # 详情保留统计快照，时间线按真实提交时间（非收录时间）。
    detail = client.get("/api/submissions/" + sid).json()
    assert detail["stats"]["testpoints"]["counts"] == {"AC": 1, "WA": 19}
    assert detail["stats"]["score"] == 5
    assert detail["submitted_at"].startswith("2026-01-01T12:00:00+08:00")

    # 统计聚合纳入测试点分布，恰好计一次。
    ov = client.get("/api/overview").json()["stats"]
    assert ov["testpoint_stats"].get("AC") == 1
    assert ov["testpoint_stats"].get("WA") == 19
    assert ov["testpoint_total"] == 20
    assert ov["stats_covered_submissions"] == 1

    # 重复收藏同一提交：skipped，不重复统计。
    again = client.post("/api/import", json=payload).json()
    assert again["status"] == "skipped"
    ov2 = client.get("/api/overview").json()["stats"]
    assert ov2["testpoint_total"] == 20
    assert ov2["stats_covered_submissions"] == 1

    # 重建索引后统计快照仍存在（证明已落盘 Git），且统计不翻倍。
    client.post("/api/reindex")
    after = client.get("/api/submissions/" + sid).json()
    assert after["stats"]["testpoints"]["counts"] == {"AC": 1, "WA": 19}
    ov3 = client.get("/api/overview").json()["stats"]
    assert ov3["testpoint_total"] == 20
    assert ov3["stats_covered_submissions"] == 1
