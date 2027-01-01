#!/usr/bin/env python3
"""
戰神實價登錄：桃園預售屋自動同步
1. 下載內政部本期批次（每月 1、11、21 日更新）＋尚未載入的季度歷史檔
2. 取桃園預售屋（h_lvr_land_b.csv），以「編號」累積到 data/presale_all.json
3. 依 config/rules.json 清洗；可疑資料進待審，不發布
4. 輸出 docs/（GitHub Pages）：
   - data_YYYYMM.json：儀表板格式（依交易日期分月）
   - months.json：儀表板要顯示的月份清單
   - presale_clean.json、manifest.json、review.json
5. 某月份開放資料還有缺口時，若 manual/data_YYYYMM.json 存在就改用手動版
"""
import csv, hashlib, io, json, re, sys, time, urllib.request, zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = json.loads((ROOT / "config/rules.json").read_text(encoding="utf-8"))
ALL = ROOT / "data/presale_all.json"
DOCS = ROOT / "docs"
MANUAL = ROOT / "manual"
BASE = "https://plvr.land.moi.gov.tw"
URL_CURRENT = BASE + "/Download?type=zip&fileName=lvr_landcsv.zip"
URL_SEASON = BASE + "/DownloadSeason?season={s}&type=zip&fileName=lvr_landcsv.zip"
TW = timezone(timedelta(hours=8))
PING = 0.3025
FMT = 2   # 儀表板資料格式版本：欄位改版時加 1，已鎖定月份會用原交易重建
START_YEAR = RULES.get("start_year", RULES.get("dashboard_year", 2026))
FIRST_SEASON = RULES.get("first_season", "115S1")
AREA_ORDER = ["桃園區", "八德區", "中壢區", "平鎮區", "龜山區", "蘆竹區", "楊梅區",
              "大園區", "觀音區", "大溪區", "龍潭區", "新屋區", "復興區"]
CN = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


# ───────────────────────── 下載 ─────────────────────────
def fetch(url, tries=3, wait=60):
    """下載；連線失敗或逾時會等 wait 秒再試，最多 tries 次（內政部伺服器偶爾不穩）"""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (givemehouse-lvr)"})
    for i in range(tries):
        try:
            data = urllib.request.urlopen(req, timeout=300).read()
            return data if data.startswith(b"PK") else None   # 未發布的期別會回 HTML
        except Exception as e:
            if i == tries - 1:
                raise
            print(f"下載失敗（第 {i + 1} 次）：{e}，{wait} 秒後重試", flush=True)
            time.sleep(wait)


def read_presale(data):
    zf = zipfile.ZipFile(io.BytesIO(data))
    target = f"{RULES['city_code']}_lvr_land_b.csv"
    name = next(n for n in zf.namelist() if n.lower() == target)
    rows = list(csv.reader(io.StringIO(zf.read(name).decode("utf-8-sig"))))
    h = rows[0]
    return [dict(zip(h, r)) for r in rows[2:] if len(r) == len(h)]


def season_list(today):
    """FIRST_SEASON 到本季為止的季度代碼"""
    y, q = int(FIRST_SEASON[:3]), int(FIRST_SEASON[-1])
    cy, cq = today.year - 1911, (today.month - 1) // 3 + 1
    out = []
    while (y, q) <= (cy, cq):
        out.append(f"{y}S{q}")
        y, q = (y, q + 1) if q < 4 else (y + 1, 1)
    return out


def season_range(s):
    y, q = int(s[:3]) + 1911, int(s[-1])
    start = date(y, 3 * q - 2, 1)
    end = (date(y + (q == 4), (3 * q) % 12 + 1, 1)) - timedelta(days=1)
    return start, end


# ───────────────────────── 清洗 ─────────────────────────
def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def cn_floor(s):
    """「二十一層」→ 21；多層取第一個"""
    s = re.split(r"[，,、]", s or "")[0].replace("層", "").strip()
    if s.isdigit():
        return int(s)
    if not s or "地下" in s:
        return None
    if "十" in s:
        a, _, b = s.partition("十")
        return (CN.get(a, 1) if a else 1) * 10 + (CN.get(b, 0) if b else 0)
    return CN.get(s)


FW = str.maketrans("０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ－",
                   "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-")


