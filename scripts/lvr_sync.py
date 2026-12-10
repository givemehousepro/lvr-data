#!/usr/bin/env python3
"""
戰神實價登錄：桃園預售屋自動同步
1. 下載內政部本期批次（每月 1、11、21 日更新）；與上次相同就結束
2. 取桃園預售屋（h_lvr_land_b.csv），以「編號」累積到 data/presale_all.json
3. 依 config/rules.json 清洗；可疑資料進待審，不發布
4. 輸出 docs/（GitHub Pages）：presale_clean.json、manifest.json、review.json
"""
import csv, hashlib, io, json, re, statistics, sys, urllib.request, zipfile
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = json.loads((ROOT / "config/rules.json").read_text(encoding="utf-8"))
ALL = ROOT / "data/presale_all.json"
DOCS = ROOT / "docs"
URL = "https://plvr.land.moi.gov.tw/Download?type=zip&fileName=lvr_landcsv.zip"
TW = timezone(timedelta(hours=8))
PING = 0.3025


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def fetch():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (givemehouse-lvr)"})
    data = urllib.request.urlopen(req, timeout=180).read()
    if not data.startswith(b"PK"):
        sys.exit(f"下載內容不是 zip（{len(data)} bytes），中止")
    return data


def read_presale(data):
    zf = zipfile.ZipFile(io.BytesIO(data))
    target = f"{RULES['city_code']}_lvr_land_b.csv"
    name = next(n for n in zf.namelist() if n.lower() == target)
    rows = list(csv.reader(io.StringIO(zf.read(name).decode("utf-8-sig"))))
    h = rows[0]
    return [dict(zip(h, r)) for r in rows[2:] if len(r) == len(h)]


def enrich(x):
    """坪數、車位拆分，西元日期"""
    b = num(x["建物移轉總面積平方公尺"]); p = num(x["車位移轉總面積平方公尺"])
    t = num(x["總價元"]); pp = num(x["車位總價元"])
    d = x["交易年月日"]
    m = re.search(r"車位(\d+)", x.get("交易筆棟數", ""))
    house_ping = (b - p) * PING
    off = num(x["單價元平方公尺"]) / PING / 1e4
    calc = (t - pp) / house_ping / 1e4 if house_ping > 0 else 0
    name = RULES["name_fixes"].get(x["建案名稱"], x["建案名稱"])
    return {
        "編號": x["編號"],
        "行政區": x["鄉鎮市區"],
        "建案": name,
        "原始建案名": x["建案名稱"],
        "交易日期": f"{int(d[:-4]) + 1911}-{d[-4:-2]}-{d[-2:]}" if len(d) >= 7 else d,
        "棟及號": x.get("棟及號", ""),
        "樓層": x["移轉層次"],
        "總樓層": x["總樓層數"],
        "建物型態": x["建物型態"],
        "格局": f'{x["建物現況格局-房"]}房{x["建物現況格局-廳"]}廳{x["建物現況格局-衛"]}衛',
        "總價萬": round(t / 1e4),
        "車位數": int(m.group(1)) if m else 0,
        "車位類別": x["車位類別"],
        "車位總價萬": round(pp / 1e4),
        "權狀總坪": round(b * PING, 2),
        "車位坪": round(p * PING, 2),
        "扣車位坪": round(house_ping, 2),
        "單價萬坪": round(off, 2),
        "_自算單價": round(calc, 2),
        "交易筆棟數": x.get("交易筆棟數", ""),
        "解約情形": x.get("解約情形", "").strip(),
        "備註": x.get("備註", "").strip(),
        "門牌": x["土地位置建物門牌"],
    }


def classify(r):
    """回傳 (狀態, 原因)。狀態：keep / exclude / review"""
    sid = r["編號"]
    if sid in RULES["exclude"]:
        return "exclude", "人工排除：" + RULES["exclude"][sid]
    if r["解約情形"]:
        return "exclude", "解約"
    keep_proj = r["建案"] in RULES["keep_projects"]
    if not keep_proj and any(k in r["建物型態"] for k in RULES["exclude_building_types"]):
        return "exclude", "非住宅型態"
    if RULES["exclude_first_floor"] and r["樓層"] == "一層" and not keep_proj:
        return "exclude", "一樓（店面）"
    m = re.search(r"建物(\d+)", r["交易筆棟數"])
    if m and int(m.group(1)) > 1:
        return "exclude", "多棟S戶"
    for kw, why in RULES["exclude_note_keywords"].items():
        if kw in r["備註"]:
            return "exclude", why
    if sid in RULES["approve"]:
        return "keep", ""
    if "?" in r["建案"] or "�" in r["建案"]:
        return "review", "建案名疑似亂碼"
    if r["備註"]:
        rest = r["備註"]
        for kw in RULES["ok_note_keywords"]:
            rest = rest.replace(kw, "")
        if re.sub(r"[此戶為。；;，,\s]", "", rest):
            return "review", "未知備註：" + r["備註"]
    if abs(r["單價萬坪"] - r["_自算單價"]) > max(0.5, r["單價萬坪"] * 0.01):
        return "review", f"單價對不上（官方 {r['單價萬坪']}／自算 {r['_自算單價']}）"
    return "keep", ""


