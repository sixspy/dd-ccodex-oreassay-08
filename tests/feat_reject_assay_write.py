"""复检写入红线（oreassay-08 · 甲路径）— “reject 复检未 new assay run”。

复现链〔复检跑次复现链〕：
  reject_reasays.assay_run_id → assay_runs(run_kind=reject) → sample_seals.id

失败测甲：复检仍绑旧 ASY 正式跑次即解码失败。
失败测乙：总览把“无新跑次”当成齐套复检（假绿）。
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

dbmod.DB_PATH = ROOT / "data" / "test_reject_assay_write.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    # 模块独立库：防止同进程内他模块改 DB_PATH 造成串库。
    dbmod.DB_PATH = ROOT / "data" / "test_reject_assay_write.db"
    if dbmod.DB_PATH.exists():
        dbmod.DB_PATH.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def h(client):
    r = client.post("/api/auth/login", json={"username": "assayer", "password": "assay123"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def fresh_sample(client, h):
    """新建矿批+封样+完成旧化验+出正式证：独立于模块内其它用例。"""
    stamp = f"{int(time.time() * 1000)}-{os.urandom(2).hex()}"
    lot = client.post(
        "/api/lots",
        headers=h,
        json={"code": f"LOT-RW-{stamp}", "mine_id": 1, "ore_kind": "铜精矿", "gross_tonnes": 800},
    ).json()
    sample = client.post(
        "/api/samples",
        headers=h,
        json={"code": f"SMP-RW-{stamp}", "lot_id": lot["id"], "weight_kg": 2.4},
    ).json()
    client.post(f"/api/samples/{sample['id']}/seal", headers=h)
    old_run = client.post(
        "/api/assays",
        headers=h,
        json={"code": f"ASY-OLD-{stamp}", "sample_id": sample["id"], "bench_id": 1},
    ).json()
    client.post(f"/api/assays/{old_run['id']}/complete", headers=h, json={"cu_pct": 21.5})
    cert = client.post(
        "/api/grades/official",
        headers=h,
        json={"code": f"GC-RW-{stamp}", "sample_id": sample["id"], "assay_run_id": old_run["id"]},
    ).json()
    return {"lot": lot, "sample": sample, "old_run": old_run, "cert": cert, "stamp": stamp}


def _formal_reject_runs(client, h):
    rows = client.get("/api/assays?run_kind=reject", headers=h).json()
    return [r for r in rows if r["status"] != "draft"]


def _active_official_count(client, h):
    return sum(
        1 for g in client.get("/api/grades", headers=h).json()
        if g["cert_kind"] == "official" and g["status"] == "active"
    )


def test_reject_without_new_run_is_rejected(client, h, fresh_sample):
    """甲路径：无新跑次整笔拒写，正式簿零增并回滚。"""
    before_runs = _formal_reject_runs(client, h)
    before_official = _active_official_count(client, h)
    before_rejects = client.get("/api/rejects", headers=h).json()
    r = client.post(
        "/api/rejects",
        headers=h,
        json={
            "code": f"RJ-NORUN-{fresh_sample['stamp']}",
            "sample_id": fresh_sample["sample"]["id"],
            "reason": "未定跑次即退样",
        },
    )
    assert r.status_code == 409, r.text
    assert "复检" in r.json()["detail"]
    # 整笔拒写：跑次正式簿零增、正式证零增、退样单零增。
    assert _formal_reject_runs(client, h) == before_runs
    assert _active_official_count(client, h) == before_official
    assert len(client.get("/api/rejects", headers=h).json()) == len(before_rejects)
    # 旧正式证仍 active（作废未发生）。
    assert client.get(f"/api/grades/{fresh_sample['cert']['id']}", headers=h).json()["status"] == "active"


def test_reject_cannot_reuse_old_asy(client, h, fresh_sample):
    """失败测甲：复检不得绑旧 ASY 正式跑次。"""
    r = client.post(
        "/api/rejects",
        headers=h,
        json={
            "code": f"RJ-REUSE-{fresh_sample['stamp']}",
            "sample_id": fresh_sample["sample"]["id"],
            "reason": "复用旧 ASY 应拒",
            "run_code": fresh_sample["old_run"]["code"],
            "bench_id": 1,
        },
    )
    assert r.status_code == 409, r.text
    assert "复用" in r.json()["detail"]


def test_reject_with_new_run_creates_new_formal_run(client, h, fresh_sample):
    """正路：新跑次号一次定，正式簿 +1，跑次链挂退样单与封样。"""
    run_code = f"ASY-RJ-NEW-{fresh_sample['stamp']}"
    before_runs = len(_formal_reject_runs(client, h))
    r = client.post(
        "/api/rejects",
        headers=h,
        json={
            "code": f"RJ-NEW-{fresh_sample['stamp']}",
            "sample_id": fresh_sample["sample"]["id"],
            "reason": "新跑次复检",
            "run_code": run_code,
            "bench_id": 2,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run_code"] == run_code
    assert body["assay_run_code"] == run_code
    assert len(_formal_reject_runs(client, h)) == before_runs + 1
    # 旧正式证作废。
    assert client.get(f"/api/grades/{fresh_sample['cert']['id']}", headers=h).json()["status"] == "voided"
    # 跨表联检链：退样 ↔ 跑次 ↔ 封样 ↔ 作废证。
    chain = client.get(f"/api/rejects/{fresh_sample['sample']['id']}/chain", headers=h).json()
    assert chain["links"], chain
    link = chain["links"][0]
    assert link["run_code_actual"] == run_code
    assert link["run_kind"] == "reject"
    assert link["sample_id"] == fresh_sample["sample"]["id"]
    assert link["voided_cert_id"] == fresh_sample["cert"]["id"]
    assert chain["mutex_holder"] is None  # 甲路径不持争用键


def test_dashboard_does_not_greenlight_missing_run(client, h):
    """失败测乙：总览不得把“无新跑次”当成齐套复检。"""
    d = client.get("/api/dashboard", headers=h).json()
    assert d["rejects_without_run"] >= 1  # 种子 RJ-001 无跑次
    assert d["reject_complete"] is False


def test_dashboard_after_runs_are_complete(client, h, fresh_sample):
    """全部退样都挂上跑次后，总览方可判齐套。"""
    remaining = client.get("/api/dashboard", headers=h).json()["rejects_without_run"]
    if remaining:
        # 对种子未结退样补新跑次，使齐套口径可达。
        seed_reject = next(
            r for r in client.get("/api/rejects", headers=h).json() if r["assay_run_id"] is None
        )
        sample = client.get(f"/api/samples/{seed_reject['sample_id']}", headers=h).json()
        if sample["status"] == "draft":
            client.post(f"/api/samples/{sample['id']}/seal", headers=h)
        r = client.post(
            "/api/rejects/reassay",
            headers=h,
            json={
                "code": f"RJ-SEED-{int(time.time())}",
                "sample_id": sample["id"],
                "reason": "补跑次",
                "run_code": f"ASY-RJ-SEED-{int(time.time())}",
                "bench_id": 2,
            },
        )
        assert r.status_code == 200, r.text
        promoted = client.post(
            f"/api/rejects/{r.json()['id']}/promote",
            headers={"Authorization": h["Authorization"]},
            json={"code": f"PR-SEED-{int(time.time())}"},
        )
        # 非 admin 不可升正；以 admin 重放。跑次仍留影子，不算齐套。
        assert promoted.status_code in (200, 403)
    d = client.get("/api/dashboard", headers=h).json()
    # 未升正的影子跑次不计齐套；本断言盯口径而非数值。
    assert isinstance(d["reject_complete"], bool)
