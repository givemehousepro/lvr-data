"""圖卡驗算：讀「圖卡上實際印出來的字」，再用原始逐筆資料獨立重算一次，兩邊對不上就擋下來。

make_cards.py 產每張圖之後呼叫 verify()；也可以單獨跑：
    python scripts/check_card.py 2026 10        # 驗算 docs/cards/ 以外、直接開 card.html 檢查
"""
import re
from collections import Counter

TOL = 0.011   # 顯示到小數 2 位，容許四捨五入差


def expected(cur, prev):
    """只用逐筆 rows 重算，不信任 data json 裡已算好的摘要欄位。"""
    rows = [r for c in cur["cards"] for r in c["rows"]]
    n = len(rows)
    avg = sum(r[1] for r in rows) / n
    rooms = Counter(m.group(0) for r in rows if (m := re.match(r"\d+房", str(r[3]))))
    room, rc = rooms.most_common(1)[0] if rooms else ("", 0)
    proj = [(c["name"], len(c["rows"]), sum(r[1] for r in c["rows"]) / len(c["rows"])) for c in cur["cards"]]
    hot = max(proj, key=lambda x: x[1])
    hi = sorted(proj, key=lambda x: -x[2])[:3]
    rest = [x for x in proj if x[0] not in {h[0] for h in hi}]
    lo = sorted(rest, key=lambda x: x[2])[:3]
    e = {"total": n, "avg": avg, "room": room, "room_pct": round(rc / n * 100), "hot": hot[0], "hot_n": hot[1],
         "hi": hi, "lo": lo, "summary": cur}
    if prev:
        pr = [r for c in prev["cards"] for r in c["rows"]]
        e["prev_total"], e["prev_avg"] = len(pr), sum(r[1] for r in pr) / len(pr)
    return e


READ_JS = """() => {
  const c = document.getElementById('card'), t = s => (c.querySelector(s)||{}).innerText || '';
  const big = [...c.querySelectorAll('.r1 .bignum .numf')].map(e => e.innerText.trim());
  const kv = [...c.querySelectorAll('.r2 .kvb .v')].map(e => e.innerText.replace(/\\s+/g,' ').trim());
  const tabs = [...c.querySelectorAll('.r3 table')].map(tb => [...tb.querySelectorAll('tr')].slice(1).map(tr => {
    const nm = tr.querySelector('.nmc'), em = nm && nm.querySelector('em');
    const name = nm ? nm.innerText.replace(em ? em.innerText : '', '').trim() : '';
    return [name, em ? parseInt(em.innerText) : null, (tr.querySelector('.pr')||{}).innerText || ''];
  }));
  return {big, kv, tabs, cmp: t('.cmpb .ln').replace(/\\s+/g,' '), pills: [...c.querySelectorAll('.cmpb .pl .numf')].map(e=>e.innerText)};
}"""


def num(s):
    return float(str(s).replace("−", "-").replace("±", "").replace("+", "").replace(",", ""))


