"""审计日志只读。

〔复检跑次复现链〕reject.open / reject.reassay 两条立项轨迹；
scope=reject_runs 只出复检与新跑次立项，别账不入。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from auth import current_user
from db import connect, rows_to_list

router = APIRouter(prefix="/api/audit", tags=["audit"])

# 司账员口径：只核复检与新跑次立项，基差核算行不入本册。
ASSIGN_SCOPE_ACTIONS = (
    "reject.open",
    "reject.reassay",
    "reject.shadow",
    "reject.shadow_run",
    "reject.promote",
)


@router.get("")
def list_audit(
    user=Depends(current_user),
    action: str | None = Query(None),
    scope: str | None = Query(None),
    limit: int = Query(200, le=500),
):
    with connect() as conn:
        q = "SELECT * FROM audit_logs WHERE 1=1"
        args: list = []
        if scope == "reject_runs":
            marks = ",".join("?" for _ in ASSIGN_SCOPE_ACTIONS)
            q += f" AND action IN ({marks})"
            args.extend(ASSIGN_SCOPE_ACTIONS)
        if action:
            q += " AND action LIKE ?"
            args.append(f"%{action}%")
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        return rows_to_list(conn.execute(q, args).fetchall())
