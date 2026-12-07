(function () {
  var root = document.documentElement;
  var savedTheme = null;
  try { savedTheme = localStorage.getItem('faultless_theme') || localStorage.getItem('autopilot_theme'); } catch (e) {}
  if (savedTheme === 'dark' || savedTheme === 'light') {
    root.setAttribute('data-theme', savedTheme);
  }
  var themeBtn = document.getElementById('theme-toggle');
  function syncThemeLabel() {
    if (!themeBtn) return;
    var isDark = root.getAttribute('data-theme') === 'dark';
    themeBtn.setAttribute('aria-pressed', isDark ? 'true' : 'false');
    themeBtn.textContent = isDark ? 'Light' : 'Dark';
  }
  syncThemeLabel();
  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try {
        localStorage.setItem('faultless_theme', next);
        localStorage.setItem('autopilot_theme', next);
      } catch (e) {}
      syncThemeLabel();
      renderChart();
    });
  }

  var announcer = document.getElementById('copy-announcer');
  function announce(msg) {
    if (announcer) announcer.textContent = msg;
  }

  // 1-Click Copy Bundles
  var copyEl = document.getElementById('copy-bundle-data');
  var copyMap = {};
  if (copyEl) {
    try { copyMap = JSON.parse(copyEl.textContent || '{}'); } catch (e) { copyMap = {}; }
  }
  document.addEventListener('click', function (ev) {
    var btn = ev.target.closest('.copy-pack-btn');
    if (!btn) return;
    var key = btn.getAttribute('data-copy-key') || '';
    var directText = btn.getAttribute('data-copy-text') || '';
    var payload = directText || copyMap[key] || '';
    var orig = btn.getAttribute('data-label') || btn.textContent;
    function done() {
      btn.textContent = 'Copied ✓';
      btn.setAttribute('data-copied', 'true');
      announce(orig + ' copied to clipboard.');
      setTimeout(function () {
        btn.textContent = orig;
        btn.removeAttribute('data-copied');
      }, 1800);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(payload).then(done).catch(done);
    } else {
      done();
    }
  });

  // Load Insights State
  var insightsEl = document.getElementById('insights-data');
  var STATE = {};
  if (insightsEl) {
    try { STATE = JSON.parse(insightsEl.textContent || '{}'); } catch (e) { STATE = {}; }
  }

  var isLocalApi = (
    (location.hostname === '127.0.0.1' || location.hostname === 'localhost' || location.hostname === '[::1]') &&
    location.protocol.indexOf('http') === 0
  );

  var chartState = {
    mode: 'curriculum',     // 'curriculum' | 'daily'
    window: 'all',          // 'all' | '7' | '14' | 'pillar_a' | 'pillar_b' | 'pillar_c'
    series: {
      views: true,
      devto: true,
      whop: true,
      engagement: true,
      latency: false
    },
    activeIndex: -1
  };

  function getActivePoints() {
    var ts = (STATE && STATE.timeseries) || {};
    var raw = chartState.mode === 'daily' ? (ts.daily || []) : (ts.curriculum || []);
    var filtered = raw.slice();
    if (chartState.window === '7') {
      filtered = filtered.slice(-7);
    } else if (chartState.window === '14') {
      filtered = filtered.slice(-14);
    } else if (chartState.window.indexOf('pillar_') === 0 && chartState.mode === 'curriculum') {
      filtered = filtered.filter(function (p) { return p.pillar === chartState.window; });
    }
    return filtered;
  }

  function svgEl(tag, attrs) {
    var el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (var k in attrs) {
      if (Object.prototype.hasOwnProperty.call(attrs, k)) {
        el.setAttribute(k, String(attrs[k]));
      }
    }
    return el;
  }

  function renderChart() {
    var svg = document.getElementById('cf-main-svg');
    var tooltip = document.getElementById('cf-chart-tooltip');
    if (!svg) return;
    while (svg.firstChild) svg.removeChild(svg.firstChild);

    var pts = getActivePoints();
    var W = 1060, H = 290;
    var padL = 46, padR = 24, padT = 18, padB = 36;
    var plotW = W - padL - padR;
    var plotH = H - padT - padB;
    var isDark = root.getAttribute('data-theme') === 'dark';

    var colPrimary = isDark ? '#748ffc' : '#364fc7';
    var colDevto = isDark ? '#91a7ff' : '#4c6ef5';
    var colWhop = isDark ? '#2dd4bf' : '#0d9488';
    var colEng = isDark ? '#fbbf24' : '#d97706';
    var colLat = isDark ? '#c084fc' : '#7c3aed';
    var colGrid = isDark ? '#2a2e3d' : '#e3e3ec';
    var colText = isDark ? '#9396a8' : '#62627a';

    if (!pts.length) {
      var emptyTxt = svgEl('text', { x: W / 2, y: H / 2, 'text-anchor': 'middle', fill: colText, 'font-size': '14' });
      emptyTxt.textContent = 'No telemetry points match the selected filter.';
      svg.appendChild(emptyTxt);
      if (tooltip) tooltip.hidden = true;
      return;
    }

    var maxY = 4;
    pts.forEach(function (p) {
      if (chartState.series.views) maxY = Math.max(maxY, Number(p.views || 0));
      if (chartState.series.devto) maxY = Math.max(maxY, Number(p.devto_views || 0));
      if (chartState.series.whop) maxY = Math.max(maxY, Number(p.whop_views || 0));
      if (chartState.series.engagement) maxY = Math.max(maxY, Number(p.engagement || p.clicks || 0));
      if (chartState.series.latency) maxY = Math.max(maxY, Number(p.verify_ms || 0));
    });
    maxY = Math.ceil(maxY * 1.15);

    var defs = svgEl('defs', {});
    var grad = svgEl('linearGradient', { id: 'cfAreaGrad', x1: '0', y1: '0', x2: '0', y2: '1' });
    grad.appendChild(svgEl('stop', { offset: '0%', 'stop-color': colPrimary, 'stop-opacity': isDark ? '0.26' : '0.16' }));
    grad.appendChild(svgEl('stop', { offset: '100%', 'stop-color': colPrimary, 'stop-opacity': '0.0' }));
    defs.appendChild(grad);
    svg.appendChild(defs);

    function xAt(i) {
      if (pts.length === 1) return padL + plotW / 2;
      return padL + (i / (pts.length - 1)) * plotW;
    }
    function yAt(val) {
      return padT + plotH - (Math.max(0, Number(val || 0)) / maxY) * plotH;
    }

    // 4 Cloudflare horizontal dashed gridlines + Y labels
    for (var g = 0; g <= 3; g++) {
      var frac = g / 3;
      var gy = padT + plotH - frac * plotH;
      var gVal = Math.round(maxY * frac);
      svg.appendChild(svgEl('line', {
        x1: padL, y1: gy.toFixed(1), x2: W - padR, y2: gy.toFixed(1),
        stroke: colGrid, 'stroke-width': '1', 'stroke-dasharray': g === 0 ? 'none' : '3 3'
      }));
      var yLbl = svgEl('text', {
        x: padL - 8, y: (gy + 4).toFixed(1),
        'text-anchor': 'end', fill: colText, 'font-size': '11', 'font-family': 'Inter, sans-serif'
      });
      yLbl.textContent = String(gVal);
      svg.appendChild(yLbl);
    }

    // Engagement vertical subtle bars (Cloudflare secondary histogram style)
    if (chartState.series.engagement) {
      var barW = Math.max(4, Math.min(18, (plotW / Math.max(pts.length, 2)) * 0.42));
      pts.forEach(function (p, idx) {
        var ev = Number(p.engagement || p.clicks || 0);
        if (ev <= 0) return;
        var bx = xAt(idx) - barW / 2;
        var by = yAt(ev);
        var bh = Math.max(2, padT + plotH - by);
        svg.appendChild(svgEl('rect', {
          x: bx.toFixed(1), y: by.toFixed(1), width: barW.toFixed(1), height: bh.toFixed(1),
          rx: '2', fill: colEng, opacity: isDark ? '0.38' : '0.28'
        }));
      });
    }

    function drawSeriesLine(getter, color, width, withArea, dashed) {
      var coords = pts.map(function (p, i) { return [xAt(i), yAt(getter(p))]; });
      var dPath = coords.map(function (c, i) {
        return (i === 0 ? 'M ' : 'L ') + c[0].toFixed(1) + ' ' + c[1].toFixed(1);
      }).join(' ');
      if (withArea && coords.length > 1) {
        var areaD = dPath +
          ' L ' + coords[coords.length - 1][0].toFixed(1) + ' ' + (padT + plotH).toFixed(1) +
          ' L ' + coords[0][0].toFixed(1) + ' ' + (padT + plotH).toFixed(1) + ' Z';
        svg.appendChild(svgEl('path', { d: areaD, fill: 'url(#cfAreaGrad)' }));
      }
      var pathAttrs = {
        d: dPath, fill: 'none', stroke: color, 'stroke-width': String(width),
        'stroke-linecap': 'round', 'stroke-linejoin': 'round'
      };
      if (dashed) pathAttrs['stroke-dasharray'] = dashed;
      svg.appendChild(svgEl('path', pathAttrs));
      coords.forEach(function (c) {
        svg.appendChild(svgEl('circle', {
          cx: c[0].toFixed(1), cy: c[1].toFixed(1), r: '2.6',
          fill: isDark ? '#151720' : '#ffffff', stroke: color, 'stroke-width': '1.6'
        }));
      });
    }

    if (chartState.series.whop) {
      drawSeriesLine(function (p) { return p.whop_views || 0; }, colWhop, 1.75, false, '');
    }
    if (chartState.series.devto && !chartState.series.views) {
      drawSeriesLine(function (p) { return p.devto_views || 0; }, colDevto, 1.9, true, '');
    } else if (chartState.series.devto) {
      drawSeriesLine(function (p) { return p.devto_views || 0; }, colDevto, 1.4, false, '4 3');
    }
    if (chartState.series.latency && chartState.mode === 'curriculum') {
      drawSeriesLine(function (p) { return p.verify_ms || 0; }, colLat, 1.6, false, '2 2');
    }
    if (chartState.series.views) {
      drawSeriesLine(function (p) { return p.views || 0; }, colPrimary, 2.25, true, '');
    }

    // X-axis sparse ticks
    var stride = Math.max(1, Math.ceil(pts.length / 9));
    pts.forEach(function (p, idx) {
      if (idx !== 0 && idx !== pts.length - 1 && idx % stride !== 0) return;
      var tx = xAt(idx);
      var tEl = svgEl('text', {
        x: tx.toFixed(1), y: H - 10,
        'text-anchor': idx === 0 ? 'start' : (idx === pts.length - 1 ? 'end' : 'middle'),
        fill: colText, 'font-size': '11', 'font-family': 'Inter, sans-serif'
      });
      tEl.textContent = p.day_label || p.label || '';
      svg.appendChild(tEl);
    });

    // Crosshair group + invisible pointer overlay
    var crossG = svgEl('g', { id: 'cf-crosshair-g', visibility: 'hidden' });
    var crossLine = svgEl('line', {
      x1: padL, y1: padT, x2: padL, y2: padT + plotH,
      stroke: colPrimary, 'stroke-width': '1', 'stroke-dasharray': '3 2'
    });
    var crossDot = svgEl('circle', {
      cx: padL, cy: padT, r: '4.5',
      fill: colPrimary, stroke: isDark ? '#151720' : '#ffffff', 'stroke-width': '2'
    });
    crossG.appendChild(crossLine);
    crossG.appendChild(crossDot);
    svg.appendChild(crossG);

    function showPoint(idx) {
      if (idx < 0 || idx >= pts.length) return;
      chartState.activeIndex = idx;
      var p = pts[idx];
      var cx = xAt(idx);
      var cy = yAt(chartState.series.views ? (p.views || 0) : (p.devto_views || 0));
      crossLine.setAttribute('x1', cx.toFixed(1));
      crossLine.setAttribute('x2', cx.toFixed(1));
      crossDot.setAttribute('cx', cx.toFixed(1));
      crossDot.setAttribute('cy', cy.toFixed(1));
      crossG.setAttribute('visibility', 'visible');

      if (tooltip) {
        tooltip.hidden = false;
        var kicker = p.day_badge ? (p.day_badge + ' · ' + (p.created_date || '')) : ('Date · ' + (p.date || p.label));
        var title = p.title || (p.articles_live + ' Verified Articles Live');
        var rowsHtml =
          '<div class="cf-tooltip-row"><span>Total Views</span><strong>' + Number(p.views || 0) + '</strong></div>' +
          '<div class="cf-tooltip-row"><span>DEV.to Views / Reacts</span><strong>' + Number(p.devto_views || 0) + (p.devto_reactions !== undefined ? (' · ' + (Number(p.devto_reactions || 0) + Number(p.devto_comments || 0)) + ' eng') : '') + '</strong></div>' +
          '<div class="cf-tooltip-row"><span>Whop Forum Views</span><strong>' + Number(p.whop_views || 0) + '</strong></div>' +
          '<div class="cf-tooltip-row"><span>Medium Views / Status</span><strong>' + Number(p.medium_views || 0) + (p.medium_publication ? (' · ' + p.medium_publication) : '') + '</strong></div>' +
          '<div class="cf-tooltip-row"><span>Engagements &amp; Clicks</span><strong>' + Number(p.engagement || p.clicks || 0) + '</strong></div>';
        if (p.verify_ms !== undefined) {
          rowsHtml += '<div class="cf-tooltip-row"><span>Sandbox Runtime</span><strong>' + p.verify_ms + ' ms</strong></div>';
        }
        tooltip.innerHTML =
          '<div class="cf-tooltip-kicker">' + kicker.replace(/</g, '&lt;') + '</div>' +
          '<div class="cf-tooltip-title">' + title.replace(/</g, '&lt;') + '</div>' +
          rowsHtml;
        var pctX = cx / W;
        if (pctX > 0.62) {
          tooltip.style.left = 'auto';
          tooltip.style.right = '0.85rem';
        } else {
          tooltip.style.right = 'auto';
          tooltip.style.left = '3.25rem';
        }
      }
    }

    var hitRect = svgEl('rect', {
      x: padL, y: padT, width: plotW, height: plotH,
      fill: 'transparent', style: 'cursor: crosshair;'
    });
    hitRect.addEventListener('pointermove', function (ev) {
      var box = svg.getBoundingClientRect();
      if (!box.width) return;
      var relX = ((ev.clientX - box.left) / box.width) * W;
      var clamped = Math.max(padL, Math.min(padL + plotW, relX));
      var idx = pts.length === 1 ? 0 : Math.round(((clamped - padL) / plotW) * (pts.length - 1));
      showPoint(idx);
    });
    hitRect.addEventListener('pointerleave', function () {
      chartState.activeIndex = -1;
      crossG.setAttribute('visibility', 'hidden');
      if (tooltip) tooltip.hidden = true;
    });
    svg.appendChild(hitRect);
    if (chartState.activeIndex >= 0 && chartState.activeIndex < pts.length) {
      showPoint(chartState.activeIndex);
    } else if (tooltip) {
      tooltip.hidden = true;
    }
  }

  // Keyboard accessible chart scrubbing
  var stageEl = document.getElementById('cf-chart-region');
  if (stageEl) {
    stageEl.addEventListener('keydown', function (ev) {
      var pts = getActivePoints();
      if (!pts.length) return;
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') {
        ev.preventDefault();
        var next = chartState.activeIndex;
        if (next < 0) next = pts.length - 1;
        else next = ev.key === 'ArrowRight' ? Math.min(pts.length - 1, next + 1) : Math.max(0, next - 1);
        chartState.activeIndex = next;
        renderChart();
        var p = pts[next];
        announce((p.day_badge || p.date || '') + ': ' + (p.views || 0) + ' views, ' + (p.clicks || 0) + ' clicks.');
      } else if (ev.key === 'Escape') {
        chartState.activeIndex = -1;
        renderChart();
      }
    });
    stageEl.addEventListener('blur', function () {
      chartState.activeIndex = -1;
      renderChart();
    });
  }

  // Mode, Window & Legend Toggle Listeners
  document.querySelectorAll('[data-chart-mode]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      chartState.mode = btn.getAttribute('data-chart-mode') || 'curriculum';
      chartState.activeIndex = -1;
      document.querySelectorAll('[data-chart-mode]').forEach(function (b) {
        var on = b === btn;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      renderChart();
    });
  });

  document.querySelectorAll('[data-chart-window]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      chartState.window = btn.getAttribute('data-chart-window') || 'all';
      chartState.activeIndex = -1;
      document.querySelectorAll('[data-chart-window]').forEach(function (b) {
        var on = b === btn;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      renderChart();
    });
  });

  document.querySelectorAll('[data-series-toggle]').forEach(function (chip) {
    chip.addEventListener('click', function () {
      var key = chip.getAttribute('data-series-toggle') || '';
      if (!key) return;
      chartState.series[key] = !chartState.series[key];
      chip.setAttribute('aria-pressed', chartState.series[key] ? 'true' : 'false');
      renderChart();
    });
  });

  // Page-Wise SPA/SSR Router (zero-reload on localhost, real multi-file HTML on static mirror)
  var routerMode = document.body.getAttribute('data-router-mode') || 'multipage';
  var brandTitlePrefix = document.body.getAttribute('data-brand-title') || 'Faultless AI';
  var pageHrefMap = {
    overview: '/',
    platforms: '/platforms',
    actions: '/actions',
    revenue: '/revenue',
    curriculum: '/curriculum'
  };
  var pageLabelMap = {
    overview: 'Overview',
    platforms: 'Platforms',
    actions: 'Action Desk',
    revenue: 'Revenue & SKUs',
    curriculum: 'Curriculum'
  };

  function pageFromPathname(pathname, searchStr) {
    var qMatch = /[?&]page=([a-z]+)/i.exec(searchStr || '');
    if (qMatch && pageLabelMap[qMatch[1].toLowerCase()]) return qMatch[1].toLowerCase();
    var clean = (pathname || '/').replace(/\/+$/, '') || '/';
    if (clean === '/platforms' || clean === '/dashboard/platforms') return 'platforms';
    if (clean === '/actions' || clean === '/dashboard/actions') return 'actions';
    if (clean === '/revenue' || clean === '/dashboard/revenue') return 'revenue';
    if (clean === '/curriculum' || clean === '/dashboard/curriculum') return 'curriculum';
    return 'overview';
  }

  function activatePage(pageKey, opts) {
    var options = opts || {};
    var target = pageLabelMap[pageKey] ? pageKey : 'overview';
    document.querySelectorAll('.cf-page-view').forEach(function (sec) {
      var match = sec.getAttribute('data-page-view') === target;
      sec.hidden = !match;
    });
    document.querySelectorAll('.ed-desk-tab[data-nav-page]').forEach(function (tab) {
      var isCur = tab.getAttribute('data-nav-page') === target;
      tab.classList.toggle('is-active', isCur);
      if (isCur) tab.setAttribute('aria-current', 'page');
      else tab.removeAttribute('aria-current');
    });
    document.body.setAttribute('data-active-page', target);
    document.title = brandTitlePrefix + ' — ' + pageLabelMap[target] + ' · Analytics & Ops';
    if (options.push && window.history && window.history.pushState) {
      window.history.pushState({ page: target }, '', pageHrefMap[target] || '/');
    }
    if (options.scroll !== false) {
      window.scrollTo(0, 0);
    }
    if (options.announce !== false) {
      announce('Viewing ' + pageLabelMap[target] + ' page.');
    }
    if (target === 'overview') {
      renderChart();
    }
  }

  if (routerMode === 'spa-ssr') {
    document.addEventListener('click', function (ev) {
      if (ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
      var link = ev.target.closest('[data-nav-page]');
      if (!link) return;
      var targetPage = link.getAttribute('data-nav-page') || '';
      if (!pageLabelMap[targetPage]) return;
      ev.preventDefault();
      activatePage(targetPage, { push: true, scroll: true, announce: true });
    });
    window.addEventListener('popstate', function () {
      var resolved = pageFromPathname(window.location.pathname, window.location.search);
      activatePage(resolved, { push: false, scroll: true, announce: true });
    });
  } else {
    var initQ = /[?&]page=([a-z]+)/i.exec(window.location.search || '');
    if (initQ && initQ[1]) {
      var qKey = initQ[1].toLowerCase();
      var staticFiles = {
        overview: './dashboard.html',
        platforms: './dashboard-platforms.html',
        actions: './dashboard-actions.html',
        revenue: './dashboard-revenue.html',
        curriculum: './dashboard-curriculum.html'
      };
      var curPage = document.body.getAttribute('data-active-page') || 'overview';
      if (staticFiles[qKey] && qKey !== curPage) {
        window.location.replace(staticFiles[qKey]);
      }
    }
  }

  // Live Curriculum Search, Filter & 8-Per-Page Focused Pagination
  var searchInput = document.getElementById('cf-ledger-search');
  var pagerInfo = document.getElementById('cf-pager-info');
  var pagerBtns = document.getElementById('cf-pager-btns');
  var ledgerFilter = 'all';
  var ledgerPage = 1;
  var ledgerPageSize = 8;
  var ledgerShowAll = false;

  function applyLedgerFilter() {
    var q = (searchInput ? searchInput.value : '').trim().toLowerCase();
    var allCards = Array.prototype.slice.call(document.querySelectorAll('[data-ledger-card]'));
    var matched = [];
    allCards.forEach(function (card) {
      var hay = (card.getAttribute('data-search') || '').toLowerCase();
      var missMed = card.getAttribute('data-missing-medium') === '1';
      var missSub = card.getAttribute('data-missing-substack') === '1';
      var missPat = card.getAttribute('data-missing-patreon') === '1';
      var cardPillar = card.getAttribute('data-pillar') || '';
      var matchQ = !q || hay.indexOf(q) !== -1;
      var matchF = true;
      if (ledgerFilter === 'missing_medium') matchF = missMed;
      else if (ledgerFilter === 'missing_substack') matchF = missSub;
      else if (ledgerFilter === 'missing_patreon') matchF = missPat;
      else if (ledgerFilter.indexOf('pillar_') === 0) matchF = cardPillar === ledgerFilter;
      var ok = matchQ && matchF;
      card.hidden = !ok;
      if (ok) matched.push(card);
      else card.removeAttribute('data-page-hidden');
    });

    var totalMatched = matched.length;
    var totalPages = ledgerShowAll ? 1 : Math.max(1, Math.ceil(totalMatched / ledgerPageSize));
    if (ledgerPage > totalPages) ledgerPage = totalPages;
    if (ledgerPage < 1) ledgerPage = 1;

    var startIdx = ledgerShowAll ? 0 : (ledgerPage - 1) * ledgerPageSize;
    var endIdx = ledgerShowAll ? totalMatched : Math.min(totalMatched, startIdx + ledgerPageSize);

    matched.forEach(function (card, idx) {
      if (idx >= startIdx && idx < endIdx) {
        card.removeAttribute('data-page-hidden');
      } else {
        card.setAttribute('data-page-hidden', '1');
      }
    });

    var countBadge = document.getElementById('cf-ledger-count');
    if (countBadge) {
      countBadge.textContent = totalMatched === 0
        ? '0 dispatches'
        : ('Showing ' + (startIdx + 1) + '–' + endIdx + ' of ' + totalMatched);
    }
    if (pagerInfo) {
      pagerInfo.textContent = totalMatched === 0
        ? 'No matching curriculum dispatches.'
        : ('Showing ' + (startIdx + 1) + '–' + endIdx + ' of ' + totalMatched + ' ordered dispatches');
    }
    if (pagerBtns) {
      pagerBtns.innerHTML = '';
      if (totalMatched > ledgerPageSize) {
        if (!ledgerShowAll) {
          var prevBtn = document.createElement('button');
          prevBtn.type = 'button';
          prevBtn.className = 'cf-page-btn';
          prevBtn.textContent = '← Prev';
          prevBtn.disabled = ledgerPage <= 1;
          prevBtn.addEventListener('click', function () {
            if (ledgerPage > 1) { ledgerPage--; applyLedgerFilter(); }
          });
          pagerBtns.appendChild(prevBtn);

          for (var pIdx = 1; pIdx <= totalPages; pIdx++) {
            (function (pageNum) {
              var numBtn = document.createElement('button');
              numBtn.type = 'button';
              numBtn.className = 'cf-page-btn' + (pageNum === ledgerPage ? ' is-active' : '');
              if (pageNum === ledgerPage) numBtn.setAttribute('aria-current', 'page');
              numBtn.setAttribute('aria-label', 'Curriculum page ' + pageNum);
              numBtn.textContent = String(pageNum);
              numBtn.addEventListener('click', function () {
                ledgerPage = pageNum;
                applyLedgerFilter();
              });
              pagerBtns.appendChild(numBtn);
            })(pIdx);
          }

          var nextBtn = document.createElement('button');
          nextBtn.type = 'button';
          nextBtn.className = 'cf-page-btn';
          nextBtn.textContent = 'Next →';
          nextBtn.disabled = ledgerPage >= totalPages;
          nextBtn.addEventListener('click', function () {
            if (ledgerPage < totalPages) { ledgerPage++; applyLedgerFilter(); }
          });
          pagerBtns.appendChild(nextBtn);
        }

        var toggleAllBtn = document.createElement('button');
        toggleAllBtn.type = 'button';
        toggleAllBtn.className = 'cf-page-btn';
        toggleAllBtn.textContent = ledgerShowAll ? 'Paginate (8 / page)' : ('Show All (' + totalMatched + ')');
        toggleAllBtn.addEventListener('click', function () {
          ledgerShowAll = !ledgerShowAll;
          ledgerPage = 1;
          applyLedgerFilter();
        });
        pagerBtns.appendChild(toggleAllBtn);
      }
    }
  }
  if (searchInput) {
    searchInput.addEventListener('input', function () {
      ledgerPage = 1;
      applyLedgerFilter();
    });
  }
  document.querySelectorAll('[data-ledger-filter]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      ledgerFilter = btn.getAttribute('data-ledger-filter') || 'all';
      ledgerPage = 1;
      document.querySelectorAll('[data-ledger-filter]').forEach(function (b) {
        var on = b === btn;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      applyLedgerFilter();
    });
  });
  applyLedgerFilter();

  function makeBadgeLink(href, label) {
    var a = document.createElement('a');
    a.className = 'badge badge-verified';
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener';
    a.textContent = label;
    return a;
  }

  function makeBadgeSpan(label, verified) {
    var s = document.createElement('span');
    s.className = verified ? 'badge badge-verified' : 'badge';
    s.textContent = label;
    return s;
  }

  function buildHydratedLedgerCard(item, idx) {
    var card = document.createElement('article');
    card.className = 'cf-dispatch-card';
    card.setAttribute('data-ledger-card', '1');
    if (idx >= ledgerPageSize) card.setAttribute('data-page-hidden', '1');
    card.setAttribute('data-pillar', String(item.pillar || ''));
    card.setAttribute('data-missing-medium', item.medium_url ? '0' : '1');
    card.setAttribute('data-missing-substack', item.substack_url ? '0' : '1');
    card.setAttribute('data-missing-patreon', item.patreon_post_id ? '0' : '1');
    card.setAttribute(
      'data-search',
      [item.day_badge || '', item.title || '', item.pillar_label || '', item.pillar || '', item.medium_publication || ''].join(' ')
    );

    var top = document.createElement('div');
    top.className = 'cf-dispatch-top';
    var metaRow = document.createElement('div');
    metaRow.className = 'meta-row';
    var dayBadge = makeBadgeSpan((item.day_badge || '') + ' · ' + Number(item.verify_ms || 0) + ' ms', true);
    dayBadge.className += ' tabular';
    metaRow.appendChild(dayBadge);

    if (item.devto_article_id && item.devto_url) {
      metaRow.appendChild(makeBadgeLink(item.devto_url, 'DEV.to LIVE · ' + Number(item.devto_views || 0) + 'v / ' + (Number(item.devto_reactions || 0) + Number(item.devto_comments || 0)) + 'e ↗'));
    } else {
      metaRow.appendChild(makeBadgeSpan('DEV.to Queued', false));
    }

    if (item.whop_post_id) {
      metaRow.appendChild(makeBadgeSpan('Whop: LIVE FORUM SYNCED · ' + Number(item.whop_views || 0) + 'v', true));
    } else {
      metaRow.appendChild(makeBadgeSpan('Whop: 1-HR PACK READY · ' + Number(item.whop_views || 0) + 'v', false));
    }

    if (item.substack_url) {
      metaRow.appendChild(makeBadgeLink(item.substack_url, 'Substack LIVE ↗'));
    } else {
      metaRow.appendChild(makeBadgeSpan('Substack RSS Ready', false));
    }

    if (item.medium_url) {
      metaRow.appendChild(makeBadgeLink(item.medium_url, 'Medium · ' + (item.medium_publication || 'Live') + ' ↗'));
    } else {
      metaRow.appendChild(makeBadgeSpan('Medium Ready', false));
    }

    if (item.patreon_post_id && item.patreon_url) {
      metaRow.appendChild(makeBadgeLink(item.patreon_url, 'Patreon LIVE ↗'));
    } else {
      metaRow.appendChild(makeBadgeSpan('Patreon MD Ready', false));
    }
    top.appendChild(metaRow);

    var postHref = './posts/' + encodeURIComponent(String(item.slug || '')) + '/index.html';
    var metrics = document.createElement('div');
    metrics.className = 'cf-bar-metrics';
    var viewsSpan = document.createElement('span');
    var viewsStrong = document.createElement('strong');
    viewsStrong.textContent = String(Number(item.views || 0));
    viewsSpan.appendChild(viewsStrong);
    viewsSpan.appendChild(document.createTextNode(' total views'));
    metrics.appendChild(viewsSpan);
    var dotSpan = document.createElement('span');
    dotSpan.textContent = '·';
    metrics.appendChild(dotSpan);
    var wordsSpan = document.createElement('span');
    wordsSpan.textContent = String(Number(item.word_count || 0)) + ' words';
    metrics.appendChild(wordsSpan);
    var prevLink = document.createElement('a');
    prevLink.className = 'quiet-link';
    prevLink.href = postHref;
    prevLink.textContent = 'Preview →';
    metrics.appendChild(prevLink);
    top.appendChild(metrics);
    card.appendChild(top);

    var h3 = document.createElement('h3');
    h3.className = 'cf-dispatch-title';
    var titleLink = document.createElement('a');
    titleLink.href = postHref;
    titleLink.textContent = String(item.title || '');
    h3.appendChild(titleLink);
    card.appendChild(h3);

    var details = document.createElement('details');
    details.className = 'cf-drawer';
    var summary = document.createElement('summary');
    summary.textContent = 'Syndication & 1-Click Copy Packs (' + String(item.day_label || '') + ')';
    details.appendChild(summary);
    var ctaRow = document.createElement('div');
    ctaRow.className = 'cta-row';
    ctaRow.style.paddingTop = '0.5rem';
    ctaRow.setAttribute('role', 'group');
    ctaRow.setAttribute('aria-label', 'Syndication actions for ' + String(item.title || ''));

    var whopBtn = document.createElement('a');
    whopBtn.className = 'btn btn-primary';
    whopBtn.href = String(item.whop_site_url || item.canonical_url || '#');
    whopBtn.target = '_blank';
    whopBtn.rel = 'noopener';
    whopBtn.textContent = 'Open on faultlessai.whop.site ↗';
    ctaRow.appendChild(whopBtn);

    var studioBtn = document.createElement('a');
    studioBtn.className = 'btn';
    studioBtn.href = './studio.html';
    studioBtn.textContent = 'Open Rich Copy Studio →';
    ctaRow.appendChild(studioBtn);

    var copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'btn copy-pack-btn';
    copyBtn.setAttribute('data-copy-text', String(item.canonical_url || ''));
    copyBtn.setAttribute('data-label', 'Copy Canonical URL');
    copyBtn.textContent = 'Copy Canonical URL';
    ctaRow.appendChild(copyBtn);

    details.appendChild(ctaRow);
    card.appendChild(details);
    return card;
  }

  function hydrateFromCurriculumLedgerJson() {
    if (routerMode !== 'multipage') return;
    if (typeof fetch !== 'function' || !location.protocol || location.protocol.indexOf('http') !== 0) return;
    fetch('./curriculum_ledger.json')
      .then(function (r) {
        if (!r || !r.ok) throw new Error('ledger_unavailable');
        return r.json();
      })
      .then(function (payload) {
        if (!payload || !Array.isArray(payload.articles) || !payload.articles.length) return;
        var list = payload.articles;
        if (STATE && STATE.timeseries && list.length > (STATE.timeseries.curriculum || []).length) {
          STATE.timeseries.curriculum = list;
          renderChart();
        }
        var ledgerHost = document.getElementById('cf-ledger-list');
        if (ledgerHost) {
          while (ledgerHost.firstChild) ledgerHost.removeChild(ledgerHost.firstChild);
          list.forEach(function (item, idx) {
            ledgerHost.appendChild(buildHydratedLedgerCard(item, idx));
          });
          var totalBadge = document.getElementById('cf-ledger-total-badge');
          if (totalBadge) totalBadge.textContent = list.length + ' Verified Total';
          applyLedgerFilter();
        }
        var slugSelect = document.getElementById('m-slug');
        if (slugSelect && list.length > slugSelect.options.length) {
          while (slugSelect.firstChild) slugSelect.removeChild(slugSelect.firstChild);
          list.forEach(function (item) {
            var opt = document.createElement('option');
            opt.value = String(item.slug || '');
            opt.textContent = String(item.day_badge || '') + ' — ' + String(item.title || '').slice(0, 58);
            slugSelect.appendChild(opt);
          });
        }
      })
      .catch(function () {});
  }
  hydrateFromCurriculumLedgerJson();

  // Hot-update KPIs & Platform Bars when /api/actions/* returns fresh insights
  function applyFreshInsights(nextInsights) {
    if (!nextInsights || !nextInsights.kpis) return;
    STATE = nextInsights;
    var k = nextInsights.kpis;
    var mapIds = {
      'kpi-total-views': k.total_views,
      'kpi-total-clicks': k.total_clicks,
      'kpi-ctr-sub': k.ctr_pct + '% CTR · ' + k.total_reactions + ' reacts · ' + k.total_comments + ' comments',
      'kpi-net-usd': '$' + Number(k.net_usd || 0).toFixed(2),
      'kpi-curriculum': k.verified_articles + ' / ' + k.target_articles
    };
    if (nextInsights.daily_budget) {
      var db = nextInsights.daily_budget;
      var ac = db.active_cycle || {};
      var rw = db.runway || {};
      var vt = db.views_target || {};
      var tUsd = Number(db.target_usd || 2).toFixed(2);
      mapIds['kpi-net-sub'] = 'Today 3:30p: $' + Number(ac.net_usd || 0).toFixed(2) + '/$' + tUsd + ' · Runway: ' + Number(rw.days_funded || 0).toFixed(2) + 'd';
      mapIds['daily-active-net'] = '$' + Number(ac.net_usd || 0).toFixed(2) + ' / $' + tUsd;
      mapIds['daily-active-views'] = Number(vt.cycle_views_gained || 0).toLocaleString() + ' / ' + Number(vt.target_views || db.daily_views_target || 1000).toLocaleString();
      mapIds['daily-runway-days'] = Number(rw.days_funded || 0).toFixed(2) + ' Days Funded ($' + Number(rw.cumulative_net_usd || 0).toFixed(2) + ' net)';
      var acPct = Math.min(100, Math.max(0, Number(ac.progress_pct || 0)));
      var vtPct = Math.min(100, Math.max(0, Number(vt.progress_pct || 0)));
      var rwPct = Math.min(100, Math.max(0, Number(rw.progress_pct || 0)));
      var af = document.getElementById('daily-active-fill');
      if (af) {
        af.style.width = acPct.toFixed(1) + '%';
        if (af.parentElement) af.parentElement.setAttribute('aria-valuenow', String(Math.round(acPct)));
      }
      var vf = document.getElementById('daily-views-fill');
      if (vf) {
        vf.style.width = vtPct.toFixed(1) + '%';
        if (vf.parentElement) vf.parentElement.setAttribute('aria-valuenow', String(Math.round(vtPct)));
      }
      var rf = document.getElementById('daily-runway-fill');
      if (rf) {
        rf.style.width = rwPct.toFixed(1) + '%';
        if (rf.parentElement) rf.parentElement.setAttribute('aria-valuenow', String(Math.round(rwPct)));
      }
    }
    for (var id in mapIds) {
      var el = document.getElementById(id);
      if (el) el.textContent = String(mapIds[id]);
    }
    renderChart();
  }

  // Live 1-second ticking countdown to daily 3:30 PM Asia/Colombo cutoff
  function updateDailyCutoffCountdown() {
    var nodes = document.querySelectorAll('[data-cutoff-epoch-ms]');
    if (!nodes.length) return;
    var nowMs = Date.now();
    nodes.forEach(function (node) {
      var targetMs = Number(node.getAttribute('data-cutoff-epoch-ms') || 0);
      if (!targetMs) return;
      while (nowMs >= targetMs) {
        targetMs += 86400000;
        node.setAttribute('data-cutoff-epoch-ms', String(targetMs));
      }
      var diffSec = Math.max(0, Math.floor((targetMs - nowMs) / 1000));
      var hrs = Math.floor(diffSec / 3600);
      var mins = Math.floor((diffSec % 3600) / 60);
      var secs = diffSec % 60;
      var pad = function (n) { return n < 10 ? '0' + n : String(n); };
      var prefix = node.getAttribute('data-countdown-prefix') || 'Closes in ';
      var suffix = node.getAttribute('data-countdown-suffix') || ' (3:30 PM IST)';
      node.textContent = prefix + pad(hrs) + 'h ' + pad(mins) + 'm ' + pad(secs) + 's' + suffix;
    });
  }
  updateDailyCutoffCountdown();
  setInterval(updateDailyCutoffCountdown, 1000);

  // Live Sync All Platforms Button
  var syncBtn = document.getElementById('sync-all-btn');
  var syncStatus = document.getElementById('cf-action-status');
  if (syncBtn) {
    syncBtn.addEventListener('click', function () {
      if (!isLocalApi) {
        if (syncStatus) syncStatus.textContent = 'Static snapshot mode — run python3 autopilot.py serve --port 8787 locally for live API sync.';
        announce('Static snapshot mode.');
        return;
      }
      var origTxt = syncBtn.textContent;
      syncBtn.disabled = true;
      syncBtn.textContent = 'Syncing APIs…';
      if (syncStatus) syncStatus.textContent = 'Querying DEV.to v1, Whop v1, and Patreon v2…';
      fetch('/api/actions/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Autopilot-Client': 'dashboard' },
        body: '{}'
      })
        .then(function (r) { return r.json(); })
        .then(function (res) {
          syncBtn.disabled = false;
          if (res && res.ok) {
            syncBtn.textContent = 'Synced ✓';
            applyFreshInsights(res.insights);
            if (syncStatus) syncStatus.textContent = 'Live sync complete (' + (res.insights.kpis.total_views) + ' total views across platforms).';
            announce('All platforms synced successfully.');
            setTimeout(function () { syncBtn.textContent = origTxt; }, 2200);
          } else {
            syncBtn.textContent = origTxt;
            if (syncStatus) syncStatus.textContent = 'Sync error: ' + ((res && res.error) || 'unknown');
          }
        })
        .catch(function (err) {
          syncBtn.disabled = false;
          syncBtn.textContent = origTxt;
          if (syncStatus) syncStatus.textContent = 'Network error reaching localhost server: ' + err;
        });
    });
  }

  // Inline Quick Metric Logger Form
  var metricForm = document.getElementById('cf-metric-form');
  if (metricForm) {
    metricForm.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var fd = new FormData(metricForm);
      var payload = {
        slug: String(fd.get('slug') || ''),
        channel: String(fd.get('channel') || 'medium'),
        views: fd.get('views') !== '' ? Number(fd.get('views')) : null,
        clicks: fd.get('clicks') !== '' ? Number(fd.get('clicks')) : null,
        medium_publication: String(fd.get('medium_publication') || ''),
        medium_url: String(fd.get('medium_url') || '')
      };
      if (!isLocalApi) {
        var cmd = 'python3 autopilot.py log-metrics --slug ' + payload.slug + ' --channel ' + payload.channel +
          (payload.views !== null ? (' --views ' + payload.views) : '') +
          (payload.clicks !== null ? (' --clicks ' + payload.clicks) : '');
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(cmd);
        if (syncStatus) syncStatus.textContent = 'Static mode: CLI log-metrics command copied to clipboard.';
        return;
      }
      fetch('/api/actions/log-metric', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Autopilot-Client': 'dashboard' },
        body: JSON.stringify(payload)
      })
        .then(function (r) { return r.json(); })
        .then(function (res) {
          if (res && res.ok) {
            applyFreshInsights(res.insights);
            if (syncStatus) syncStatus.textContent = 'Saved ' + payload.channel + ' metrics for ' + payload.slug + '.';
            announce('Metrics saved and chart updated.');
          } else if (syncStatus) {
            syncStatus.textContent = 'Validation error: ' + ((res && res.error) || 'invalid input');
          }
        });
    });
  }

  // Inline Order Logger Form
  var orderForm = document.getElementById('cf-order-form');
  if (orderForm) {
    orderForm.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var fd = new FormData(orderForm);
      var payload = {
        storefront: String(fd.get('storefront') || 'whop'),
        order_id: String(fd.get('order_id') || ''),
        gross_usd: String(fd.get('gross_usd') || '6.00'),
        utm_source: String(fd.get('utm_source') || 'devto'),
        sku: String(fd.get('sku') || 'complete-18day-python-reliability-code-pack'),
        slug: String(fd.get('slug') || '')
      };
      if (!isLocalApi) {
        if (syncStatus) syncStatus.textContent = 'Run python3 autopilot.py serve locally to log live orders.';
        return;
      }
      fetch('/api/actions/log-order', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Autopilot-Client': 'dashboard' },
        body: JSON.stringify(payload)
      })
        .then(function (r) { return r.json(); })
        .then(function (res) {
          if (res && res.ok) {
            applyFreshInsights(res.insights);
            if (syncStatus) syncStatus.textContent = 'Logged order ' + payload.order_id + ' ($' + payload.gross_usd + ' gross) — revenue meters updated.';
            announce('Order recorded.');
            orderForm.reset();
          } else if (syncStatus) {
            syncStatus.textContent = 'Order error: ' + ((res && res.error) || 'invalid order');
          }
        });
    });
  }

  renderChart();
})();
