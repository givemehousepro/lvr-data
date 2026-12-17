#!/usr/bin/env python3
"""
把內政部實價登錄查詢網站下載的 Excel（每區一檔）轉成儀表板月份檔，含扣車位坪數與車位價格。
用在開放資料還沒補齊的月份，輸出到 manual/data_YYYYMM.json。

用法：python3 scripts/import_excel.py 2026 10 檔案1.xlsx 檔案2.xlsx ...
      加 --special-only：只產生樓層成交表用的特殊交易／店面檔（manual/special_YYYYMM.json），不動月份檔
扣車位坪數 =（總價 − 車位總價）÷ 單價（官方單價本來就已扣除車位）
"""
import json, re, sys
from pathlib import Path
import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lvr_sync as L
from build_projects import special_tag, row_of

COLS = {"建物坐落": 0, "棟及號": 1, "建案名稱": 2, "交易日期": 3, "總價": 4, "單價": 5, "總面積": 6,
        "型態": 8, "樓別": 9, "交易筆棟數": 11, "格局": 12, "車位總價": 13, "解約": 16, "備註": 17}


def cell(r, k):
    v = r[COLS[k]] if COLS[k] < len(r) else None
    return "" if v is None else str(v).replace("　", " ").strip()


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return 0.0


def district(addr):
    for a in L.AREA_ORDER:
        if addr.startswith(a) or addr.startswith(a[:-1]):
            return a
    m = re.match(r"(\S+?區)", addr)
    return m.group(1) if m else ""


def to_record(r, year, month):
    d = cell(r, "交易日期").replace(" ", "")
    y, mo, dd = (d.split("/") + ["", "", ""])[:3]
    if not y.isdigit() or int(y) + 1911 != year or int(mo) != month:
        return None
    total = num(cell(r, "總價")); price = num(cell(r, "單價")); park = num(cell(r, "車位總價"))
    stack = cell(r, "交易筆棟數")
    cars = re.search(r"車[:：]\s*(\d+)", stack); blds = re.search(r"建[:：]\s*(\d+)", stack)
    floor = cell(r, "樓別").replace(" ", "")
    lay = cell(r, "格局")
    rooms = re.match(r"(\d+)房", lay)
    name = L.RULES["name_fixes"].get(cell(r, "建案名稱"), cell(r, "建案名稱"))
    house_ping = round((total - park) / price, 2) if price > 0 else 0
    return {
        "行政區": district(cell(r, "建物坐落")), "建案": name, "原始建案名": cell(r, "建案名稱"),
        "交易日期": f"{year}-{month:02d}-{int(dd):02d}" if dd.isdigit() else f"{year}-{month:02d}",
        "樓別": floor, "樓層": "一層" if floor.startswith("1/") else floor,
        "戶別": L.unit_label(cell(r, "棟及號"), int(floor.split("/")[0]) if floor.split("/")[0].isdigit() else None),
        "建物型態": cell(r, "型態"), "格局": lay, "房數": int(rooms.group(1)) if rooms else 0,
        "總價萬": round(total, 1), "車位數": int(cars.group(1)) if cars else 0, "車位總價萬": round(park),
        "權狀總坪": round(num(cell(r, "總面積")), 2), "扣車位坪": house_ping, "單價萬坪": round(price, 2),
        "交易筆棟數": f"建物{blds.group(1)}" if blds else "", "解約情形": cell(r, "解約"),
        "備註": cell(r, "備註"), "編號": f"excel-{cell(r, '建物坐落')}-{cell(r, '棟及號')}-{d}",
        "_自算單價": round(price, 2), "_歷史": True,
    }


def main():
    only_special = "--special-only" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    year, month, files = int(args[0]), int(args[1]), args[2:]
    kept, excluded, seen, special = [], {}, set(), []
    for f in files:
        rows = list(openpyxl.load_workbook(f, read_only=True, data_only=True).active.iter_rows(values_only=True))
        start = next(i for i, r in enumerate(rows) if r and r[0] == "建物坐落") + 1
        for r in rows[start:]:
            if not r or not r[0]:
                continue
            rec = to_record(r, year, month)
            if not rec or rec["編號"] in seen:
                continue
            seen.add(rec["編號"])
            st, why = L.classify(rec)
            if st == "keep":
                kept.append(rec)
            else:
                excluded[why or "待審"] = excluded.get(why or "待審", 0) + 1
                t = special_tag(rec, why) if st == "exclude" else None
                if t:
                    special.append({"行政區": rec["行政區"], "建案": rec["建案"], "row": row_of(rec), "tag": t[0], "why": t[1]})
    sp = L.MANUAL / f"special_{year}{month:02d}.json"
    sp.parent.mkdir(exist_ok=True)
    sp.write_text(json.dumps(special, ensure_ascii=False), encoding="utf-8")
    print(f"{sp.name}：特殊交易／店面 {len(special)} 筆")
    if only_special:
        return
    out = L.month_json(month, kept, year)
    p = L.MANUAL / f"data_{year}{month:02d}.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"{p.name}：保留 {len(kept)} 筆，排除 {sum(excluded.values())} 筆 {excluded}")
    for a, b in out["all_data"].items():
        print(f"  {a} {b['total']} 筆 均價 {b['avg']}")


if __name__ == "__main__":
    main()
