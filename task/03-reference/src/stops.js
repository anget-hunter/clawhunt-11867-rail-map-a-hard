/* stops.js — 站点：圆、分档着色、依次点亮、悬停提示框，以及由点亮集合算出的读数面板。
 *
 * 站点圆半径 = radiusK × √boardings；填充色按 boardings 分四档。
 * 线路描边头部越过站点在线路上的位置时，这个站点点亮；线路筛选只显示 lines 字段含该线的站点，
 * 换乘站的 lines 里有两条线，所以在它所属的任一条线下都显示。
 */
(function () {
  'use strict';

  var DATA = window.RAILMAP_DATA;
  var RailMap = window.RailMap;
  var el = RailMap.el;
  var clamp01 = RailMap.clamp01;

  var TIER_NAMES = ['一档', '二档', '三档', '四档'];
  var LINE_NAMES = {};
  DATA.lines.forEach(function (def) {
    LINE_NAMES[def.id] = def.name;
  });

  var layer = document.getElementById('layer-stops');
  var card = document.querySelector('.map-card');
  var tip = document.getElementById('tip');
  var readLine = document.getElementById('read-line');
  var readCount = document.getElementById('read-count');
  var readTotal = document.getElementById('read-total');
  var readSum = document.getElementById('read-sum');
  var readTop = document.getElementById('read-top');

  document.getElementById('legend-k').textContent = String(DATA.radiusK);

  var stops = DATA.stations.map(function (def) {
    var transfer = def.lines.length > 1;
    var radius = Number(def.radius.toFixed(2));
    var group = el('g', {
      id: def.id,
      'class': 'stop',
      'data-station': def.station,
      'data-lines': def.lines.join('|'),
      'data-order': def.order.join('|'),
      'data-tier': def.tier,
      'data-boardings': def.boardings,
      'aria-label': def.station + '，' + def.lines.join(' / ') + '，上车客流 ' + def.boardings +
        ' 千人次/日，' + TIER_NAMES[def.tier - 1]
    }, layer);

    // 点亮时扩散的一圈光晕，只在点亮那一刻播放，不改变站点圆的大小。
    var glow = el('circle', { 'class': 'stop-glow', cx: def.x, cy: def.y, r: radius + 5 }, group);
    if (transfer) {
      el('circle', { 'class': 'stop-ring', cx: def.x, cy: def.y, r: (radius + 3.4).toFixed(2) }, group);
    }
    var dot = el('circle', { 'class': 'stop-dot', cx: def.x, cy: def.y, r: radius }, group);
    // 透明的命中圈：小站点也容易悬停。
    el('circle', { 'class': 'stop-hit', cx: def.x, cy: def.y, r: Math.max(radius + 5, 11) }, group);
    var label = el('text', {
      'class': 'stop-label',
      x: def.label.x,
      y: def.label.y,
      'text-anchor': def.label.anchor
    }, group);
    label.textContent = def.station;

    var stop = { def: def, group: group, dot: dot, glow: glow, lit: false, visible: true };
    group.addEventListener('mouseenter', function () {
      showTip(stop);
    });
    group.addEventListener('mouseleave', hideTip);
    return stop;
  });

  function ripple(stop) {
    stop.glow.animate(
      [{ transform: 'scale(0.5)', opacity: 0.75 }, { transform: 'scale(1.9)', opacity: 0 }],
      { duration: 620, easing: 'cubic-bezier(0.2, 0.7, 0.3, 1)' }
    );
  }

  // 描边头部越过站点在线路上的位置时点亮；这条线描完时，它的站点全部点亮。
  function isLit(stop, p, filter) {
    var lines = stop.def.lines;
    for (var i = 0; i < lines.length; i++) {
      var id = lines[i];
      if (filter !== 'ALL' && filter !== id) {
        continue;
      }
      var line = RailMap.lineById[id];
      var fraction = RailMap.fractionOf(line, p, filter);
      if (fraction >= 1) {
        return true;
      }
      if (fraction > 0 && stop.def.dist[id] + 1e-6 < fraction * line.length) {
        return true;
      }
    }
    return false;
  }

  // 按当前进度与筛选刷新全部站点，返回 { shown: 显示的站点, lit: 已点亮的站点 }。
  function update(p, filter, animate) {
    var shown = [];
    var lit = [];
    stops.forEach(function (stop) {
      var visible = filter === 'ALL' || stop.def.lines.indexOf(filter) !== -1;
      if (visible !== stop.visible) {
        stop.visible = visible;
        stop.group.classList.toggle('is-hidden', !visible);
      }
      var litNow = visible && isLit(stop, p, filter);
      if (litNow !== stop.lit) {
        stop.lit = litNow;
        stop.group.classList.toggle('is-lit', litNow);
        if (litNow && animate) {
          ripple(stop);
        }
      }
      if (visible) {
        shown.push(stop);
      }
      if (litNow) {
        lit.push(stop);
      }
    });
    return { shown: shown, lit: lit };
  }

  // 读数面板：线路名、站点数、合计客流、最高客流站，都按当前筛选下已点亮的站点现算。
  function renderPanel(state, filter) {
    var count = 0;
    var sum = 0;
    var top = null;
    state.lit.forEach(function (stop) {
      count += 1;
      sum += stop.def.boardings;
      if (!top || stop.def.boardings > top.def.boardings) {
        top = stop;
      }
    });
    readLine.textContent = filter === 'ALL' ? '全部线路' : filter + ' ' + LINE_NAMES[filter];
    readCount.textContent = String(count);
    readTotal.textContent = '/ ' + state.shown.length + ' 站';
    readSum.textContent = String(sum);
    readTop.textContent = top ? top.def.station : '—';
  }

  function tipRow(label, value) {
    var row = document.createElement('div');
    row.className = 'tip-row';
    row.appendChild(document.createTextNode(label + '　'));
    var strong = document.createElement('b');
    strong.textContent = value;
    row.appendChild(strong);
    return row;
  }

  function showTip(stop) {
    var def = stop.def;
    while (tip.firstChild) {
      tip.removeChild(tip.firstChild);
    }
    var name = document.createElement('div');
    name.className = 'tip-name';
    name.textContent = def.station;
    tip.appendChild(name);
    tip.appendChild(tipRow('线路', def.lines.map(function (id) {
      return id + ' ' + LINE_NAMES[id];
    }).join(' · ')));
    tip.appendChild(tipRow('上车客流', def.boardings + ' 千人次/日'));
    tip.appendChild(tipRow('客流档位', TIER_NAMES[def.tier - 1]));
    tip.hidden = false;

    // 提示框放在站点上方；上方放不下就放到下方，左右不出线路图卡片。
    var dotRect = stop.dot.getBoundingClientRect();
    var cardRect = card.getBoundingClientRect();
    var tipWidth = tip.offsetWidth;
    var tipHeight = tip.offsetHeight;
    var left = dotRect.left + dotRect.width / 2 - cardRect.left - tipWidth / 2;
    left = Math.max(8, Math.min(cardRect.width - tipWidth - 8, left));
    var top = dotRect.top - cardRect.top - tipHeight - 12;
    if (top < 8) {
      top = dotRect.bottom - cardRect.top + 12;
    }
    tip.style.left = left + 'px';
    tip.style.top = top + 'px';
  }

  function hideTip() {
    tip.hidden = true;
  }

  RailMap.stops = {
    list: stops,
    update: update,
    renderPanel: renderPanel,
    hideTip: hideTip
  };
})();
