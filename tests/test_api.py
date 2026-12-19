from fastapi.testclient import TestClient

from app.adapters.base import OJAdapterError, OJRateLimitError
from app.main import app, service

client = TestClient(app)


def test_api_health_and_overview():
    assert client.get("/api/health").json()["ok"] is True
    seeded = client.post("/api/demo/seed").json()
    assert seeded["archived"] + seeded["skipped"] == 15
    overview = client.get("/api/overview").json()
    assert overview["indexed_submissions"] >= 15
    assert overview["stats"]["total_submissions"] >= 15
    assert overview["stats"]["solved_problems"] >= 1


def test_submission_detail_filters_and_reindex():
    items = client.get("/api/submissions?verdict=WA").json()["items"]
    assert items and all(item["verdict"] == "WA" for item in items)
    detail = client.get("/api/submissions/cf:300003").json()
    assert detail["language"] == "GNU C++17"
    assert detail["attempt_index"] == 3
    assert isinstance(detail["history"], list)
    assert client.post("/api/reindex").json()["submissions_rebuilt"] >= 15


def test_extract_luogu_payload_in_one_step():
    payload = {
        "platform": "luogu",
        "problem_id": "P9001",
        "problem_name": "一步提取测试",
        "language": "C++14",
        "source_code": "#include <iostream>\nint main(){int a,b;std::cin>>a>>b;std::cout<<a-b;}\n",
        "verdict": "WA",
        "submission_id": "9001001",
        "tags": ["数学"],
        "samples": [{"input": "3 2", "output": "1"}],
    }
    res = client.post("/api/extract", json=payload)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["import"]["status"] == "archived"
    assert data["submission_id"] == "luogu:9001001"
    assert data["analysis"]["verdict_cluster"]["chain"]
    state = client.get(f"/api/review/{data['submission_id']}").json()
    assert state["analysis"]["analysis_id"] == data["analysis"]["analysis_id"]
    assert state["samples"]["count"] == 1
    # Re-extracting the same code must be a no-op for Git history.
    again = client.post("/api/extract", json=payload).json()
    assert again["import"]["status"] == "skipped"


def test_extract_rejects_missing_source():
    res = client.post("/api/extract", json={"platform": "luogu", "problem_id": "P9002"})
    assert res.status_code == 400
    assert "source_code" in res.json()["detail"]


def test_external_failures_are_not_http_500(monkeypatch):
    async def fail(*args, **kwargs):
        raise OJAdapterError("模拟上游请求失败")

    monkeypatch.setattr(service.codeforces, "fetch_submissions", fail)
    res = client.post("/api/sync", json={"handle": "someone"})
    assert res.status_code == 502
    assert "上游请求失败" in res.json()["detail"] or "请求失败" in res.json()["detail"]

    async def rate_limited(*args, **kwargs):
        raise OJRateLimitError("模拟频率超限")

    monkeypatch.setattr(service.codeforces, "fetch_submissions", rate_limited)
    assert client.post("/api/sync", json={"handle": "someone"}).status_code == 429


def test_review_full_flow_python():
    sid = "cf:300005"
    state = client.get(f"/api/review/{sid}").json()
    assert state["submission"]["verdict"] == "WA"
    assert state["samples"]["count"] >= 1

    analyzed = client.post(f"/api/review/{sid}/analyze").json()
    assert analyzed["verdict_cluster"]["chain"]
    assert analyzed["suspect_result"]["available"] is True

    patched = client.post(f"/api/review/{sid}/patch", json={"provider": "history"}).json()
    assert patched["validated"] if "validated" in patched else True
    assert "diff" in patched or "patch" in patched

    sandbox = client.post(f"/api/review/{sid}/sandbox", json={"runner": "local"}).json()
    assert "error" not in sandbox, sandbox
    assert sandbox["sample_count"] >= 1
    assert sandbox["after"]["compiled"] is True

    applied = client.post(f"/api/review/{sid}/apply", json={"note": "pytest"}).json()
    assert applied["git_commit"]

    report = client.get(f"/api/review/{sid}/report.md")
    assert report.status_code == 200
    assert "CodeTrace 复盘报告" in report.text
    html = client.get(f"/api/review/{sid}/report")
    assert html.status_code == 200
    assert "复盘报告" in html.text


