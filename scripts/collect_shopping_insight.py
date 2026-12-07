#!/usr/bin/env python3
"""네이버 쇼핑인사이트 수집기.

config/shopping_insight.json 에 적힌 분야·검색어의 클릭량 추이(상대값)를 받아
data/shopping-insight/ 아래에 원본(JSON)과 요약(latest.md)을 저장한다.

인증 키는 환경 변수로 받는다. 둘 중 하나가 있으면 된다.
  - NAVER API HUB(2026-07-31 이후 신규 발급):  NAVER_HUB_KEY_ID, NAVER_HUB_KEY
  - 기존 네이버 개발자센터 키:                 NAVER_CLIENT_ID, NAVER_CLIENT_SECRET

표준 라이브러리만 쓴다(설치 불필요).
  python scripts/collect_shopping_insight.py              # 실제 호출
  python scripts/collect_shopping_insight.py --fixture F  # F(JSON 응답)로 대신 실행, 네트워크 없음
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "shopping_insight.json"
OUT_DIR = ROOT / "data" / "shopping-insight"
KST = dt.timezone(dt.timedelta(hours=9))

# 경로는 공식 문서 원문을 확인하지 못한 부분이 있어 환경 변수로 바꿀 수 있게 둔다.
PROVIDERS = {
    "hub": {
        "base": "https://naverapihub.apigw.ntruss.com",
        "categories": os.environ.get("NAVER_HUB_CATEGORIES_PATH", "/shopping/v1/categories"),
        "keywords": os.environ.get("NAVER_HUB_KEYWORDS_PATH", "/shopping/v1/category/keywords"),
        "id_header": "X-NCP-APIGW-API-KEY-ID",
        "secret_header": "X-NCP-APIGW-API-KEY",
        "id_env": "NAVER_HUB_KEY_ID",
        "secret_env": "NAVER_HUB_KEY",
    },
    "legacy": {
        "base": "https://openapi.naver.com",
        "categories": "/v1/datalab/shopping/categories",
        "keywords": "/v1/datalab/shopping/category/keywords",
        "id_header": "X-Naver-Client-Id",
        "secret_header": "X-Naver-Client-Secret",
        "id_env": "NAVER_CLIENT_ID",
        "secret_env": "NAVER_CLIENT_SECRET",
    },
}

MAX_CATEGORIES = 3
MAX_KEYWORDS = 5


def pick_provider() -> tuple[str, dict]:
    for name, p in PROVIDERS.items():
        if os.environ.get(p["id_env"]) and os.environ.get(p["secret_env"]):
            return name, p
    raise SystemExit(
        "API 키가 없습니다. NAVER_HUB_KEY_ID/NAVER_HUB_KEY 또는 "
        "NAVER_CLIENT_ID/NAVER_CLIENT_SECRET 환경 변수를 설정하세요."
    )


def date_range(cfg: dict, today: dt.date) -> tuple[str, str]:
    """끝 날짜: 어제. 주 단위면 지난 일요일로 맞춰 마지막 주가 온전하게 한다."""
    end = today - dt.timedelta(days=1)
    if cfg["time_unit"] == "week":
        end -= dt.timedelta(days=(end.weekday() + 1) % 7)  # 일요일(weekday 6)로
    elif cfg["time_unit"] == "month":
        end = end.replace(day=1) - dt.timedelta(days=1)  # 지난달 말일
    start = end - dt.timedelta(days=cfg["period_days"] - 1)
    if cfg["time_unit"] == "week":
        start -= dt.timedelta(days=start.weekday())  # 월요일로 맞춰 첫 주도 온전하게
    return start.isoformat(), end.isoformat()


def build_requests(cfg: dict, start: str, end: str) -> list[dict]:
    common = {"startDate": start, "endDate": end, "timeUnit": cfg["time_unit"]}
    reqs = []
    for r in cfg.get("category_requests", []):
        cats = r["categories"]
        if len(cats) > MAX_CATEGORIES:
            raise SystemExit(f"{r['label']}: 분야는 한 요청에 최대 {MAX_CATEGORIES}개입니다.")
        body = dict(common, category=[{"name": c["name"], "param": [c["code"]]} for c in cats])
        reqs.append({"kind": "categories", "label": r["label"], "body": body})
    for r in cfg.get("keyword_requests", []):
        kws = r["keywords"]
        if len(kws) > MAX_KEYWORDS:
            raise SystemExit(f"{r['label']}: 검색어 묶음은 한 요청에 최대 {MAX_KEYWORDS}개입니다.")
        body = dict(
            common,
            category=r["category_code"],
            keyword=[{"name": k["name"], "param": k["terms"]} for k in kws],
        )
        reqs.append({"kind": "keywords", "label": r["label"], "body": body})
    return reqs


def call(provider: dict, kind: str, body: dict) -> dict:
    req = urllib.request.Request(
        provider["base"] + provider[kind],
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            provider["id_header"]: os.environ[provider["id_env"]],
            provider["secret_header"]: os.environ[provider["secret_env"]],
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"HTTP {e.code} {provider[kind]}: {detail}") from None


def summarize_series(data: list[dict]) -> dict:
    vals = [float(d["ratio"]) for d in data]
    if not vals:
        return {"points": 0}
    out = {
        "points": len(vals),
        "last_period": data[-1]["period"],
        "last": vals[-1],
        "prev": vals[-2] if len(vals) > 1 else None,
        "max": max(vals),
        "max_period": data[vals.index(max(vals))]["period"],
    }
    if len(vals) >= 8:
        recent, before = sum(vals[-4:]) / 4, sum(vals[-8:-4]) / 4
        out["recent4_avg"] = recent
        out["change4_pct"] = (recent - before) / before * 100 if before else None
    return out


def fmt(v, digits=1, suffix=""):
    return "-" if v is None else f"{v:.{digits}f}{suffix}"


def render_markdown(meta: dict, results: list[dict]) -> str:
    unit = {"date": "일", "week": "주", "month": "월"}[meta["time_unit"]]
    lines = [
        "# 네이버 쇼핑인사이트 수집 결과 (최신)",
        "",
        f"- 수집 시각: {meta['collected_at']} (KST)",
        f"- 조회 구간: {meta['start']} ~ {meta['end']}, 단위: {unit}",
        f"- 사용 키: {meta['provider']}",
        "- 값은 요청마다 구간 최댓값을 100으로 둔 상대값이다. 실제 검색 횟수가 아니며, 같은 표 안의 항목끼리만 비교할 수 있다.",
        f"- '최근 4{unit} 변화'는 최근 4{unit} 평균을 그 전 4{unit} 평균과 비교한 값이다.",
        "",
    ]
    for r in results:
        title = "분야 비교" if r["kind"] == "categories" else "검색어 비교"
        lines += [f"## {title}: {r['label']}", ""]
        if "error" in r:
            lines += [f"수집 실패: {r['error']}", ""]
            continue
        lines += [
            f"| 항목 | 마지막 {unit} | 마지막 값 | 직전 값 | 최근 4{unit} 변화 | 구간 최고 (시점) |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for s in r["response"].get("results", []):
            m = summarize_series(s.get("data", []))
            if not m["points"]:
                lines.append(f"| {s.get('title')} | - | 데이터 없음 | - | - | - |")
                continue
            lines.append(
                f"| {s.get('title')} | {m['last_period']} | {fmt(m['last'])} | {fmt(m['prev'])} "
                f"| {fmt(m.get('change4_pct'), 0, '%')} | {fmt(m['max'])} ({m['max_period']}) |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", help="API 대신 이 JSON 파일을 모든 요청의 응답으로 쓴다")
    ap.add_argument("--out", default=str(OUT_DIR))
    args = ap.parse_args()

    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    now = dt.datetime.now(KST)
    start, end = date_range(cfg, now.date())
    reqs = build_requests(cfg, start, end)

    if args.fixture:
        provider_name, provider = "fixture", None
        fixture = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
    else:
        provider_name, provider = pick_provider()

    results, failed = [], 0
    for r in reqs:
        item = {"kind": r["kind"], "label": r["label"], "request": r["body"]}
        try:
            item["response"] = fixture if args.fixture else call(provider, r["kind"], r["body"])
        except Exception as e:  # 한 요청이 실패해도 나머지는 저장한다
            item["error"] = str(e)
            failed += 1
            print(f"[실패] {r['label']}: {e}", file=sys.stderr)
        results.append(item)

    meta = {
        "collected_at": now.strftime("%Y-%m-%d %H:%M"),
        "start": start,
        "end": end,
        "time_unit": cfg["time_unit"],
        "provider": provider_name,
    }
    out = Path(args.out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    raw_path = out / "raw" / f"{now:%Y%m%d}.json"
    raw_path.write_text(
        json.dumps({"meta": meta, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out / "latest.md").write_text(render_markdown(meta, results), encoding="utf-8")
    print(f"저장: {raw_path}, {out / 'latest.md'} (실패 {failed}/{len(reqs)})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
