/* Form og niveau — nederst på Rytterhistorik og i rytter-dialogen.
   Data: data/klassiker_form.json (CQ Ranking: sæsonens resultater og rangliste) og
   data/klassiker_market.json (Sporza-pris). Formtal regnes her, så datoen kan vælges. */
(function () {
  var KF = window.KF = {};
  var F = null, M = null, $ = KM.$, esc = KM.esc;
  var ST = { ref: null, sort: { key: 'f30', dir: -1 }, q: '', cats: { 1: 1, 2: 1, 3: 1, 4: 1 }, all: false };
  var DAY = 864e5, ROWS = [];

  function d2t(s) { return Date.parse(s + 'T12:00:00Z'); }
  function t2d(t) { return new Date(t).toISOString().slice(0, 10); }
  function dk(s) { var d = new Date(d2t(s)); return d.getUTCDate() + '/' + (d.getUTCMonth() + 1); }
  function short(n) {
    n = String(n).replace(/\s*\(.*?\)\s*/g, ' ').replace(/ R\.R\.$/, '').trim();
    var p = n.split(/ - | \/ /)[0];
    return p.length > 16 ? p.slice(0, 15) + '…' : p;
  }

  KF.init = function (host) {
    return Promise.all([
      fetch('data/klassiker_form.json', { cache: 'no-cache' }).then(function (r) { return r.ok ? r.json() : null; }),
      fetch('data/klassiker_market.json', { cache: 'no-cache' }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
    ]).then(function (a) {
      F = a[0]; M = a[1];
      if (!F || !F.races.length) { host.innerHTML = '<p class="note">Ingen formdata endnu.</p>'; return; }
      // Standarddato: i dag — men er der ikke kørt løb de seneste 30 dage (vinterpause), så sæsonens sidste løbsdag
      var last = F.races[F.races.length - 1].d, today = t2d(Date.now());
      ST.ref = (d2t(today) - d2t(last) > 30 * DAY) ? last : (today < last ? today : today);
      ST.offseason = ST.ref !== today;
      shell(host);
      calc(); draw();
    });
  };

  // ── Beregning ───────────────────────────────────────────────────────
  function sumPts(res, from, to) {
    var s = 0, n = 0;
    res.forEach(function (x) { var d = F.races[x[0]].d; if (d > from && d <= to) { s += x[2]; n++; } });
    return { p: s, n: n };
  }
  function pctl(list, key) {               // 0–100: andel af spillets ryttere man slår (0 point = 0)
    var v = list.map(function (o) { return o[key]; }).filter(function (x) { return x > 0; }).sort(function (a, b) { return a - b; });
    list.forEach(function (o) {
      var x = o[key];
      if (!x) { o[key + 'i'] = 0; return; }
      var lo = 0, hi = v.length; while (lo < hi) { var m = (lo + hi) >> 1; if (v[m] < x) lo = m + 1; else hi = m; }
      o[key + 'i'] = Math.round(100 * (lo + 1) / v.length);
    });
  }
  function calc() {
    var ref = ST.ref, t = d2t(ref);
    var back = function (n) { return t2d(t - n * DAY); };
    var D = KM.D, dy = String(D.data_year);
    ROWS = KM.riders.filter(function (r) { return r.cat; }).map(function (r) {
      var f = F.riders[r.id] || { res: [] };
      var res = f.res.filter(function (x) { return F.races[x[0]].d <= ref; });
      var a30 = sumPts(res, back(30), ref), a90 = sumPts(res, back(90), ref), b30 = sumPts(res, back(44), back(14));
      var lastR = res.length ? F.races[res[res.length - 1][0]].d : null;
      var cst = 0, cpt = 0;
      KM.races.forEach(function (rc, i) { var p = KM.points(r, dy, i); if (p) { cst++; cpt += p.pts; } });
      var sp = M && M.riders && M.riders[r.id] && M.riders[r.id].sporza;
      return {
        r: r, id: r.id, name: r.name, cat: r.cat, team: r.team, has: !!F.riders[r.id],
        last5: res.slice(-5).reverse(), nst: res.length,
        f30: a30.p, f90: a90.p, n30: a30.n, b30: b30.p,
        days: lastR ? Math.round((t - d2t(lastR)) / DAY) : null,
        rank: f.rank ? f.rank[0] : null, prev: f.rank ? f.rank[1] : null, cqp: f.rank ? f.rank[2] : null,
        cpt: cpt, cst: cst, cpp: cst ? Math.round(10 * cpt / cst) / 10 : null,
        price: sp ? sp.price : null
      };
    });
    pctl(ROWS, 'f30'); pctl(ROWS, 'f90'); pctl(ROWS, 'b30');
    ROWS.forEach(function (o) { o.mv = o.f30i - o.b30i; });
  }

  // ── Visning ─────────────────────────────────────────────────────────
  var COLS = [
    { k: 'name', l: 'Rytter', cls: 'l stick nm', text: 1 },
    { k: 'cat', l: 'Kat', cls: 'c', html: function (o) { return KM.kat(o.cat); } },
    { k: 'last5', l: 'Seneste 5 løb', cls: 'l', nosort: 1, html: function (o) { return o.last5.map(chip).join(' ') || '<span class="muted">—</span>'; } },
    { k: 'f30', l: 'Form 30 d', tip: 'Formtal 0–100 ud fra CQ-point de seneste 30 dage (100 = bedst blandt spillets ryttere)', html: function (o) { return bar(o.f30i, o.f30 + ' CQ-point i ' + o.n30 + ' løb'); } },
    { k: 'f90', l: 'Form 90 d', tip: 'Samme over 90 dage', html: function (o) { return bar(o.f90i, o.f90 + ' CQ-point'); } },
    { k: 'mv', l: '14 d', tip: 'Ændring i formtal (30 d) mod for 14 dage siden', html: function (o) { return arrow(o.mv); } },
    { k: 'days', l: 'Dage siden', tip: 'Dage siden seneste løb', asc: 1, html: function (o) { return o.days == null ? '<span class="muted">—</span>' : o.days > 60 ? '<span class="muted">' + o.days + '</span>' : o.days; } },
    { k: 'rank', l: 'CQ-rang', asc: 1, tip: 'CQ Ranking nu (i parentes: sidste sæson)', html: function (o) {
      if (o.rank == null) return '<span class="muted">—</span>';
      var d = o.prev ? o.prev - o.rank : 0;
      return '<b>' + o.rank + '</b> <span class="muted" style="font-size:.68rem">(' + (o.prev || '–') + ')</span>' + (o.prev && Math.abs(d) >= 10 ? ' ' + (d > 0 ? '<span class="up">▲</span>' : '<span class="down">▼</span>') : '');
    } },
    { k: 'cpt', l: 'Klassikerpoint', tip: 'Point i spillets 13 løb i ' + '{dy}', html: function (o) { return o.cst ? '<b>' + o.cpt + '</b>' : '<span class="muted">—</span>'; } },
    { k: 'cpp', l: 'pr. start', html: function (o) { return o.cpp == null ? '' : o.cpp + ' <span class="muted" style="font-size:.68rem">(' + o.cst + ')</span>'; } },
    { k: 'price', l: 'Sporza', tip: 'Pris i Sporza Wielermanager (mio.)', html: function (o) { return o.price == null ? '' : o.price; } }
  ];

  function chip(x) {
    var rc = F.races[x[0]], p = x[1];
    var cls = p === 1 ? 'pl1' : p <= 3 ? 'pl10' : p <= 10 ? 'pl10' : p <= 30 ? 'pl30' : 'pl75';
    return '<span class="fchip" title="' + esc(rc.n + ' · ' + rc.c + ' · ' + dk(rc.d) + ' · ' + x[2] + ' CQ-point' + (rc.st ? ' (samlet)' : '')) + '"><span class="' + cls + '">' + p + '</span> ' + esc(short(rc.n)) + '</span>';
  }
  function bar(v, tip) {
    var c = v >= 80 ? 'var(--accent)' : v >= 50 ? 'var(--good)' : v > 0 ? 'var(--info)' : 'transparent';
    return '<span class="fbar" title="' + esc(tip) + '"><i style="width:' + v + '%;background:' + c + '"></i><b>' + (v || '·') + '</b></span>';
  }
  function arrow(d) {
    if (d >= 10) return '<span class="up" title="+' + d + '">▲ ' + d + '</span>';
    if (d <= -10) return '<span class="down" title="' + d + '">▼ ' + (-d) + '</span>';
    return '<span class="muted" title="' + d + '">→</span>';
  }

  function shell(host) {
    host.innerHTML =
      '<div class="eyebrow" style="margin-top:28px">Hvem kører stærkt lige nu?</div>' +
      '<h2 class="sec" id="form">Form og niveau</h2>' +
      '<p class="sec-sub">Resultater fra <b>alle</b> stærke løb i sæsonen (WorldTour, ProSeries, .1-løb, grand tours og mesterskaber) via ' +
      '<a href="https://cqranking.com" target="_blank" rel="noopener">CQ Ranking</a>. <b>Formtal</b> 0–100 = hvor mange af spillets ryttere man har ' +
      'slået på CQ-point i perioden. Etapeløb tæller med samlet placering på slutdatoen. <b>Klik et navn</b> for sæsonen som tidslinje.</p>' +
      '<div class="toolbar"><label class="note">Formen pr. <input type="date" id="fRef"></label>' +
      '<span class="note" id="fNote"></span></div>' +
      '<div id="fTop" class="ftop"></div>' +
      '<div class="toolbar"><input type="search" id="fQ" placeholder="Søg rytter eller hold…"><span id="fCats"></span>' +
      '<span class="sp"></span><span class="note" id="fShown"></span></div>' +
      '<div class="scroll" style="max-height:72vh"><table class="grid" id="fTbl"></table></div>' +
      '<div class="toolbar" style="margin-top:8px"><button id="fMore" class="ghost" hidden>Vis alle</button></div>' +
      '<p class="note">Kilde: CQ Ranking, opdateret ' + esc(F.updated || '') + '. Klassikerpoint er fra ' + KM.D.data_year + ' (spillets pointskala, uden kaptajn).</p>';
    var inp = $('fRef');
    inp.value = ST.ref; inp.min = F.races[0].d; inp.max = t2d(Date.now());
    inp.addEventListener('change', function () { if (inp.value) { ST.ref = inp.value; ST.offseason = false; calc(); draw(); } });
    $('fQ').addEventListener('input', function () { ST.q = this.value.toLowerCase(); ST.all = false; draw(); });
    $('fCats').innerHTML = [1, 2, 3, 4].map(function (c) { return '<button class="chip" data-c="' + c + '" aria-pressed="true">K' + c + '</button>'; }).join(' ');
    $('fCats').querySelectorAll('.chip').forEach(function (b) {
      b.addEventListener('click', function () { var c = b.dataset.c; ST.cats[c] = ST.cats[c] ? 0 : 1; b.setAttribute('aria-pressed', !!ST.cats[c]); draw(); });
    });
    $('fMore').addEventListener('click', function () { ST.all = true; draw(); });
    COLS.forEach(function (c) { if (c.tip) c.tip = c.tip.replace('{dy}', KM.D.data_year); });
  }

  function draw() {
    $('fNote').textContent = ST.offseason ? 'Sæsonen er slut — formen vises pr. sidste løbsdag (' + dk(ST.ref) + '). Vælg en anden dato for at se formen tidligere på året.' : '';
    // I form nu: top-5 pr. kategori
    $('fTop').innerHTML = [1, 2, 3, 4].map(function (c) {
      var top = ROWS.filter(function (o) { return o.cat === c && o.f30 > 0; }).sort(function (a, b) { return b.f30 - a.f30; }).slice(0, 5);
      return '<div class="card"><div class="ftop-h">' + KM.kat(c) + ' I form nu</div>' + (top.length ? '<ol>' + top.map(function (o) {
        return '<li><a href="#" data-id="' + esc(o.id) + '">' + esc(o.name) + '</a> <span class="muted">' + o.f30 + ' p</span> ' + arrow(o.mv) + '</li>';
      }).join('') + '</ol>' : '<p class="note">Ingen løb de seneste 30 dage.</p>') + '</div>';
    }).join('');
    $('fTop').querySelectorAll('a[data-id]').forEach(function (a) { a.addEventListener('click', function (e) { e.preventDefault(); KF.open(a.dataset.id); }); });

    var rows = ROWS.filter(function (o) {
      return ST.cats[o.cat] && (!ST.q || (o.name + ' ' + (o.r.full || '') + ' ' + o.team).toLowerCase().indexOf(ST.q) !== -1);
    });
    var sc = ST.sort, c0 = COLS.find(function (c) { return c.k === sc.key; });
    rows.sort(function (a, b) {
      var x = a[sc.key], y = b[sc.key];
      if (c0 && c0.text) return sc.dir * String(x).localeCompare(String(y), 'da');
      if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1;
      return sc.dir * (x - y) || b.f30 - a.f30;
    });
    var lim = ST.all ? rows.length : 60;
    $('fShown').textContent = rows.length + ' ryttere';
    $('fMore').hidden = rows.length <= lim;
    var h = '<thead><tr>' + COLS.map(function (c) {
      return '<th class="' + (c.cls || '') + (c.nosort ? '' : ' sort') + (sc.key === c.k ? ' sorted' : '') + '" data-k="' + c.k + '"' + (c.tip ? ' title="' + esc(c.tip) + '"' : '') + '>' +
        c.l + (sc.key === c.k ? (sc.dir > 0 ? ' ▲' : ' ▼') : '') + '</th>';
    }).join('') + '</tr></thead><tbody>';
    h += rows.slice(0, lim).map(function (o) {
      return '<tr>' + COLS.map(function (c) {
        var v = c.html ? c.html(o) : esc(o[c.k] == null ? '' : o[c.k]);
        return '<td class="' + (c.cls || '') + '"' + (c.k === 'name' ? ' data-id="' + esc(o.id) + '"' : '') + '>' + v +
          (c.k === 'name' ? '<div class="muted" style="font-size:.66rem;font-weight:400">' + esc(String(o.team || '').split(' - ')[0].slice(0, 26)) + '</div>' : '') + '</td>';
      }).join('') + '</tr>';
    }).join('') + '</tbody>';
    $('fTbl').innerHTML = h;
    KM.stickHead($('fTbl'));
    $('fTbl').querySelectorAll('th.sort').forEach(function (t) {
      t.addEventListener('click', function () {
        var k = t.dataset.k, c = COLS.find(function (x) { return x.k === k; });
        if (ST.sort.key === k) ST.sort.dir = -ST.sort.dir; else ST.sort = { key: k, dir: c.text || c.asc ? 1 : -1 };
        draw();
      });
    });
    $('fTbl').querySelectorAll('td.nm').forEach(function (td) { td.addEventListener('click', function () { KF.open(td.dataset.id); }); });
  }

  KF.open = function (id) { if (KF.onOpen) KF.onOpen(KM.byId[id]); };

  // ── Tidslinje til rytter-dialogen ───────────────────────────────────
  KF.timeline = function (r) {
    if (!F || !r) return '';
    var f = F.riders[r.id];
    var o = ROWS.find(function (x) { return x.id === r.id; });
    var h = '<h4 style="margin:16px 0 6px">Sæsonen ' + F.year + ' <span class="muted" style="font-weight:400;font-size:.76rem">(CQ Ranking)</span></h4>';
    if (!f || !f.res.length) return h + '<p class="note">Ingen resultater i de løb CQ følger.</p>';
    if (o) h += '<p class="note">Form 30 d: <b>' + o.f30i + '</b> · 90 d: <b>' + o.f90i + '</b> · CQ-rang: <b>' + (o.rank || '—') + '</b>' +
      (o.prev ? ' (sidste sæson ' + o.prev + ')' : '') + ' · ' + o.nst + ' løb · pr. ' + dk(ST.ref) + '</p>';
    // Tidslinje jan–dec: prik pr. løb, højde = placering (top øverst), størrelse = CQ-point
    var W = 720, H = 120, pad = 22, y0 = Date.UTC(F.year, 0, 1), y1 = Date.UTC(F.year, 11, 31);
    var X = function (d) { return pad + (W - 2 * pad) * (d2t(d) - y0) / (y1 - y0); };
    var Yp = function (p) { return 10 + (H - 34) * Math.min(1, Math.log(p) / Math.log(100)); };
    var s = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block" role="img" aria-label="Sæsonens resultater">';
    for (var m = 0; m < 12; m++) {
      var x = X(t2d(Date.UTC(F.year, m, 1)));
      s += '<line x1="' + x + '" x2="' + x + '" y1="6" y2="' + (H - 20) + '" stroke="var(--border)" />' +
        '<text x="' + (x + 3) + '" y="' + (H - 6) + '" font-size="10" fill="var(--muted)">' + 'jfmamjjasond'[m].toUpperCase() + '</text>';
    }
    [1, 10, 100].forEach(function (p) {
      s += '<text x="2" y="' + (Yp(p) + 3) + '" font-size="9" fill="var(--muted)">' + p + '</text>';
    });
    var kl = KM.races.map(function (rc) { return rc.name; });
    if (ST.ref) s += '<line x1="' + X(ST.ref) + '" x2="' + X(ST.ref) + '" y1="4" y2="' + (H - 20) + '" stroke="var(--accent)" stroke-dasharray="3 3" />';
    f.res.forEach(function (x) {
      var rc = F.races[x[0]], p = x[1], rad = 3 + Math.min(6, Math.sqrt(x[2]) / 2.2);
      var col = p === 1 ? 'var(--accent)' : p <= 10 ? 'var(--good)' : p <= 30 ? 'var(--info)' : 'var(--muted)';
      if (rc.st) s += '<line x1="' + X(rc.s) + '" x2="' + X(rc.d) + '" y1="' + Yp(p) + '" y2="' + Yp(p) + '" stroke="' + col + '" stroke-width="2" opacity=".5" />';
      s += '<circle cx="' + X(rc.d) + '" cy="' + Yp(p) + '" r="' + rad + '" fill="' + col + '" stroke="var(--surface)"><title>' +
        esc(dk(rc.d) + ' ' + rc.n + ' (' + rc.c + '): nr. ' + p + ' · ' + x[2] + ' CQ-point') + '</title></circle>';
    });
    s += '</svg>';
    h += '<div class="card" style="padding:8px">' + s + '</div>';
    h += '<div class="scroll" style="max-height:260px;margin-top:8px"><table class="grid"><thead><tr><th class="l">Dato</th><th class="l">Løb</th><th>Klasse</th><th>Plac.</th><th>CQ-point</th></tr></thead><tbody>' +
      f.res.slice().reverse().map(function (x) {
        var rc = F.races[x[0]];
        return '<tr><td class="l">' + dk(rc.d) + '</td><td class="l">' + esc(rc.n) + (rc.st ? ' <span class="muted">(samlet)</span>' : '') + '</td><td>' + esc(rc.c) + '</td><td>' +
          KM.placeHtml(x[1]) + ' <span class="muted" style="font-size:.66rem">/' + rc.f + '</span></td><td>' + (x[2] || '') + '</td></tr>';
      }).join('') + '</tbody></table></div>';
    return h;
  };
})();
