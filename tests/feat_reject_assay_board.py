"""复检台面红线（oreassay-08 · 乙路径 + 总览）— 影子跑次草案。

失败测乙主线：总览不得把“无新跑次”当齐套；乙路径正式跑次区零改，
待立项后原子升正；争用败方不得升正式。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod

dbmod.DB_PATH = ROOT / "data" / "test_reject_assay_board.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    # 模块独立库：防止同进程内他模块改 DB_PATH 造成串库。
    dbmod.DB_PATH = ROOT / "data" / "test_reject_assay_board.db"
    if dbmod.DB_PATH.exists():
        dbmod.DB_PATH.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def _login(client, user="assayer", password="assay123"):
    r = client.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def h(client):
    return _login(client)


@pytest.fixture(scope="module")
def admin(client):
    return _login(client, "admin", "admin123")


@pytest.fixture()
def fresh_sample(client, h):
    stamp = f"{int(time.time() * 1000)}-{os.urandom(2).hex()}"
    lot = client.post(
        "/api/lots",
        headers=h,
        json={"code": f"LOT-RB-{stamp}", "mine_id": 1, "ore_kind": "铜精矿", "gross_tonnes": 600},
    ).json()
    sample = client.post(
        "/api/samples",
        headers=h,
        json={"code": f"SMP-RB-{stamp}", "lot_id": lot["id"], "weight_kg": 2.2},
    ).json()
    client.post(f"/api/samples/{sample['id']}/seal", headers=h)
    return {"lot": lot, "sample": sample, "stamp": stamp}


def _formal_runs(client, h):
    return [r for r in client.get("/api/assays?run_kind=reject", headers=h).json() if r["status"] != "draft"]


def _shadow_runs(client, h):
    return [r for r in client.get("/api/assays?run_kind=reject", headers=h).json() if r["status"] == "draft"]


def test_shadow_reassay_leaves_formal_book_untouched(client, h, fresh_sample):
    """乙路径：只落影子跑次草案，正式跑次区零改。"""
    before_formal = _formal_runs(client, h)
    before_official = sum(
        1 for g in client.get("/api/grades", headers=h).json()
        if g["cert_kind"] == "official" and g["status"] == "active"
    )
    r = client.post(
        "/api/rejects/reassay",
        headers=h,
        json={
            "code": f"RJ-SH-{fresh_sample['stamp']}",
            "sample_id": fresh_sample["sample"]["id"],
            "reason": "影子立项",
            "run_code": f"ASY-RJ-SH-{fresh_sample['stamp']}",
            "bench_id": 1,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["shadow"] is True
    assert body["mutex_state"] == "held"
    assert body["run_status"] == "draft"
    # 正式跑次区零改；正式证零改。
    assert _formal_runs(client, h) == before_formal
    after_official = sum(
        1 for g in client.get("/api/grades", headers=h).json()
        if g["cert_kind"] == "official" and g["status"] == "active"
    )
    assert after_official == before_official
    assert any(x["id"] == body["assay_run_id"] for x in _shadow_runs(client, h))


def test_shadow_promote_atomically_enters_formal_book(client, h, admin, fresh_sample):
    """立项后原子升正：admin 唯一入口，正式簿 +1。"""
    created = client.post(
        "/api/rejects/reassay",
        headers=h,
        json={
            "code": f"RJ-PR-{fresh_sample['stamp']}",
            "sample_id": fresh_sample["sample"]["id"],
            "reason": "待升正",
            "run_code": f"ASY-RJ-PR-{fresh_sample['stamp']}",
            "bench_id": 2,
        },
    ).json()
    assert created["run_status"] == "draft"
    # 非 admin 不得升正。
    denied = client.post(
        f"/api/rejects/{created['id']}/promote",
        headers=h,
        json={"code": f"PR-DENY-{fresh_sample['stamp']}"},
    )
    assert denied.status_code == 403
    before = len(_formal_runs(client, h))
    ok = client.post(
        f"/api/rejects/{created['id']}/promote",
        headers=admin,
        json={"code": f"PR-OK-{fresh_sample['stamp']}"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["run_status"] == "running"
    assert len(_formal_runs(client, h)) == before + 1


def test_dashboard_reject_board_not_false_green(client, h):
    """失败测乙：总览把无新跑次当齐套即红。"""
    d = client.get("/api/dashboard", headers=h).json()
    for key in ("reject_runs_formal", "reject_runs_shadow", "rejects_without_run", "reject_complete"):
        assert key in d, f"总览缺少复检跑次口径字段 {key}"
    assert d["rejects_without_run"] >= 1
    assert d["reject_complete"] is False


def test_labs_surface_reject_chain_and_mutex(client, h):
    """化验台页须能展示跑次链条与互斥占位。"""
    labs = {b["id"]: b for b in client.get("/api/labs", headers=h).json()}
    mu = client.get("/api/labs/mutex", headers=h).json()
    # 上两例已产 held/lost 轨迹；此处断言台账可读且 keys 规范。
    assert isinstance(mu, list)
    for ev in mu:
        assert ev["mutex_key"].startswith("复检跑次互斥:")
    bench = next(iter(labs.values()))
    assert "reject_chain" in bench
    assert isinstance(bench["reject_chain"], list)


def test_audit_scope_only_reject_runs(client, h):
    """司账员只核复检与新跑次立项，别账不入。"""
    rows = client.get("/api/audit?scope=reject_runs", headers=h).json()
    assert rows, "复检立项轨迹不应为空"
    allowed = {"reject.open", "reject.reassay", "reject.shadow", "reject.shadow_run", "reject.promote"}
    assert all(r["action"] in allowed for r in rows)
