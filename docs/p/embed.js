/* 戰神實價登錄｜文章內嵌「本案成交行情」區塊
 * 用法（Elementor 的 HTML 元件）：
 *   <div class="lvr-floor" data-a="中壢區" data-n="安彊"></div>
 *   <script src="https://givemehousepro.github.io/lvr-data/p/embed.js" async></script>
 * 可選：data-title="本案成交行情"（標題）、data-rows="2"（預設列幾筆）
 * 樣式包在 Shadow DOM 裡，不受網站主題影響；資料每月 11 日自動更新。
 */
(function () {
  if (window.__lvrEmbed) { window.__lvrEmbed.scan(); return; }
  const me = document.currentScript && document.currentScript.src;
  const BASE = me ? me.replace(/embed\.js.*$/, '') : 'https://givemehousepro.github.io/lvr-data/p/';
  const DASH = 'https://givemehouse.com/戰神實價登錄/';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const f2 = v => Number(v).toFixed(2);
  const ymT = ym => ym.slice(2, 4) + '/' + ym.slice(4);
  const money = v => Math.round(v).toLocaleString('en-US');
  const room = s => (String(s || '').match(/^\d+房/) || [s || '—'])[0];
  // 車位：有拆價就顯示價格，2 個以上顯示數量
  const park = r => !r.pn ? '' : '・車位' + (r.pn > 1 ? '×' + r.pn : '') + (r.pk > 0 ? ' ' + money(r.pk) + '萬' : r.pke ? '（未拆價，估' + money(r.pke) + '萬）' : '（未拆價）');
  let IDX = null;

  // 字型（文件層載入一次，Shadow DOM 內也吃得到）
  if (!document.querySelector('link[data-lvr-font]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.dataset.lvrFont = '1';
    l.href = 'https://fonts.googleapis.com/css2?family=Montserrat:wght@700;900&family=Noto+Sans+TC:wght@400;500;700;900&display=swap';
    document.head.appendChild(l);
  }

  const CSS = `
:host{all:initial;display:block;--y:#facc15;--ink:#111;--mut:#666;--line:#e5e5e5;--up:#e11d48;--dn:#047857}
*{box-sizing:border-box;min-width:0}
.num{font-family:Montserrat,'Noto Sans TC',sans-serif;font-weight:900;letter-spacing:-.01em}
.lvr{border:3px solid var(--ink);border-radius:10px;box-shadow:4px 4px 0 var(--ink);background:#fff;overflow:hidden;margin:8px 4px 24px 0;font:16px/1.45 'Noto Sans TC',system-ui,sans-serif;color:var(--ink);text-align:left}
.hd{background:var(--ink);color:#fff;padding:12px 16px;display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline;justify-content:space-between}
.hd h3{margin:0;font-size:20px;font-weight:900;line-height:1.3;color:#fff}
.hd h3 em{font-style:normal;color:var(--y)}
.hd span{font-size:12px;color:#ccc}
.k{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;padding:14px}
.k>div{border:2px solid var(--ink);border-radius:8px;padding:8px 10px;background:#fff}
.k>div.y{background:var(--y)}
.k span{display:block;font-size:12px;font-weight:700;color:#444}
.k b{display:block;font-size:26px;line-height:1.15;margin:2px 0}
.k b small{font-size:12px;font-family:'Noto Sans TC',sans-serif;font-weight:700;margin-left:2px}
.k p{margin:0;font-size:11.5px;color:#555}
.up{color:var(--up)}.dn{color:var(--dn)}
.r{padding:0 14px 4px}
.r h4{margin:4px 0 6px;font-size:15px;font-weight:900;display:flex;justify-content:space-between;align-items:baseline;color:var(--ink)}
.r h4 span{font-size:12px;font-weight:500;color:var(--mut)}
ol{list-style:none;margin:0;padding:0;border-top:2px solid var(--ink)}
li{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:2px 12px;align-items:center;padding:9px 2px;border-bottom:1px solid var(--line);margin:0}
.d{font-size:12px;color:var(--mut);width:42px}
.d i{display:block;font-style:normal;background:var(--up);color:#fff;font-weight:900;font-size:11px;text-align:center;border-radius:3px;margin-top:2px;width:22px}
.d i.rs{background:var(--ink);color:var(--y);width:auto;padding:0 4px}
.d i.pr{background:#e5e5e5;color:#444;width:auto;padding:0 4px}
.u b{font-size:16px;font-weight:900}
.u small{display:block;font-size:12.5px;color:#555}
.p{text-align:right}
.p b{font-size:19px;white-space:nowrap}
.p b small{font-size:10.5px;font-family:'Noto Sans TC',sans-serif;font-weight:700}
.p small{display:block;font-size:12.5px;color:#555}
.fold li.more{display:none}
.fold li.more.peek{display:grid;max-height:46px;overflow:hidden;opacity:.6;-webkit-mask-image:linear-gradient(#000,transparent);mask-image:linear-gradient(#000,transparent)}
.fold.open li.more{display:grid;max-height:none;opacity:1;-webkit-mask-image:none;mask-image:none}
.more-btn{display:block;margin:2px auto 0;min-height:44px;padding:0 16px;border:0;background:none;font:inherit;font-size:14.5px;font-weight:700;color:#444;text-decoration:underline;text-underline-offset:4px;cursor:pointer}
.rest{display:none;margin:4px 0 0;text-align:center;font-size:13.5px;color:#555}
.rest.on{display:block}
.rest a{color:var(--ink);font-weight:900;cursor:pointer}
.btn{display:flex;align-items:center;justify-content:center;width:calc(100% - 28px);margin:12px 14px 14px;min-height:52px;padding:6px 10px;border:3px solid var(--ink);border-radius:8px;background:var(--y);box-shadow:3px 3px 0 var(--ink);font:inherit;font-size:17px;font-weight:900;cursor:pointer;color:var(--ink)}
.btn .arr{font-family:Montserrat,sans-serif;font-weight:900;margin-left:10px;font-size:1.1em;line-height:1}
.btn:active{transform:translate(2px,2px);box-shadow:1px 1px 0 var(--ink)}
button:focus-visible,a:focus-visible{outline:3px solid #2563eb;outline-offset:3px}
.ft{border-top:2px solid var(--ink);padding:8px 14px;font-size:12px;color:#555;display:flex;flex-wrap:wrap;gap:4px 10px;justify-content:space-between;background:#fafafa}
.ft a{color:var(--ink);font-weight:700;text-decoration:underline}
.empty{padding:22px 18px 20px;text-align:center;color:#555}
.empty b{display:block;font-size:17px;font-weight:900;color:var(--ink);margin-bottom:4px}
.empty p{margin:0 auto 14px;font-size:14px;max-width:34em}
.go{display:inline-flex;align-items:center;min-height:44px;padding:4px 18px;border:2.5px solid var(--ink);border-radius:8px;background:#fff;box-shadow:3px 3px 0 var(--ink);color:var(--ink);font-weight:900;font-size:15px;text-decoration:none}
.go .arr{font-family:Montserrat,sans-serif;font-weight:900;margin-left:8px}
.sk{padding:14px}
.skk{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:14px}
.skk i,.sk b{display:block;height:64px;border-radius:8px;background:linear-gradient(90deg,#eee 25%,#f7f7f7 50%,#eee 75%);background-size:200% 100%;animation:shim 1.2s linear infinite}
.sk b{height:40px;margin-top:8px}
@keyframes shim{to{background-position:-200% 0}}
.ov{position:fixed;inset:0;z-index:2147483000;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center}
.sh{width:min(1000px,96vw);height:92%;background:#fff;border:3px solid var(--ink);border-radius:12px;overflow:hidden;display:flex;flex-direction:column}
.bar{background:var(--ink);display:flex;align-items:center;justify-content:center;position:relative;height:48px;flex:none;touch-action:none}
.bar i{width:60px;height:6px;border-radius:3px;background:#666}
.x{position:absolute;right:8px;top:4px;width:40px;height:40px;border:2px solid var(--y);background:transparent;color:var(--y);font-size:22px;cursor:pointer;line-height:1;padding:0}
.sh iframe{flex:1;border:0;width:100%}
/* 電腦版（區塊寬度 ≥ 760px）：每筆成交排成一行，減少中間空白 */
  .w760 .hd{padding:12px 20px}
  .w760 .k{gap:12px;padding:16px 20px}
  .w760 .k>div{padding:10px 14px}
  .w760 .r{padding:0 20px 4px}
  .w760 li{grid-template-columns:150px minmax(0,1fr) auto;gap:0 20px;padding:10px 6px}
  .w760 li:hover{background:#fffbea}
  .w760 .d{width:auto;display:flex;align-items:center;gap:8px;font-size:14px}
  .w760 .d i{margin:0}
  .w760 .u{display:flex;align-items:baseline;gap:16px}
  .w760 .u b{font-size:17px;min-width:84px}
  .w760 .u small{display:inline;font-size:14px}
  .w760 .p{display:flex;align-items:baseline;justify-content:flex-end;gap:0}
  .w760 .p b{font-size:20px;min-width:140px;text-align:right}
  .w760 .p small{display:inline;font-size:14px;min-width:110px;text-align:right}
  .w760 .fold li.more.peek{max-height:30px}
  .w760 .fold.open li.more.peek{max-height:none}
  .w760 .btn{width:auto;min-width:340px;margin:14px auto 18px;padding:6px 36px}
  .w760 .ft{padding:9px 20px}
/* 寬螢幕（≥ 980px）：左邊 4 個數字、右邊最近成交，左右並排 */
  .w980 .bd{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);grid-template-rows:auto 1fr;grid-template-areas:"k r" "b r";gap:0 4px;align-items:start;padding-top:4px;padding-bottom:12px}
  .w980 .bd .k{grid-area:k}
  .w980 .bd .r{grid-area:r}
  .w980 .bd .btn{grid-area:b;width:auto;min-width:0;margin:2px 8px 0 20px;padding:6px 12px}
  .w980 .bd .k{grid-template-columns:repeat(2,minmax(0,1fr));padding-right:8px}
  .w980 .bd .r{padding:16px 20px 4px 8px}
  .w980 li{grid-template-columns:118px minmax(0,1fr) auto;gap:0 14px}
  .w980 .u{gap:12px}
  .w980 .p b{min-width:120px}
  .w980 .p small{min-width:96px}
@media(max-width:620px){.k{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:700px){.ov{align-items:flex-end}.sh{width:100%;height:90%;border-radius:14px 14px 0 0;border-bottom:0}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}`;

  function stats(D) {
    const N = D.rows.filter(r => !r.tag);
    const avg = N.reduce((a, r) => a + r.p, 0) / N.length;
    const byM = {}; N.forEach(r => byM[r.ym] = (byM[r.ym] || 0) + 1);
    let w = 0, s = 0; Object.entries(byM).forEach(([m, c]) => { if (D.dist[m]) { s += D.dist[m] * c; w += c; } });
    const st = {}; N.filter(r => r.st && r.f).forEach(r => (st[r.st] = st[r.st] || []).push(r));
    let num = 0, den = 0, used = 0;
    Object.values(st).forEach(rs => {
      if (new Set(rs.map(r => r.f)).size < 2) return;
      const mf = rs.reduce((a, r) => a + r.f, 0) / rs.length, mp = rs.reduce((a, r) => a + r.p, 0) / rs.length;
      rs.forEach(r => { num += (r.f - mf) * (r.p - mp); den += (r.f - mf) ** 2; }); used++;
    });
    const ps = N.map(r => r.p);
    return {N, avg, distAvg: w ? s / w : null, slope: (used >= 2 && den > 0) ? num / den : null, used,
      min: Math.min(...ps), max: Math.max(...ps), months: Object.keys(byM).sort()};
  }

  // 讀 JSON：8 秒逾時，失敗自動再試一次
  async function getJSON(url) {
    for (let i = 0; i < 2; i++) {
      try {
        const ac = window.AbortController ? new AbortController() : null;
        const t = ac && setTimeout(() => ac.abort(), 8000);
        const r = await fetch(url, {cache: 'no-cache', signal: ac && ac.signal});
        clearTimeout(t);
        if (r.ok) return await r.json();
      } catch (_) {}
      await new Promise(res => setTimeout(res, 1500));
    }
    throw new Error('load');
  }

  // 回傳 {D}：有資料；{none:true}：查無此案；丟出錯誤：連線失敗
  async function getData(area, name) {
    IDX = IDX || getJSON(BASE + 'index.json');
    let idx;
    try { idx = await IDX; } catch (e) { IDX = null; throw e; }
    const key = area ? area + '|' + name : Object.keys(idx.projects).find(k => k.split('|')[1] === name);
    const it = key && idx.projects[key];
    if (!it) return {none: true};
    return {D: await getJSON(BASE + 'data/' + it.id + '.json')};
  }

  function openSheet(root, area, name, from) {
    const ov = document.createElement('div');
    ov.className = 'ov';
    ov.innerHTML = `<div class="sh" role="dialog" aria-modal="true" aria-label="${esc(name)} 樓層成交表"><div class="bar"><i></i><button class="x" type="button" aria-label="關閉">✕</button></div><iframe title="樓層成交表" src="${BASE}?${new URLSearchParams({n: name, a: area})}"></iframe></div>`;
    const y = window.scrollY, de = document.documentElement, bd = document.body;
    const old = [de.style.overflow, bd.style.overflow];
    de.style.overflow = 'hidden'; bd.style.overflow = 'hidden';
    const close = () => {
      ov.remove(); de.style.overflow = old[0]; bd.style.overflow = old[1];
      window.scrollTo(0, y);
      removeEventListener('message', msg); removeEventListener('keydown', key);
      try { from.focus({preventScroll: true}); } catch (_) {}
    };
    const msg = e => { if (e.data && e.data.lvr === 'close') close(); };
    const key = e => { if (e.key === 'Escape') close(); };
    ov.addEventListener('click', e => { if (e.target === ov) close(); });
    ov.querySelector('.x').onclick = close;
    // 手機：在黑色把手往下拉可關閉
    const bar = ov.querySelector('.bar'), sh = ov.querySelector('.sh'); let sy = null;
    bar.addEventListener('touchstart', e => { sy = e.touches[0].clientY; }, {passive: true});
    bar.addEventListener('touchmove', e => { if (sy !== null) { const dy = Math.max(0, e.touches[0].clientY - sy); sh.style.transform = `translateY(${dy}px)`; } }, {passive: true});
    bar.addEventListener('touchend', e => { const dy = e.changedTouches[0].clientY - (sy || 0); sy = null; if (dy > 90) close(); else sh.style.transform = ''; });
    addEventListener('message', msg); addEventListener('keydown', key);
    root.appendChild(ov); ov.querySelector('.x').focus({preventScroll: true});
  }

  async function mount(host) {
    if (host.__lvr) return; host.__lvr = 1;
    const area = (host.dataset.a || '').trim(), name = (host.dataset.n || '').trim();
    const title = host.dataset.title || '本案成交行情';
    const show = Math.max(1, parseInt(host.dataset.rows, 10) || 2), MAX = 10;
    const root = host.attachShadow ? host.attachShadow({mode: 'open'}) : host;
    const head = `<div class="hd"><h3><em>${esc(name)}</em>　${esc(title)}</h3></div>`;
    root.innerHTML = `<style>${CSS}</style><div class="lvr">${head}<div class="sk" aria-label="成交資料載入中"><div class="skk"><i></i><i></i><i></i><i></i></div><b></b><b></b></div></div>`;
    let D = null, state = 'ok';
    try { const res = name ? await getData(area, name) : {none: true}; if (res.none) state = 'none'; else D = res.D; } catch (_) { state = 'err'; }
    const box = root.querySelector('.lvr');
    // 依區塊實際寬度切換電腦版排版（不用 CSS container query，避免 Elementor 彈性容器把高度撐大）
    const fit = () => { const w = host.getBoundingClientRect().width; box.classList.toggle('w760', w >= 760); box.classList.toggle('w980', w >= 980); };
    fit(); if (window.ResizeObserver) new ResizeObserver(fit).observe(host); else addEventListener('resize', fit);
    if (state === 'ok' && (!D || !D.rows || !D.rows.some(r => !r.tag))) state = 'none';
    if (state !== 'ok') {
      const msg = state === 'none'
        ? `<b>本案實價登錄尚未公布</b><p>預售屋成交後，通常要 1～2 個月才會登錄公布；公布後這裡會自動出現每一筆成交。</p>`
        : `<b>成交資料暫時無法載入</b><p>可能是網路不穩，請稍後重新整理，或直接到戰神實價登錄查看。</p>`;
      box.innerHTML = `${head}<div class="empty">${msg}<a class="go" href="${DASH}" target="_blank" rel="noopener">看全區預售行情<span class="arr">→</span></a></div>`;
      return;
    }
    const RESALE = D.kind === 'resale';
    const ALLN = D.rows.filter(r => !r.tag), RS = ALLN.filter(r => r.k === 're');
    const X = stats(RESALE ? {rows: D.rows.filter(r => r.k !== 're'), dist: {}} : D), d = X.distAvg ? (X.avg / X.distAvg - 1) * 100 : null;
    const reAvg = RS.length ? RS.reduce((a, r) => a + r.p, 0) / RS.length : null;
    const ymS = m => m.slice(0, 4) + '/' + (+m.slice(4));
    const ar = D.area || area;
    const recent = ALLN.slice().sort((a, b) => b.ym.localeCompare(a.ym)).slice(0, MAX);
    const span = X.months.length > 1 ? `${ymT(X.months[0])}～${ymT(X.months[X.months.length - 1])}` : ymT(X.months[0]);
    const fold = recent.length > show;
    box.innerHTML = `
      <div class="hd"><h3><em>${esc(D.name)}</em>　${esc(title)}</h3><span>${RESALE ? `${ymS(D.built)} 完工｜預售成交＋交屋後轉手｜自動更新` : `成交期間 ${span}｜每月 11 日自動更新`}</span></div>
      <div class="bd"><div class="k">${RESALE ? `
        <div class="y"><span>預售成交</span><b class="num">${X.N.length}<small>筆</small></b><p>${ymT(X.months[0])}～${ymT(X.months[X.months.length - 1])} 簽約</p></div>
        <div><span>預售均價</span><b class="num">${f2(X.avg)}<small>萬/坪</small></b><p>${f2(X.min)}～${f2(X.max)}</p></div>
        <div><span>交屋後轉手</span>${RS.length ? `<b class="num">${f2(reAvg)}<small>萬/坪</small></b><p>${RS.length < 3 ? `目前 ${RS.length} 筆，樣本少參考就好` : `${RS.length} 筆，比預售 ${reAvg >= X.avg ? '+' : '−'}${Math.abs((reAvg / X.avg - 1) * 100).toFixed(1)}%`}</p>` : '<b style="font-size:18px;padding:5px 0">尚無轉手</b><p>有轉手成交會自動出現</p>'}</div>` : `
        <div class="y"><span>累積成交</span><b class="num">${X.N.length}<small>筆</small></b><p>${D.rows.length > X.N.length ? `另有 ${D.rows.length - X.N.length} 筆特殊交易未計入` : '已排除特殊交易'}</p></div>
        <div><span>成交均價</span><b class="num">${f2(X.avg)}<small>萬/坪</small></b><p>${f2(X.min)}～${f2(X.max)}</p></div>
        <div><span>比${esc(ar)}均價</span><b class="num ${d === null ? '' : d >= 0 ? 'up' : 'dn'}">${d === null ? '—' : (d >= 0 ? '+' : '−') + Math.abs(d).toFixed(1) + '%'}</b><p>${d === null ? '無區域資料' : '同期區域均價 ' + f2(X.distAvg)}</p></div>`}
        <div><span>每升一層</span>${X.slope === null ? '<b style="font-size:18px;padding:5px 0">資料累積中</b><p>同戶別需 2 層以上成交</p>' : `<b class="num">${X.slope >= 0 ? '+' : '−'}${Math.abs(X.slope).toFixed(2)}<small>萬/坪</small></b><p>依 ${X.used} 個戶別計算</p>`}</div>
      </div>
      <div class="r">
        <h4>最近成交 <span>單價｜總價（含車位）</span></h4>
        <div class="lw${fold ? ' fold' : ''}"><ol>${recent.map((r, i) => `<li class="${i >= show ? 'more' + (i === show ? ' peek' : '') : ''}">
          <div class="d">${ymT(r.ym)}${RESALE ? (r.k === 're' ? '<i class="rs">轉手</i>' : '<i class="pr">預售</i>') : r.ym === D.latest ? '<i>新</i>' : ''}</div>
          <div class="u"><b>${esc(r.u || (r.f ? r.f + 'F' : '—'))}</b><small>${esc(room(r.lay))}・${Math.floor(r.hp || r.ap)} 坪${park(r)}</small></div>
          <div class="p"><b class="num">${f2(r.p)}<small> 萬/坪</small></b><small>${money(r.t)} 萬</small></div>
        </li>`).join('')}</ol>${fold ? '<button class="more-btn" type="button" aria-expanded="false">看更多成交 ▼</button>' : ''}</div>
        ${X.N.length > MAX ? `<p class="rest">還有 ${X.N.length - MAX} 筆 → <a role="button" tabindex="0" data-open>看完整樓層成交表</a></p>` : ''}
      </div>
      <button class="btn" type="button" data-open>看完整樓層成交表<span class="arr">→</span></button></div>
      <div class="ft"><span>資料來源：內政部實價登錄</span><a href="${DASH}" target="_blank" rel="noopener">看全區行情 → 戰神實價登錄</a></div>`;
    box.querySelectorAll('[data-open]').forEach(b => {
      b.addEventListener('click', e => { e.preventDefault(); openSheet(root, ar, D.name, b); });
      b.addEventListener('keydown', e => { if (e.key === 'Enter' && b.tagName === 'A') { e.preventDefault(); openSheet(root, ar, D.name, b); } });
    });
    const mb = box.querySelector('.more-btn');
    if (mb) mb.onclick = () => {
      const w = box.querySelector('.lw'), open = w.classList.toggle('open');
      mb.setAttribute('aria-expanded', open); mb.textContent = open ? '收合 ▲' : '看更多成交 ▼';
      const rest = box.querySelector('.rest'); if (rest) rest.classList.toggle('on', open);
      if (!open) w.scrollIntoView({block: 'nearest'});
    };
  }

  function scan() { document.querySelectorAll('.lvr-floor').forEach(mount); }
  window.__lvrEmbed = {scan};
  scan();
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', scan);
  window.addEventListener('load', scan);
})();
