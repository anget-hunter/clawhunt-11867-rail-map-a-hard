/* 垣川市轨道交通线路图 · 线网与站点数据
 * 由 tools/gen_stations.py 生成（固定种子 11867），请勿手改。
 * boardings：日均上车客流，单位千人次/日；radius = radiusK × √boardings。
 * window：这条线在全局进度 0–1 里的生长时间窗。
 */
window.RAILMAP_DATA = {
  "city": "垣川市",
  "seed": 11867,
  "duration": 16000,
  "dashPad": 30,
  "trainLag": 26,
  "radiusK": 1.2,
  "tierEdges": [40, 70, 100],
  "viewBox": [0, 0, 700, 570],
  "lines": [
    {"id": "L1", "name": "垣环线", "color": "#35d0e6", "window": [0.0, 0.72], "closed": true, "length": 1424.548, "d": "M236 84 L470 84 L540 154 L540 360 L450 450 L170 450 L100 380 L100 174 L190 84 Z", "points": [[236, 84], [470, 84], [540, 154], [540, 360], [450, 450], [170, 450], [100, 380], [100, 174], [190, 84]]},
    {"id": "L2", "name": "砚川线", "color": "#f7b733", "window": [0.14, 0.86], "closed": false, "length": 703.411, "d": "M40 310 L100 250 L210 250 L270 190 L390 190 L450 250 L540 250 L600 310 L644 310", "points": [[40, 310], [100, 250], [210, 250], [270, 190], [390, 190], [450, 250], [540, 250], [600, 310], [644, 310]]},
    {"id": "L3", "name": "星槎线", "color": "#ff6b5e", "window": [0.28, 1.0], "closed": false, "length": 585.304, "d": "M398 16 L330 84 L330 320 L370 360 L370 500 L410 540", "points": [[398, 16], [330, 84], [330, 320], [370, 360], [370, 500], [410, 540]]}
  ],
  "stations": [
    {"id": "stop-01", "station": "垣北门", "lines": ["L1"], "order": [1], "x": 236, "y": 84, "boardings": 67, "tier": 2, "radius": 9.82, "dist": {"L1": 0.0}, "label": {"x": 236, "y": 67.18, "anchor": "middle"}},
    {"id": "stop-02", "station": "观星台", "lines": ["L1", "L3"], "order": [2, 2], "x": 330, "y": 84, "boardings": 126, "tier": 4, "radius": 13.47, "dist": {"L1": 94.0, "L3": 96.167}, "label": {"x": 313.75, "y": 66.75, "anchor": "end"}},
    {"id": "stop-03", "station": "青槐里", "lines": ["L1"], "order": [3], "x": 424, "y": 84, "boardings": 32, "tier": 1, "radius": 6.79, "dist": {"L1": 188.0}, "label": {"x": 424, "y": 70.21, "anchor": "middle"}},
    {"id": "stop-04", "station": "东垣渡", "lines": ["L1", "L2"], "order": [4, 7], "x": 540, "y": 250, "boardings": 111, "tier": 4, "radius": 12.64, "dist": {"L1": 428.995, "L2": 574.558}, "label": {"x": 562.84, "y": 254.2, "anchor": "start"}},
    {"id": "stop-05", "station": "栖云坡", "lines": ["L1"], "order": [5], "x": 495, "y": 405, "boardings": 22, "tier": 1, "radius": 5.63, "dist": {"L1": 602.635}, "label": {"x": 515.63, "y": 409.2, "anchor": "start"}},
    {"id": "stop-06", "station": "南薰门", "lines": ["L1", "L3"], "order": [6, 6], "x": 370, "y": 450, "boardings": 106, "tier": 4, "radius": 12.35, "dist": {"L1": 746.274, "L3": 478.735}, "label": {"x": 354.59, "y": 475.41, "anchor": "end"}},
    {"id": "stop-07", "station": "柳浪堤", "lines": ["L1"], "order": [7], "x": 284, "y": 450, "boardings": 75, "tier": 3, "radius": 10.39, "dist": {"L1": 832.274}, "label": {"x": 284, "y": 475.39, "anchor": "middle"}},
    {"id": "stop-08", "station": "芳甸口", "lines": ["L1"], "order": [8], "x": 198, "y": 450, "boardings": 86, "tier": 3, "radius": 11.13, "dist": {"L1": 918.274}, "label": {"x": 198, "y": 476.13, "anchor": "middle"}},
    {"id": "stop-09", "station": "望川台", "lines": ["L1"], "order": [9], "x": 135, "y": 415, "boardings": 63, "tier": 2, "radius": 9.52, "dist": {"L1": 995.772}, "label": {"x": 116.48, "y": 419.2, "anchor": "end"}},
    {"id": "stop-10", "station": "西垣门", "lines": ["L1"], "order": [10], "x": 100, "y": 330, "boardings": 76, "tier": 3, "radius": 10.46, "dist": {"L1": 1095.269}, "label": {"x": 117.46, "y": 334.2, "anchor": "start"}},
    {"id": "stop-11", "station": "钟鼓巷", "lines": ["L1", "L2"], "order": [11, 2], "x": 100, "y": 250, "boardings": 72, "tier": 3, "radius": 10.18, "dist": {"L1": 1175.269, "L2": 84.853}, "label": {"x": 86.22, "y": 235.22, "anchor": "end"}},
    {"id": "stop-12", "station": "拱辰门", "lines": ["L1"], "order": [12], "x": 145, "y": 129, "boardings": 24, "tier": 1, "radius": 5.88, "dist": {"L1": 1314.909}, "label": {"x": 130.84, "y": 113.84, "anchor": "end"}},
    {"id": "stop-13", "station": "石桥驿", "lines": ["L2"], "order": [1], "x": 40, "y": 310, "boardings": 29, "tier": 1, "radius": 6.46, "dist": {"L2": 0.0}, "label": {"x": 40, "y": 331.46, "anchor": "middle"}},
    {"id": "stop-14", "station": "茶市口", "lines": ["L2"], "order": [3], "x": 170, "y": 250, "boardings": 42, "tier": 2, "radius": 7.78, "dist": {"L2": 154.853}, "label": {"x": 170, "y": 235.22, "anchor": "middle"}},
    {"id": "stop-15", "station": "斜街口", "lines": ["L2"], "order": [4], "x": 240, "y": 220, "boardings": 49, "tier": 2, "radius": 8.4, "dist": {"L2": 237.279}, "label": {"x": 250.05, "y": 240.05, "anchor": "start"}},
    {"id": "stop-16", "station": "垣心台", "lines": ["L2", "L3"], "order": [5, 3], "x": 330, "y": 190, "boardings": 120, "tier": 4, "radius": 13.15, "dist": {"L2": 339.706, "L3": 202.167}, "label": {"x": 346.01, "y": 172.99, "anchor": "start"}},
    {"id": "stop-17", "station": "瓷窑洼", "lines": ["L2"], "order": [6], "x": 420, "y": 220, "boardings": 14, "tier": 1, "radius": 4.49, "dist": {"L2": 442.132}, "label": {"x": 439.49, "y": 224.2, "anchor": "start"}},
    {"id": "stop-18", "station": "青榆驿", "lines": ["L2"], "order": [8], "x": 644, "y": 310, "boardings": 70, "tier": 3, "radius": 10.04, "dist": {"L2": 703.411}, "label": {"x": 644, "y": 335.04, "anchor": "middle"}},
    {"id": "stop-19", "station": "北岭台", "lines": ["L3"], "order": [1], "x": 398, "y": 16, "boardings": 64, "tier": 2, "radius": 9.6, "dist": {"L3": 0.0}, "label": {"x": 414.6, "y": 20.2, "anchor": "start"}},
    {"id": "stop-20", "station": "槐荫里", "lines": ["L3"], "order": [4], "x": 330, "y": 270, "boardings": 38, "tier": 1, "radius": 7.4, "dist": {"L3": 282.167}, "label": {"x": 315.6, "y": 274.2, "anchor": "end"}},
    {"id": "stop-21", "station": "杏花坞", "lines": ["L3"], "order": [5], "x": 350, "y": 340, "boardings": 52, "tier": 2, "radius": 8.65, "dist": {"L3": 360.451}, "label": {"x": 326.35, "y": 344.2, "anchor": "end"}},
    {"id": "stop-22", "station": "雁回渡", "lines": ["L3"], "order": [7], "x": 410, "y": 540, "boardings": 55, "tier": 2, "radius": 8.9, "dist": {"L3": 585.304}, "label": {"x": 425.9, "y": 544.2, "anchor": "start"}}
  ]
};