def outliers(kept):
    by = defaultdict(list)
    for r in kept:
        by[(r["行政區"], r["建案"])].append(r)
    flagged = set()
    for rows in by.values():
        if len(rows) < RULES["outlier_min_peers"]:
            continue
        med = statistics.median(r["單價萬坪"] for r in rows)
        for r in rows:
            if r["編號"] not in RULES["approve"] and abs(r["單價萬坪"] - med) / med * 100 > RULES["outlier_pct"]:
                flagged.add(r["編號"])
                r["_review"] = f"偏離同建案中位數 {med:.1f} 超過 {RULES['outlier_pct']}%"
    return flagged


def main():
    force = "--force" in sys.argv
    manifest_p = DOCS / "manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.exists() else {}

    data = fetch()
    # 官方資料或規則檔任一改變，都要重新處理
    rules_bytes = (ROOT / "config/rules.json").read_bytes()
    digest = hashlib.sha256(data + rules_bytes).hexdigest()[:16]
    if digest == manifest.get("source_hash") and not force:
        print("官方資料沒有更新，結束")
        return

    store = json.loads(ALL.read_text(encoding="utf-8")) if ALL.exists() else {}
    batch = read_presale(data)
    new = sum(1 for x in batch if x["編號"] not in store)
    for x in batch:
        store[x["編號"]] = x
    ALL.parent.mkdir(exist_ok=True)
    ALL.write_text(json.dumps(store, ensure_ascii=False, indent=0), encoding="utf-8")

    rows = [enrich(x) for x in store.values()]
    kept, excluded, review = [], defaultdict(int), []
    for r in rows:
        st, why = classify(r)
        if st == "keep":
            kept.append(r)
        elif st == "exclude":
            excluded[why] += 1
        else:
            r["_review"] = why
            review.append(r)
    flagged = outliers(kept)
    review += [r for r in kept if r["編號"] in flagged]
    kept = [r for r in kept if r["編號"] not in flagged]

    # 對帳：原始 = 保留 + 排除 + 待審
    total = len(rows)
    assert total == len(kept) + sum(excluded.values()) + len(review), "對帳失敗"

    pub = [{k: v for k, v in r.items() if not k.startswith("_") and k != "原始建案名"} for r in kept]
    pub.sort(key=lambda r: (r["行政區"], r["建案"], r["交易日期"]))
    DOCS.mkdir(exist_ok=True)
    (DOCS / "presale_clean.json").write_text(json.dumps(pub, ensure_ascii=False), encoding="utf-8")

    rev = [{"編號": r["編號"], "行政區": r["行政區"], "建案": r["原始建案名"], "樓層": r["樓層"],
            "格局": r["格局"], "總價萬": r["總價萬"], "單價萬坪": r["單價萬坪"], "原因": r["_review"]}
           for r in review]
    (DOCS / "review.json").write_text(json.dumps(rev, ensure_ascii=False, indent=1), encoding="utf-8")

    now = datetime.now(TW).isoformat(timespec="minutes")
    manifest.update({
        "updated_at": now,
        "source_hash": digest,
        "total": total, "kept": len(kept), "review": len(rev),
        "excluded": dict(excluded),
        "latest_deal_date": max((r["交易日期"] for r in kept), default=""),
    })
    manifest_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [f"## 實價登錄同步 {now}",
             f"- 本批 {len(batch)} 筆，新增 {new} 筆；累積 {total} 筆",
             f"- 發布 {len(kept)} 筆｜排除 {sum(excluded.values())} 筆｜**待審 {len(rev)} 筆**",
             "- 排除明細：" + "、".join(f"{k} {v}" for k, v in excluded.items())]
    if rev:
        lines += ["", "### 待審（未發布，請在 config/rules.json 處理）", "",
                  "| 編號 | 區 | 建案 | 樓層 | 單價 | 原因 |", "|---|---|---|---|---|---|"]
        lines += [f"| {r['編號']} | {r['行政區']} | {r['建案']} | {r['樓層']} | {r['單價萬坪']} | {r['原因']} |" for r in rev]
    (ROOT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
