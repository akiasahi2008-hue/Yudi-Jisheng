/**
 * 『輿地紀勝』南宋東南十六路天下輿図 インタラクティブ歴史GISコントローラ
 *
 * - 十六路・197府州軍監（行在所／存巻／残簡／全闕）の政区図
 * - 十二子目（府州沿革・県沿革・風俗形勝・景物上下・古跡・官吏・人物・仙釋・碑記・詩・四六）の分布比較
 * - 缺巻31巻（＋残簡1巻〔卷50濠州〕＝目録上欠32巻）・岑建功『補闕』逸文70段（69府州割当）の可視化
 * - 現代語訳（日本語・AI生成）＋「▶原文を見る」トグル付き原文全文（約176万字）の遅延読込
 * - 府州別タブ表示・原文全文検索
 */
(function () {
  'use strict';

  const ASSET_VER = '20261229c';
  const RAD_TO_DEG = 180 / Math.PI;
  const DEG_TO_RAD = Math.PI / 180;

  const SECTION_KEYS = ['府州沿革', '縣沿革', '風俗形勝', '景物上', '景物下', '古跡', '官吏', '人物', '仙釋', '碑記', '詩', '四六'];
  const MAP_BOUNDS = { west: 100.2, east: 123.4, south: 17.2, north: 35.6 };
  const KM_PER_SONG_LI = 0.3721;
  const BUBBLE_STOPS = [
    [0.0, [243, 217, 164]],
    [0.35, [230, 161, 92]],
    [0.7, [201, 105, 58]],
    [1.0, [143, 45, 22]],
  ];

  function escHtml(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function fmtNum(n) {
    if (n == null || isNaN(n)) return '—';
    return Number(n).toLocaleString('ja-JP');
  }

  function normalizeSearchText(str) {
    const api = window.TaipingSearchNorm || window.YudiSearchNorm;
    if (api && typeof api.normalize === 'function') return api.normalize(str);
    const s = String(str == null ? '' : str);
    const base = typeof s.normalize === 'function' ? s.normalize('NFKC') : s;
    return base.toLowerCase();
  }

  function bubbleColor(t) {
    const x = Math.max(0, Math.min(1, t));
    for (let i = 0; i < BUBBLE_STOPS.length - 1; i++) {
      const [t0, c0] = BUBBLE_STOPS[i];
      const [t1, c1] = BUBBLE_STOPS[i + 1];
      if (x <= t1) {
        const f = (x - t0) / (t1 - t0 || 1);
        const r = Math.round(c0[0] + (c1[0] - c0[0]) * f);
        const g = Math.round(c0[1] + (c1[1] - c0[1]) * f);
        const b = Math.round(c0[2] + (c1[2] - c0[2]) * f);
        return `rgb(${r},${g},${b})`;
      }
    }
    return 'rgb(143,45,22)';
  }

  class MercatorProjector {
    constructor(width, height, bounds) {
      this.width = width;
      this.height = height;
      this.bounds = bounds;
      const spanLng = bounds.east - bounds.west;
      const spanLat = (this._latToMerc(bounds.north) - this._latToMerc(bounds.south)) * RAD_TO_DEG;
      this.scale = Math.min(width / spanLng, height / spanLat);
      this.padX = (width - spanLng * this.scale) * 0.5;
      this.padY = (height - spanLat * this.scale) * 0.5;
      this.northMerc = this._latToMerc(bounds.north);
    }

    _latToMerc(lat) {
      const clamped = Math.max(-80, Math.min(80, lat));
      return Math.log(Math.tan(Math.PI * 0.25 + clamped * DEG_TO_RAD * 0.5));
    }

    toScreen(lng, lat) {
      const x = (lng - this.bounds.west) * this.scale + this.padX;
      const y = (this.northMerc - this._latToMerc(lat)) * RAD_TO_DEG * this.scale + this.padY;
      return [x, y];
    }

    ringToSvgPath(ring) {
      if (!ring || !ring.length) return '';
      let out = '';
      for (let i = 0; i < ring.length; i++) {
        const [px, py] = this.toScreen(ring[i][0], ring[i][1]);
        out += (i === 0 ? 'M' : 'L') + px.toFixed(2) + ' ' + py.toFixed(2);
      }
      return out + 'Z';
    }

    lineToSvgPath(line) {
      if (!line || line.length < 2) return '';
      let out = '';
      for (let i = 0; i < line.length; i++) {
        const [px, py] = this.toScreen(line[i][0], line[i][1]);
        out += (i === 0 ? 'M' : 'L') + px.toFixed(2) + ' ' + py.toFixed(2);
      }
      return out;
    }
  }

  class YudiAtlasApp {
    constructor() {
      this.data = window.YUDI_ATLAS_DATA;
      if (!this.data) throw new Error('YUDI_ATLAS_DATA not loaded');
      this.projector = new MercatorProjector(1000, 700, MAP_BOUNDS);

      this.camera = { x: 0, y: 0, k: 1.0 };
      this.fontScale = 1.0;
      this.activeDaoId = 'ALL';
      this.displayMode = 'polity'; // 'polity' | 'sections' | 'theme' | 'missing'
      this.activeSectionKey = 'ALL';
      this.activeThemeId = null;
      this.geoLayers = window.YUDI_GEO_LAYERS || null;
      this.themes = (window.YUDI_THEMES && window.YUDI_THEMES.themes) || [];
      this.themeById = new Map();
      this.routeByKey = new Map();
      this._activeRouteKey = null;
      this.selectedPref = null;
      this._activeCardTab = null;
      this._requestedTab = null;
      this._cardExpanded = false;

      this.prefById = new Map();
      this.prefByName = new Map();
      this.daoById = new Map();

      this.textsLoaded = false;
      this._loadingTextsScript = false;
      this.jaLoaded = false;
      this._loadingJaScript = false;
      this.jaLoadFailed = false;
      this.jaMeta = null;
      this._hoveredEl = null;
      this._rafCamera = 0;
      this._movingTimer = 0;
      this._viewportRect = null;

      this._indexData();
      this._cacheDom();
      this._indexGeoData();
      this._initBaseMap();
      this._initGeoOverlays();
      this._initDaoDock();
      this._initSectionBar();
      this._initThemeBar();
      this._bindEvents();
      this._syncStaticLayers();
      this.renderAll();
      this.updateSidePane();

      // 原文バンドル（約5.5MB）は初期描画後にアイドル読込
      requestAnimationFrame(() => {
        setTimeout(() => this._loadTextsAsync(), 700);
      });
    }

    /* ------------------------------------------------------------------ */
    /* データ索引                                                          */
    /* ------------------------------------------------------------------ */
    _indexData() {
      for (const d of this.data.daos) {
        let pathD = '';
        for (const r of d.rings || []) pathD += this.projector.ringToSvgPath(r);
        d._pathD = pathD;
        if (d.anchor) {
          const [ax, ay] = this.projector.toScreen(d.anchor[0], d.anchor[1]);
          d._ax = ax;
          d._ay = ay;
        }
        this.daoById.set(d.id, d);
      }
      for (const p of this.data.prefectures) {
        let [sx, sy] = this.projector.toScreen(p.coord[0], p.coord[1]);
        // 行在所 [120.14, 30.23] と臨安府 [120.16, 30.25] は近接するため、低ズームでも重ならないよう表示アンカーを北西へずらす
        if (p.id === '行在所') {
          sx -= 14;
          sy -= 10;
        }
        p._sx = sx;
        p._sy = sy;
        p._sections = null;
        p._buque = null;
        p._jaSections = null;
        p._jaBuque = null;
        p._normSec = null;
        p._normBq = null;
        this.prefById.set(p.id, p);
        this.prefByName.set(p.name, p);
      }
      // 別名索引（既存名を優先）
      for (const p of this.data.prefectures) {
        for (const a of p.aliases || []) {
          if (!this.prefByName.has(a)) this.prefByName.set(a, p);
        }
      }
    }

    _inScope(p) {
      return this.activeDaoId === 'ALL' || p.dao_id === this.activeDaoId;
    }

    /* ------------------------------------------------------------------ */
    /* 原文・現代語訳バンドルの遅延読込                                    */
    /* ------------------------------------------------------------------ */
    _loadTextsAsync() {
      this._loadOriginalAsync();
      this._loadJaAsync();
    }

    _loadOriginalAsync() {
      if (this.textsLoaded || this._loadingTextsScript) return;
      if (window.YUDI_ATLAS_TEXTS) {
        this.hydrateTexts(window.YUDI_ATLAS_TEXTS);
        return;
      }
      this._loadingTextsScript = true;
      const s = document.createElement('script');
      s.src = `js/yudi_atlas_texts.js?v=${ASSET_VER}`;
      s.async = true;
      s.onload = () => {
        this._loadingTextsScript = false;
        this.hydrateTexts(window.YUDI_ATLAS_TEXTS || { texts: {} });
      };
      s.onerror = () => {
        this._loadingTextsScript = false;
        this.hydrateTexts({ texts: {} });
      };
      document.body.appendChild(s);
    }

    _loadJaAsync() {
      if (this.jaLoaded || this._loadingJaScript) return;
      if (window.YUDI_ATLAS_JA) {
        this.hydrateJa(window.YUDI_ATLAS_JA);
        return;
      }
      this._loadingJaScript = true;
      const s = document.createElement('script');
      s.src = `js/yudi_atlas_ja.js?v=${ASSET_VER}`;
      s.async = true;
      s.onload = () => {
        this._loadingJaScript = false;
        this.hydrateJa(window.YUDI_ATLAS_JA || { texts: {} });
      };
      s.onerror = () => {
        this._loadingJaScript = false;
        this.jaLoadFailed = true;
        this.hydrateJa({ texts: {} });
      };
      document.body.appendChild(s);
    }

    hydrateTexts(bundle) {
      if (!bundle || this.textsLoaded) return;
      const texts = bundle.texts || {};
      for (const p of this.data.prefectures) {
        const tp = texts[p.id];
        p._sections = (tp && tp.sections) || {};
        p._buque = (tp && tp.buque) || [];
      }
      this.textsLoaded = true;
      this._onTextsLoaded();
    }

    hydrateJa(bundle) {
      if (this.jaLoaded) return;
      const texts = (bundle && bundle.texts) || {};
      for (const p of this.data.prefectures) {
        const tp = texts[p.id];
        p._jaSections = (tp && tp.sections) || {};
        p._jaBuque = (tp && tp.buque) || [];
      }
      this.jaMeta = (bundle && bundle.meta) || null;
      this.jaLoaded = true;
      this._onJaLoaded();
    }

    _onTextsLoaded() {
      if (this.selectedPref && !this.genCard.classList.contains('is-hidden')) {
        this._renderCard(this.selectedPref);
      }
      const inp = document.getElementById('inp-map-search');
      if (inp && inp.value.trim() && document.activeElement === inp) {
        this._runSearch(inp.value.trim(), this.resList);
      }
    }

    _onJaLoaded() {
      const guide = document.getElementById('gesture-guide');
      if (guide) {
        guide.textContent = 'ホイールで拡大縮小 · 府州クリックで十二子目現代語訳・原文・補闕逸文・缺巻情報を表示 · 検索ボックスで原文全文（約176万字）も検索可能';
      }
      if (this.selectedPref && !this.genCard.classList.contains('is-hidden')) {
        this._renderCard(this.selectedPref);
      }
    }

    /* ------------------------------------------------------------------ */
    /* DOM キャッシュ・基盤レイヤー                                        */
    /* ------------------------------------------------------------------ */
    _cacheDom() {
      this.viewportFrame = document.getElementById('viewport-frame');
      this.svg = document.getElementById('atlas-svg');
      this.cameraRig = document.getElementById('camera-rig');
      this.grpTerrain = document.getElementById('grp-terrain');
      this.grpProvinces = document.getElementById('grp-provinces');
      this.grpProvNames = document.getElementById('grp-prov-names');
      this.grpRivers = document.getElementById('grp-rivers');
      this.grpRanges = document.getElementById('grp-ranges');
      this.grpRoutes = document.getElementById('grp-routes');
      this.grpPersonRoutes = document.getElementById('grp-person-routes');
      this.grpGeoLabels = document.getElementById('grp-geo-labels');
      this.grpDaos = document.getElementById('grp-daos');
      this.grpPrefectures = document.getElementById('grp-prefectures');
      this.grpMissing = document.getElementById('grp-missing');
      this.grpBuque = document.getElementById('grp-buque');
      this.grpSettlements = document.getElementById('grp-settlements');
      this.grpActiveRays = document.getElementById('grp-active-rays');
      this.themeBar = document.getElementById('theme-bar');

      this.hoverTip = document.getElementById('hover-tip');
      this.genCard = document.getElementById('genealogy-card');
      this.genKicker = document.getElementById('txt-genealogy-kicker');
      this.genHeading = document.getElementById('genealogy-heading');
      this.genSub = document.getElementById('genealogy-sub');
      this.genBody = document.getElementById('genealogy-body');
      this.resList = document.getElementById('map-search-results');

      this.chkDaos = document.getElementById('chk-daos');
      this.chkPrefectures = document.getElementById('chk-prefectures');
      this.chkSettlements = document.getElementById('chk-settlements');
      this.chkMissing = document.getElementById('chk-missing');
      this.chkBuque = document.getElementById('chk-buque');
      this.chkTerrain = document.getElementById('chk-terrain');
      this.chkHydro = document.getElementById('chk-hydro');
      this.chkRanges = document.getElementById('chk-ranges');
      this.chkRoutes = document.getElementById('chk-routes');
      this.chkPersonRoutes = document.getElementById('chk-person-routes');
      this.chkGeoLabels = document.getElementById('chk-geo-labels');
      this.chkProvinces = document.getElementById('chk-provinces');
      this.chkProvNames = document.getElementById('chk-prov-names');
    }

    _initBaseMap() {
      // 1. 現代省界
      const provs = window.PROVINCE_OUTLINES || [];
      let provCasings = '';
      let provPaths = '';
      let provLabels = '';
      for (const p of provs) {
        let d = '';
        // PROVINCE_OUTLINES の rings は [ポリゴン[[ring点...],...], ...] の入れ子
        const walk = (arr) => {
          for (const el of arr || []) {
            if (!el || !el.length) continue;
            if (typeof el[0][0] === 'number') d += this.projector.ringToSvgPath(el);
            else walk(el);
          }
        };
        walk(p.rings);
        if (d) {
          provCasings += `<path class="province-path-casing" d="${d}" fill="none" stroke="rgba(54,44,34,0.38)" stroke-width="2.6" stroke-dasharray="5 3" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`;
          provPaths += `<path class="province-path" d="${d}" fill="none" stroke="rgba(255,255,255,0.96)" stroke-width="1.45" stroke-dasharray="5 3" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`;
        }
        if (p.hub) {
          const [hx, hy] = this.projector.toScreen(p.hub[0], p.hub[1]);
          provLabels += `<g transform="translate(${hx.toFixed(1)},${hy.toFixed(1)})" pointer-events="none"><g class="inv-scale"><text x="0" y="0" text-anchor="middle" font-size="9.5" fill="rgba(90,80,70,0.45)">${escHtml(p.title)}</text></g></g>`;
        }
      }
      this.grpProvinces.innerHTML = provCasings + provPaths;
      this.grpProvNames.innerHTML = provLabels;

      // 2. 南宋期（1220年頃）の水系
      const hydro = window.HYDRO_DATA;
      let hHtml = '';
      if (hydro) {
        const yr = 1220;
        for (const l of hydro.lakes || []) {
          if ((l.appear != null && yr < l.appear) || (l.vanish != null && yr >= l.vanish)) continue;
          let d = '';
          for (const r of l.rings || []) d += this.projector.ringToSvgPath(r);
          if (d) {
            hHtml += `<path d="${d}" fill="rgba(116,162,178,0.42)" stroke="rgba(75,126,145,0.55)" stroke-width="0.5" vector-effect="non-scaling-stroke"/>`;
          }
        }
        for (const r of hydro.rivers || []) {
          if ((r.appear != null && yr < r.appear) || (r.vanish != null && yr >= r.vanish)) continue;
          let d = '';
          for (const ln of r.lines || []) d += this.projector.lineToSvgPath(ln);
          if (d) {
            const sw = r.rank === 1 ? 1.35 : 0.8;
            const op = r.rank === 1 ? 0.68 : 0.45;
            hHtml += `<path d="${d}" fill="none" stroke="rgba(68,122,148,${op})" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>`;
          }
        }
      }
      // 歴史的水系の補完（桂江・靈渠など）
      for (const r of (this.geoLayers && this.geoLayers.riverLines) || []) {
        let d = '';
        for (const ln of r.lines || []) d += this.projector.lineToSvgPath(ln);
        if (!d) continue;
        const sw = r.rank === 1 ? 1.55 : 1.0;
        const op = r.rank === 1 ? 0.76 : 0.58;
        hHtml += `<path class="hydro-river rank-major curated-river" data-river-id="${escHtml(r.id)}" d="${d}" fill="none" stroke="rgba(48,114,146,${op})" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>`;
      }
      this.grpRivers.innerHTML = hHtml;
    }

    _indexGeoData() {
      this.themeById.clear();
      for (const t of this.themes) this.themeById.set(t.id, t);
      if (!this.activeThemeId && this.themes.length) this.activeThemeId = this.themes[0].id;
      this.routeByKey.clear();
      const geo = this.geoLayers;
      if (!geo) return;
      const add = (arr, group) => {
        for (const r of arr || []) {
          if (!r || !r.id) continue;
          this.routeByKey.set(r.id, Object.assign({ group }, r, { kind: r.kind || group }));
        }
      };
      add(geo.canalRoutes, 'canal');
      add(geo.roadRoutes, 'road');
      add(geo.seaRoutes, 'sea');
      add(geo.personRoutes, 'person');
    }

    _initGeoOverlays() {
      const geo = this.geoLayers;
      if (!geo) return;
      // 山脈・五嶺の稜線
      let rHtml = '';
      for (const rg of geo.ranges || []) {
        let d = '';
        for (const ln of rg.lines || []) d += this.projector.lineToSvgPath(ln);
        if (!d) continue;
        const isMajor = rg.rank === 'major';
        const dash = rg.group === '五嶺' ? '4 2.2' : 'none';
        rHtml += `<path class="range-ridge${isMajor ? ' is-major' : ''}" d="${d}" fill="none" stroke="rgba(112,84,52,${isMajor ? 0.62 : 0.46})" stroke-width="${isMajor ? 1.7 : 1.05}" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="${dash}" vector-effect="non-scaling-stroke"/>`;
      }
      this.grpRanges.innerHTML = rHtml;
      this._renderRoutes();
      this._renderGeoLabels();
    }

    _renderRoutes() {
      const geo = this.geoLayers;
      if (!geo) return;
      const routes = [];
      // 官道を下層に、主要幹線の大運河・海路を上層に描き、重複区間でも幹線をクリックしやすくする
      for (const r of geo.roadRoutes || []) routes.push({ r, g: 'road' });
      for (const r of geo.seaRoutes || []) routes.push({ r, g: 'sea' });
      for (const r of geo.canalRoutes || []) routes.push({ r, g: 'canal' });
      let html = '';
      for (const { r, g } of routes) {
        const pts = (r.points || []).map((p) => p.coord);
        const d = this.projector.lineToSvgPath(pts);
        if (!d) continue;
        const isActive = this._activeRouteKey === r.id;
        const stroke =
          g === 'canal' ? 'rgba(38,100,132,0.82)' : g === 'road' ? 'rgba(122,86,48,0.62)' : 'rgba(30,104,134,0.72)';
        const width = isActive ? 3.0 : g === 'canal' ? 2.2 : g === 'sea' ? 1.9 : 1.25;
        const dash = g === 'canal' ? '' : g === 'sea' ? ' stroke-dasharray="6 3.5"' : ' stroke-dasharray="2.2 2.2"';
        html += `<path class="geo-route route-${g}${isActive ? ' is-active' : ''}" data-route-key="${escHtml(r.id)}" d="${d}" fill="none" stroke="${stroke}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round"${dash} vector-effect="non-scaling-stroke"/>`;
        html += `<path class="geo-route-hit" data-route-key="${escHtml(r.id)}" d="${d}" fill="none" stroke="transparent" stroke-width="12" stroke-linecap="round" vector-effect="non-scaling-stroke" pointer-events="stroke"/>`;
        for (const pt of r.points || []) {
          const [x, y] = this.projector.toScreen(pt.coord[0], pt.coord[1]);
          html += `<circle class="route-stop route-${g}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${g === 'canal' ? 2.3 : 1.8}" fill="#fbf8f1" stroke="${stroke}" stroke-width="1.1" pointer-events="none"/>`;
        }
        let lc = r.label_coord;
        if (!lc && r.points && r.points.length) lc = r.points[Math.floor(r.points.length / 2)].coord;
        if (lc) {
          const [lx, ly] = this.projector.toScreen(lc[0], lc[1]);
          const rot = r.label_rot || 0;
          html += `<g transform="translate(${lx.toFixed(1)},${ly.toFixed(1)}) rotate(${rot})" pointer-events="none"><g class="inv-scale"><text class="route-label route-${g}" text-anchor="middle" font-size="${g === 'canal' ? 8.6 : 7.8}">${escHtml(r.short_label || r.label || r.name)}</text></g></g>`;
        }
      }
      this.grpRoutes.innerHTML = html;

      // 人物足跡ルート
      let pHtml = '';
      for (const r of geo.personRoutes || []) {
        const pts = (r.points || []).map((p) => p.coord);
        const d = this.projector.lineToSvgPath(pts);
        if (!d) continue;
        const color = r.color || '#b5452f';
        const isActive = this._activeRouteKey === r.id;
        pHtml += `<path class="geo-route route-person${isActive ? ' is-active' : ''}" data-route-key="${escHtml(r.id)}" d="${d}" fill="none" stroke="${escHtml(color)}" stroke-width="${isActive ? 2.8 : 2.0}" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="5 3" vector-effect="non-scaling-stroke"/>`;
        pHtml += `<path class="geo-route-hit" data-route-key="${escHtml(r.id)}" d="${d}" fill="none" stroke="transparent" stroke-width="12" stroke-linecap="round" vector-effect="non-scaling-stroke" pointer-events="stroke"/>`;
        for (const pt of r.points || []) {
          const [x, y] = this.projector.toScreen(pt.coord[0], pt.coord[1]);
          pHtml += `<circle class="person-stop" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2.6" fill="${escHtml(color)}" fill-opacity="0.92" stroke="#fff" stroke-width="1" pointer-events="none"/>`;
        }
        let lc = r.label_coord;
        if (!lc && r.points && r.points.length) lc = r.points[Math.floor(r.points.length / 2)].coord;
        if (lc) {
          const [lx, ly] = this.projector.toScreen(lc[0], lc[1]);
          pHtml += `<g transform="translate(${lx.toFixed(1)},${ly.toFixed(1)}) rotate(${r.label_rot || 0})" pointer-events="none"><g class="inv-scale"><text class="route-label route-person" fill="${escHtml(color)}" text-anchor="middle" font-size="9" font-weight="700">${escHtml(r.label || r.name)}</text></g></g>`;
        }
      }
      this.grpPersonRoutes.innerHTML = pHtml;
    }

    _renderGeoLabels() {
      const geo = this.geoLayers;
      if (!geo) return;
      let html = '';
      for (const w of geo.waterLabels || []) {
        const [x, y] = this.projector.toScreen(w.coord[0], w.coord[1]);
        const cls = `geo-label geo-label-${w.kind || 'river'}${w.rank === 'major' ? ' is-major' : ''}`;
        const rot = w.rot ? ` rotate(${w.rot})` : '';
        html += `<g transform="translate(${x.toFixed(1)},${y.toFixed(1)})${rot}" pointer-events="none"><g class="inv-scale"><text class="${cls}" text-anchor="middle" dominant-baseline="central">${escHtml(w.text)}</text></g></g>`;
      }
      for (const rg of geo.ranges || []) {
        if (!rg.label) continue;
        const [x, y] = this.projector.toScreen(rg.label[0], rg.label[1]);
        const rot = rg.rot ? ` rotate(${rg.rot})` : '';
        const cls = `geo-label geo-label-range${rg.rank === 'major' ? ' is-major' : ''}`;
        html += `<g transform="translate(${x.toFixed(1)},${y.toFixed(1)})${rot}" pointer-events="none"><g class="inv-scale"><text class="${cls}" text-anchor="middle" dominant-baseline="central">${escHtml(rg.name)}</text></g></g>`;
      }
      this.grpGeoLabels.innerHTML = html;
    }

    _syncStaticLayers() {
      const toggle = (grp, chk) => {
        if (grp) grp.classList.toggle('is-hidden', chk ? !chk.checked : false);
      };
      toggle(this.grpTerrain, this.chkTerrain);
      toggle(this.grpRivers, this.chkHydro);
      toggle(this.grpRanges, this.chkRanges);
      toggle(this.grpRoutes, this.chkRoutes);
      toggle(this.grpPersonRoutes, this.chkPersonRoutes);
      toggle(this.grpGeoLabels, this.chkGeoLabels);
      toggle(this.grpProvinces, this.chkProvinces);
      toggle(this.grpProvNames, this.chkProvNames);
    }

    _initDaoDock() {
      const dock = document.getElementById('dao-dock-list');
      let html = `<button type="button" class="dao-pill-btn is-active" data-dao="ALL"><span class="dao-dot" style="background:#b5452f"></span>天下十六路</button>`;
      for (const d of this.data.daos) {
        html += `<button type="button" class="dao-pill-btn" data-dao="${escHtml(d.id)}"><span class="dao-dot" style="background:${escHtml(d.tint || '#888')}"></span>${escHtml(d.name)}</button>`;
      }
      dock.innerHTML = html;
      dock.addEventListener('click', (e) => {
        const btn = e.target.closest('.dao-pill-btn');
        if (btn) this.selectDao(btn.dataset.dao, true);
      });
    }

    _initSectionBar() {
      const bar = document.getElementById('lm-cat-bar');
      let html = `<button type="button" class="lm-cat-pill is-active" data-sec="ALL">全十二子目（総字数）</button>`;
      for (const k of SECTION_KEYS) {
        html += `<button type="button" class="lm-cat-pill" data-sec="${escHtml(k)}">${escHtml(k)}</button>`;
      }
      bar.innerHTML = html;
      bar.addEventListener('click', (e) => {
        const btn = e.target.closest('.lm-cat-pill');
        if (!btn) return;
        this.activeSectionKey = btn.dataset.sec;
        this._syncSectionPills();
        if (this.displayMode !== 'sections') {
          this.setDisplayMode('sections');
        } else {
          this.renderAll();
        }
      });
    }

    _syncSectionPills() {
      document.querySelectorAll('#lm-cat-bar .lm-cat-pill').forEach((b) => {
        b.classList.toggle('is-active', b.dataset.sec === this.activeSectionKey);
      });
    }

    _initThemeBar() {
      const bar = this.themeBar;
      if (!bar) return;
      let html = '';
      for (const t of this.themes) {
        html += `<button type="button" class="theme-pill" data-theme="${escHtml(t.id)}" title="${escHtml(t.description || '')}"><span class="theme-pill-icon" style="color:${escHtml(t.color || '#b5452f')}">${escHtml(t.icon || '')}</span>${escHtml(t.short || t.name)}</button>`;
      }
      bar.innerHTML = html;
      if (!html) return;
      bar.addEventListener('click', (e) => {
        const btn = e.target.closest('.theme-pill');
        if (!btn) return;
        this.activeThemeId = btn.dataset.theme;
        this._syncThemePills();
        if (this.displayMode !== 'theme') this.setDisplayMode('theme');
        else this.renderAll();
      });
      this._syncThemePills();
    }

    _syncThemePills() {
      document.querySelectorAll('#theme-bar .theme-pill').forEach((b) => {
        b.classList.toggle('is-active', b.dataset.theme === this.activeThemeId);
      });
    }

    _activeTheme() {
      return this.themeById.get(this.activeThemeId) || null;
    }

    /* ------------------------------------------------------------------ */
    /* イベント                                                            */
    /* ------------------------------------------------------------------ */
    _markCameraMoving() {
      this.viewportFrame.classList.add('is-camera-moving');
      this.hoverTip.classList.add('is-hidden');
      if (this._movingTimer) clearTimeout(this._movingTimer);
      this._movingTimer = setTimeout(() => {
        this.viewportFrame.classList.remove('is-camera-moving');
        this._viewportRect = null;
      }, 140);
    }

    _bindEvents() {
      // --- パン＆ズーム ---
      let isDragging = false;
      let startX = 0;
      let startY = 0;
      let dragMoved = false;
      let svgRect = null;

      this.svg.addEventListener('mousedown', (e) => {
        if (e.button !== 0) return;
        isDragging = true;
        dragMoved = false;
        startX = e.clientX;
        startY = e.clientY;
        svgRect = this.svg.getBoundingClientRect();
        this.svg.style.cursor = 'grabbing';
      });

      window.addEventListener(
        'mousemove',
        (e) => {
          if (!isDragging) return;
          const dx = e.clientX - startX;
          const dy = e.clientY - startY;
          if (!dragMoved && Math.hypot(dx, dy) > 3) {
            dragMoved = true;
            this._markCameraMoving();
          }
          startX = e.clientX;
          startY = e.clientY;
          const rect = svgRect || this.svg.getBoundingClientRect();
          const scaleX = 1000 / rect.width;
          const scaleY = 700 / rect.height;
          this.camera.x += dx * scaleX;
          this.camera.y += dy * scaleY;
          if (!this._rafCamera) {
            this._rafCamera = requestAnimationFrame(() => {
              this._rafCamera = 0;
              this._applyCamera();
            });
          }
        },
        { passive: true }
      );

      window.addEventListener('mouseup', () => {
        if (isDragging) {
          isDragging = false;
          svgRect = null;
          this.svg.style.cursor = '';
          if (dragMoved) this._applyCamera();
        }
      });

      this.svg.addEventListener(
        'wheel',
        (e) => {
          e.preventDefault();
          this._markCameraMoving();
          const rect = this._viewportRect || (this._viewportRect = this.svg.getBoundingClientRect());
          const mx = ((e.clientX - rect.left) / rect.width) * 1000;
          const my = ((e.clientY - rect.top) / rect.height) * 700;
          const factor = e.deltaY < 0 ? 1.24 : 1 / 1.24;
          const nextK = Math.max(0.85, Math.min(120.0, this.camera.k * factor));
          const ratio = nextK / this.camera.k;
          this.camera.x = mx - (mx - this.camera.x) * ratio;
          this.camera.y = my - (my - this.camera.y) * ratio;
          this.camera.k = nextK;
          if (!this._rafCamera) {
            this._rafCamera = requestAnimationFrame(() => {
              this._rafCamera = 0;
              this._applyCamera();
            });
          }
        },
        { passive: false }
      );

      // --- クリック（府州ノード・十六路ポリゴン・ルート） ---
      this.svg.addEventListener('click', (e) => {
        if (dragMoved) return;
        const routeEl = e.target.closest('[data-route-key]');
        if (routeEl) {
          e.stopPropagation();
          const key = routeEl.dataset.routeKey;
          const r = this.routeByKey.get(key);
          this._activeRouteKey = this._activeRouteKey === key ? null : key;
          this._renderRoutes();
          if (r && r.points && r.points.length) {
            if (this._activeRouteKey) {
              const mid = r.points[Math.floor(r.points.length / 2)];
              this.flyToGeo(mid.coord[0], mid.coord[1], Math.max(this.camera.k, 1.8));
            }
            this._showHoverTip(
              e,
              this._routeTipHtml(r) +
                (this._activeRouteKey
                  ? '<br/><span style="font-size:10.5px;color:#f0e6d8;opacity:0.85;">クリックで強調を解除</span>'
                  : '')
            );
          }
          return;
        }
        const target = e.target.closest('[data-pref-id], [data-dao]');
        if (!target) return;
        e.stopPropagation();
        if (target.dataset.prefId) {
          const p = this.prefById.get(target.dataset.prefId);
          if (p) this._openFromMap(p);
        } else if (target.dataset.dao) {
          this.selectDao(target.dataset.dao, true);
        }
      });

      // --- ホバーチップ ---
      this.svg.addEventListener(
        'mousemove',
        (e) => {
          if (isDragging) return;
          const routeEl = e.target.closest('[data-route-key]');
          if (routeEl) {
            if (routeEl !== this._hoveredEl) {
              this._hoveredEl = routeEl;
              const r = this.routeByKey.get(routeEl.dataset.routeKey);
              if (r) this._showHoverTip(e, this._routeTipHtml(r));
            } else {
              this._moveHoverTip(e);
            }
            return;
          }
          const target = e.target.closest('.pref-node, .buque-node');
          if (!target || !target.dataset.prefId) {
            if (this._hoveredEl) {
              this._hoveredEl = null;
              this.hoverTip.classList.add('is-hidden');
            }
            return;
          }
          if (target !== this._hoveredEl) {
            this._hoveredEl = target;
            const p = this.prefById.get(target.dataset.prefId);
            if (p) this._showHoverTip(e, this._prefTipHtml(p));
          } else {
            this._moveHoverTip(e);
          }
        },
        { passive: true }
      );

      this.svg.addEventListener('mouseleave', () => {
        this._hoveredEl = null;
        this.hoverTip.classList.add('is-hidden');
      });

      // --- カメラ操作ボタン ---
      document.getElementById('act-reset-camera').addEventListener('click', () => {
        this.selectDao('ALL', true);
      });
      const btnZoomIn = document.getElementById('act-zoom-in');
      const btnZoomOut = document.getElementById('act-zoom-out');
      if (btnZoomIn) btnZoomIn.addEventListener('click', () => this.zoomByFactor(1.45));
      if (btnZoomOut) btnZoomOut.addEventListener('click', () => this.zoomByFactor(1 / 1.45));
      document.getElementById('act-home').addEventListener('click', (e) => {
        e.preventDefault();
        this.selectDao('ALL', true);
      });

      // --- 戻るバー・前後の路 ---
      document.getElementById('polity-backbar').addEventListener('click', () => {
        this.selectDao('ALL', true);
      });
      const daoOrder = ['ALL', ...this.data.daos.map((d) => d.id)];
      document.getElementById('act-vol-prev').addEventListener('click', () => {
        const idx = daoOrder.indexOf(this.activeDaoId);
        this.selectDao(daoOrder[(idx - 1 + daoOrder.length) % daoOrder.length], true);
      });
      document.getElementById('act-vol-next').addEventListener('click', () => {
        const idx = daoOrder.indexOf(this.activeDaoId);
        this.selectDao(daoOrder[(idx + 1) % daoOrder.length], true);
      });

      // --- 表示モード切替 ---
      document.querySelectorAll('.mode-switch-btn').forEach((btn) => {
        btn.addEventListener('click', () => this.setDisplayMode(btn.dataset.mode));
      });

      // --- レイヤーポップオーバー ---
      const btnLayers = document.getElementById('act-layers-menu');
      const popLayers = document.getElementById('layers-popover');
      btnLayers.addEventListener('click', (e) => {
        e.stopPropagation();
        const hidden = popLayers.classList.toggle('is-hidden');
        btnLayers.classList.toggle('is-active', !hidden);
        btnLayers.setAttribute('aria-expanded', String(!hidden));
      });
      document.addEventListener('click', (e) => {
        if (!popLayers.contains(e.target) && e.target !== btnLayers) {
          popLayers.classList.add('is-hidden');
          btnLayers.classList.remove('is-active');
          btnLayers.setAttribute('aria-expanded', 'false');
        }
      });

      // --- レイヤーチェックボックス ---
      [
        this.chkDaos,
        this.chkPrefectures,
        this.chkSettlements,
        this.chkMissing,
        this.chkBuque,
        this.chkTerrain,
        this.chkHydro,
        this.chkRanges,
        this.chkRoutes,
        this.chkPersonRoutes,
        this.chkGeoLabels,
        this.chkProvinces,
        this.chkProvNames,
      ].forEach((chk) => {
        if (!chk) return;
        chk.addEventListener('change', () => {
          this._syncStaticLayers();
          this.renderAll();
        });
      });

      // --- 側欄の折りたたみ ---
      const shell = document.getElementById('atlas-shell');
      document.getElementById('act-toggle-pane').addEventListener('click', () => {
        shell.classList.toggle('pane-collapsed');
        this._viewportRect = null;
      });

      // --- 詳細カード ---
      document.getElementById('act-close-genealogy').addEventListener('click', () => {
        this.genCard.classList.add('is-hidden');
        this.selectedPref = null;
        this._requestedTab = null;
        this._activeCardTab = null;
        this._cardExpanded = false;
        this.grpActiveRays.innerHTML = '';
        this.renderPrefectures();
        this._syncSideSelection();
      });
      document.getElementById('act-expand-genealogy').addEventListener('click', () => {
        this.genCard.classList.toggle('is-expanded');
      });
      this.genBody.addEventListener('click', (e) => {
        const origLink = e.target.closest('.orig-link');
        if (origLink) {
          e.preventDefault();
          const targetId = origLink.dataset.origToggle;
          const box = targetId ? document.getElementById(targetId) : null;
          if (box) {
            const willShow = box.hasAttribute('hidden');
            if (willShow) box.removeAttribute('hidden');
            else box.setAttribute('hidden', '');
            origLink.setAttribute('aria-expanded', willShow ? 'true' : 'false');
            origLink.textContent = willShow ? '▼原文を閉じる' : '▶原文を見る';
            if (willShow) box.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
          }
          return;
        }
        const tabEl = e.target.closest('[data-card-tab]');
        if (tabEl && this.selectedPref) {
          this._requestedTab = tabEl.dataset.cardTab;
          this._cardExpanded = false;
          this._renderCard(this.selectedPref);
          return;
        }
        const more = e.target.closest('#btn-card-more');
        if (more && this.selectedPref) {
          this._cardExpanded = true;
          this._renderCard(this.selectedPref);
          const tabBtn = this.genBody.querySelector('.sec-tab-btn.is-active');
          if (tabBtn) tabBtn.scrollIntoView({ block: 'nearest' });
        }
      });

      // --- データモーダル ---
      const modalWrap = document.getElementById('pipeline-modal-wrap');
      document.getElementById('act-data-modal').addEventListener('click', () => {
        modalWrap.classList.remove('is-hidden');
      });
      document.getElementById('act-close-modal').addEventListener('click', () => {
        modalWrap.classList.add('is-hidden');
      });
      modalWrap.addEventListener('click', (e) => {
        if (e.target === modalWrap) modalWrap.classList.add('is-hidden');
      });

      // --- 検索 ---
      const inpSearch = document.getElementById('inp-map-search');
      const resList = this.resList;
      let searchTimer = 0;
      inpSearch.addEventListener('input', () => {
        const q = inpSearch.value.trim();
        if (!q) {
          resList.classList.add('is-hidden');
          return;
        }
        this._loadTextsAsync();
        if (searchTimer) clearTimeout(searchTimer);
        searchTimer = setTimeout(() => this._runSearch(q, resList), 90);
      });
      inpSearch.addEventListener('focus', () => {
        this._loadTextsAsync();
        if (inpSearch.value.trim()) this._runSearch(inpSearch.value.trim(), resList);
      });
      document.addEventListener('click', (e) => {
        const box = document.getElementById('map-search-box');
        if (box && !box.contains(e.target)) resList.classList.add('is-hidden');
      });
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
          resList.classList.add('is-hidden');
          modalWrap.classList.add('is-hidden');
        }
      });

      // --- 文字サイズ ---
      const inpFont = document.getElementById('inp-font-scale');
      const btnFontDec = document.getElementById('act-font-dec');
      const btnFontInc = document.getElementById('act-font-inc');
      const lblFont = document.getElementById('lbl-font-scale');
      if (inpFont) {
        let initPct = 100;
        try {
          const saved = Number(localStorage.getItem('yudi_font_scale'));
          if (saved >= 50 && saved <= 180) initPct = saved;
        } catch (_) {}
        this.setFontScale(initPct, false);
        inpFont.addEventListener('input', () => this.setFontScale(Number(inpFont.value), true));
        if (btnFontDec) btnFontDec.addEventListener('click', () => this.setFontScale(Math.round(this.fontScale * 100) - 10, true));
        if (btnFontInc) btnFontInc.addEventListener('click', () => this.setFontScale(Math.round(this.fontScale * 100) + 10, true));
        if (lblFont) lblFont.addEventListener('click', () => this.setFontScale(100, true));
      }
    }

    setFontScale(pct, rerender = true) {
      const clamped = Math.max(50, Math.min(180, Math.round(pct / 5) * 5));
      this.fontScale = clamped / 100;
      this.svg.style.setProperty('--text-scale', this.fontScale.toFixed(3));
      document.documentElement.style.setProperty('--text-scale', this.fontScale.toFixed(3));
      const inpFont = document.getElementById('inp-font-scale');
      const lblFont = document.getElementById('lbl-font-scale');
      if (inpFont) inpFont.value = String(clamped);
      if (lblFont) lblFont.textContent = `${clamped}%`;
      try {
        localStorage.setItem('yudi_font_scale', String(clamped));
      } catch (_) {}
      if (rerender) this._applyCamera();
    }

    /* ------------------------------------------------------------------ */
    /* カメラ                                                              */
    /* ------------------------------------------------------------------ */
    _applyCamera() {
      const { x, y, k } = this.camera;
      this.cameraRig.setAttribute('transform', `translate(${x.toFixed(2)},${y.toFixed(2)}) scale(${k.toFixed(4)})`);
      const visualBoost = k > 1.0 ? Math.min(1.65, Math.pow(k, 0.24)) : 1.0;
      const invK = visualBoost / Math.max(1.0, k);
      this.svg.style.setProperty('--inv-k', invK.toFixed(5));
      // ラベルの全表示切替
      if (this.grpSettlements) {
        this.grpSettlements.classList.toggle('show-all-labels', this.activeDaoId !== 'ALL' || k >= 1.65);
      }
      // スケールバー（84 CSS px ルーラー相当）
      const kmPerUnit = (111.32 * Math.cos(28 * DEG_TO_RAD)) / this.projector.scale;
      let cssW = 960;
      try {
        const r = this.svg.getBoundingClientRect();
        if (r.width > 60) cssW = r.width;
      } catch (_) {}
      const km = (84 * kmPerUnit * (1000 / cssW)) / k;
      const kmShown = km >= 200 ? Math.round(km / 10) * 10 : Math.round(km);
      const li = Math.round(kmShown / KM_PER_SONG_LI);
      const lbl = document.getElementById('scale-label-text');
      if (lbl) lbl.textContent = `約 ${kmShown.toLocaleString('ja-JP')} km（約 ${li.toLocaleString('ja-JP')} 宋里）`;
    }

    zoomByFactor(factor) {
      const mx = 500;
      const my = 350;
      const nextK = Math.max(0.85, Math.min(120.0, this.camera.k * factor));
      const ratio = nextK / this.camera.k;
      this.camera.x = mx - (mx - this.camera.x) * ratio;
      this.camera.y = my - (my - this.camera.y) * ratio;
      this.camera.k = nextK;
      this._applyCamera();
    }

    flyToGeo(lon, lat, targetK = 3.2) {
      const [sx, sy] = this.projector.toScreen(lon, lat);
      const nextK = Math.max(1.0, Math.min(120.0, targetK));
      this.camera.k = nextK;
      this.camera.x = 500 - sx * nextK;
      this.camera.y = 350 - sy * nextK;
      this._applyCamera();
    }

    selectDao(daoId, fly = true) {
      this.activeDaoId = daoId;
      document.querySelectorAll('.dao-pill-btn').forEach((b) => {
        b.classList.toggle('is-active', b.dataset.dao === daoId);
      });
      const backbar = document.getElementById('polity-backbar');
      const lblDao = document.getElementById('lbl-active-dao');
      if (daoId === 'ALL') {
        backbar.classList.add('is-hidden');
        lblDao.textContent = '全路総覧';
        if (fly) {
          this.camera = { x: 0, y: 0, k: 1.0 };
          this._applyCamera();
        }
      } else {
        backbar.classList.remove('is-hidden');
        const d = this.daoById.get(daoId);
        lblDao.textContent = d ? d.short || d.name : daoId;
        if (fly && d && d.anchor) this.flyToGeo(d.anchor[0], d.anchor[1], 2.6);
      }
      this.renderAll();
      this.updateSidePane();
    }

    setDisplayMode(mode) {
      this.displayMode = mode;
      document.querySelectorAll('.mode-switch-btn').forEach((b) => {
        b.classList.toggle('is-active', b.dataset.mode === mode);
      });
      const bar = document.getElementById('lm-cat-bar');
      if (bar) bar.classList.toggle('is-hidden', mode !== 'sections');
      if (this.themeBar) this.themeBar.classList.toggle('is-hidden', mode !== 'theme');
      if (mode === 'sections') this._syncSectionPills();
      if (mode === 'theme') this._syncThemePills();
      this.renderAll();
    }

    /* ------------------------------------------------------------------ */
    /* 描画：全レイヤー                                                    */
    /* ------------------------------------------------------------------ */
    renderAll() {
      this.renderDaos();
      this.renderPrefectures();
      this.renderMissingLayer();
      this.renderBuqueLayer();
      this.renderSettlements();
      this.renderActiveRays();
      this.updateLegend();
      this._applyCamera();
    }

    renderDaos() {
      if (!this.chkDaos.checked) {
        this.grpDaos.innerHTML = '';
        return;
      }
      const mode = this.displayMode;
      const baseOp = mode === 'polity' ? 0.15 : 0.065;
      let html = '';
      for (const d of this.data.daos) {
        if (!d._pathD) continue;
        if (this.activeDaoId !== 'ALL' && this.activeDaoId !== d.id) continue;
        const active = this.activeDaoId === d.id;
        const op = active ? (mode === 'polity' ? 0.24 : 0.15) : baseOp;
        html += `<path class="dao-poly" data-dao="${escHtml(d.id)}" d="${d._pathD}" fill="${escHtml(d.tint)}" fill-opacity="${op}" stroke="${escHtml(d.tint)}"/>`;
      }
      for (const d of this.data.daos) {
        if (this.activeDaoId !== 'ALL' && this.activeDaoId !== d.id) continue;
        if (d._ax == null) continue;
        const op = mode === 'polity' ? 0.8 : 0.5;
        html += `<g transform="translate(${d._ax.toFixed(1)},${d._ay.toFixed(1)})" pointer-events="none"><g class="inv-scale"><text x="0" y="0" text-anchor="middle" font-family="var(--calligraphy-stack)" font-size="15.5" fill="${escHtml(d.tint)}" opacity="${op}">${escHtml(d.name)}</text></g></g>`;
      }
      this.grpDaos.innerHTML = html;
    }

    _sectionMetric(p) {
      if (this.displayMode !== 'sections') return p.char_count || 0;
      if (this.activeSectionKey === 'ALL') return p.char_count || 0;
      return (p.section_chars || {})[this.activeSectionKey] || 0;
    }

    _buildSectionBubbles() {
      const scope = this.data.prefectures.filter((p) => this._inScope(p));
      let maxV = 1;
      for (const p of scope) {
        if (p.status === 'missing') continue;
        const v = this._sectionMetric(p);
        if (v > maxV) maxV = v;
      }
      let html = '';
      for (const p of scope) {
        const v = p.status === 'missing' ? 0 : this._sectionMetric(p);
        const tx = p._sx.toFixed(1);
        const ty = p._sy.toFixed(1);
        if (p.status === 'missing' || v <= 0) {
          p._r = 2.5;
          html += `<g transform="translate(${tx},${ty})"><g class="inv-scale"><circle class="pref-node is-empty" data-pref-id="${escHtml(p.id)}" r="2.5" fill="#d8cfc1" stroke="#a89c8d" stroke-width="0.9"/></g></g>`;
          continue;
        }
        const t = Math.sqrt(v / maxV);
        const r = 3 + 12.5 * t;
        p._r = r;
        const fill = bubbleColor(v / maxV);
        const op = p.is_capital ? 0.96 : 0.86;
        html += `<g transform="translate(${tx},${ty})"><g class="inv-scale"><circle class="pref-node is-bubble${p.is_capital ? ' is-capital-bubble' : ''}" data-pref-id="${escHtml(p.id)}" r="${r.toFixed(2)}" fill="${fill}" fill-opacity="${op}" stroke="#fff" stroke-width="1.1"/></g></g>`;
      }
      return html;
    }

    _buildThemeBubbles(theme) {
      const scope = this.data.prefectures.filter((p) => this._inScope(p));
      let maxV = 1;
      for (const p of scope) {
        const e = theme.counts ? theme.counts[p.id] : null;
        if (e && e.value > maxV) maxV = e.value;
      }
      let html = '';
      for (const p of scope) {
        const tx = p._sx.toFixed(1);
        const ty = p._sy.toFixed(1);
        const e = theme.counts ? theme.counts[p.id] : null;
        if (!e || e.value <= 0) {
          p._r = 2.2;
          html += `<g transform="translate(${tx},${ty})"><g class="inv-scale"><circle class="pref-node theme-node is-empty" data-pref-id="${escHtml(p.id)}" r="2.2" fill="#d8cfc1" fill-opacity="0.6" stroke="#a89c8d" stroke-width="0.7"/></g></g>`;
          continue;
        }
        const t = Math.sqrt(e.value / maxV);
        const r = 2.6 + 13.5 * t;
        p._r = r;
        const op = 0.42 + 0.55 * t;
        html += `<g transform="translate(${tx},${ty})"><g class="inv-scale"><circle class="pref-node theme-node${p.is_capital ? ' is-capital-bubble' : ''}" data-pref-id="${escHtml(p.id)}" r="${r.toFixed(2)}" fill="${escHtml(theme.color || '#b5452f')}" fill-opacity="${op.toFixed(2)}" stroke="#fff" stroke-width="1.15"/></g></g>`;
      }
      return html;
    }

    renderPrefectures() {
      const mode = this.displayMode;
      if (mode === 'theme') {
        const theme = this._activeTheme();
        this.grpPrefectures.innerHTML = theme ? this._buildThemeBubbles(theme) : '';
        return;
      }
      if (mode !== 'sections' && !this.chkPrefectures.checked) {
        this.grpPrefectures.innerHTML = '';
        return;
      }
      if (mode === 'sections') {
        this.grpPrefectures.innerHTML = this._buildSectionBubbles();
        return;
      }
      // 政区モード：本文収録字数の平方根比例で円径を決定
      let maxChar = 1;
      if (mode === 'polity') {
        for (const p of this.data.prefectures) {
          if (!this._inScope(p) || p.status === 'missing') continue;
          const c = p.char_count || 0;
          if (c > maxChar) maxChar = c;
        }
      }
      let html = '';
      for (const p of this.data.prefectures) {
        if (!this._inScope(p)) continue;
        const tx = p._sx.toFixed(1);
        const ty = p._sy.toFixed(1);
        const id = escHtml(p.id);
        if (mode === 'missing') {
          if (p.status === 'missing') {
            p._r = 7;
            html += `<g transform="translate(${tx},${ty})"><g class="inv-scale"><circle class="pref-node is-missing" data-pref-id="${id}" r="7" fill="#fffaf3" fill-opacity="0.92" stroke="#b5452f" stroke-width="1.9" stroke-dasharray="3 2.2"/></g></g>`;
          } else {
            p._r = 3;
            html += `<g transform="translate(${tx},${ty})"><g class="inv-scale"><circle class="pref-node is-dim${p.buque_count ? '' : ' is-faint'}" data-pref-id="${id}" r="3" fill="#8f8478" fill-opacity="${p.buque_count ? 0.55 : 0.32}" stroke="#f6f1e6" stroke-width="0.8"/></g></g>`;
          }
          continue;
        }
        // polity mode
        const d = this.daoById.get(p.dao_id);
        const tint = d ? d.tint : '#8b5e3c';
        if (p.status === 'missing') {
          p._r = 5.2;
          html += `<g transform="translate(${tx},${ty})"><g class="inv-scale"><circle class="pref-node is-missing" data-pref-id="${id}" r="5.2" fill="#fbf8f1" fill-opacity="0.85" stroke="#8f2d16" stroke-width="1.5" stroke-dasharray="2.6 2"/></g></g>`;
        } else {
          const isCap = !!p.is_capital;
          const c = p.char_count || 0;
          const t = c > 0 ? Math.sqrt(c / maxChar) : 0;
          const r = 2.8 + 10.7 * t;
          p._r = r;
          const fillOp = p.is_partial ? 0.45 : 0.95;
          const dash = p.is_partial ? ' stroke-dasharray="2.4 1.5"' : '';
          const cls = `pref-node is-extant${isCap ? ' is-capital' : ''}${p.is_partial ? ' is-partial' : ''}`;
          html += `<g transform="translate(${tx},${ty})"><g class="inv-scale"><circle class="${cls}" data-pref-id="${id}" r="${r.toFixed(2)}" fill="${escHtml(tint)}" fill-opacity="${fillOp}" stroke="#fff" stroke-width="1.35"${dash}/>`;
          if (isCap) {
            html += `<circle class="capital-ring" r="${(r + 4.2).toFixed(2)}" fill="none" stroke="#b5452f" stroke-width="1.2" stroke-dasharray="2.2 1.8" pointer-events="none"/>`;
          }
          html += `</g></g>`;
        }
      }
      this.grpPrefectures.innerHTML = html;
    }

    renderMissingLayer() {
      if (this.displayMode !== 'missing' || !this.chkMissing.checked) {
        this.grpMissing.innerHTML = '';
        return;
      }
      let html = '';
      for (const p of this.data.prefectures) {
        if (!this._inScope(p) || p.status !== 'missing') continue;
        html += `<g transform="translate(${p._sx.toFixed(1)},${p._sy.toFixed(1)})" pointer-events="none"><g class="inv-scale"><circle class="missing-halo" r="15.5" fill="rgba(181,69,47,0.10)" stroke="#b5452f" stroke-width="1.1" stroke-dasharray="2 3"/></g></g>`;
      }
      this.grpMissing.innerHTML = html;
    }

    renderBuqueLayer() {
      const mode = this.displayMode;
      if (mode === 'sections' || mode === 'theme') {
        this.grpBuque.innerHTML = '';
        return;
      }
      const show = mode === 'missing' ? true : !!this.chkBuque.checked;
      if (!show) {
        this.grpBuque.innerHTML = '';
        return;
      }
      let html = '';
      for (const p of this.data.prefectures) {
        if (!this._inScope(p) || !p.buque_count) continue;
        if (mode === 'missing') {
          const size = 4.6 + Math.min(3.4, Math.sqrt((p.buque_chars || 0) / 450));
          const gx = p._sx + 10;
          const gy = p._sy - 9;
          html += `<g transform="translate(${gx.toFixed(1)},${gy.toFixed(1)})"><g class="inv-scale"><path class="buque-node" data-pref-id="${escHtml(p.id)}" d="M 0 ${(-size).toFixed(2)} L ${size.toFixed(2)} 0 L 0 ${size.toFixed(2)} L ${(-size).toFixed(2)} 0 Z" fill="#2e7357" stroke="#fff" stroke-width="1.2"/></g></g>`;
        } else {
          const size = 3.8 + Math.min(2.2, Math.sqrt((p.buque_chars || 0) / 700));
          const off = Math.max(7.5, (p._r || 0) * 0.707 + 2.8);
          const gx = p._sx + off;
          const gy = p._sy - off;
          html += `<g transform="translate(${gx.toFixed(1)},${gy.toFixed(1)})"><g class="inv-scale"><path class="buque-node" data-pref-id="${escHtml(p.id)}" d="M 0 ${(-size).toFixed(2)} L ${size.toFixed(2)} 0 L 0 ${size.toFixed(2)} L ${(-size).toFixed(2)} 0 Z" fill="#2e7357" stroke="#fff" stroke-width="1.1"/></g></g>`;
        }
      }
      this.grpBuque.innerHTML = html;
    }

    renderSettlements() {
      if (!this.chkSettlements.checked) {
        this.grpSettlements.innerHTML = '';
        return;
      }
      const mode = this.displayMode;
      const scope = this.data.prefectures.filter((p) => this._inScope(p));
      const major = new Set();
      if (mode === 'sections') {
        scope
          .filter((p) => p.status !== 'missing')
          .slice()
          .sort((a, b) => this._sectionMetric(b) - this._sectionMetric(a))
          .slice(0, 14)
          .forEach((p) => major.add(p.id));
      } else if (mode === 'theme') {
        const theme = this._activeTheme();
        if (theme && theme.counts) {
          scope
            .filter((p) => theme.counts[p.id] && theme.counts[p.id].value > 0)
            .slice()
            .sort((a, b) => theme.counts[b.id].value - theme.counts[a.id].value)
            .slice(0, 14)
            .forEach((p) => major.add(p.id));
        }
      } else if (mode === 'missing') {
        for (const p of scope) {
          if (p.status === 'missing') major.add(p.id);
          if (p.buque_count && p.buque_count >= 2) major.add(p.id);
        }
      } else {
        for (const p of scope) {
          if (p.char_count >= 15000) major.add(p.id);
        }
      }
      for (const p of scope) {
        if (p.is_capital) major.add(p.id);
      }

      let html = '';
      for (const p of scope) {
        const isMissing = p.status === 'missing';
        // 缺巻・残簡は名称を常に表示（十二子目・主題図モードでは円が主役なので非表示）
        const isMajor = major.has(p.id) || (mode !== 'sections' && mode !== 'theme' && (isMissing || p.is_partial));
        let label = p.name;
        let dx = isMissing && mode === 'missing' ? 10 : 6.5;
        if (p.id !== '行在所' && (mode === 'polity' || mode === 'sections' || mode === 'theme')) {
          dx = Math.max(6.5, (p._r || 0) + 3.2);
        }
        let anchor = 'start';
        if (p.id === '行在所') {
          label = '行在所（臨安）';
          dx = -9;
          anchor = 'end';
        }
        const dy = 3.4;
        const cls = `pref-label${isMajor ? ' is-major' : ''}${isMissing ? ' is-missing' : ''}${p.is_capital ? ' is-capital' : ''}${p.is_partial ? ' is-partial' : ''}`;
        html += `<g class="${cls}" transform="translate(${(p._sx + dx).toFixed(1)},${(p._sy + dy).toFixed(1)})"><g class="inv-scale"><text x="0" y="0" text-anchor="${anchor}">${escHtml(label)}</text></g></g>`;
      }
      this.grpSettlements.innerHTML = html;
    }

    renderActiveRays() {
      const p = this.selectedPref;
      if (!p || !this._inScope(p)) {
        this.grpActiveRays.innerHTML = '';
        return;
      }
      const r1 = Math.max(16, (p._r || 0) + 4.5);
      const r2 = r1 + 7.5;
      this.grpActiveRays.innerHTML = `<g transform="translate(${p._sx.toFixed(1)},${p._sy.toFixed(1)})" pointer-events="none"><g class="inv-scale"><circle class="sel-halo" r="${r1.toFixed(1)}" fill="none" stroke="#b5452f" stroke-width="1.9" stroke-dasharray="4 3"/><circle r="${r2.toFixed(1)}" fill="none" stroke="#b5452f" stroke-width="1" opacity="0.4"/></g></g>`;
    }

    updateLegend() {
      const box = document.getElementById('map-key');
      if (!box) return;
      const mode = this.displayMode;
      const wrap = (inner) => `<div class="legend-card">${inner}</div>`;
      if (mode === 'sections') {
        const key = this.activeSectionKey;
        const label = key === 'ALL' ? '全十二子目（本文総字数）' : key;
        box.innerHTML = wrap(
          `<strong>十二子目 分布：${escHtml(label)}</strong><br/>` +
            `<span style="display:inline-block;width:78px;height:8px;border-radius:4px;vertical-align:middle;background:linear-gradient(90deg,#f3d9a4,#e6a15c,#c9693a,#8f2d16);"></span>` +
            `<span style="font-size:10.5px;margin-left:4px;">少 → 多</span><br/>` +
            `円の大きさ・濃さ＝文字数　<span style="color:#b8ad9d">○</span> 門なし／缺巻　※上部の子目ピルで切替<br/>` +
            `<span style="font-size:10.5px;color:var(--text-muted);">※路領域は模式領域・府州座標は治所近似（CHGIS参照の推計値）</span>`
        );
      } else if (mode === 'theme') {
        const theme = this._activeTheme();
        if (theme) {
          const scaleRule =
            theme.mode === 'hits'
              ? '円の大きさ・濃さ＝文脈手がかり語による該当記事数（√比例）'
              : '円の大きさ・濃さ＝該当子目の収録字数（√比例）';
          box.innerHTML = wrap(
            `<strong>主題図：${escHtml(theme.name)}</strong><br/>` +
              `<span style="display:inline-block;width:11px;height:11px;border-radius:50%;background:${escHtml(theme.color || '#b5452f')};vertical-align:middle;margin-right:4px;"></span>` +
              `${escHtml(theme.description || '')}<br/>` +
              `${scaleRule}　最多：<strong>${escHtml((theme.top || [])[0] || '—')}</strong><br/>` +
              `全 <strong>${fmtNum(theme.prefecture_count)}</strong>府州・計 <strong>${fmtNum(theme.total)}</strong>${escHtml(theme.unit || '')}　<span style="color:#b8ad9d">○</span> 該当なし／缺巻　※上部の主題ピルで切替<br/>` +
              `<span style="font-size:10.5px;color:var(--text-muted);">※路領域は模式領域・府州座標は治所近似（CHGIS参照の推計値）</span>`
          );
        } else {
          box.innerHTML = wrap('主題図データが読み込まれていません');
        }
      } else if (mode === 'missing') {
        box.innerHTML = wrap(
          `<strong>缺巻・補闕 分布</strong><br/>` +
            `<span style="color:#b5452f">◌</span> 原本全闕（30府州・31巻：補闕あり23・補闕/和訳なし7〔彭・綿・漢・邛・階・天水・珍〕）<br/>` +
            `<span style="color:#2e7357">◆</span> 補闕逸文（69府州・70段：現存46＋欠巻23）　<span style="color:#9a8f82">●</span> 存巻府州（参考）<br/>` +
            `<span style="font-size:10.5px;color:var(--text-muted);">※座標は歴史地理比定（CHGIS参照）による推計値。路領域は模式領域。</span>`
        );
      } else {
        box.innerHTML = wrap(
          `<span style="color:#b5452f">●</span> 現存府州（166・治所近似推計） <span style="color:#8f2d16">◌</span> 全闕（30・補闕/比定推計）<br/>` +
            `<span style="color:#b8862b">◐</span> 残簡（濠州・治所近似） <span style="color:#2e7357">◆</span> 補闕逸文（69府州：現存46・欠巻23）<br/>` +
            `円の大きさ＝本文収録字数（√比例：最大 建康府 36,391字）<br/>` +
            `<span style="font-size:10.5px;color:var(--text-muted);">※十六路の領域面は府州点の凸包による模式領域（実際の宋代路界ではない）</span>`
        );
      }
    }

    /* ------------------------------------------------------------------ */
    /* サイドパネル                                                        */
    /* ------------------------------------------------------------------ */
    _missingRangesForDao() {
      const vols = new Set();
      for (const p of this.data.prefectures) {
        if (p.dao_id === this.activeDaoId && p.status === 'missing') {
          for (const v of p.vols || []) vols.add(v);
        }
      }
      const ranges = this.data.missing_ranges || [];
      return ranges.filter((r) => {
        for (let v = r.start; v <= r.end; v++) if (vols.has(v)) return true;
        return false;
      });
    }

    updateSidePane() {
      const titleEl = document.getElementById('dynasty-title');
      const spanEl = document.getElementById('dynasty-span');
      const seatEl = document.getElementById('dynasty-seat');
      const descEl = document.getElementById('dynasty-summary');
      const statsEl = document.getElementById('dao-stats-container');
      const listEl = document.getElementById('prefecture-list-container');
      const kickerEl = document.getElementById('txt-seat-label');

      const isAll = this.activeDaoId === 'ALL';
      const daoObj = isAll ? null : this.daoById.get(this.activeDaoId);
      const prefs = isAll ? this.data.prefectures : this.data.prefectures.filter((p) => p.dao_id === this.activeDaoId);
      const nExtant = prefs.filter((p) => p.has_original && !p.is_partial).length;
      const nPartial = prefs.filter((p) => p.is_partial).length;
      const nMissing = prefs.filter((p) => p.status === 'missing').length;
      const nBuquePrefs = prefs.filter((p) => p.buque_count > 0).length;
      const nBuqueSegs = prefs.reduce((s, p) => s + (p.buque_count || 0), 0);
      const nBuqueChars = prefs.reduce((s, p) => s + (p.buque_chars || 0), 0);
      const chars = prefs.reduce((s, p) => s + (p.char_count || 0), 0);

      if (isAll) {
        titleEl.textContent = '南宋十六路総覧';
        spanEl.textContent = '全200巻（存168＋断簡1・闕31）';
        seatEl.textContent = '行在所 臨安府 · 十六路197府州軍監';
        if (kickerEl) kickerEl.textContent = '行在';
        descEl.textContent =
          '『輿地紀勝』は南宋の王象之が嘉定年間に撰し宝慶三年（1227）に成った全国地理総志。淮河以南の東南十六路（兩浙・江南・淮南・荆湖・京西・廣南・福建・成都・潼川・利州・夔州）を府州軍監ごとに立て、行在所を巻一に置く。各府州は府州沿革・県沿革・風俗形勝・景物上下・古跡・官吏・人物・仙釋・碑記・詩・四六の十二子目を備え、南宋の疆域・政治・社会・文物を最も詳細に伝える。全二百巻のうち目録上三十二巻が闕し（全闕31巻・残簡1巻〔卷50濠州〕、現存168巻＋断簡1巻＝計169巻伝存）、岑建功『補闕』十巻が逸文を輯う。';
      } else if (daoObj) {
        titleEl.textContent = daoObj.name;
        spanEl.textContent = daoObj.vols;
        seatEl.textContent = daoObj.capital;
        if (kickerEl) kickerEl.textContent = '路治';
        descEl.textContent = daoObj.desc;
      }

      let cards = `<div class="stat-grid-box">
        <div class="stat-card">
          <div class="stat-lbl">府州軍監</div>
          <div class="stat-val">${prefs.length} 府州</div>
          <div class="stat-sub">存 ${nExtant}${nPartial ? ` ・残簡 ${nPartial}` : ''}${nMissing ? ` ・全闕 ${nMissing}` : ''}</div>
        </div>
        <div class="stat-card">
          <div class="stat-lbl">本文（十二子目）</div>
          <div class="stat-val">${fmtNum(chars)} 字</div>
          <div class="stat-sub">${isAll ? '十二子目＋行在所' : `${daoObj ? daoObj.extant_count : nExtant}府州に本文`}</div>
        </div>
        <div class="stat-card">
          <div class="stat-lbl">補闕逸文</div>
          <div class="stat-val">${nBuquePrefs} 府州</div>
          <div class="stat-sub">${nBuqueSegs}段・${fmtNum(nBuqueChars)}字</div>
        </div>
        <div class="stat-card">
          <div class="stat-lbl">缺巻（目録闕）</div>
          <div class="stat-val">${nMissing} 府州</div>
          <div class="stat-sub">${isAll ? '全闕31巻（補闕あり23・なし7）＋残簡1' : nMissing ? '全闕（補闕有無は一覧参照）' : '缺巻なし'}</div>
        </div>
      </div>`;

      if (isAll) {
        cards += `<div class="section-subhead"><span>十六路一覧（クリックで路別表示）</span></div>`;
        for (const d of this.data.daos) {
          cards += `<div class="dao-overview-item" data-dao-select="${escHtml(d.id)}">
            <div><span class="doi-dot" style="background:${escHtml(d.tint)}"></span><strong>${escHtml(d.name)}</strong><span class="pl-sub"> ${escHtml(d.vols)}</span></div>
            <div class="doi-right">存${d.extant_count}${d.missing_count ? `・闕<span style="color:#8f2d16;font-weight:700">${d.missing_count}</span>` : ''}・補${d.buque_count}<br/>${fmtNum(d.char_count)}字</div>
          </div>`;
        }
      } else {
        const ranges = this._missingRangesForDao();
        if (ranges.length) {
          cards += `<div class="section-subhead"><span>缺巻情報（全闕 ${ranges.reduce((s, r) => s + (r.end - r.start + 1), 0)} 巻）</span></div>`;
          for (const r of ranges) {
            cards += `<div class="missing-range-item"><strong>${escHtml(r.label)}</strong>（全闕${r.end - r.start + 1}巻）<br/>${escHtml(r.note)}</div>`;
          }
        }
      }
      statsEl.innerHTML = cards;
      statsEl.onclick = (e) => {
        const it = e.target.closest('[data-dao-select]');
        if (it) this.selectDao(it.dataset.daoSelect, true);
      };

      let pHtml = '';
      for (const p of prefs) {
        const isSel = this.selectedPref && this.selectedPref.id === p.id;
        const badge = p.status === 'missing'
          ? '<span class="status-badge is-missing">闕</span>'
          : p.is_partial
          ? '<span class="status-badge is-partial">残簡</span>'
          : '<span class="status-badge is-extant">存</span>';
        const bq = p.buque_count ? `<span class="status-badge is-buque">補${p.buque_count}</span>` : '';
        const sub = `${isAll ? escHtml(p.dao) : escHtml(p.vol_label)}${p.status === 'missing' ? '' : ` ・十二子目 ${p.section_keys.length}門`}`;
        pHtml += `<div class="pref-list-item${isSel ? ' is-selected' : ''}" data-pref-id="${escHtml(p.id)}">
          <div><strong>${escHtml(p.name)}</strong><span class="pl-badges">${badge}${bq}</span><br/><span class="pl-sub">${sub}</span></div>
          <div class="pl-right">${p.char_count ? `${fmtNum(p.char_count)}字` : '本文なし'}${p.buque_count ? `<br/>補闕 ${fmtNum(p.buque_chars)}字` : ''}</div>
        </div>`;
      }
      listEl.innerHTML = pHtml;
      listEl.onclick = (e) => {
        const item = e.target.closest('.pref-list-item[data-pref-id]');
        if (!item) return;
        const p = this.prefById.get(item.dataset.prefId);
        if (p) this.openPrefectureDetail(p, true);
      };
      const h3 = document.getElementById('txt-milestones-heading');
      if (h3) h3.textContent = isAll ? `収録府州軍監一覧（${prefs.length}）` : `${daoObj ? daoObj.name : ''} 府州軍監一覧（${prefs.length}）`;
    }

    _syncSideSelection() {
      const listEl = document.getElementById('prefecture-list-container');
      if (!listEl) return;
      listEl.querySelectorAll('.pref-list-item').forEach((el) => {
        el.classList.toggle('is-selected', !!this.selectedPref && el.dataset.prefId === this.selectedPref.id);
      });
    }

    /* ------------------------------------------------------------------ */
    /* 府州詳細カード                                                      */
    /* ------------------------------------------------------------------ */
    _openFromMap(p) {
      let tab = null;
      if (this.displayMode === 'sections' && this.activeSectionKey !== 'ALL') {
        if (((p.section_chars || {})[this.activeSectionKey] || 0) > 0) tab = this.activeSectionKey;
      } else if (this.displayMode === 'theme') {
        const theme = this._activeTheme();
        let ps = theme && theme.primary_section;
        if (!ps && theme && theme.counts) {
          const e = theme.counts[p.id];
          ps = (e && e.hits && e.hits[0] && e.hits[0].section) || null;
        }
        if (ps && ((p.section_chars || {})[ps] || 0) > 0) tab = ps;
      }
      this.openPrefectureDetail(p, false, { tab });
    }

    openPrefectureDetail(pref, fly = true, opts = {}) {
      this._loadTextsAsync();
      if (this.selectedPref && this.selectedPref.id !== pref.id) {
        this._cardExpanded = false;
      }
      if (this.activeDaoId !== 'ALL' && this.activeDaoId !== pref.dao_id) {
        this.selectDao('ALL', false);
      }
      this.selectedPref = pref;
      this._requestedTab = opts.tab || null;
      if (opts.tab) this._cardExpanded = false;
      this.genCard.classList.remove('is-hidden');
      if (fly) {
        this.flyToGeo(pref.coord[0], pref.coord[1], Math.max(this.camera.k, 4.8));
      }
      this.renderActiveRays();
      this._renderCard(pref);
      this._syncSideSelection();
    }

    _formatTextHtml(text, expanded = true, limit = 2800) {
      let shown = String(text == null ? '' : text);
      let truncated = false;
      let remain = 0;
      if (!expanded && limit > 0 && shown.length > limit) {
        let cut = shown.lastIndexOf('\n', limit);
        if (cut < limit * 0.5) cut = shown.lastIndexOf('。', limit);
        if (cut < limit * 0.5) cut = limit;
        remain = shown.length - cut;
        shown = shown.slice(0, cut);
        truncated = true;
      }
      const esc = escHtml(shown).replace(/〔([^〕]*)〕/g, '<span class="note-text">〔$1〕</span>');
      const html = esc
        .split(/\n+/)
        .map((s) => s.trim())
        .filter(Boolean)
        .map((s) => (/^[^。]{1,14}[：:]$/.test(s) ? `<p style="font-weight:700;color:#7a2e1d;">${s}</p>` : `<p>${s}</p>`))
        .join('');
      return { html, truncated, remain };
    }

    _themeEvidenceHtml(pref) {
      if (this.displayMode !== 'theme') return '';
      const theme = this._activeTheme();
      if (!theme) return '';
      const e = theme.counts ? theme.counts[pref.id] : null;
      const unit = theme.mode === 'hits' ? '件' : '字';
      let html = `<div class="theme-evidence" style="border-left-color:${escHtml(theme.color || '#b5452f')};">`;
      html += `<div class="theme-evidence-head"><span class="theme-evidence-icon" style="color:${escHtml(theme.color || '#b5452f')};">${escHtml(theme.icon || '')}</span><strong>主題図：${escHtml(theme.name)}</strong>`;
      if (e && e.value) html += `<span class="theme-evidence-val">${fmtNum(e.value)}${unit}</span>`;
      html += `</div>`;
      if (!e || !e.value) {
        html += `<div style="font-size:11.5px;color:var(--text-muted);">この府州には「${escHtml(theme.name)}」に該当する記載は見つかりません。</div>`;
      } else {
        if (e.breakdown) {
          const items = Object.entries(e.breakdown).sort((a, b) => b[1] - a[1]).slice(0, 8);
          if (items.length) {
            html += `<div class="theme-evidence-tags">`;
            for (const [k, v] of items) {
              html += `<span class="theme-tag">${escHtml(k)}<em>${theme.mode === 'hits' ? v : `${fmtNum(v)}字`}</em></span>`;
            }
            html += `</div>`;
          }
        }
        if (e.entries && e.entries.length) {
          html += `<div class="theme-evidence-sub">代表項目：${escHtml(e.entries.join('・'))}</div>`;
        }
        if (e.hits && e.hits.length) {
          html += `<div class="theme-evidence-sub">根拠箇所（原文抜粋）：</div><ul class="theme-evidence-hits">`;
          for (const h of e.hits) {
            html += `<li><span class="theme-hit-meta">${escHtml(h.section)}・「${escHtml(h.term)}」</span><span class="theme-hit-snippet">${escHtml(h.snippet)}</span></li>`;
          }
          html += `</ul>`;
        }
        const note =
          theme.mode === 'hits'
            ? '文脈手がかり語による原文の簡易抽出（出現数）。'
            : `${(theme.sections || []).join('・')}の収録字数。`;
        html += `<div style="font-size:10.5px;color:var(--text-muted);margin-top:4px;">※${escHtml(note)}原文・現代語訳は下の十二子目タブから確認できます。</div>`;
      }
      html += `</div>`;
      return html;
    }

    _renderCard(pref) {
      const statusLabel = pref.status === 'missing' ? '全闕' : pref.is_partial ? '残簡' : '存巻';
      this.genKicker.textContent = `${pref.dao} · ${pref.vol_label} · ${statusLabel}`;
      let heading = pref.name;
      if (pref.kind && pref.kind !== '州' && pref.kind !== '行在所' && pref.kind !== '府' && pref.kind !== '軍' && pref.kind !== '監') heading += `（${pref.kind}）`;
      this.genHeading.textContent = heading;
      const subParts = [];
      if (pref.seat) subParts.push(`治所: ${pref.seat}`);
      if (pref.coord) subParts.push(`座標: [${pref.coord[0].toFixed(2)}, ${pref.coord[1].toFixed(2)}]`);
      if (pref.aliases && pref.aliases.length) subParts.push(`別称: ${pref.aliases.slice(0, 6).join('・')}`);
      this.genSub.textContent = subParts.join(' ｜ ');

      const loaded = this.textsLoaded;
      const sections = loaded ? pref._sections || {} : null;
      const buque = loaded ? pref._buque || [] : [];
      const secKeys = pref.section_keys || [];
      const secChars = pref.section_chars || {};

      let html = '';
      html += `<div style="display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin-bottom:4px;">`;
      html += `<span class="status-badge ${pref.status === 'missing' ? 'is-missing' : pref.is_partial ? 'is-partial' : 'is-extant'}">${statusLabel}</span>`;
      if (pref.name === '行在所') html += `<span class="status-badge is-extant">南宋行在所</span>`;
      else if (pref.is_capital) html += `<span class="status-badge is-extant">南宋の都</span>`;
      if (pref.buque_count) html += `<span class="status-badge is-buque">補闕 ${pref.buque_count}件・${fmtNum(pref.buque_chars)}字</span>`;
      if (pref.coord_source_label) html += `<span class="status-badge is-plain" title="${escHtml(pref.coord_note || '')}">座標: ${escHtml(pref.coord_source_label)}</span>`;
      html += `<span style="font-size:11px;color:var(--text-muted);">${escHtml(pref.dao)} · ${escHtml(pref.vol_label)}${pref.char_count ? ` · 本文 ${fmtNum(pref.char_count)}字` : ''}</span></div>`;
      if (pref.coord_note) {
        html += `<div style="font-size:10.5px;color:var(--text-muted);margin:0 0 5px;">※配置根拠：${escHtml(pref.coord_note)}</div>`;
      }

      if (pref.status === 'missing') {
        html += `<div class="info-notice warn"><strong>原本全闕（${escHtml(pref.vol_label)}）。</strong>底本目録は当巻を闕とする。${
          pref.buque_count
            ? `岑建功『輿地紀勝補闕』により逸文 ${pref.buque_count} 件（${fmtNum(pref.buque_chars)}字）を輯録する。`
            : '『補闕』逸文・現代語訳ともに収録なし（欠巻30府州のうち逸文未収録7府州の1つ）。'
        }</div>`;
      } else if (pref.is_partial) {
        html += `<div class="info-notice partial"><strong>残簡（部分伝存）。</strong>${escHtml(pref.partial_note || '目録は闕とするが断簡が伝存する。')}${
          pref.buque_count ? ` ほかに『補闕』逸文 ${pref.buque_count} 件（${fmtNum(pref.buque_chars)}字）。` : ''
        }</div>`;
      }
      if (pref.name === '行在所') {
        html += `<div class="info-notice buque">巻一は南宋の都・臨安府（杭州）の行宮・官省・郊廟・軍営などを詳述する。行在の置かれた臨安府（巻二）と併せて参照。</div>`;
      }
      if (pref.name === '臨安府') {
        html += `<div class="info-notice partial"><strong>底本目録の脱条・巻頭欠落。</strong>識典古籍所収底本の卷末目録は卷第二の一条を欠き「卷三，嘉興府」へ続くが、卷二本文（本巻）は伝存するため目録を補い臨安府として収録した。本文は巻頭（杭州陞格以前の沿革）を欠き「守杭州，是年歲在丙午…」から始まる。行在所の條（卷一）と併せて参照。</div>`;
      }
      if (pref.name === '寶慶府') {
        html += `<div class="info-notice partial"><strong>巻頭欠落。</strong>卷五十九の本文は巻頭を欠き、途中「縣爲昭陽縣…」から始まる。末尾には「今皇上登極，以潛藩陞寶慶府」と宝慶元年（1225）の昇格を記す。</div>`;
      }

      html += this._themeEvidenceHtml(pref);

      if (!loaded || !this.jaLoaded) {
        const loadMsg = !loaded
          ? '原文・現代語訳データ（原文 約176万字）を読み込み中…'
          : '現代語訳データを読み込み中…';
        html += `<div style="font-size:12px;color:var(--text-muted);padding:14px 4px;">${loadMsg}</div>`;
        this.genBody.innerHTML = html;
        return;
      }

      // タブ一覧と初期タブ
      const tabs = [];
      for (const k of secKeys) tabs.push({ key: k, label: k, chars: secChars[k] || 0, buque: false });
      if (buque.length) tabs.push({ key: 'buque', label: '補闕逸文', chars: pref.buque_chars || 0, buque: true });
      let active = this._requestedTab;
      if (!active || !tabs.some((t) => t.key === active)) {
        if (pref.name === '行在所') {
          active = tabs.length ? tabs[0].key : null;
        } else {
          const def = tabs.find((t) => t.key === '府州沿革') || tabs.find((t) => t.key === '縣沿革') || tabs.find((t) => !t.buque) || tabs[0];
          active = def ? def.key : null;
        }
      }
      this._activeCardTab = active;

      // 十二子目 収録内訳（折りたたみ）
      if (pref.name === '行在所') {
        const c = secChars['行在所'] || 0;
        html += `<details class="sec-overview"><summary>収録内訳：行在所（${fmtNum(c)}字）</summary>
          <div class="sec-bar-row${active === '行在所' ? ' is-active' : ''}" data-card-tab="行在所" role="button" tabindex="0"><span class="sec-bar-label">行在所</span><span class="sec-bar-track"><span class="sec-bar-fill" style="width:100%"></span></span><span class="sec-bar-val">${fmtNum(c)}字</span></div></details>`;
      } else {
        const maxSec = Math.max(1, ...SECTION_KEYS.map((k) => secChars[k] || 0));
        const maxAll = Math.max(maxSec, pref.buque_chars || 1);
        html += `<details class="sec-overview"><summary>十二子目 収録内訳（${secKeys.length}/12門・本文 ${fmtNum(pref.char_count)}字${
          pref.buque_count ? ` ／ 補闕 ${fmtNum(pref.buque_chars)}字` : ''
        }）</summary>`;
        for (const k of SECTION_KEYS) {
          const c = secChars[k] || 0;
          const w = c > 0 ? Math.max(3, Math.round((c / maxSec) * 100)) : 0;
          html += `<div class="sec-bar-row${active === k ? ' is-active' : ''}" data-card-tab="${k}" role="button" tabindex="0"><span class="sec-bar-label">${k}</span><span class="sec-bar-track"><span class="sec-bar-fill" style="width:${w}%"></span></span><span class="sec-bar-val">${c > 0 ? `${fmtNum(c)}字` : '—'}</span></div>`;
        }
        if (pref.buque_count > 0) {
          html += `<div class="sec-bar-row${active === 'buque' ? ' is-active' : ''}" data-card-tab="buque" role="button" tabindex="0"><span class="sec-bar-label" style="color:#24624a;font-weight:700;">補闕逸文</span><span class="sec-bar-track"><span class="sec-bar-fill is-buque" style="width:${Math.max(3, Math.round(((pref.buque_chars || 0) / maxAll) * 100))}%"></span></span><span class="sec-bar-val">${fmtNum(pref.buque_chars || 0)}字</span></div>`;
        }
        html += `</details>`;
      }

      if (!tabs.length) {
        html += `<div class="info-notice">原文・逸文ともに現存しない。</div>`;
        this.genBody.innerHTML = html;
        return;
      }

      html += `<div class="sec-tabs" role="tablist">`;
      for (const t of tabs) {
        html += `<button type="button" class="sec-tab-btn${t.buque ? ' is-buque-tab' : ''}${t.key === active ? ' is-active' : ''}" data-card-tab="${escHtml(t.key)}" role="tab">${escHtml(t.label)}<span class="tab-cnt">${t.buque ? `${buque.length}件` : fmtNum(t.chars)}</span></button>`;
      }
      html += `</div>`;

      html += `<div id="card-tab-body">`;
      if (active === 'buque') {
        html += `<div class="info-notice buque"><strong>岑建功『輿地紀勝補闕』所輯逸文（${buque.length}件・${fmtNum(pref.buque_chars || 0)}字）。</strong>清人が他書（一統志・方輿紀要・輿地碑目など）の引文から輯録したもので、按語・出典注記を含む。現代語訳の文末「▶原文を見る」から原文を確認できる。</div>`;
        for (let i = 0; i < buque.length; i++) {
          const b = buque[i];
          const raw = b.text || '';
          const jaText = ((pref._jaBuque || [])[i] || '').trim();
          const fOrig = this._formatTextHtml(raw, true, 0);
          const headLabel = `${escHtml(b.title || '補闕')}${buque.length > 1 ? `（その${i + 1}）` : ''}・${escHtml(pref.name)}`;
          if (jaText) {
            const fJa = this._formatTextHtml(jaText, true, 0);
            const oid = `orig-buque-${i}`;
            html += `<div class="buque-item"><div class="buque-item-head"><span>${headLabel}<span class="ja-badge">現代語訳</span></span><span style="font-weight:400;color:var(--text-muted);">${fmtNum(raw.length)}字</span></div><div class="section-text-box is-ja">${fJa.html}</div><div class="orig-link-row"><span class="orig-link-note">原文（漢文）${fmtNum(raw.length)}字</span><a href="#" class="orig-link" role="button" aria-expanded="false" data-orig-toggle="${oid}">▶原文を見る</a></div><div class="orig-text-box" id="${oid}" hidden><div class="orig-box-head">原文（漢文）</div>${fOrig.html}</div></div>`;
          } else {
            const missNote = this.jaLoadFailed
              ? '現代語訳データを読み込めなかったため、原文を表示しています。'
              : 'この補闕逸文は現代語訳が未収録のため、原文を表示しています。';
            html += `<div class="buque-item"><div class="buque-item-head"><span>${headLabel}</span><span style="font-weight:400;color:var(--text-muted);">${fmtNum(raw.length)}字</span></div><div class="info-notice partial" style="margin:0 0 5px;">${missNote}</div><div class="section-text-box">${fOrig.html}</div></div>`;
          }
        }
      } else if (active) {
        const raw = (sections && sections[active]) || '';
        const chars = secChars[active] || raw.length;
        const jaText = ((pref._jaSections || {})[active] || '').trim();
        if (jaText) {
          html += `<div class="section-subhead"><span>${escHtml(active)}<span class="ja-badge">現代語訳</span></span><span style="font-weight:400;color:var(--text-muted);font-size:11px;">${escHtml(pref.name)} · ${escHtml(pref.vol_label)} · 原文 ${fmtNum(chars)}字</span></div>`;
          const f = this._formatTextHtml(jaText, this._cardExpanded, 2800);
          html += `<div class="section-text-box is-ja" id="card-section-text">${f.html || '<p style="color:var(--text-muted)">（現代語訳なし）</p>'}</div>`;
          if (f.truncated) {
            html += `<button type="button" id="btn-card-more">続きを読む（残り ${fmtNum(f.remain)}字／全 ${fmtNum(jaText.length)}字）</button>`;
          }
          const fOrig = this._formatTextHtml(raw, true, 0);
          html += `<div class="orig-link-row"><span class="orig-link-note">原文（漢文）${fmtNum(raw.length)}字</span><a href="#" class="orig-link" role="button" aria-expanded="false" data-orig-toggle="orig-section">▶原文を見る</a></div>`;
          html += `<div class="orig-text-box" id="orig-section" hidden><div class="orig-box-head">原文（漢文）</div>${fOrig.html || '<p style="color:var(--text-muted)">（原文なし）</p>'}</div>`;
        } else {
          html += `<div class="section-subhead"><span>${escHtml(active)}（原文・${fmtNum(chars)}字）</span><span style="font-weight:400;color:var(--text-muted);font-size:11px;">${escHtml(pref.name)} · ${escHtml(pref.vol_label)}</span></div>`;
          const missNote = raw && this.jaLoadFailed
            ? '現代語訳データを読み込めなかったため、原文を表示しています。'
            : 'この子目は現代語訳が未収録のため、原文を表示しています。';
          if (raw) html += `<div class="info-notice partial" style="margin:0 0 5px;">${missNote}</div>`;
          const f = this._formatTextHtml(raw, this._cardExpanded, 2800);
          html += `<div class="section-text-box" id="card-section-text">${f.html || '<p style="color:var(--text-muted)">（本文なし）</p>'}</div>`;
          if (f.truncated) {
            html += `<button type="button" id="btn-card-more">続きを読む（残り ${fmtNum(f.remain)}字／全 ${fmtNum(raw.length)}字）</button>`;
          }
        }
      }
      html += `</div>`;
      this.genBody.innerHTML = html;
    }

    /* ------------------------------------------------------------------ */
    /* 検索                                                                */
    /* ------------------------------------------------------------------ */
    _normSection(p, k) {
      if (!p._normSec) p._normSec = {};
      if (p._normSec[k] == null) p._normSec[k] = normalizeSearchText((p._sections && p._sections[k]) || '');
      return p._normSec[k];
    }

    _normBuque(p) {
      if (!p._normBq) p._normBq = (p._buque || []).map((b) => normalizeSearchText(b.text || ''));
      return p._normBq;
    }

    _snippet(raw, pos, qLen) {
      const start = Math.max(0, pos - 24);
      const end = Math.min(raw.length, pos + qLen + 40);
      return (start > 0 ? '…' : '') + raw.slice(start, end).replace(/\s*\n\s*/g, ' ') + (end < raw.length ? '…' : '');
    }

    _runSearch(q, resList) {
      const qNorm = normalizeSearchText(q);
      if (!qNorm) {
        resList.classList.add('is-hidden');
        return;
      }
      const hits = [];
      const MAX = 30;
      const matches = (t) => {
        if (!t) return false;
        return normalizeSearchText(t).includes(qNorm);
      };

      // 1. 府州名・別称・治所
      for (const p of this.data.prefectures) {
        if (matches(p.name) || (p.aliases || []).some((a) => matches(a)) || matches(p.seat)) {
          const st = p.status === 'missing' ? '原本全闕' : p.is_partial ? '残簡' : '存巻';
          hits.push({
            label: `【府州】${p.name}（${p.dao} · ${p.vol_label}）`,
            sub: `${st} ・ 本文 ${fmtNum(p.char_count)}字${p.buque_count ? ` ・ 補闕 ${p.buque_count}件` : ''}${p.aliases && p.aliases.length ? ` ・ 別称: ${p.aliases.join('・')}` : ''}`,
            act: () => this.openPrefectureDetail(p, true),
          });
        }
      }

      // 2. 所属県
      if (hits.length < MAX) {
        for (const p of this.data.prefectures) {
          const c = (p.counties || []).find((cn) => matches(cn));
          if (c) {
            hits.push({
              label: `【県】${c}（${p.name} · ${p.dao}）`,
              sub: `${p.vol_label}「縣沿革」${p.status === 'missing' ? '（原本全闕・補闕参照）' : ''}`,
              act: () => this.openPrefectureDetail(p, true, { tab: '縣沿革' }),
            });
            if (hits.length >= MAX) break;
          }
        }
      }

      // 3. 十二子目カテゴリ
      if (hits.length < MAX) {
        for (const k of SECTION_KEYS) {
          const nk = normalizeSearchText(k);
          if (nk.includes(qNorm) || (qNorm.length >= 2 && qNorm.includes(nk))) {
            hits.push({
              label: `【十二子目】${k}`,
              sub: '十二子目モードで府州別の収録文字数分布を表示',
              act: () => {
                this.activeSectionKey = k;
                this._syncSectionPills();
                this.setDisplayMode('sections');
              },
            });
          }
        }
        for (const t of this.themes) {
          if (matches(t.name) || matches(t.short) || matches(t.id)) {
            hits.push({
              label: `【主題図】${t.name}`,
              sub: `${t.prefecture_count}府州・計 ${fmtNum(t.total)}${t.unit} — 主題別比例シンボル分布を表示`,
              act: () => {
                this.activeThemeId = t.id;
                this._syncThemePills();
                this.setDisplayMode('theme');
              },
            });
          }
        }
        if (matches('補闕') || matches('逸文') || matches('缺巻') || matches('欠巻')) {
          hits.push({
            label: '【表示モード】缺巻・補闕',
            sub: '全闕30府州・残簡1（濠州）・補闕逸文69府州の分布を表示',
            act: () => this.setDisplayMode('missing'),
          });
        }
      }

      // 4. 原文全文・補闕逸文
      if (this.textsLoaded) {
        for (const p of this.data.prefectures) {
          if (hits.length >= MAX) break;
          const keys = p.section_keys || [];
          for (const k of keys) {
            if (hits.length >= MAX) break;
            const raw = (p._sections && p._sections[k]) || '';
            if (!raw) continue;
            const pos = this._normSection(p, k).indexOf(qNorm);
            if (pos >= 0) {
              hits.push({
                label: `【原文・${k}】${p.name}（${p.dao} · ${p.vol_label}）`,
                sub: this._snippet(raw, pos, qNorm.length),
                act: () => this.openPrefectureDetail(p, true, { tab: k }),
              });
            }
          }
          if (p._buque && p._buque.length && hits.length < MAX) {
            const normB = this._normBuque(p);
            for (let i = 0; i < p._buque.length && hits.length < MAX; i++) {
              const pos = normB[i].indexOf(qNorm);
              if (pos >= 0) {
                const raw = p._buque[i].text || '';
                hits.push({
                  label: `【補闕逸文・${p._buque[i].title || '補闕'}】${p.name}（${p.vol_label}）`,
                  sub: this._snippet(raw, pos, qNorm.length),
                  act: () => this.openPrefectureDetail(p, true, { tab: 'buque' }),
                });
              }
            }
          }
        }
      }

      const visible = hits.slice(0, MAX);
      if (!visible.length) {
        resList.innerHTML = `<li style="padding:8px 12px;font-size:12px;color:var(--text-muted);">「${escHtml(q)}」に一致する項目はありません</li>`;
      } else {
        let listHtml = visible
          .map(
            (h, i) => `<li class="search-res-item" data-idx="${i}" role="option" style="padding:7px 12px;cursor:pointer;border-bottom:1px solid rgba(43,38,34,0.07);">
            <div style="font-size:12.5px;font-weight:600;color:var(--text-main);">${escHtml(h.label)}</div>
            <div style="font-size:11px;color:var(--text-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escHtml(h.sub)}</div>
          </li>`
          )
          .join('');
        if (!this.textsLoaded) {
          listHtml += `<li style="padding:6px 12px;font-size:11px;color:var(--text-muted);background:rgba(43,38,34,0.04);">原文全文（約176万字）を読み込み中… 読み込み完了後に原文も検索できます</li>`;
        }
        resList.innerHTML = listHtml;
        resList.querySelectorAll('.search-res-item').forEach((li) => {
          li.addEventListener('click', () => {
            const h = visible[Number(li.dataset.idx)];
            resList.classList.add('is-hidden');
            if (h) h.act();
          });
        });
      }
      resList.classList.remove('is-hidden');
    }

    /* ------------------------------------------------------------------ */
    /* ホバーチップ                                                        */
    /* ------------------------------------------------------------------ */
    _routeTipHtml(r) {
      const kindLabels = { canal: '大運河', road: '官道（駅路）', sea: '海路', person: '人物足跡' };
      let html = `<strong>${escHtml(r.name)}</strong>（${escHtml(kindLabels[r.kind || r.group] || 'ルート')}）`;
      if (r.note) html += `<br/><span style="font-size:11px;color:#f0e6d8;line-height:1.5;">${escHtml(r.note)}</span>`;
      if (r.points && r.points.length) {
        html += `<br/><span style="font-size:10.5px;color:#f0e6d8;">経由: ${escHtml(r.points.map((p) => p.label || p.name).join(' → '))}</span>`;
      }
      return html;
    }

    _prefTipHtml(p) {
      const status = p.status === 'missing' ? '全闕' : p.is_partial ? '残簡' : '存巻';
      const mode = this.displayMode;
      let line2 = '';
      if (mode === 'theme') {
        const theme = this._activeTheme();
        const e = theme && theme.counts ? theme.counts[p.id] : null;
        if (theme) {
          if (!e || !e.value) {
            line2 = `<br/><span style="font-size:11px;color:#f0e6d8">${escHtml(theme.name)}: 該当記載なし</span>`;
          } else {
            const unit = theme.mode === 'hits' ? '件' : '字';
            const bd = Object.entries(e.breakdown || {})
              .sort((a, b) => b[1] - a[1])
              .slice(0, 5)
              .map(([k, v]) => `${k}${theme.mode === 'hits' ? '×' + v : ' ' + fmtNum(v) + '字'}`)
              .join('・');
            line2 = `<br/><span style="font-size:11px;color:#f0e6d8">${escHtml(theme.name)}: <strong>${fmtNum(e.value)}${unit}</strong>${
              bd ? `（${escHtml(bd)}）` : ''
            }</span>`;
          }
        }
      } else if (mode === 'sections' && p.status !== 'missing') {
        const key = this.activeSectionKey;
        const c = key === 'ALL' ? p.char_count : (p.section_chars || {})[key] || 0;
        const label = key === 'ALL' ? '本文総字数' : key;
        line2 = `<br/><span style="font-size:11px;color:#f0e6d8">${escHtml(label)}: <strong>${c ? `${fmtNum(c)}字` : '門なし（記載なし）'}</strong>${
          key !== 'ALL' && c ? `（全${fmtNum(p.char_count)}字の${Math.round((c / p.char_count) * 100)}%）` : ''
        }</span>`;
      } else if (p.status === 'missing') {
        line2 = `<br/><span style="font-size:11px;color:#f0e6d8">補闕逸文: ${p.buque_count ? `${p.buque_count}件・${fmtNum(p.buque_chars)}字` : 'なし'}</span>`;
      } else {
        line2 = `<br/><span style="font-size:11px;color:#f0e6d8">本文 ${fmtNum(p.char_count)}字 ・ 十二子目 ${p.section_keys.length}門${
          p.buque_count ? ` ・ 補闕 ${p.buque_count}件（${fmtNum(p.buque_chars)}字）` : ''
        }</span>`;
      }
      return `<strong>${escHtml(p.name)}</strong>（${escHtml(p.dao)} · ${escHtml(p.vol_label)} · ${status}）${line2}`;
    }

    _showHoverTip(e, html) {
      this.hoverTip.innerHTML = html;
      this.hoverTip.classList.remove('is-hidden');
      this._moveHoverTip(e);
    }

    _moveHoverTip(e) {
      const rect = this._viewportRect || (this._viewportRect = this.viewportFrame.getBoundingClientRect());
      const x = Math.min(rect.width - 260, Math.max(6, e.clientX - rect.left + 14));
      const y = Math.max(10, e.clientY - rect.top - 36);
      this.hoverTip.style.left = `${x}px`;
      this.hoverTip.style.top = `${y}px`;
    }
  }

  window.addEventListener('DOMContentLoaded', () => {
    window.yudiApp = new YudiAtlasApp();
  });
})();
