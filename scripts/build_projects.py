#!/usr/bin/env python3
"""
樓層成交表資料：把「已公布（鎖定）」月份整理成每個建案的累積成交，給 docs/p/ 頁面使用。

- 一般成交：直接讀 docs/data_YYYYMM.json（儀表板同一份，數字一定一致）
- 特殊交易／店面（只顯示、不計算）：
    開放資料月份 → 從 data/presale_all.json 依清洗規則找出被排除的「特殊關係、毛胚、事務所、一樓店面」
    Excel 月份   → 讀 manual/special_YYYYMM.json（由 import_excel.py 產生；沒有就略過）
  解約、廠辦、多棟、人工排除等不顯示
- 輸出：docs/p/index.json（建案清單）＋ docs/p/data/<id>.json（每案一檔）；內容沒變就不改檔

用法：python3 scripts/build_projects.py
"""
import hashlib, json, re, sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lvr_sync as L

ROOT = L.ROOT
DOCS = L.DOCS
OUT = DOCS / "p"
NOTE_SPECIAL = set(L.RULES["exclude_note_keywords"].values())   # 特殊關係交易、毛胚屋、事務所用途


def special_tag(r, why):
    """被排除的交易要不要在樓層成交表顯示：回傳 ('店'|'殊', 原因) 或 None"""
    if why == "一樓（店面）" or (why == "非住宅型態" and "店面" in r.get("建物型態", "")):
        return "店", "一樓店面"
    if why in NOTE_SPECIAL:
        return "殊", why
    return None


def row_of(r):
    """與儀表板明細同欄位：[樓別, 單價, 總價, 格局, 權狀坪, 房屋坪, 車位總價, 車位數, 戶別]"""
    return [r["樓別"], r["單價萬坪"], r["總價萬"], r["格局"], r["權狀總坪"], r["扣車位坪"],
            r["車位總價萬"], r["車位數"], r.get("戶別", "")]


def pid(area, name):
    return hashlib.sha1(f"{area}|{name}".encode()).hexdigest()[:10]


def unit_pos(row):
    """戶別 → (棟號欄, 樓層)。樓層以樓別為準；戶別只取「-」前面當欄位"""
    fl = str(row[0]).split("/")
    floor = int(fl[0]) if fl[0].isdigit() else None
    tf = int(fl[1]) if len(fl) > 1 and fl[1].isdigit() else None
    u = str(row[8] or "")
    stack = u.split("-")[0] if "-" in u else ""
    if not re.fullmatch(r"[A-Za-z0-9]{1,6}", stack or "-"):
        stack = ""
    return stack, floor, tf


def main():
    months = [m for m in json.loads((DOCS / "months.json").read_text(encoding="utf-8"))["months"] if m["status"] == "完整"]
    if not months:
        print("沒有已公布月份")
        return
    latest = max(m["ym"] for m in months)

    proj = defaultdict(lambda: {"rows": []})
    dist = defaultdict(dict)           # area → {ym: 區域均價}
    for m in months:
        d = json.loads((DOCS / f"data_{m['ym']}.json").read_text(encoding="utf-8"))
        for area, blk in d["all_data"].items():
            dist[area][m["ym"]] = blk["avg"]
            for c in blk["cards"]:
                for row in c["rows"]:
                    proj[(area, c["name"])]["rows"].append({"ym": m["ym"], "r": row})

    # 特殊交易／店面
    special_n = 0
    open_months = {m["ym"] for m in months if m.get("source") == "open_data"}
    if open_months and L.ALL.exists():
        store = json.loads(L.ALL.read_text(encoding="utf-8"))
        for x in store.values():
            r = L.enrich(x)
            ym = r["交易日期"][:7].replace("-", "")
            if ym not in open_months:
                continue
            st, why = L.classify(r)
            if st != "exclude":
                continue
            t = special_tag(r, why)
            if t:
                proj[(r["行政區"], r["建案"])]["rows"].append({"ym": ym, "r": row_of(r), "tag": t[0], "why": t[1]})
                special_n += 1
    for m in months:
        if m["ym"] in open_months:
            continue
        sp = L.MANUAL / f"special_{m['ym']}.json"
        if sp.exists():
            for it in json.loads(sp.read_text(encoding="utf-8")):
                proj[(it["行政區"], it["建案"])]["rows"].append({"ym": m["ym"], "r": it["row"], "tag": it["tag"], "why": it["why"]})
                special_n += 1

    (OUT / "data").mkdir(parents=True, exist_ok=True)
    index, changed, unplaced = {}, 0, 0
    for (area, name), p in proj.items():
        normal = [x for x in p["rows"] if "tag" not in x]
        if not normal:            # 只有特殊交易、沒有一般成交的建案不列
            continue
        rows = []
        for x in sorted(p["rows"], key=lambda x: (x["ym"], -x["r"][1])):
            r = x["r"]
            stack, floor, tf = unit_pos(r)
            if not stack or not floor:
                unplaced += "tag" not in x
            rows.append({"ym": x["ym"], "st": stack, "f": floor, "tf": tf, "u": r[8], "p": r[1], "t": r[2],
                         "lay": r[3], "ap": r[4], "hp": r[5], "pk": r[6], "pn": r[7],
                         **({"tag": x["tag"], "why": x["why"]} if "tag" in x else {})})
        i = pid(area, name)
        doc = {"name": name, "area": area, "latest": latest, "rows": rows,
               "dist": {ym: dist[area][ym] for ym in sorted({x["ym"] for x in normal}) if ym in dist[area]}}
        f = OUT / "data" / f"{i}.json"
        txt = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        if not f.exists() or f.read_text(encoding="utf-8") != txt:
            f.write_text(txt, encoding="utf-8")
            changed += 1
        index[f"{area}|{name}"] = {"id": i, "n": len(normal), "sp": len(rows) - len(normal)}
    idx = {"latest": latest, "projects": dict(sorted(index.items()))}
    ip = OUT / "index.json"
    txt = json.dumps(idx, ensure_ascii=False, separators=(",", ":"))
    if not ip.exists() or ip.read_text(encoding="utf-8") != txt:
        ip.write_text(txt, encoding="utf-8")
    print(f"樓層成交表：{len(index)} 個建案，更新 {changed} 檔；特殊交易／店面 {special_n} 筆；"
          f"戶別無法定位（只計入統計）{unplaced} 筆")


if __name__ == "__main__":
    main()
