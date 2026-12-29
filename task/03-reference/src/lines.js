/* lines.js — 线网几何、描边生长与时间线主时钟。
 *
 * 线路沿路径描边生长：每条线是一条 <path>，用 stroke-dasharray 把整条路径变成一段虚线，
 * 生长动画把 stroke-dashoffset 从「整段长度」推到 0，线就从头长到尾。
 *
 * 时间线只有一只钟：主时钟是一条线性、fill: both 的 Web Animations API 动画。
 * 各线的生长动画创建后一律暂停，由主时钟的 currentTime 定位（sync）。
 */
(function () {
  'use strict';

  var DATA = window.RAILMAP_DATA;
  var NS = 'http://www.w3.org/2000/svg';
  var RailMap = (window.RailMap = window.RailMap || {});

  function el(name, attrs, parent) {
    var node = document.createElementNS(NS, name);
    for (var key in attrs) {
      node.setAttribute(key, attrs[key]);
    }
    if (parent) {
      parent.appendChild(node);
    }
    return node;
  }

  function clamp01(value) {
    return value < 0 ? 0 : value > 1 ? 1 : value;
  }

  var DURATION = DATA.duration;

  // 主时钟：播放、暂停、定位都只动它。
  var master = document.getElementById('clock').animate(
    [{ transform: 'scaleX(0)' }, { transform: 'scaleX(1)' }],
    { duration: DURATION, fill: 'both', easing: 'linear' }
  );
  master.pause();
  master.currentTime = 0;

  var layer = document.getElementById('layer-lines');
  var byId = {};

  var lines = DATA.lines.map(function (def) {
    var group = el('g', {
      id: 'line-group-' + def.id,
      'class': 'line-group',
      'data-line': def.id
    }, layer);
    var path = el('path', {
      id: 'line-' + def.id,
      'class': 'line',
      d: def.d,
      stroke: def.color
    }, group);

    // 描边用浏览器量到的路径长度；点亮与列车的模型用数据里的长度（两条相差不到 0.001）。
    var dash = (path.getTotalLength() + DATA.dashPad).toFixed(3);
    path.setAttribute('stroke-dasharray', dash + ' ' + dash);
    path.setAttribute('stroke-dashoffset', dash);

    var w0 = def.window[0];
    var w1 = def.window[1];
    var growth = path.animate(
      [{ strokeDashoffset: dash + 'px' }, { strokeDashoffset: '0px' }],
      { duration: (w1 - w0) * DURATION, delay: w0 * DURATION, fill: 'both', easing: 'linear' }
    );
    growth.pause();

    // 图例与筛选按钮上的线路色也取自这份数据，页面里只有一处线路色。
    document.documentElement.style.setProperty('--' + def.id.toLowerCase(), def.color);

    var line = {
      id: def.id,
      name: def.name,
      color: def.color,
      w0: w0,
      w1: w1,
      length: def.length,
      group: group,
      path: path,
      growth: growth,
      fraction: 0
    };
    byId[def.id] = line;
    return line;
  });

  var timeline = {
    duration: DURATION,
    master: master,

    progress: function () {
      return clamp01(master.currentTime / DURATION);
    },

    isPlaying: function () {
      return master.playState === 'running';
    },

    isFinished: function () {
      return master.playState === 'finished';
    },

    // 定位到进度 p（0–1）并冻结。
    seek: function (p) {
      master.pause();
      master.currentTime = clamp01(p) * DURATION;
    },

    play: function () {
      if (master.currentTime >= DURATION) {
        master.currentTime = 0;
      }
      master.play();
    },

    pause: function () {
      master.pause();
    },

    // 把主时钟的时间交给各线的生长动画，返回当前进度。
    sync: function (filter) {
      var p = clamp01(master.currentTime / DURATION);
      lines.forEach(function (line) {
        line.growth.currentTime = animationTime(line, p, filter);
        line.fraction = fractionOf(line, p, filter);
      });
      return p;
    }
  };

  // 一条线在进度 p、筛选 filter 下长出了多少：按时间窗生长；单线筛选时这条线独占整条时间线。
  function fractionOf(line, p, filter) {
    if (filter === line.id) {
      return clamp01(p);
    }
    return clamp01((p - line.w0) / (line.w1 - line.w0));
  }

  // 生长动画与列车动画要定位到的动画时间。
  function animationTime(line, p, filter) {
    if (filter === line.id) {
      return (line.w0 + clamp01(p) * (line.w1 - line.w0)) * DURATION;
    }
    return clamp01(p) * DURATION;
  }

  RailMap.el = el;
  RailMap.clamp01 = clamp01;
  RailMap.fractionOf = fractionOf;
  RailMap.animationTime = animationTime;
  RailMap.lines = lines;
  RailMap.lineById = byId;
  RailMap.timeline = timeline;
})();
