"""复检争用红线（oreassay-08 · 争用）— 「复检跑次互斥」占位键。

入口：race_reject_new_assay
失败测：并发争抢占位键无锁双成 —— 若两侧都能升正式，本测即红。

口径：夺键方 held，争用败方 lost 且不得升正式；正式跑次区在争用期零改；
争用键可稽（run_mutex 逐笔留痕）。
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod

dbmod.DB_PATH = ROOT / "data" / "test_reject_assay_race.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402

MUTEX_PREFIX = "复检跑次互斥:"
CONTENDERS = 4


@pytest.fixture(scope="module")
def client():
    # 模块独立库：防止同进程内他模块改 DB_PATH 造成串库。
    dbmod.DB_PATH = ROOT / "data" / "test_reject_assay_race.db"
    if dbmod.DB_PATH.exists():
        dbmod.DB_PATH.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def _login(client, user="assayer", password="assay123"):
    r = client.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def race_reject_new_assay(client, sample_id: int, headers, contenders: int = CONTENDERS):
    """并发打压复检跑次互斥：同一样品多线程同抢新跑次立项。"""
    stamp = f"{int(time.time() * 1000)}-{os.urandom(2).hex()}"
    barrier = threading.Barrier(contenders)
    results: list[dict] = []
    lock = threading.Lock()

    def worker(idx: int):
        barrier.wait()
        r = client.post(
            "/api/rejects/reassay",
            headers=headers,
            json={
                "code": f"RJ-RACE-{stamp}-{idx}",
                "sample_id": sample_id,
                "reason": f"争用 {idx}",
                "run_code": f"ASY-RJ-RACE-{stamp}-{idx}",
                "bench_id": 1 + (idx % 3),
            },
        )
        with lock:
            results.append({"idx": idx, "status": r.status_code, "body": r.json()})

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(contenders)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return {"stamp": stamp, "results": results}


@pytest.fixture()
def fresh_sample(client, h):
    stamp = f"{int(time.time() * 1000)}-{os.urandom(2).hex()}"
    lot = client.post(
        "/api/lots",
        headers=h,
        json={"code": f"LOT-RC-{stamp}", "mine_id": 1, "ore_kind": "铜精矿", "gross_tonnes": 500},
    ).json()
    sample = client.post(
        "/api/samples",
        headers=h,
        json={"code": f"SMP-RC-{stamp}", "lot_id": lot["id"], "weight_kg": 2.0},
    ).json()
    client.post(f"/api/samples/{sample['id']}/seal", headers=h)
    return {"lot": lot, "sample": sample, "stamp": stamp}


@pytest.fixture(scope="module")
def h(client):
    return _login(client)


@pytest.fixture(scope="module")
def admin(client):
    return _login(client, "admin", "admin123")


def _formal_runs(client, h):
    return [r for r in client.get("/api/assays?run_kind=reject", headers=h).json() if r["status"] != "draft"]


def test_race_single_winner_and_losers_not_promotable(client, h, admin, fresh_sample):
    before_formal = len(_formal_runs(client, h))
    out = race_reject_new_assay(client, fresh_sample["sample"]["id"], h, CONTENDERS)
    results = out["results"]
    assert len(results) == CONTENDERS
    assert all(r["status"] == 200 for r in results), results

    held = [r for r in results if r["body"]["mutex_state"] == "held"]
    lost = [r for r in results if r["body"]["mutex_state"] == "lost"]
    # 无锁双成则 held > 1，本断言即红。
    assert len(held) == 1, f"复检跑次互斥应单成，实得 held={len(held)}"
    assert len(lost) == CONTENDERS - 1
    # 争用期正式跑次区零改。
    assert len(_formal_runs(client, h)) == before_formal

    # 争用键可稽：逐笔 held/lost 留痕。
    mu = [e for e in client.get("/api/labs/mutex", headers=h).json()
          if e["mutex_key"] == f"{MUTEX_PREFIX}{fresh_sample['sample']['id']}"]
    assert sum(1 for e in mu if e["state"] == "held") == 1
    assert sum(1 for e in mu if e["state"] == "lost") == CONTENDERS - 1

    # 败方零正式改：升正一律拒。
    for r in lost:
        denied = client.post(
            f"/api/rejects/{r['body']['id']}/promote",
            headers=admin,
            json={"code": f"PR-LOSE-{out['stamp']}-{r['idx']}"},
        )
        assert denied.status_code == 409, denied.text
    # 胜方原子升正，且正式簿恰好 +1。
    win = held[0]
    ok = client.post(
        f"/api/rejects/{win['body']['id']}/promote",
        headers=admin,
        json={"code": f"PR-WIN-{out['stamp']}"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["run_status"] == "running"
    assert len(_formal_runs(client, h)) == before_formal + 1
    # 第二次升正不再生效（原子一次性）。
    again = client.post(
        f"/api/rejects/{win['body']['id']}/promote",
        headers=admin,
        json={"code": f"PR-WIN2-{out['stamp']}"},
    )
    assert again.status_code == 409


def test_race_single_winning_run_code_only(client, h, fresh_sample):
    """争用后只允许一个正式新跑次进入正式簿。"""
    out = race_reject_new_assay(client, fresh_sample["sample"]["id"], h, CONTENDERS)
    winning_code = None
    for r in out["results"]:
        if r["body"]["mutex_state"] == "held":
            winning_code = r["body"]["run_code"]
    assert winning_code is not None
    formal = [x for x in _formal_runs(client, h) if x["sample_id"] == fresh_sample["sample"]["id"]]
    assert all(x["status"] == "draft" for x in formal)  # 未升正前正式区为零
