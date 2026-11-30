"""退样复检 — 复检必新跑次（oreassay-08）。

〔复检跑次复现链〕reject_reasays.assay_run_id → assay_runs(run_kind=reject)
→ assay_runs.reject_id / sample_seals.id；旧 ASY 只读，禁止复用。

主链路唯一：**复检必须新建化验跑次**。两条口径互斥、不得混用：

- 甲路径（整笔拒写）：无新跑次则整笔拒写，跑次正式簿零增并回滚。
- 乙路径（影子草案）：复检意图只落影子跑次草案，正式跑次区零改，
  待立项后原子升正。影子草案记于 assay_runs，status='draft'，不入正式簿。

并发占位键 ``复检跑次互斥:<sample_id>`` 记于 run_mutex；夺键败方只落
影子草案，不得升正式，争用轨迹可稽。复检主持人一次定跑次号，禁止复用
旧 ASY，化验页不设改号口。取舍句后置（见 SKELETON / README）。
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import current_user, require_roles
from db import audit, connect, row_to_dict, rows_to_list, record_change, write_tx

router = APIRouter(prefix="/api/rejects", tags=["rejects"])


class RejectBody(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    sample_id: int
    reason: str
    run_code: str = Field(default="", max_length=32)
    bench_id: int | None = None
    note: str = ""


class RejectAssayBody(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    sample_id: int
    reason: str = ""
    run_code: str = Field(default="", max_length=32)
    bench_id: int | None = None
    note: str = ""


class PromoteBody(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    note: str = ""


def mutex_key(sample_id: int) -> str:
    """复检跑次互斥占位键。"""
    return f"复检跑次互斥:{sample_id}"


def _official_count(conn) -> int:
    return conn.execute(
        "SELECT COUNT(*) c FROM grade_certs WHERE cert_kind='official' AND status='active'"
    ).fetchone()["c"]


def _formal_run_count(conn) -> int:
    """正式跑次簿行数：已立项的复检跑次（非影子草案）。"""
    return conn.execute(
        "SELECT COUNT(*) c FROM assay_runs WHERE run_kind='reject' AND status!='draft'"
    ).fetchone()["c"]


def _held_mutex(conn, key: str):
    return conn.execute(
        "SELECT * FROM run_mutex WHERE mutex_key=? AND state='held' ORDER BY id DESC LIMIT 1",
        (key,),
    ).fetchone()


def _next_run_code(conn) -> str:
    n = conn.execute("SELECT COUNT(*) c FROM assay_runs WHERE run_kind='reject'").fetchone()["c"] + 1
    while True:
        code = f"ASY-RJ-{n:03d}"
        if not conn.execute("SELECT id FROM assay_runs WHERE code=?", (code,)).fetchone():
            return code
        n += 1


def _reject_with_run(conn, reject_id: int):
    return row_to_dict(
        conn.execute(
            "SELECT r.*, a.code assay_run_code, a.status run_status, a.bench_id "
            "FROM reject_reasays r LEFT JOIN assay_runs a ON a.id=r.assay_run_id WHERE r.id=?",
            (reject_id,),
        ).fetchone()
    )


def _insert_shadow_run(conn, reject_id: int, sample, run_code: str, bench_id, race_key: str, holder: str):
    """乙路径：只落影子跑次草案，正式跑次区零改。"""
    cur = conn.execute(
        "INSERT INTO assay_runs(code,sample_id,bench_id,run_kind,reject_id,chain_sample_seal_id,"
        "chain_voided_cert_id,race_key,status,operator,note) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            run_code,
            sample["id"],
            bench_id,
            "reject",
            reject_id,
            sample["id"],
            None,
            race_key,
            "draft",
            holder,
            "影子复检跑次草案，待立项升正",
        ),
    )
    run_id = cur.lastrowid
    record_change(conn, "assay_runs", run_id, "status", "", "draft", holder)
    audit(conn, holder, "reject.shadow_run", run_code, f"sample={sample['code']} mutex={race_key}")
    return run_id


@router.get("")
def list_rejects(user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT r.*, s.code sample_code, a.code assay_run_code, a.status run_status "
                "FROM reject_reasays r "
                "JOIN sample_seals s ON s.id=r.sample_id "
                "LEFT JOIN assay_runs a ON a.id=r.assay_run_id ORDER BY r.id DESC"
            ).fetchall()
        )


@router.post("")
def reject_reassay(body: RejectBody, user=Depends(require_roles("assayer", "admin"))):
    """退样复检（甲路径）：无新跑次则整笔拒写，正式簿零增并回滚。

    退样与新建复检跑次同事务落地；作废旧正式证，但旧 ASY 只读不复用。
    """
    with connect() as conn:
        with write_tx(conn):
            sample = conn.execute("SELECT * FROM sample_seals WHERE id=?", (body.sample_id,)).fetchone()
            if not sample:
                raise HTTPException(404, "矿样不存在")
            if sample["status"] not in ("sealed", "draft"):
                raise HTTPException(409, "样品状态不可退样")
            if conn.execute("SELECT id FROM reject_reasays WHERE code=?", (body.code,)).fetchone():
                raise HTTPException(409, "退样单号重复")
            # 甲：必须先定新跑次号；未定号整笔拒写。
            run_code = (body.run_code or "").strip()
            if not run_code:
                raise HTTPException(409, "复检必须新建化验跑次：未定新跑次号，整笔拒写")
            if conn.execute("SELECT id FROM assay_runs WHERE code=?", (run_code,)).fetchone():
                raise HTTPException(409, "新跑次号已被占用，禁止复用旧 ASY")
            if not body.bench_id or not conn.execute(
                "SELECT id FROM lab_benches WHERE id=?", (body.bench_id,)
            ).fetchone():
                raise HTTPException(409, "复检跑次须挂化验台")
            if _active_run_exists(conn, body.sample_id, exclude=-1):
                raise HTTPException(409, "该样品已有正式复检跑次，禁止复用旧 ASY")

            formal_before = _formal_run_count(conn)
            official_before = _official_count(conn)

            cert = conn.execute(
                "SELECT * FROM grade_certs WHERE sample_id=? AND cert_kind='official' AND status='active' "
                "ORDER BY id DESC LIMIT 1",
                (body.sample_id,),
            ).fetchone()
            voided_id = None
            if cert:
                voided_id = cert["id"]
                conn.execute(
                    "UPDATE grade_certs SET status='voided', cert_kind='voided' WHERE id=?",
                    (cert["id"],),
                )
                record_change(
                    conn, "grade_certs", cert["id"], "status", "active", "voided", user["username"]
                )
            conn.execute("UPDATE sample_seals SET status='rejected' WHERE id=?", (body.sample_id,))
            cur = conn.execute(
                "INSERT INTO reject_reasays(code,sample_id,voided_cert_id,reason,status,race_key,"
                "opened_at,opened_by,note) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    body.code,
                    body.sample_id,
                    voided_id,
                    body.reason,
                    "reassaying",
                    mutex_key(body.sample_id),
                    time.time(),
                    user["username"],
                    body.note,
                ),
            )
            reject_id = cur.lastrowid
            # 同事务新建正式复检跑次，链封样与退样单。
            run_cur = conn.execute(
                "INSERT INTO assay_runs(code,sample_id,bench_id,run_kind,reject_id,chain_sample_seal_id,"
                "chain_voided_cert_id,race_key,status,started_at,operator,note) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_code,
                    body.sample_id,
                    body.bench_id,
                    "reject",
                    reject_id,
                    body.sample_id,
                    voided_id,
                    mutex_key(body.sample_id),
                    "running",
                    time.time(),
                    user["username"],
                    "复检新跑次",
                ),
            )
            run_id = run_cur.lastrowid
            conn.execute(
                "UPDATE reject_reasays SET assay_run_id=?, run_code=? WHERE id=?",
                (run_id, run_code, reject_id),
            )
            record_change(conn, "assay_runs", run_id, "run_kind", "", "reject", user["username"])
            if _formal_run_count(conn) != formal_before + 1:
                raise HTTPException(500, "复检跑次正式簿计数异常，整笔回滚")
            if _official_count(conn) != official_before - (1 if voided_id else 0):
                raise HTTPException(500, "正式证计数异常，整笔回滚")
            audit(conn, user["username"], "reject.open", body.code, body.reason)
            audit(conn, user["username"], "reject.reassay", run_code, f"退样单 {body.code} 立项")
        return _reject_with_run(conn, reject_id)


@router.post("/reassay")
def draft_reject_reassay(body: RejectAssayBody, user=Depends(require_roles("assayer", "admin"))):
    """复检立项（乙路径 + 争用）：只落影子跑次草案，正式簿零改。

    抢 ``复检跑次互斥:<sample_id>``，夺键者记 held，败方记 lost；
    败方只落影子草案，不得升正式；争用轨迹留在 run_mutex 可稽。
    """
    with connect() as conn:
        with write_tx(conn):
            sample = conn.execute("SELECT * FROM sample_seals WHERE id=?", (body.sample_id,)).fetchone()
            if not sample:
                raise HTTPException(404, "矿样不存在")
            if conn.execute("SELECT id FROM reject_reasays WHERE code=?", (body.code,)).fetchone():
                raise HTTPException(409, "退样单号重复")
            run_code = (body.run_code or "").strip() or _next_run_code(conn)
            if conn.execute("SELECT id FROM assay_runs WHERE code=?", (run_code,)).fetchone():
                raise HTTPException(409, "新跑次号已被占用，禁止复用旧 ASY")
            if body.bench_id and not conn.execute(
                "SELECT id FROM lab_benches WHERE id=?", (body.bench_id,)
            ).fetchone():
                raise HTTPException(404, "化验台不存在")

            key = mutex_key(body.sample_id)
            held = _held_mutex(conn, key)
            formal_before = _formal_run_count(conn)
            lost = held is not None

            cur = conn.execute(
                "INSERT INTO reject_reasays(code,sample_id,voided_cert_id,reason,status,race_key,"
                "opened_at,opened_by,note) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    body.code,
                    body.sample_id,
                    None,
                    body.reason,
                    "open",
                    key,
                    time.time(),
                    user["username"],
                    body.note,
                ),
            )
            reject_id = cur.lastrowid
            conn.execute(
                "INSERT INTO run_mutex(mutex_key,intent_code,holder,state,note,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (
                    key,
                    body.code,
                    user["username"],
                    "lost" if lost else "held",
                    f"夺得={held['holder']}" if lost else "夺键",
                    time.time(),
                ),
            )
            run_id = _insert_shadow_run(conn, reject_id, sample, run_code, body.bench_id, key, user["username"])
            conn.execute(
                "UPDATE reject_reasays SET assay_run_id=?, run_code=? WHERE id=?",
                (run_id, run_code, reject_id),
            )
            if _formal_run_count(conn) != formal_before:
                raise HTTPException(500, "乙路径正式跑次区不得变更，整笔回滚")
            audit(
                conn,
                user["username"],
                "reject.shadow",
                body.code,
                "争用败方落影子" if lost else "影子复检立项",
            )
        out = _reject_with_run(conn, reject_id)
        out["mutex_state"] = "lost" if lost else "held"
        out["shadow"] = True
        return out


@router.post("/{reject_id}/promote")
def promote_reject_run(reject_id: int, body: PromoteBody, user=Depends(require_roles("admin"))):
    """影子跑次原子升正：立项后唯一落正式簿的入口，争用败方不得升正。"""
    with connect() as conn:
        with write_tx(conn):
            reject = conn.execute("SELECT * FROM reject_reasays WHERE id=?", (reject_id,)).fetchone()
            if not reject:
                raise HTTPException(404, "退样单不存在")
            run = conn.execute("SELECT * FROM assay_runs WHERE id=?", (reject["assay_run_id"],)).fetchone()
            if not run:
                raise HTTPException(409, "无影子跑次草案，禁止升正")
            if run["status"] != "draft":
                raise HTTPException(409, "仅影子草案可升正")
            key = reject["race_key"] or mutex_key(reject["sample_id"])
            winner = conn.execute(
                "SELECT * FROM run_mutex WHERE mutex_key=? AND state='held' ORDER BY id DESC LIMIT 1",
                (key,),
            ).fetchone()
            if winner and winner["intent_code"] != reject["code"]:
                raise HTTPException(409, "争用败方不得升正式")
            if _active_run_exists(conn, reject["sample_id"], exclude=run["id"]):
                raise HTTPException(409, "该样品已有正式复检跑次，禁止重复升正")
            formal_before = _formal_run_count(conn)
            conn.execute(
                "UPDATE assay_runs SET status='running', started_at=? WHERE id=?",
                (time.time(), run["id"]),
            )
            conn.execute("UPDATE reject_reasays SET status='reassaying' WHERE id=?", (reject_id,))
            record_change(conn, "assay_runs", run["id"], "status", "draft", "running", user["username"])
            if _formal_run_count(conn) != formal_before + 1:
                raise HTTPException(500, "升正计数异常，整笔回滚")
            audit(conn, user["username"], "reject.promote", body.code, f"影子升正 {run['code']}")
        return _reject_with_run(conn, reject_id)


def _active_run_exists(conn, sample_id: int, exclude: int) -> bool:
    """同一样品是否已有在检（running/pending）的正式复检跑次。"""
    return conn.execute(
        "SELECT id FROM assay_runs WHERE sample_id=? AND run_kind='reject' "
        "AND status IN ('running','pending') AND id!=?",
        (sample_id, exclude),
    ).fetchone() is not None


@router.get("/{sample_id}/chain")
def reject_chain(sample_id: int, user=Depends(current_user)):
    """复检号与跑次链跨表联检：退样单 ↔ 跑次 ↔ 封样 ↔ 作废正式证。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT r.id reject_id, r.code reject_code, r.status reject_status, r.run_code, "
            "a.id run_id, a.code run_code_actual, a.status run_status, a.run_kind, "
            "s.id sample_id, s.code sample_code, s.status sample_status, "
            "g.id voided_cert_id, g.code voided_cert_code "
            "FROM reject_reasays r "
            "JOIN sample_seals s ON s.id=r.sample_id "
            "LEFT JOIN assay_runs a ON a.id=r.assay_run_id "
            "LEFT JOIN grade_certs g ON g.id=r.voided_cert_id "
            "WHERE r.sample_id=? ORDER BY r.id DESC",
            (sample_id,),
        ).fetchall()
        held = _held_mutex(conn, mutex_key(sample_id))
        return {
            "sample_id": sample_id,
            "mutex_key": mutex_key(sample_id),
            "mutex_holder": held["holder"] if held else None,
            "links": rows_to_list(rows),
        }