def verify(pg, area, cur, prev):
    """回傳錯誤清單（空＝通過）與警告清單。"""
    e, d, err, warn = expected(cur, prev), pg.evaluate(READ_JS), [], []
    s = e["summary"]
    # 1. 摘要欄位本身要和逐筆重算一致（抓資料整理階段的錯）
    if s["total"] != e["total"]: err.append(f"資料檔筆數 {s['total']} ≠ 逐筆 {e['total']}")
    if abs(s["avg"] - e["avg"]) > TOL: err.append(f"資料檔均價 {s['avg']} ≠ 逐筆 {e['avg']:.2f}")
    # 2. 圖卡上印的字要和重算一致（抓圖卡程式的錯）
    if len(d["big"]) < 2: return ["讀不到均價／筆數"], warn
    if abs(num(d["big"][0]) - e["avg"]) > TOL: err.append(f"均價印 {d['big'][0]}，應為 {e['avg']:.2f}")
    if int(num(d["big"][1])) != e["total"]: err.append(f"筆數印 {d['big'][1]}，應為 {e['total']}")
    if d["kv"]:
        if not d["kv"][0].startswith(e["room"]) or f"{e['room_pct']}%" not in d["kv"][0]:
            err.append(f"熱銷格局印「{d['kv'][0]}」，應為 {e['room']} {e['room_pct']}%")
        if not d["kv"][1].startswith(e["hot"]) or str(e["hot_n"]) not in d["kv"][1]:
            err.append(f"成交之冠印「{d['kv'][1]}」，應為 {e['hot']} {e['hot_n']} 筆")
    for label, got, exp in (("最高", d["tabs"][0], e["hi"]), ("最低", d["tabs"][1], e["lo"])):
        got = [g for g in got if g[0] and g[0] != "—"]
        if len(got) != len(exp): err.append(f"{label}榜印 {len(got)} 名，應為 {len(exp)} 名")
        for i, (g, x) in enumerate(zip(got, exp)):
            if g[0] != x[0] or abs(num(g[2]) - x[2]) > TOL or (g[1] is not None and g[1] != x[1]):
                err.append(f"{label}榜第 {i+1} 名印「{g[0]} {g[2]}（{g[1]}筆）」，應為「{x[0]} {x[2]:.2f}（{x[1]}筆）」")
    # 3. 常識檢查（就算算法改錯，這幾條也一定要成立）
    hp = [num(g[2]) for g in d["tabs"][0] if g[2]]
    lp = [num(g[2]) for g in d["tabs"][1] if g[2]]
    if hp != sorted(hp, reverse=True): err.append(f"最高榜沒有由高到低：{hp}")
    if lp != sorted(lp): err.append(f"最低榜沒有由低到高：{lp}")
    if hp and lp and max(lp) > min(hp) + TOL: err.append(f"最低榜 {max(lp)} 比最高榜 {min(hp)} 還高")
    if {g[0] for g in d["tabs"][0]} & {g[0] for g in d["tabs"][1]} - {"", "—"}: err.append("同一建案同時出現在最高和最低榜")
    if any("undefined" in str(x) or "NaN" in str(x) for x in (d["big"], d["kv"], d["tabs"], d["cmp"])):
        err.append("圖卡出現 undefined／NaN")
    # 4. 月度比較
    if prev and d["pills"]:
        dn, dp = e["total"] - e["prev_total"], round(e["avg"] - e["prev_avg"], 2)
        if int(num(d["pills"][0])) != dn: err.append(f"成交增減印 {d['pills'][0]}，應為 {dn:+d}")
        if abs(abs(num(d["pills"][1])) - abs(dp)) > TOL * 2 or (dp < 0) != d["pills"][1].startswith("−"):
            err.append(f"均價增減印 {d['pills'][1]}，應為 {dp:+.2f}")
        if f"{e['prev_total']}筆／{e['prev_avg']:.2f}萬" not in d["cmp"]: err.append(f"上月數字印「{d['cmp']}」")
    # 5. 提醒（不擋，但列出來給人看）
    for g in d["tabs"][0][:1]:
        if g[1] == 1 and hp and num(g[2]) > e["avg"] * 1.3:
            warn.append(f"最高榜第一 {g[0]} 只有 1 筆，且比區域均價高 {num(g[2]) / e['avg'] * 100 - 100:.0f}%")
    if prev and e["prev_avg"] and abs(e["avg"] / e["prev_avg"] - 1) > 0.10:
        warn.append(f"均價月變動 {(e['avg'] / e['prev_avg'] - 1) * 100:+.1f}%，多半是建案組成改變，發文時注意說法")
    return err, warn


if __name__ == "__main__":
    import sys, json, http.server, socketserver, threading
    from functools import partial
    from pathlib import Path
    from urllib.parse import quote
    from playwright.sync_api import sync_playwright
    docs = Path(__file__).resolve().parent.parent / "docs"
    y, m = int(sys.argv[1]), int(sys.argv[2])
    ym, pym = f"{y}{m:02d}", (f"{y}{m - 1:02d}" if m > 1 else f"{y - 1}12")
    alld = json.loads((docs / f"data_{ym}.json").read_text(encoding="utf-8"))["all_data"]
    pf = docs / f"data_{pym}.json"
    prevd = json.loads(pf.read_text(encoding="utf-8"))["all_data"] if pf.exists() else {}
    H = type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    srv = socketserver.TCPServer(("127.0.0.1", 0), partial(H, directory=str(docs)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    bad = 0
    with sync_playwright() as p:
        pg = p.chromium.launch().new_page(viewport={"width": 1080, "height": 1350})
        pg.route("**/fonts.googleapis.com/**", lambda r: r.fulfill(body="", content_type="text/css"))
        for a, cur in alld.items():
            if cur["total"] < 5: continue
            pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/card.html?render=1&ym={ym}&area={quote(a)}")
            pg.wait_for_function("window.__ready === true", timeout=60000)
            err, warn = verify(pg, a, cur, prevd.get(a))
            bad += bool(err)
            print(("❌ " if err else "✅ ") + a, *("   ✗ " + x for x in err), *("   ⚠ " + x for x in warn), sep="\n")
    srv.shutdown()
    sys.exit(1 if bad else 0)
