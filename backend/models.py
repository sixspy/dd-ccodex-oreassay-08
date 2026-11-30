"""领域常量与用户表 — 矿样化验封批台。"""
from __future__ import annotations

PRODUCT_NAME = "矿样化验封批台"
SKELETON = (
    "矿批取样后须先封样冻结，才能出具正式品位证并回写交割吨位；"
    "未封样则正式品位证与交割吨位零增；扣湿锁定后才能发运放行。"
    "退样复检须新建化验跑次，无新跑次则退样整笔拒写、正式簿零增。"
)
DOMAIN = "其它垂类行业"
SUB_DIRECTION = "矿业资源化验交割"

H3_CANDIDATES = (
    "封样→品位证：未封样整笔拒写正式证 vs 只落影子品位草案待封样后原子升正",
    "扣湿→交割吨：缺扣湿锁整笔拒写交割吨 vs 影子吨位草案",
    "退样复检：同事务作废正式证并新建复检跑次 vs 影子作废草案（复检必新跑次）",
)

USERS = {
    "admin": {"password": "admin123", "role": "admin", "display": "化验室主任"},
    "assayer": {"password": "assay123", "role": "assayer", "display": "化验员"},
    "viewer": {"password": "viewer123", "role": "viewer", "display": "仓储只读"},
}

LOT_STATES = ("open", "assaying", "settling", "released", "closed")
SAMPLE_STATES = ("draft", "sealed", "rejected")
ASSAY_STATES = ("pending", "running", "completed", "void")
ASSAY_RUN_KINDS = ("routine", "reject")
CERT_KINDS = ("official", "shadow", "voided")
MOISTURE_STATES = ("draft", "locked")
SETTLE_STATES = ("draft", "posted", "void")
SHIP_STATES = ("pending", "released", "cancelled")

# 复检跑次辛槽（oreassay-08）：复检须新跑次本篇立规，不借台位双占措辞。
REJECT_RUN_RULE = (
    "复检必须新建化验跑次：复检主持人一次定跑次号，严禁复用旧 ASY，"
    "新跑次须链封样与退样单；化学化验页不设改号口。"
)
REJECT_RUN_MUTEX = "复检跑次互斥"
REJECT_RUN_TAKEOFF = (
    "闭环取甲：复检无新跑次整笔拒写、正式簿零增并回滚；"
    "影子草案仅记乙路径，夺键败方不升正式。"
)