def unit_label(raw, floor):
    """「A棟A09-27F號」→「A09-27F」；「C棟3-03F號」→「C3-03F」；「E2棟7號」→「E2-7F」"""
    s = (raw or "").translate(FW).replace(" ", "").replace("\u3000", "").rstrip("號").replace("樓", "F")
    if not s:
        return ""
    bldg, _, rest = s.partition("棟") if "棟" in s else ("", "", s)
    if re.fullmatch(r"0+", bldg):
        bldg = ""
    if "-" in rest:
        unit, _, fl = rest.rpartition("-")
        if not fl.upper().endswith("F") and fl.isdigit():
            fl += "F"
        return (unit if unit.startswith(bldg) else bldg + unit) + "-" + fl
    if rest.upper().endswith("F"):
        return f"{bldg}-{rest}" if bldg else rest
    if rest.isdigit() and floor:
        return f"{bldg}-{floor}F" if int(rest) in (0, floor) else f"{bldg}{rest}-{floor}F"
    return s


def layout(x):
    parts = [(x["建物現況格局-房"], "房"), (x["建物現況格局-廳"], "廳"), (x["建物現況格局-衛"], "衛")]
    return "".join(f"{int(num(v))}{u}" for v, u in parts if num(v) > 0)


def enrich(x):
    b = num(x["建物移轉總面積平方公尺"]); p = num(x["車位移轉總面積平方公尺"])
    t = num(x["總價元"]); pp = num(x["車位總價元"])
    d = x["交易年月日"]
    m = re.search(r"車位(\d+)", x.get("交易筆棟數", ""))
    house_ping = (b - p) * PING
    off = num(x["單價元平方公尺"]) / PING / 1e4
    calc = (t - pp) / house_ping / 1e4 if house_ping > 0 else 0
    name = RULES["name_fixes"].get(x["建案名稱"], x["建案名稱"])
    fl = cn_floor(x["移轉層次"])
    return {
        "編號": x["編號"], "行政區": x["鄉鎮市區"], "建案": name, "原始建案名": x["建案名稱"],
        "交易日期": f"{int(d[:-4]) + 1911}-{d[-4:-2]}-{d[-2:]}" if len(d) >= 7 else d,
        "棟及號": x.get("棟及號", ""), "樓層": x["移轉層次"], "總樓層": x["總樓層數"],
        "樓別": f"{fl}/{x['總樓層數']}" if fl else x["移轉層次"],
        "戶別": unit_label(x.get("棟及號", ""), fl),
        "建物型態": x["建物型態"], "格局": layout(x), "房數": int(num(x["建物現況格局-房"])),
        "總價萬": round(t / 1e4, 1), "車位數": int(m.group(1)) if m else 0,
        "車位類別": x["車位類別"], "車位總價萬": round(pp / 1e4),
        "權狀總坪": round(b * PING, 2), "車位坪": round(p * PING, 2), "扣車位坪": round(house_ping, 2),
        "單價萬坪": round(off, 2), "_自算單價": round(calc, 2),
        "交易筆棟數": x.get("交易筆棟數", ""), "解約情形": x.get("解約情形", "").strip(),
        "備註": x.get("備註", "").strip(), "門牌": x["土地位置建物門牌"],
        "_歷史": x.get("_來源") == "季度",
    }


