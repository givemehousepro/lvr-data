#!/usr/bin/env python3
"""
成屋案追蹤：從內政部「成屋買賣」資料（h_lvr_land_a.csv）找出指定社區的成交，給樓層成交表與文章區塊使用。

- 追蹤哪些案子：manual/resale_projects.json（行政區＋路段＋總樓層數＋建築完成年月 一起比對，避免抓到同路段別棟）
- 每筆分兩類：
    pre：預售屋交屋過戶（備註「預售屋、或土地及建物分件登記」）→ 價格是當初的預售合約價，日期用簽約日
    re ：交屋後轉手 → 真正的成屋行情
- 特殊關係交易標「殊」、一樓標「店」：只顯示、不計算
- 累積存在 data/resale_all.json（以「編號」去重）；已結束超過 2 個月的季度下載一次後不再重抓，每天只抓本期與未結束的季度
- 輸出：docs/p/data/<id>.json，並把案子加進 docs/p/index.json（須在 build_projects.py 之後執行）

用法：python3 scripts/build_resale.py
"""
import csv, io, json, re, sys, zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lvr_sync as L
from build_projects import pid

ROOT, DOCS = L.ROOT, L.DOCS
CFG = ROOT / "manual" / "resale_projects.json"
STORE = ROOT / "data" / "resale_all.json"
OUT = DOCS / "p"
PING = 0.3025
FW = str.maketrans("０１２３４５６７８９", "0123456789")
CN = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
KEEP = ["鄉鎮市區", "土地位置建物門牌", "交易年月日", "交易筆棟數", "移轉層次", "總樓層數", "建物型態",
        "建築完成年月", "建物移轉總面積平方公尺", "建物現況格局-房", "建物現況格局-廳", "建物現況格局-衛",
        "總價元", "車位移轉總面積平方公尺", "車位總價元", "備註", "編號"]


def cn_num(s):
    """「二十二」→22、「十三」→13、「九」→9"""
    s = s.replace("層", "").replace("樓", "")
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, _, b = s.partition("十")
        return (CN.get(a, 1) if a else 1) * 10 + (CN.get(b, 0) if b else 0)
    return CN.get(s)


def read_a(data):
    zf = zipfile.ZipFile(io.BytesIO(data))
    target = f"{L.RULES['city_code']}_lvr_land_a.csv"
    name = next((n for n in zf.namelist() if n.lower() == target), None)
    if not name:
        return []
    rows = list(csv.reader(io.StringIO(zf.read(name).decode("utf-8-sig"))))
    h = rows[0]
    return [dict(zip(h, r)) for r in rows[2:] if len(r) == len(h)]


def match(r, p):
    return (r.get("鄉鎮市區") == p["area"] and p["street"] in r.get("土地位置建物門牌", "")
            and r.get("總樓層數") == p["floors"] and r.get("建築完成年月") == p["built"])


def seasons_from(start, today):
    y, q = int(start[:3]), int(start[-1])
    cy, cq = today.year - 1911, (today.month - 1) // 3 + 1
    while (y, q) <= (cy, cq):
        yield f"{y}S{q}"
        y, q = (y, q + 1) if q < 4 else (y + 1, 1)


def to_row(r, p):
    """成屋原始資料 → 樓層成交表格式"""
    addr = r["土地位置建物門牌"].translate(FW)
    m = re.search(re.escape(p["street"]) + r"(\d+(?:之\d+)?)號(.*)", addr)
    door = (m.group(1) + "號") if m else ""
    rest = m.group(2) if m else ""
    fl = cn_num(r["移轉層次"]) or (cn_num(re.match(r"([一二三四五六七八九十]+)樓", rest).group(1))
                                   if re.match(r"([一二三四五六七八九十]+)樓", rest) else None)
    tf = cn_num(r["總樓層數"])
    t = float(r["總價元"] or 0) / 1e4
    pk = float(r["車位總價元"] or 0) / 1e4
    area = float(r["建物移轉總面積平方公尺"] or 0)
    parea = float(r["車位移轉總面積平方公尺"] or 0)
    hp = (area - parea) * PING
    pn = int((re.search(r"車位(\d+)", r["交易筆棟數"]) or [0, 0])[1])
    nb = int((re.search(r"建物(\d+)", r["交易筆棟數"]) or [0, 1])[1])
    note = r["備註"]
    d = r["交易年月日"]
    row = {"ym": f"{int(d[:3]) + 1911}{d[3:5]}", "st": door, "f": fl, "tf": tf,
           "u": f"{door} {fl}F" if door and fl else door,
           "p": round((t - pk) / hp, 2) if hp > 0 else 0, "t": round(t), "lay": f"{r['建物現況格局-房']}房{r['建物現況格局-廳']}廳{r['建物現況格局-衛']}衛",
           "ap": round(area * PING, 2), "hp": round(hp, 2), "pk": round(pk), "pn": pn,
           "k": "pre" if ("預售屋" in note and "分件" in note) else "re"}
    if "特殊關係" in note:
        row.update(tag="殊", why="特殊關係交易")
    elif fl == 1 or not rest.strip():
        row.update(tag="店", why="一樓店面")
    elif nb > 1:
        row.update(tag="殊", why="多戶一起交易")
    elif row["p"] <= 0:
        row.update(tag="殊", why="面積資料不完整")
    return row


