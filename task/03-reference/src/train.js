/* train.js — 列车标记、播放与暂停、进度条、线路筛选，以及对外的时间线接口 window.railMap。
 *
 * 列车标记是圆角矩形车厢，位置与朝向由一条 Web Animations API 动画驱动：
 * 关键帧取自线路折线的每个顶点及其前后 10 个单位，转角处朝向平滑过渡。
 * 列车跟着描边头部走：中心在描边头部后方 trainLag 个单位（起点处贴在起点站），
 * 描边完成时停在终点站前。
 */
(function () {
  'use strict';

  var DATA = window.RAILMAP_DATA;
  var RailMap = window.RailMap;
  var el = RailMap.el;
  var timeline = RailMap.timeline;
  var DURATION = timeline.duration;
  var RAMP = 10;

  function buildFrames(def, length, lag) {
    var pts = def.points.map(function (point) {
      return [point[0], point[1]];
    });
    if (def.closed) {
      pts.push(pts[0]);
    }
    var n = pts.length - 1;
    var seg = [];
    var cum = [0];
    var dir = [];
    var i;
    for (i = 0; i < n; i++) {
      var dx = pts[i + 1][0] - pts[i][0];
      var dy = pts[i + 1][1] - pts[i][1];
      var len = Math.sqrt(dx * dx + dy * dy);
      var angle = Math.atan2(dy, dx) * 180 / Math.PI;
      if (i > 0) {
        while (angle - dir[i - 1] > 180) {
          angle -= 360;
        }
        while (angle - dir[i - 1] < -180) {
          angle += 360;
        }
      }
      seg.push(len);
      cum.push(cum[i] + len);
      dir.push(angle);
    }

    function angleAt(s) {
      var k = 0;
      while (k < n - 1 && s > cum[k + 1]) {
        k++;
      }
      var fromStart = s - cum[k];
      var toEnd = cum[k + 1] - s;
      if (fromStart < RAMP && (k > 0 || def.closed)) {
        var before = k > 0 ? (dir[k - 1] + dir[k]) / 2 : (dir[n - 1] - 360 + dir[0]) / 2;
        return before + (dir[k] - before) * (fromStart / RAMP);
      }
      if (toEnd < RAMP && (k < n - 1 || def.closed)) {
        var after = k < n - 1 ? (dir[k] + dir[k + 1]) / 2 : (dir[n - 1] + dir[0] + 360) / 2;
        return dir[k] + (after - dir[k]) * (1 - toEnd / RAMP);
      }
      return dir[k];
    }

    function pointAt(s) {
      var k = 0;
      while (k < n - 1 && s > cum[k + 1]) {
        k++;
      }
      var t = (s - cum[k]) / seg[k];
      return [
        pts[k][0] + (pts[k + 1][0] - pts[k][0]) * t,
        pts[k][1] + (pts[k + 1][1] - pts[k][1]) * t
      ];
    }

    var travel = length - lag;
    var marks = [0, travel];
    for (i = 0; i <= n; i++) {
      marks.push(cum[i]);
      marks.push(cum[i] - RAMP);
      marks.push(cum[i] + RAMP);
    }
    marks = marks.filter(function (s) {
      return s > 0 && s <= travel;
    }).sort(function (a, b) {
      return a - b;
    });

    var start = pointAt(0);
    var startFrame = 'translate(' + start[0].toFixed(3) + 'px, ' + start[1].toFixed(3) + 'px) rotate(' +
      angleAt(0).toFixed(2) + 'deg)';
    // 描边头部走出 lag 之前，列车停在起点；之后每一帧的位置是「头部位置 − lag」。
    var frames = [
      { transform: startFrame, offset: 0 },
      { transform: startFrame, offset: lag / length }
    ];
    marks.forEach(function (s) {
      var point = pointAt(s);
      frames.push({
        transform: 'translate(' + point[0].toFixed(3) + 'px, ' + point[1].toFixed(3) + 'px) rotate(' +
          angleAt(s).toFixed(2) + 'deg)',
        offset: (s + lag) / length
      });
    });
    frames[frames.length - 1].offset = 1;
    return frames;
  }

  var trains = DATA.lines.map(function (def) {
    var line = RailMap.lineById[def.id];
    var group = el('g', {
      id: 'train-' + def.id,
      'class': 'train',
      'data-line': def.id
    }, document.getElementById('layer-trains'));
    el('rect', { 'class': 'train-body', x: -15, y: -6, width: 30, height: 12, rx: 6, stroke: def.color }, group);
    el('rect', { 'class': 'train-window', x: 5.5, y: -3, width: 5, height: 6, rx: 2, fill: def.color }, group);

    var motion = group.animate(buildFrames(def, line.length, DATA.trainLag), {
      duration: (line.w1 - line.w0) * DURATION,
      delay: line.w0 * DURATION,
      fill: 'both',
      easing: 'linear'
    });
    motion.pause();
    return { id: def.id, group: group, motion: motion };
  });

  var filter = 'ALL';
  var playButton = document.getElementById('play');
  var playText = document.getElementById('play-text');
  var slider = document.getElementById('progress');
  var progressText = document.getElementById('progress-text');
  var filterButtons = Array.prototype.slice.call(document.querySelectorAll('.filter-btn'));
  var raf = 0;
  var dragging = false;
  var wasPlaying = false;

  // 画面是「主时钟时间」的纯函数：描边、列车、点亮集合、面板、进度条都从这一刻的进度算出来。
  function render(animate) {
    var p = timeline.sync(filter);
    var state = RailMap.stops.update(p, filter, animate !== false);

    RailMap.lines.forEach(function (line) {
      line.group.classList.toggle('is-hidden', filter !== 'ALL' && filter !== line.id);
    });
    trains.forEach(function (train) {
      train.motion.currentTime = RailMap.animationTime(RailMap.lineById[train.id], p, filter);
      train.group.classList.toggle('is-hidden', filter !== 'ALL' && filter !== train.id);
    });

    RailMap.stops.renderPanel(state, filter);

    slider.value = String(Math.round(p * 1000));
    slider.style.setProperty('--p', (p * 100).toFixed(2) + '%');
    progressText.textContent = Math.round(p * 100) + '%';

    var playing = timeline.isPlaying();
    playButton.classList.toggle('is-playing', playing);
    playButton.setAttribute('aria-label', playing ? '暂停' : '播放');
    playText.textContent = playing ? '暂停' : timeline.isFinished() ? '重播' : '播放';
  }

  function tick() {
    raf = 0;
    render();
    if (timeline.isPlaying()) {
      raf = requestAnimationFrame(tick);
    }
  }

  function play() {
    timeline.play();
    render();
    if (!raf) {
      raf = requestAnimationFrame(tick);
    }
  }

  function pause() {
    timeline.pause();
    render();
  }

  function setFilter(id) {
    if (id !== 'ALL' && !RailMap.lineById[id]) {
      return;
    }
    filter = id;
    filterButtons.forEach(function (button) {
      var on = button.getAttribute('data-filter') === id;
      button.classList.toggle('is-active', on);
      button.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    RailMap.stops.hideTip();
    render(false);
  }

  playButton.addEventListener('click', function () {
    if (timeline.isPlaying()) {
      pause();
    } else {
      play();
    }
  });
  timeline.master.addEventListener('finish', render);

  slider.addEventListener('pointerdown', function () {
    dragging = true;
    wasPlaying = timeline.isPlaying();
    if (wasPlaying) {
      pause();
    }
  });
  slider.addEventListener('input', function () {
    timeline.seek(Number(slider.value) / 1000);
    render();
  });
  slider.addEventListener('change', function () {
    var resume = dragging && wasPlaying;
    dragging = false;
    wasPlaying = false;
    if (resume) {
      play();
    }
  });
  slider.addEventListener('pointerup', function () {
    setTimeout(function () {
      dragging = false;
      wasPlaying = false;
    }, 0);
  });

  filterButtons.forEach(function (button) {
    button.addEventListener('click', function () {
      setFilter(button.getAttribute('data-filter'));
    });
  });

  // 对外时间线接口（README 有说明）：seek 定位并冻结，play / pause 播放与暂停。
  window.railMap = {
    ready: true,
    duration: DURATION,
    seek: function (p) {
      timeline.seek(p);
      render();
      // 等两帧，让各线生长动画与列车动画的取值落到样式上再返回。
      return new Promise(function (resolve) {
        var done = false;
        function finish() {
          if (!done) {
            done = true;
            resolve();
          }
        }
        requestAnimationFrame(function () {
          requestAnimationFrame(finish);
        });
        setTimeout(finish, 150);
      });
    },
    play: play,
    pause: pause,
    setFilter: setFilter,
    get progress() {
      return timeline.progress();
    },
    get playing() {
      return timeline.isPlaying();
    },
    get filter() {
      return filter;
    }
  };

  render();
  play();
})();