def classify(r):
    sid = r["編號"]
    if sid in RULES["exclude"]:
        return "exclude", "人工排除"
    if r["解約情形"]:
        return "exclude", "解約"
    keep_proj = r["建案"] in RULES["keep_projects"]
    if not keep_proj and any(k in r["建物型態"] for k in RULES["exclude_building_types"]):
        return "exclude", "非住宅型態"
    if RULES["exclude_first_floor"] and r["樓層"].startswith("一層"):
        return "exclude", "一樓（店面）"
    m = re.search(r"建物(\d+)", r["交易筆棟數"])
    if m and int(m.group(1)) > 1:
        return "exclude", "多棟S戶"
    for kw, why in RULES["exclude_note_keywords"].items():
        if kw in r["備註"] and not any(e in r["備註"] for e in RULES.get("note_keyword_exceptions", {}).get(kw, [])):
            return "exclude", why
    if r["單價萬坪"] <= 0:
        return "exclude", "無單價"
    if sid in RULES["approve"]:
        return "keep", ""
    if "?" in r["建案"] or "�" in r["建案"]:
        return "review", "建案名疑似亂碼"
    if r["_歷史"]:
        return "keep", ""   # 季度歷史檔：照過去手動作法保留，只在報告列出
    if r["備註"] and RULES.get("unknown_note_action", "keep") == "review":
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
        by[(r["行政區"], r["建案"], r["交易日期"][:7])].append(r)
    flagged = set()
    for rows in by.values():
        if len(rows) < RULES["outlier_min_peers"]:
            continue
        ps = sorted(r["單價萬坪"] for r in rows)
        med = ps[len(ps) // 2]
        for r in rows:
            if not r["_歷史"] and r["編號"] not in RULES["approve"] and abs(r["單價萬坪"] - med) / med * 100 > RULES["outlier_pct"]:
                flagged.add(r["編號"])
                r["_review"] = f"偏離同建案同月中位數 {med:.1f} 超過 {RULES['outlier_pct']}%"
    return flagged


# ─────────────────────── 儀表板 JSON ───────────────────────
def nearest(ps, q):
    return ps[min(int(q * len(ps)), len(ps) - 1)]


def park_avg(rs):
    """單一車位均價（萬）：只算有車位且車位有單獨計價的交易"""
    ps = [r["車位總價萬"] / r["車位數"] for r in rs if r["車位數"] > 0 and r["車位總價萬"] > 0]
    return round(sum(ps) / len(ps)) if ps else None


def area_block(rows):
    ps = sorted(r["單價萬坪"] for r in rows)
    n = len(ps)
    lo, hi = nearest(ps, .2), nearest(ps, .8)
    rooms = Counter(f"{r['房數']}房" if 1 <= r["房數"] <= 4 else "其他" for r in rows)
    room_dist = sorted(rooms.items(), key=lambda t: -t[1])
    by = defaultdict(list)
    for r in rows:
        by[r["建案"]].append(r)
    cards = []
    for name, rs in by.items():
        rs = sorted(rs, key=lambda r: -r["單價萬坪"])
        pr = [r["單價萬坪"] for r in rs]; tt = [r["總價萬"] for r in rs]
        cards.append({"name": name, "count": len(rs), "pmin": min(pr), "pmax": max(pr),
                      "tmin": min(tt), "tmax": max(tt), "_avg": round(sum(pr) / len(pr), 2),
                      "park_avg": park_avg(rs),
                      "rows": [[r["樓別"], r["單價萬坪"], r["總價萬"], r["格局"], r["權狀總坪"],
                                r["扣車位坪"], r["車位總價萬"], r["車位數"], r.get("戶別", "")] for r in rs]})
    cards.sort(key=lambda c: -c["_avg"])
    hot = max(cards, key=lambda c: (c["count"], c["_avg"]))
    asc = sorted(cards, key=lambda c: c["_avg"])
    block = {
        "total": n, "avg": round(sum(ps) / n, 2), "p20": round(lo, 1), "p80": round(hi, 1),
        "band_pct": round(100 * sum(1 for x in ps if lo <= x <= hi) / n),
        "top_room": room_dist[0][0], "top_room_pct": round(100 * room_dist[0][1] / n),
        "hottest": hot["name"], "hottest_count": hot["count"],
        "top3_high": [[c["name"], c["_avg"]] for c in cards[:3]],
        "top3_low": [[c["name"], c["_avg"]] for c in asc[:3]],
        "room_dist": [list(x) for x in room_dist],
        "price_dist": [[str(k), v] for k, v in sorted(Counter(int(x // 10 * 10) for x in ps).items())],
        "low_sample": n < 10,
        "cards": [{k: v for k, v in c.items() if k != "_avg"} for c in cards],
    }
    return block


def month_json(m, rows, year=None):
    year = year or START_YEAR
    by = defaultdict(list)
    for r in rows:
        by[r["行政區"]].append(r)
    areas = [a for a in AREA_ORDER if a in by] + sorted(a for a in by if a not in AREA_ORDER)
    all_data = {a: area_block(by[a]) for a in areas}
    top = [[c["name"], c["count"], a] for a in areas for c in all_data[a]["cards"]]
    top.sort(key=lambda t: -t[1])
    return {"year": year, "month": m, "ym": f"{year}{m:02d}", "all_data": all_data, "top10": top[:10]}


def covered(day, seasons, capture_start, today):
    if capture_start <= day <= today:
        return True
    return any(season_range(s)[0] <= day <= season_range(s)[1] for s in seasons)


def month_complete(y, m, seasons, capture_start, today):
    """依品牌規則：M 月資料在 M+2 月 11 日那批發布後公布。
    預售屋批次是「依交易日期」分段發布（官方公告：12/11 那批＝交易日期 10/21～10/31，已用實際資料核對），
    M 月的交易落在 M+1 月 21 日、M+2 月 1 日、M+2 月 11 日這三批 → 這三批都有抓到才算完整"""
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    start = date(ny, nm, 21)
    pd = RULES.get("publish_day", 11)
    end = date(y + (m + 2 > 12), (m + 1) % 12 + 1, pd)
    if end > today:
        return None   # 還在申報期內
    d = start
    while d <= end:
        if not covered(d, seasons, capture_start, today):
            return False
        d += timedelta(days=1)
    return True


# ───────────────────────── 主程式 ─────────────────────────
def main():
    force = "--force" in sys.argv
    today = datetime.now(TW).date()
    manifest_p = DOCS / "manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.exists() else {}
    seasons = manifest.get("seasons_loaded", [])
    capture_start = date.fromisoformat(manifest.get("capture_start", RULES.get("capture_start", today.isoformat())))
    store = json.loads(ALL.read_text(encoding="utf-8")) if ALL.exists() else {}

    # 季度歷史檔：還沒載入的就試著抓（未發布會跳過）
    for s in season_list(today):
        if s in seasons:
            continue
        data = fetch(URL_SEASON.format(s=s))
        if data:
            for x in read_presale(data):
                if x["編號"] not in store:
                    x["_來源"] = "季度"
                    store[x["編號"]] = x
            seasons.append(s)
            print(f"載入季度歷史檔 {s}")

    current = fetch(URL_CURRENT)
    if not current:
        sys.exit("本期下載內容不是 zip，中止")
    batch = read_presale(current)
    new = sum(1 for x in batch if x["編號"] not in store)
    for x in batch:
        x["_來源"] = store.get(x["編號"], {}).get("_來源", "本期")
        store[x["編號"]] = x

    manual_bytes = b"".join(p.read_bytes() for p in sorted(MANUAL.glob("*.json"))) if MANUAL.exists() else b""
    digest = hashlib.sha256(current + (ROOT / "config/rules.json").read_bytes() + manual_bytes
                            + Path(__file__).read_bytes()
                            + ",".join(seasons).encode()).hexdigest()[:16]
    if digest == manifest.get("source_hash") and not force:
        print("官方資料、規則、手動檔都沒有變，結束")
        return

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
    total = len(rows)
    assert total == len(kept) + sum(excluded.values()) + len(review), "對帳失敗"

    DOCS.mkdir(exist_ok=True)
    pub = [{k: v for k, v in r.items() if not k.startswith("_") and k not in ("原始建案名", "房數", "樓別")} for r in kept]
    pub.sort(key=lambda r: (r["行政區"], r["建案"], r["交易日期"]))
    (DOCS / "presale_clean.json").write_text(json.dumps(pub, ensure_ascii=False), encoding="utf-8")

    # 儀表板月份檔
    by_month = defaultdict(list)
    for r in kept:
        if r["交易日期"][:4].isdigit() and int(r["交易日期"][:4]) >= START_YEAR:
            by_month[(int(r["交易日期"][:4]), int(r["交易日期"][5:7]))].append(r)
    # 公布後鎖定：M 月在 M+2 月 11 日資料到齊時產生一次，之後不再改動
    #   manual/ 有檔 → 以手動檔為準（人工覆蓋，檔案有更新就重新複製）
    #   已鎖定     → 不動
    #   到齊       → 產生並鎖定
    first_lock_run = "locked" not in manifest
    locked = manifest.get("locked", {})
    months = []
    for y, m in [(y, m) for y in range(START_YEAR, today.year + 1) for m in range(1, 13)]:
        ym = f"{y}{m:02d}"
        rows_m = by_month[(y, m)]
        man = MANUAL / f"data_{ym}.json"
        out = DOCS / f"data_{ym}.json"
        if man.exists():
            if not out.exists() or out.read_bytes() != man.read_bytes():
                out.write_bytes(man.read_bytes())
                locked[ym] = {"date": today.isoformat(), "source": "excel"}
                print(f"{ym}：套用手動檔並鎖定")
        elif ym in locked and out.exists() and not first_lock_run:
            lk = locked[ym]
            if lk.get("source") == "open_data" and lk.get("v") != FMT:
                # 儀表板格式改版：用鎖定當時的同一批交易重建，筆數與數字不變，只補新欄位
                # （舊版鎖定沒有記錄交易編號時，改用目前這個月份的交易，並從此記錄下來）
                if lk.get("ids"):
                    same = [enrich(store[i]) for i in lk["ids"] if i in store]
                else:
                    same = rows_m
                    lk["ids"] = sorted(r["編號"] for r in rows_m)
                    lk["count"] = len(rows_m)
                out.write_text(json.dumps(month_json(m, same, y), ensure_ascii=False), encoding="utf-8")
                lk["v"] = FMT
                print(f"{ym}：格式改版，用鎖定時的 {len(same)} 筆交易重建")
        elif month_complete(y, m, seasons, capture_start, today) is True and rows_m:
            out.write_text(json.dumps(month_json(m, rows_m, y), ensure_ascii=False), encoding="utf-8")
            locked[ym] = {"date": today.isoformat(), "source": "open_data", "count": len(rows_m),
                          "v": FMT, "ids": sorted(r["編號"] for r in rows_m)}
            print(f"{ym}：資料到齊，產生並鎖定（{len(rows_m)} 筆）")
        elif RULES.get("show_preliminary", False) and rows_m and month_complete_from(y, m, seasons, capture_start, today):
            out.write_text(json.dumps(month_json(m, rows_m, y), ensure_ascii=False), encoding="utf-8")
            months.append({"year": y, "m": m, "label": f"{m} 月", "ym": ym, "status": "初步"})
            continue
        if ym in locked and out.exists():
            months.append({"year": y, "m": m, "label": f"{m} 月", "ym": ym, "status": "完整",
                           "source": locked[ym].get("source"), "locked_at": locked[ym].get("date")})
    manifest["locked"] = locked
    (DOCS / "months.json").write_text(json.dumps({"years": sorted({x["year"] for x in months}), "updated_at": datetime.now(TW).isoformat(timespec="minutes"),
                                                  "months": months}, ensure_ascii=False, indent=1), encoding="utf-8")

    rev = [{"編號": r["編號"], "行政區": r["行政區"], "建案": r["原始建案名"], "交易日期": r["交易日期"],
            "樓層": r["樓層"], "格局": r["格局"], "總價萬": r["總價萬"], "單價萬坪": r["單價萬坪"], "原因": r["_review"]}
           for r in review]
    rev.sort(key=lambda r: (r["原因"], r["行政區"], r["建案"]))
    (DOCS / "review.json").write_text(json.dumps(rev, ensure_ascii=False, indent=1), encoding="utf-8")

    now = datetime.now(TW).isoformat(timespec="minutes")
    manifest.update({
        "updated_at": now, "source_hash": digest, "seasons_loaded": seasons,
        "capture_start": capture_start.isoformat(),
        "total": total, "kept": len(kept), "review": len(rev), "excluded": dict(excluded),
        "latest_deal_date": max((r["交易日期"] for r in kept), default=""),
        "months": {x["ym"]: x["status"] for x in months}, "locked": locked,
    })
    manifest_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [f"## 實價登錄同步 {now}",
             f"- 本期 {len(batch)} 筆，新增 {new} 筆；累積 {total} 筆（季度檔：{'、'.join(seasons) or '無'}）",
             f"- 發布 {len(kept)} 筆｜排除 {sum(excluded.values())} 筆｜**待審 {len(rev)} 筆**",
             "- 排除明細：" + "、".join(f"{k} {v}" for k, v in excluded.items()),
             "- 儀表板月份：" + "、".join(f"{x['label']}（{x['status']}）" for x in months)]
    if rev:
        lines += ["", "### 待審（未發布，請在 config/rules.json 處理）", "",
                  "| 編號 | 區 | 建案 | 日期 | 樓層 | 單價 | 原因 |", "|---|---|---|---|---|---|---|"]
        lines += [f"| {r['編號']} | {r['行政區']} | {r['建案']} | {r['交易日期']} | {r['樓層']} | {r['單價萬坪']} | {r['原因']} |" for r in rev]
    noted = Counter(r["備註"] for r in kept if r["備註"])
    if noted:
        lines += ["", "<details><summary>保留但有備註的交易（參考用，不需處理）</summary>", ""]
        lines += [f"- {n} 筆：{k[:60]}" for k, n in noted.most_common(30)]
        lines += ["", "</details>"]
    (ROOT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:5]))


def month_complete_from(y, m, seasons, capture_start, today):
    """還在申報期內的月份：從當月 1 日到今天都沒有缺口，才發布成「初步」"""
    d = date(y, m, 1)
    while d <= today:
        if not covered(d, seasons, capture_start, today):
            return False
        d += timedelta(days=1)
    return True


if __name__ == "__main__":
    main()