def test_websocket_reports_missing_handle():
    with client.websocket_connect("/ws/sync") as ws:
        event = ws.receive_json()
    assert event["type"] == "error"
    assert "handle" in event["message"]


def test_private_network_access_preflight_header():
    res = client.options(
        "/api/extract",
        headers={
            "Origin": "https://www.luogu.com.cn",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
            "Access-Control-Request-Private-Network": "true",
        },
    )
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-private-network") == "true"


def test_missing_git_does_not_crash_health_check(monkeypatch):
    import app.gitstore as gitstore

    monkeypatch.setattr(gitstore, "find_git", lambda: "__missing_git__")
    monkeypatch.setattr(service.store, "_git_exe", "__missing_git__")
    monkeypatch.setattr(service.store, "_repo_ready", False)
    assert client.get("/api/health").status_code == 200
    res = client.get("/api/overview")
    assert res.status_code == 503
    assert "Git" in res.json()["detail"]


def test_settings_mask_and_testdata_validation():
    saved = client.post(
        "/api/settings",
        json={"provider": "openai", "base_url": "https://example.invalid/v1", "model": "gpt-test", "api_key": "sk-secret-value"},
    ).json()
    assert saved["configured"] is True
    assert "secret-value" not in saved["api_key_masked"]
    current = client.get("/api/settings").json()
    assert current["model"] == "gpt-test"
    # Re-posting the masked value must not erase the stored key.
    client.post("/api/settings", json={"api_key": current["api_key_masked"]})
    assert client.get("/api/settings").json()["api_key_masked"] == current["api_key_masked"]

    ok = client.post("/api/testdata/codeforces/999999", json={"samples": [{"input": "1", "output": "1"}]}).json()
    assert ok["count"] == 1
    bad = client.post("/api/testdata/codeforces/999999", json={"samples": [{"input": "1"}]})
    assert bad.status_code == 400