def main():
    cfg = json.loads(CFG.read_text(encoding="utf-8"))["projects"]
    if not cfg:
        return
    store = json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {"rows": {}, "done": []}
    today = datetime.now(L.TW).date()
    start = min(p["since"] for p in cfg)

    def take(rows):
        n = 0
        for r in rows:
            for p in cfg:
                if match(r, p) and r.get("編號"):
                    if r["編號"] not in store["rows"]:
                        n += 1
                    store["rows"][r["編號"]] = {"_p": f"{p['area']}|{p['name']}", **{k: r.get(k, "") for k in KEEP}}
        return n

    added = 0
    for s in seasons_from(start, today):
        if s in store["done"]:
            continue
        data = L.fetch(L.URL_SEASON.format(s=s))
        if not data:
            continue
        added += take(read_a(data))
        y, q = int(s[:3]) + 1911, int(s[-1])
        end = date(y + (q == 4), (3 * q) % 12 + 1, 1) - timedelta(days=1)
        if today > end + timedelta(days=60):
            store["done"].append(s)
    cur = L.fetch(L.URL_CURRENT)
    if cur:
        added += take(read_a(cur))
    STORE.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(store, ensure_ascii=False, separators=(",", ":"))
    if not STORE.exists() or STORE.read_text(encoding="utf-8") != txt:
        STORE.write_text(txt, encoding="utf-8")

    ip = OUT / "index.json"
    idx = json.loads(ip.read_text(encoding="utf-8")) if ip.exists() else {"latest": "", "projects": {}}
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    for p in cfg:
        key = f"{p['area']}|{p['name']}"
        rows = sorted((to_row(r, p) for r in store["rows"].values() if r["_p"] == key),
                      key=lambda x: (x["ym"], x["st"], x["f"] or 0))
        if not rows:
            continue
        # 有車位但沒拆價：用本案「有拆價」車位的平均價估算後扣除，單價才能和其他筆比較
        priced = [x["pk"] / x["pn"] for x in rows if x["pn"] > 0 and x["pk"] > 0 and "tag" not in x]
        avg_pk = round(sum(priced) / len(priced)) if priced else 0
        for x in rows:
            if x["pn"] > 0 and x["pk"] == 0 and avg_pk and x["hp"] > 0:
                x["pke"] = avg_pk * x["pn"]
                x["p"] = round((x["t"] - x["pke"]) / x["hp"], 2)
        normal = [x for x in rows if "tag" not in x]
        res = [x for x in normal if x["k"] == "re"]
        b = p["built"]
        doc = {"name": p["name"], "area": p["area"], "kind": "resale",
               "built": f"{int(b[:3]) + 1911}{b[3:5]}",
               "latest": max((x["ym"] for x in res), default=""), "rows": rows, "dist": {}}
        i = pid(p["area"], p["name"])
        f = OUT / "data" / f"{i}.json"
        t = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        if not f.exists() or f.read_text(encoding="utf-8") != t:
            f.write_text(t, encoding="utf-8")
        idx["projects"][key] = {"id": i, "n": len(normal), "sp": len(rows) - len(normal), "kind": "resale"}
        print(f"{key}：預售交屋 {len(normal) - len(res)} 筆、交屋後轉手 {len(res)} 筆、只顯示 {len(rows) - len(normal)} 筆")
    idx["projects"] = dict(sorted(idx["projects"].items()))
    t = json.dumps(idx, ensure_ascii=False, separators=(",", ":"))
    if ip.read_text(encoding="utf-8") != t:
        ip.write_text(t, encoding="utf-8")
    print(f"成屋案追蹤：本次新增 {added} 筆")


if __name__ == "__main__":
    main()
