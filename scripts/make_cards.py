#!/usr/bin/env python3
"""
各區圖卡（1080×1350 PNG）
樣式全部來自 docs/card.html（模板）＋ docs/card_style.json（你在編輯器調好的設定），
這支程式只負責「打開模板 → 逐區截圖」，所以編輯器看到什麼，產出就是什麼。

用法：
  python3 scripts/make_cards.py              # 最新一個已鎖定（完整）的月份；樣式與資料沒變就跳過
  python3 scripts/make_cards.py 2026 9       # 指定月份
  python3 scripts/make_cards.py 2026 9 --force
輸出：docs/cards/YYYYMM/區名_YYYYMM.png ＋ index.json
"""
import hashlib, http.server, json, socketserver, sys, threading
from functools import partial
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
AREA_ORDER = ["桃園區", "八德區", "中壢區", "平鎮區", "龜山區", "蘆竹區", "楊梅區",
              "大園區", "觀音區", "大溪區", "龍潭區", "新屋區", "復興區"]


def prev_ym(y, m):
    return (y, m - 1) if m > 1 else (y - 1, 12)


def fingerprint(y, m):
    h = hashlib.sha256()
    style = json.loads((DOCS / "card_style.json").read_text(encoding="utf-8"))
    files = ["card.html", "card_style.json", f"data_{y}{m:02d}.json", "data_%d%02d.json" % prev_ym(y, m)]
    if style.get("bg_image"):
        files.append(style["bg_image"])
    for f in files:
        p = DOCS / f
        h.update(f.encode())
        h.update(p.read_bytes() if p.exists() else b"-")
    return h.hexdigest()[:16]


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    httpd = socketserver.TCPServer(("127.0.0.1", 0), partial(Quiet, directory=str(DOCS)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    if len(args) >= 2:
        y, m = int(args[0]), int(args[1])
    else:
        done = [x for x in json.loads((DOCS / "months.json").read_text(encoding="utf-8"))["months"] if x["status"] == "完整"]
        y, m = done[-1]["year"], done[-1]["m"]
    ym = f"{y}{m:02d}"
    out = DOCS / "cards" / ym
    idx = out / "index.json"
    fp = fingerprint(y, m)
    fresh = not force and idx.exists() and json.loads(idx.read_text(encoding="utf-8")).get("fingerprint") == fp
    if "--check" in sys.argv:   # 給 Actions 用：先判斷要不要裝瀏覽器
        import os
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"need={'no' if fresh else 'yes'}\nym={ym}\n")
        print(ym, "已是最新" if fresh else "需要產圖")
        return
    if fresh:
        print(f"{ym} 圖卡已是最新，跳過")
        return
    alld = json.loads((DOCS / f"data_{ym}.json").read_text(encoding="utf-8"))["all_data"]
    pf = DOCS / ("data_%d%02d.json" % prev_ym(y, m))
    prevd = json.loads(pf.read_text(encoding="utf-8"))["all_data"] if pf.exists() else {}
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from check_card import verify
    min_n = json.loads((DOCS / "card_style.json").read_text(encoding="utf-8")).get("min_count", 5)
    areas = [a for a in AREA_ORDER if a in alld and alld[a]["total"] >= min_n]   # 筆數太少的區不產圖
    skipped = [a for a in AREA_ORDER if a in alld and alld[a]["total"] < min_n]
    if skipped:
        print("筆數少於", min_n, "不產圖：", "、".join(skipped))
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()

    httpd, port = serve()
    from playwright.sync_api import sync_playwright
    files, notes = [], []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 1350})
        import os
        fd = os.environ.get("CARD_FONT_DIR")   # 只在連不到 Google Fonts 的測試環境使用
        if fd:
            css = "".join(f"@font-face{{font-family:Oswald;font-weight:{w};src:url('https://fonts.gstatic.com/local/oswald-latin-{w}-normal.woff2')}}" for w in (500, 700))
            pg.route("**/fonts.googleapis.com/**", lambda r: r.fulfill(body=css, content_type="text/css"))
            pg.route("**/fonts.gstatic.com/local/**", lambda r: r.fulfill(path=str(Path(fd) / r.request.url.rsplit("/", 1)[1]),
                                                                          headers={"Access-Control-Allow-Origin": "*"}))
        for a in areas:
            pg.goto(f"http://127.0.0.1:{port}/card.html?render=1&ym={ym}&area={quote(a)}")
            pg.wait_for_function("window.__ready === true", timeout=60000)
            err = pg.evaluate("window.__error || ''")
            if err:
                raise SystemExit(f"{a} 產圖失敗：{err}")
            pg.wait_for_timeout(150)
            errs, warns = verify(pg, a, alld[a], prevd.get(a))
            if errs:   # 驗算不過就停，不產出、不上傳
                raise SystemExit(f"{a} 驗算不通過：\n  " + "\n  ".join(errs))
            for w in warns:
                print(f"  ⚠ {a}：{w}")
                notes.append(f"{a}：{w}")
            name = f"{len(files) + 1:02d}_{a}_{ym}.png"   # 編號＝發文順序
            pg.locator("#card").screenshot(path=str(out / name))
            files.append(name)
            print("產生", name)
        b.close()
    httpd.shutdown()

    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    import zipfile
    zname = f"戰報圖卡_{ym}.zip"
    for oz in out.glob("*.zip"):
        oz.unlink()
    with zipfile.ZipFile(out / zname, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(out / f, f)
    idx.write_text(json.dumps({"ym": ym, "generated": now, "fingerprint": fp, "files": files, "zip": zname, "warnings": notes},
                              ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