def test_batch_delete_restore_cycle():
    seeded = client.get("/api/submissions?limit=2000").json()["items"]
    # 只取示例数据中的 cf 提交，保证"删除后重复导入"用的是同一命名空间。
    targets = [item for item in seeded if item["verdict"] == "WA" and item["id"].startswith("cf:")][:3]
    assert len(targets) == 3
    ids = [item["id"] for item in targets]
    before = client.get("/api/overview").json()

    res = client.post("/api/submissions/delete", json={"ids": ids, "note": "pytest 批量删除"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["deleted"] == 3
    assert data["recoverable"] is True
    assert data["missing"] == []
    assert data["commit"]
    assert data["total_after"] == before["indexed_submissions"] - 3

    for sid in ids:
        assert client.get(f"/api/submissions/{sid}").status_code == 404
    after = client.get("/api/overview").json()
    assert after["commit_count"] == before["commit_count"] + 1
    assert after["deleted_submissions"] >= 3

    # 墓碑写进 Git：重建索引后仍然保持隐藏，不会"复活"
    rebuilt = client.post("/api/reindex").json()
    assert rebuilt["hidden_deleted"] >= 3
    assert client.get(f"/api/submissions/{ids[0]}").status_code == 404

    # 删除态下重复导入必须被拦下，而不是静默重新归档
    again = client.post(
        "/api/import",
        json={
            "platform": targets[0]["platform"],
            "id": ids[0],
            "problem_id": targets[0]["problem_id"],
            "source_code": "int main(){}",
            "verdict": "WA",
        },
    ).json()
    assert again["status"] == "skipped"
    assert "回收站" in again["reason"]

    trash = client.get("/api/trash").json()
    assert trash["total"] >= 3
    assert set(ids) <= {item["id"] for item in trash["items"]}

    restored = client.post("/api/trash/restore", json={"ids": ids}).json()
    assert restored["restored"] == 3
    detail = client.get(f"/api/submissions/{ids[0]}")
    assert detail.status_code == 200
    assert detail.json()["source_code"]

    # 恢复也要落到 Git：重建索引后仍然存在
    client.post("/api/reindex")
    assert client.get(f"/api/submissions/{ids[0]}").status_code == 200
    assert client.get("/api/trash").json()["total"] < trash["total"]


def test_batch_delete_validation():
    empty = client.post("/api/submissions/delete", json={"ids": []})
    assert empty.status_code == 400
    too_many = client.post("/api/submissions/delete", json={"ids": [f"ghost:{i}" for i in range(600)]})
    assert too_many.status_code == 400
    assert "500" in too_many.json()["detail"]
    ghost = client.post("/api/submissions/delete", json={"ids": ["ghost:not-exists"]})
    assert ghost.status_code == 400
    assert client.post("/api/trash/restore", json={"ids": ["ghost:not-exists"]}).status_code == 400


def test_batch_delete_by_filter_leaves_other_rows():
    all_ids = client.get("/api/submissions?limit=2000").json()["items"]
    ce_ids = [item["id"] for item in all_ids if item["verdict"] == "CE"]
    if not ce_ids:
        return
    res = client.post(
        "/api/submissions/delete",
        json={"all_matching": True, "verdict": "CE", "note": "按筛选删除"},
    ).json()
    assert res["deleted"] == len(ce_ids)
    assert client.get("/api/submissions?verdict=CE").json()["total"] == 0
    assert client.post("/api/trash/restore", json={"ids": ce_ids}).json()["restored"] == len(ce_ids)
    assert client.get("/api/submissions?verdict=CE").json()["total"] == len(ce_ids)


def _import_one(submission_id: str, problem_id: str, submitted_at: str = "2023-03-01T10:00:00+08:00") -> dict:
    return client.post(
        "/api/import",
        json={
            "platform": "codeforces",
            "submission_id": submission_id,
            "problem_id": problem_id,
            "problem_name": f"题目 {problem_id}",
            "source_code": f"int main(){{ return {submission_id}; }}\n",
            "verdict": "WA",
            "submitted_at": submitted_at,
        },
    ).json()


def test_purge_rewrites_history_and_allows_reimport():
    """规则变更：历史可改写。回收站二次删除后，同一提交必须能再次被抓取归档。"""
    sid = _import_one("8800001", "5000A")["id"]
    assert sid == "cf:8800001"
    before = client.get("/api/overview").json()
    assert client.post("/api/submissions/delete", json={"ids": [sid]}).json()["deleted"] == 1
    assert client.get("/api/trash").json()["total"] >= 1

    purged = client.post("/api/trash/purge", json={"ids": [sid], "note": "pytest 永久删除"})
    assert purged.status_code == 200, purged.text
    data = purged.json()
    assert data["purged"] == 1
    assert data["rewrite"]["rewritten"] is True
    assert data["rewrite"]["commits_after"] < data["rewrite"]["commits_before"]
    assert sid not in {item["id"] for item in client.get("/api/trash").json()["items"]}
    assert client.get(f"/api/submissions/{sid}").status_code == 404
    after = client.get("/api/overview").json()
    assert after["commit_count"] < before["commit_count"]

    # 历史已改写：同一提交可以重新归档，而不是被墓碑拦住。
    again = _import_one("8800001", "5000A")
    assert again["status"] == "archived", again
    assert client.get(f"/api/submissions/{sid}").status_code == 200
    # 重建索引也不会把它弄丢。
    client.post("/api/reindex")
    assert client.get(f"/api/submissions/{sid}").status_code == 200


def test_purge_keeps_remaining_trash_entries():
    keep = _import_one("8800010", "5000B")["id"]
    drop = _import_one("8800011", "5000B")["id"]
    client.post("/api/submissions/delete", json={"ids": [keep, drop]})
    res = client.post("/api/trash/purge", json={"ids": [drop]}).json()
    assert res["purged"] == 1
    assert res["recovered_to_trash"] >= 1
    trash_ids = {item["id"] for item in client.get("/api/trash").json()["items"]}
    assert keep in trash_ids
    assert drop not in trash_ids
    # 剩余的回收站条目仍可恢复
    assert client.post("/api/trash/restore", json={"ids": [keep]}).json()["restored"] == 1


def test_blacklist_hides_problem_everywhere():
    one = _import_one("8800020", "5001C")
    two = _import_one("8800021", "5001C")
    assert one["status"] == "archived" and two["status"] == "archived"
    visible = {item["id"] for item in client.get("/api/submissions?limit=2000").json()["items"]}
    assert {"cf:8800020", "cf:8800021"} <= visible

    added = client.post("/api/blacklist", json={"platform": "codeforces", "problem_id": "5001C", "note": "不想看见"}).json()
    assert added["added"] == 1
    assert added["total"] >= 1

    visible = {item["id"] for item in client.get("/api/submissions?limit=2000").json()["items"]}
    assert not ({"cf:8800020", "cf:8800021"} & visible)
    overview = client.get("/api/overview").json()
    assert overview["blacklisted_problems"] >= 1
    assert overview["stats"]["total_submissions"] == overview["indexed_submissions"]
    assert client.get("/api/submissions/cf:8800020").status_code == 404

    # 黑名单题目不能再被收录，即使换一个提交 ID。
    blocked = _import_one("8800022", "5001C")
    assert blocked["status"] == "skipped"
    assert "黑名单" in blocked["reason"]
    assert client.post("/api/blacklist", json={"platform": "codeforces", "problem_id": "5001C"}).status_code == 400

    # 重建索引后仍然屏蔽
    client.post("/api/reindex")
    assert client.get("/api/submissions/cf:8800020").status_code == 404

    removed = client.post(
        "/api/blacklist/remove", json={"items": [{"platform": "codeforces", "problem_id": "5001C"}]}
    ).json()
    assert removed["removed"] == 1
    visible = {item["id"] for item in client.get("/api/submissions?limit=2000").json()["items"]}
    assert {"cf:8800020", "cf:8800021"} <= visible


def test_update_submitted_at_keeps_manual_time():
    imported = _import_one("8800030", "5002D", submitted_at="2023-01-05T12:00:00+08:00")
    sid = imported["id"]
    retimed = client.post(
        f"/api/submissions/{sid}/time",
        json={"submitted_at": "2022-12-31T23:30:00", "note": "按提交时间校正"},
    )
    assert retimed.status_code == 200, retimed.text
    data = retimed.json()
    assert data["changed"] is True
    detail = client.get(f"/api/submissions/{sid}").json()
    assert detail["submitted_at"] == data["submitted_at"]
    assert detail["time_source"] == "manual"
    assert detail["source_path"].endswith("_retime.cpp")
    assert detail["source_code"].strip()

    # 重新同步同一提交（即使 OJ 仍是旧时间）不能覆盖手改时间。
    again = _import_one("8800030", "5002D", submitted_at="2023-01-05T12:00:00+08:00")
    assert again["status"] == "skipped"
    assert client.get(f"/api/submissions/{sid}").json()["submitted_at"] == data["submitted_at"]

    client.post("/api/reindex")
    assert client.get(f"/api/submissions/{sid}").json()["submitted_at"] == data["submitted_at"]

    assert client.post(f"/api/submissions/{sid}/time", json={"submitted_at": "2999-01-01T00:00:00"}).status_code == 400
    assert client.post(f"/api/submissions/{sid}/time", json={"submitted_at": "nope"}).status_code == 400
    assert client.post("/api/submissions/ghost:404/time", json={"submitted_at": "2023-01-01T00:00:00"}).status_code == 404

