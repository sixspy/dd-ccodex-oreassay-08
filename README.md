# 矿样化验封批台（oreassay）

## 领域

- **所属领域**：其它垂类行业
- **子方向**：矿业资源化验交割
- **产品名**：矿样化验封批台

## 业务骨架（一句话）

矿批取样后须先封样冻结，才能出具正式品位证并回写交割吨位；未封样则正式品位证与交割吨位零增；扣湿锁定后才能发运放行。

## H3 写路径备择（出题用）

1. **封样→品位证**：未封样整笔拒写正式证 vs 只落影子品位草案待封样后原子升正  
2. **扣湿→交割吨**：缺扣湿锁整笔拒写交割吨 vs 影子吨位草案  
3. **退样复检**：同事务作废正式证并新建复检跑次 vs 影子作废草案（复检必新跑次）  

## 主链路 · 复检必须新建化验跑次（oreassay-08）

编号 `oreassay-08`，主链路定为「复检必须新建化验跑次」。复检须新跑次本篇立规，
不借台位双占措辞；复检主持人一次定跑次号，严禁复用旧 ASY，化验页不设改号口。

复检跑次正确性判口径两边不得混用：

- **甲路径**：复检无新跑次整笔拒写，跑次正式簿保持零增并回滚（`POST /api/rejects`）。
- **乙路径**：复检意图只落影子跑次草案，正式跑次区零改，待立项后原子升正
  （`POST /api/rejects/reassay` → `POST /api/rejects/{id}/promote`，升正限主任）。

并发争用占位键是 `复检跑次互斥:<sample_id>`（`run_mutex`），对打败方不得升正式，
争用键可稽。取舍句后置：甲乙两径并存时，默认行甲（整笔拒写、零增回滚），
影子草案只作立项储位。

复检跑次须链封样与退样单：`GET /api/rejects/{sample_id}/chain` 跨表联检退样单、
化验跑次、封样与作废正式证；化验台页按 `reject_chain` 出跑次链条图。

复检化验规章：复检必起新跑次号，严禁复用旧 ASY，邻线台位互斥话术不入本册。

## 技术栈

FastAPI + Vue3 CDN SPA + SQLite，单服务 Docker 交付。

## 本地开发

```powershell
cd projects/21-oreassay
pip install -r requirements.txt
$env:PYTHONPATH="backend"
python -m uvicorn app:app --app-dir backend --reload --port 8000
```

浏览器打开 `http://127.0.0.1:12218/`。

## 测试

```powershell
cd projects/21-oreassay
$env:PYTHONPATH="backend"
python -m pytest
```

## Docker 一键起

```powershell
cd projects/21-oreassay
docker compose up -d --build
```

- 服务名：`oreassay`
- 端口：`12240:8000`
- 健康检查：`GET /api/health`

## 登录账号

| 用户 | 密码 | 角色 |
|------|------|------|
| admin | admin123 | 主任 |
| assayer | assay123 | 化验员 |
| viewer | viewer123 | 只读 |

## 后端模块

`auth`, `db`, `models`, `locks`, `policies`, `mine_svc`, `lots_svc`, `samples_svc`, `assays_svc`, `grades_svc`, `moisture_svc`, `settle_svc`, `rejects_svc`, `ship_svc`, `labs_svc`, `dashboard_svc`, `history_svc`, `audit_svc`, `stubs_svc`

## 前端视图

总览、矿山、矿批、封样、化验、品位证、扣湿、交割吨、退样复检、发运、化验台、沿革、空桩

## 主表

mines, ore_lots, sample_seals, assay_runs, grade_certs, moisture_cuts, settle_tonnes, reject_reasays, ship_releases, lab_benches, run_mutex, audit_logs, lock_events, change_history

## 复检红线测试（oreassay-08）

三份独占，须先见红、再逐服务亮灯：

- `tests/feat_reject_assay_write.py` — 甲路径：复检未 new assay run 整笔拒写；禁复用旧 ASY。
- `tests/feat_reject_assay_board.py` — 乙路径：总览不得把「无新跑次」当齐套复检假绿。
- `tests/feat_reject_assay_race.py` — 争用：入口 `race_reject_new_assay`，夺键单成、败方零正式改。

```powershell
python -m pytest tests/feat_reject_assay_write.py tests/feat_reject_assay_board.py tests/feat_reject_assay_race.py
```

## 空桩（501）

- `satellite_grade_bridge` 卫星快检品位桥
- `customs_manifest_bridge` 海关舱单桥

## 行数自检

```powershell
python scripts/count_loc.py
```

业务源码（py+js+html+css，不含 scripts/vendor）须 ≥3000 行。