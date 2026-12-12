'use strict';

const defaultSpatialSettings = Object.freeze({ preset: 'clusters', spacing: 55, depth: 65, pull: 45, size: 45, speed: 35, lines: 'all' });
const spatialSettings = { ...defaultSpatialSettings };

function occurrenceScale(counts, minimum, maximum) {
  let least = counts[0] || 0;
  let most = least;
  for (const count of counts) {
    least = Math.min(least, count);
    most = Math.max(most, count);
  }
  const lower = Math.log1p(least);
  const range = Math.log1p(most) - lower;
  const middle = Math.round(Math.expm1(lower + range / 2));
  return {
    samples: [...new Set([least, middle, most])],
    radius(count) {
      const weight = range > 0 ? Math.max(0, Math.min(1, (Math.log1p(count) - lower) / range)) : 0;
      return Math.sqrt(minimum ** 2 + (maximum ** 2 - minimum ** 2) * weight ** 1.45);
    },
  };
}

function corpusHypergraph(data, scope, onFocus, onGroup) {
  const local = typeof onGroup === 'function';
  const canvas = $('#corpus-graph-canvas');
  const wireCanvas = $('#corpus-wire-gl');
  const ctx = canvas.getContext('2d');
  const map = $('#corpus-graph-map');
  map.hidden = local;
  const mapContext = map.getContext('2d');
  const tooltip = $('#corpus-graph-tooltip');
  const countKey = $('#corpus-graph-counts');
  const frameSelection = $('#corpus-graph-frame-selection');
  const corpusClearButton = $('#corpus-graph-clear-selection');
  const clearSelectionButton = local ? $('#word-graph-clear-selection') : corpusClearButton;
  const selectionScope = $(local ? '#graph-results' : '#corpus-graph-results');
  corpusClearButton.hidden = local;
  const orbitButton = $('#corpus-graph-orbit');
  const panButton = $('#corpus-graph-pan');
  const spinButton = $('#corpus-graph-spin');
  const perspectiveButton = $('#corpus-graph-perspective');
  const frontButton = $('#corpus-graph-reset-view');
  const topButton = $('#corpus-graph-top');
  const sideButton = $('#corpus-graph-side');
  const rotateLeft = $('#corpus-graph-rotate-left');
  const rotateRight = $('#corpus-graph-rotate-right');
  const orientationStatus = $('#corpus-graph-orientation');
  const presetControl = $('#corpus-graph-preset');
  const linesControl = $('#corpus-graph-lines');
  const layoutControls = Object.fromEntries(['spacing', 'depth', 'pull', 'size', 'speed'].map(name => [name, $('#corpus-graph-' + name)]));
  const overviewStatus = $('#corpus-graph-layout-status');
  const list = $('#corpus-edge-list');
  const evidence = $('#corpus-edge-evidence');
  const status = $('#corpus-graph-note');
  const paging = $('#corpus-graph-page');
  const previous = $('#corpus-graph-prev');
  const next = $('#corpus-graph-next');
  const selection = $('#corpus-graph-selection');
  const controller = new AbortController();
  const { signal } = controller;
  const scene = { paper: '#171326', ink: '#d7f2ff', accent: '#88defa', selection: '#f5bb7f' };
  const palette = ['#6e83bd', '#9a96d8', '#79b7df', '#a3dcea'];
  const words = data.words;
  const edges = data.edges;
  const countBasis = data.countBasis || 'occurrences';
  const wordScale = occurrenceScale(words.map(([, count]) => count), local ? 3.6 : 1.25, local ? 12.4 : 10.8);
  const wordRadii = Float32Array.from(words, ([, count]) => wordScale.radius(count));
  const relationScale = local ? occurrenceScale(edges.map(([, count]) => count), 3.2, 8.5) : null;
  const glyphOptions = { alphabet: data.alphabet, partial: true };
  const romanFont = '600 12px ui-monospace, monospace';
  const handwriting = new Map();
  const dictionary = new Map(words.map(([word], index) => [word, index]));
  const incidence = words.map(() => []);
  const allGroups = edges.map(([members], index) => {
    for (const vertex of new Set(members)) incidence[vertex].push(index);
    return index;
  });
  const pageSize = 10;
  const camera = { x: 0, y: 0, scale: 1, fit: 1 };
  const viewport = { width: 1, height: 1, density: 1 };
  const spatialPose = { yaw: 0.43, pitch: -0.30 };
  const orientation = { ...spatialPose };
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const distance = 2300;
  let flat, spatial, positions, projected, overview, transitions, wire, fallbackWire;
  let relatedShape, activeShape, worker, frame, gesture, pendingOrientation, hoveredTarget;
  let layoutRequest = 0;
  let layoutTimer;
  let fitWhenVisible = false;
  let intersecting = false;
  let lastSpin;
  let spinEnabled = !motion.matches;
  let cameraView = 'perspective';
  let layoutExtent = 1050;
  let relatedPairs = [];
  let lastFocused = -2;
  let orbitEnabled = true;
  let mapExtent = layoutExtent;
  let focused = -1;
  let active = -1;
  let page = 0;
  let evidenceVersion = 0;
  let groups = allGroups;
  const hubs = local ? edges.map(([, count]) => ({ x: 0, y: 0, radius: relationScale.radius(count) })) : [];
  const anchor = local ? dictionary.get(data.anchor) : undefined;

  function listen(element, type, callback, options) {
    element.addEventListener(type, callback, { signal, ...options });
  }

  function edgesForVertex(index) { return index >= 0 ? incidence[index] : allGroups; }

  function name(members, separator = ' → ') { return members.map(index => words[index][0]).join(separator); }

  function wordLabel(tag, text, reading = text) {
    const label = node(tag, text);
    if (window.VoynichGlyphs?.append(label, reading, glyphOptions)) label.classList.add('eva-pair');
    return label;
  }

  function markerScale() {
    // Leave space for the links when thousands of words share a small canvas.
    const areaPerWord = viewport.width * viewport.height / Math.max(1, words.length);
    const densityScale = local ? 1 : Math.min(1, Math.max(0.3, Math.sqrt(areaPerWord) / 16));
    return densityScale * (0.45 + spatialSettings.size * 0.012);
  }

  function updateCountKey() {
    function key(label, scale, relation = false) {
      const group = node('span', `${label} `, 'spatial-count-range');
      for (const count of scale.samples) {
        const example = node('span', undefined, 'spatial-count-sample' + (relation ? ' is-relation' : ''));
        const mark = node('i');
        mark.style.setProperty('--sample-size', `${2 * markerScale() * scale.radius(count)}px`);
        mark.setAttribute('aria-hidden', 'true');
        example.append(mark, number.format(count));
        group.append(example);
      }
      return group;
    }
    countKey.hidden = !words.length;
    if (!words.length) return;
    const keys = [key(`Word ${countBasis}`, wordScale)];
    if (relationScale) keys.push(key('Group windows', relationScale, true));
    countKey.replaceChildren(...keys);
  }

  function labelGlyphs(index) {
    if (!handwriting.has(index)) {
      const face = window.VoynichGlyphs.text(words[index][0], glyphOptions);
      // Only retain paths for recently visible labels as the corpus rotates.
      if (handwriting.size >= 256) handwriting.delete(handwriting.keys().next().value);
      handwriting.set(index, window.VoynichGlyphs.canvas(face, 20));
    }
    return handwriting.get(index);
  }

  function paintLabels(indices, theme, highlighted) {
    const showHandwriting = document.documentElement.dataset.evaGlyphs !== 'off';
    ctx.lineJoin = 'round';
    ctx.font = romanFont;
    const boxes = [];
    const size = markerScale();
    const available = Math.max(1, viewport.width - 12);
    for (const index of indices) {
      const x = positions[2 * index] * camera.scale + camera.x;
      const y = positions[2 * index + 1] * camera.scale + camera.y;
      if (x < 0 || y < 0 || x > viewport.width || y > viewport.height) continue;
      const label = words[index][0];
      const width = Math.min(available, ctx.measureText(label).width);
      const hand = showHandwriting ? labelGlyphs(index) : null;
      const stacked = hand && width + 8 + hand.width > available;
      const labelWidth = stacked ? Math.min(available, Math.max(width, hand.width)) : width + (hand ? 8 + hand.width : 0);
      const radius = wordRadii[index] * size;
      const padding = radius + 5;
      const right = x + padding;
      const left = x - padding - labelWidth;
      const start = right + labelWidth <= viewport.width - 6 ? right : Math.max(6, left);
      const baseline = Math.max(stacked ? 40 : 20, y - 5);
      const top = baseline - (stacked ? 38 : 19);
      const bottom = baseline + 6;
      if (boxes.some(box => top < box.bottom && bottom > box.top && start - 3 < box.right && start + labelWidth + 3 > box.left)) continue;
      boxes.push({ top, bottom, left: start - 3, right: start + labelWidth + 3 });
      if (highlighted.has(index)) {
        ctx.beginPath();
        ctx.arc(x, y, radius + 2.5, 0, 2 * Math.PI);
        ctx.lineWidth = 2;
        ctx.strokeStyle = theme.accent;
        ctx.stroke();
      }
      ctx.lineWidth = 3;
      ctx.strokeStyle = theme.paper;
      ctx.fillStyle = theme.ink;
      const romanY = stacked ? baseline - 23 : baseline;
      ctx.strokeText(label, start, romanY, available);
      ctx.fillText(label, start, romanY, available);
      if (hand) {
        ctx.save();
        ctx.translate(stacked ? start : start + width + 8, baseline);
        if (hand.width > available) ctx.scale(available / hand.width, 1);
        ctx.fillStyle = highlighted.has(index) ? theme.selection : theme.accent;
        ctx.stroke(hand.path);
        ctx.fill(hand.path);
        ctx.restore();
      }
    }
  }

  function canSpin() {
    return Boolean(spinEnabled && intersecting && !document.hidden && !gesture && cameraView === 'perspective');
  }

  function drawHubs() {
    const size = markerScale();
    for (const [index, hub] of hubs.entries()) {
      const [members, count] = edges[index];
      const drawn = spatialSettings.lines === 'all' || spatialSettings.lines === 'selection' && active === index;
      const phase = index * 2.39996;
      hub.x = members.reduce((sum, vertex) => sum + positions[vertex * 2], 0) * camera.scale / members.length
        + camera.x + 17 * Math.cos(phase);
      hub.y = members.reduce((sum, vertex) => sum + positions[vertex * 2 + 1], 0) * camera.scale / members.length
        + camera.y + 17 * Math.sin(phase);
      if (drawn) {
        ctx.strokeStyle = active === index ? scene.selection : palette[index % palette.length];
        ctx.globalAlpha = active < 0 ? 0.53 : active === index ? 0.85 : 0.15;
        ctx.lineWidth = 0.65 + Math.min(0.9, Math.log2(count) * 0.32);
        ctx.beginPath();
        for (const vertex of new Set(members)) {
          ctx.moveTo(hub.x, hub.y);
          ctx.lineTo(positions[vertex * 2] * camera.scale + camera.x, positions[vertex * 2 + 1] * camera.scale + camera.y);
        }
        ctx.stroke();
      }
      const radius = hub.radius * size;
      ctx.fillStyle = active === index ? scene.selection : palette[index % palette.length];
      ctx.globalAlpha = active < 0 || active === index ? 1 : 0.55;
      ctx.beginPath();
      ctx.moveTo(hub.x, hub.y - radius);
      ctx.lineTo(hub.x + radius, hub.y);
      ctx.lineTo(hub.x, hub.y + radius);
      ctx.lineTo(hub.x - radius, hub.y);
      ctx.closePath();
      ctx.fill();
      if (active === index) {
        ctx.strokeStyle = scene.ink;
        ctx.lineWidth = 1.35;
        ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;
  }

  function draw(now) {
    frame = null;
    if (!positions || !viewport.width || !canvas.getClientRects().length) return;
    if (canSpin()) {
      const interval = !wire && !local && spatialSettings.lines === 'all' && transitions.size > 10000 ? 80 : 0;
      if (lastSpin === undefined) lastSpin = now;
      else if (!pendingOrientation && now - lastSpin >= interval) {
        const yaw = orientation.yaw + Math.min(140, now - lastSpin) * spatialSettings.speed * 0.0000024;
        pendingOrientation = { yaw: yaw > Math.PI ? yaw - Math.PI * 2 : yaw, pitch: orientation.pitch };
        lastSpin = now;
      } else if (!pendingOrientation) {
        redraw();
        return;
      }
    } else lastSpin = undefined;
    if (pendingOrientation) applyOrientation();
    const { width, height, density } = viewport;
    const rotating = isTilted();
    const allLines = spatialSettings.lines === 'all' && !local;
    const selectedLines = spatialSettings.lines !== 'none';
    wireCanvas.hidden = !allLines || !rotating || !wire;
    const wireVisible = !wireCanvas.hidden && wire.draw(orientation, camera, viewport, cameraView !== 'perspective');
    if (!wireVisible) wireCanvas.hidden = true;
    wireCanvas.style.opacity = focused >= 0 || active >= 0 ? '0.35' : '1';
    ctx.setTransform(density, 0, 0, density, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.save();
    ctx.translate(camera.x, camera.y);
    ctx.scale(camera.scale, camera.scale);
    ctx.lineJoin = 'round';
    ctx.globalAlpha = focused >= 0 || active >= 0 ? 0.29 : 1;
    if (allLines && !rotating) {
      overview ??= paintOverview();
      ctx.drawImage(overview, -layoutExtent, -layoutExtent, layoutExtent * 2, layoutExtent * 2);
    } else if (allLines && !wireVisible) drawFallbackWire();
    if (selectedLines && relatedShape && !activeShape) {
      ctx.globalAlpha = 0.33;
      ctx.strokeStyle = scene.accent;
      ctx.lineWidth = 1.1 / camera.scale;
      ctx.stroke(relatedShape);
    }
    if (selectedLines && activeShape) {
      ctx.globalAlpha = 0.14;
      ctx.fillStyle = scene.selection;
      const vertices = [...new Set(edges[active][0])];
      if (vertices.length > 2) ctx.fill(boundary(vertices));
      ctx.globalAlpha = 0.98;
      ctx.strokeStyle = scene.selection;
      ctx.lineWidth = 1.65 / camera.scale;
      ctx.stroke(activeShape);
    }
    ctx.restore();
    if (local) drawHubs();
    ctx.fillStyle = scene.accent;
    ctx.beginPath();
    const visible = [];
    const nodeScale = markerScale();
    for (let index = 0; index < words.length; index++) {
      const x = positions[2 * index] * camera.scale + camera.x;
      const y = positions[2 * index + 1] * camera.scale + camera.y;
      const radius = wordRadii[index] * nodeScale;
      if (x < -radius || x > width + radius || y < -radius || y > height + radius) continue;
      ctx.moveTo(x + radius, y);
      ctx.arc(x, y, radius, 0, 2 * Math.PI);
      if (visible.length < 80) visible.push(index);
    }
    ctx.globalAlpha = focused >= 0 || active >= 0 ? 0.27 : 0.75;
    ctx.fill();
    ctx.globalAlpha = 1;
    const labels = active >= 0 ? edges[active][0] : focused >= 0 ? [focused] : anchor === undefined ? [] : [anchor];
    const otherLabels = visible.slice(0, local ? 22 : camera.scale >= camera.fit * 4 ? 28 : 5);
    paintLabels([...new Set(labels.concat(otherLabels))], scene, new Set(labels));
    if (!local) drawMap();
    if (canSpin()) redraw();
  }

  function redraw() {
    if (!frame) frame = requestAnimationFrame(draw);
  }

  function isTilted() {
    return Boolean(orientation.yaw || orientation.pitch);
  }

  function rotate(yaw, pitch, announce = true, view = 'perspective') {
    if (!spatial) return;
    cameraView = view;
    pendingOrientation = {
      yaw: ((yaw + Math.PI) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) - Math.PI,
      pitch: Math.min(Math.PI / 2, Math.max(-Math.PI / 2, pitch)),
    };
    syncView();
    if (announce) {
      const degrees = angle => Math.round(angle * 180 / Math.PI);
      message(orientationStatus, `Rotation ${degrees(pendingOrientation.yaw)}°, tilt ${degrees(pendingOrientation.pitch)}°.`);
    }
    redraw();
  }

  function applyOrientation(keepTarget = true) {
    const tether = active >= 0 ? edges[active][0][0] : focused;
    const beforeX = tether >= 0 ? positions[tether * 2] : 0;
    const beforeY = tether >= 0 ? positions[tether * 2 + 1] : 0;
    Object.assign(orientation, pendingOrientation);
    pendingOrientation = null;
    fallbackWire = null;
    mapExtent = layoutExtent;
    if (isTilted()) {
      const cy = Math.cos(orientation.yaw), sy = Math.sin(orientation.yaw);
      const cp = Math.cos(orientation.pitch), sp = Math.sin(orientation.pitch);
      for (let i = 0; i < words.length; i++) {
        const x = spatial[i * 3], y = spatial[i * 3 + 1], z = spatial[i * 3 + 2];
        const rx = x * cy + z * sy;
        const rz = -x * sy + z * cy;
        const ry = y * cp - rz * sp;
        const scale = cameraView === 'perspective' ? distance / (distance - (y * sp + rz * cp)) : 1;
        projected[i * 2] = rx * scale;
        projected[i * 2 + 1] = ry * scale;
        mapExtent = Math.max(mapExtent, Math.abs(rx * scale) + 25, Math.abs(ry * scale) + 25);
      }
      positions = projected;
    } else positions = flat;
    if (keepTarget && tether >= 0) {
      camera.x += (beforeX - positions[tether * 2]) * camera.scale;
      camera.y += (beforeY - positions[tether * 2 + 1]) * camera.scale;
    }
    updateOverlays();
  }

  function drawFallbackWire() {
    if (!fallbackWire) {
      fallbackWire = palette.map(() => new Path2D());
      const size = words.length;
      for (const [key, count] of transitions) {
        const from = Math.floor(key / size), to = key % size;
        const path = fallbackWire[Math.min(palette.length - 1, Math.floor(Math.log2(count) / 2))];
        const x = positions[from * 2], y = positions[from * 2 + 1];
        if (from === to) {
          path.moveTo(x + 8, y);
          path.arc(x, y, 8, 0, 2 * Math.PI);
        } else {
          path.moveTo(x, y);
          path.lineTo(positions[to * 2], positions[to * 2 + 1]);
        }
      }
    }
    const alpha = ctx.globalAlpha;
    for (const [index, path] of fallbackWire.entries()) {
      ctx.strokeStyle = palette[index];
      ctx.globalAlpha = alpha * (0.14 + index * 0.085);
      ctx.lineWidth = (0.45 + index * 0.09) / camera.scale;
      ctx.stroke(path);
    }
  }

  function boundary(members) {
    // The selected relation uses a light boundary as well as its ordered arrows.
    const padding = 13;
    const points = members.flatMap(index => {
      const x = positions[2 * index];
      const y = positions[2 * index + 1];
      return [[x - padding, y], [x, y - padding], [x + padding, y], [x, y + padding]];
    });
    const turn = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    points.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    function half(sequence) {
      const hull = [];
      for (const point of sequence) {
        while (hull.length >= 2 && turn(hull[hull.length - 2], hull[hull.length - 1], point) <= 0) hull.pop();
        hull.push(point);
      }
      hull.pop();
      return hull;
    }
    const hull = half(points).concat(half(points.reverse()));
    const mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    const path = new Path2D();
    path.moveTo(...mid(hull.at(-1), hull[0]));
    for (let index = 0; index < hull.length; index++) {
      path.quadraticCurveTo(...hull[index], ...mid(hull[index], hull[(index + 1) % hull.length]));
    }
    path.closePath();
    return path;
  }

  function addSegment(path, from, to, arrow = false) {
    const x = positions[2 * from], y = positions[2 * from + 1];
    const x2 = positions[2 * to], y2 = positions[2 * to + 1];
    if (from === to) {
      path.moveTo(x, y - 2);
      path.bezierCurveTo(x - 22, y - 30, x + 22, y - 30, x, y - 2);
      if (arrow) {
        path.moveTo(x - 2, y - 16);
        path.lineTo(x, y - 3);
        path.lineTo(x + 9, y - 10);
      }
      return;
    }
    const dx = x2 - x, dy = y2 - y;
    const distance = Math.hypot(dx, dy) || 1;
    const bend = Math.min(20, distance * 0.11);
    const midX = (x + x2) / 2 - dy * bend / distance;
    const midY = (y + y2) / 2 + dx * bend / distance;
    path.moveTo(x, y);
    path.quadraticCurveTo(midX, midY, x2, y2);
    if (arrow && distance > 12) {
      const along = 0.72;
      const remaining = 1 - along;
      const tipX = remaining ** 2 * x + 2 * along * remaining * midX + along ** 2 * x2;
      const tipY = remaining ** 2 * y + 2 * along * remaining * midY + along ** 2 * y2;
      const angle = Math.atan2(remaining * (midY - y) + along * (y2 - midY),
        remaining * (midX - x) + along * (x2 - midX));
      const length = Math.min(15, distance * 0.25);
      path.moveTo(tipX - length * Math.cos(angle - 0.5), tipY - length * Math.sin(angle - 0.5));
      path.lineTo(tipX, tipY);
      path.lineTo(tipX - length * Math.cos(angle + 0.5), tipY - length * Math.sin(angle + 0.5));
    }
  }

  function sequencePath(members, arrow = false, path = new Path2D()) {
    for (let index = 1; index < members.length; index++) addSegment(path, members[index - 1], members[index], arrow);
    return path;
  }

  function buildTransitions() {
    // Render each shared directed segment once. Every original relation stays available for inspection.
    const index = new Map();
    const size = words.length;
    for (const [members, count] of edges) for (let i = 1; i < members.length; i++) {
      const key = members[i - 1] * size + members[i];
      index.set(key, (index.get(key) ?? 0) + count);
    }
    return index;
  }

  function paintOverview() {
    const size = words.length;
    const image = document.createElement('canvas');
    image.width = image.height = 2800;
    const ink = image.getContext('2d');
    const scale = image.width / (layoutExtent * 2);
    ink.setTransform(scale, 0, 0, scale, image.width / 2, image.height / 2);
    ink.lineCap = 'round';
    const layers = palette.map(() => new Path2D());
    for (const [key, count] of transitions) {
      const band = Math.min(layers.length - 1, Math.floor(Math.log2(count) / 2));
      addSegment(layers[band], Math.floor(key / size), key % size);
    }
    for (const [index, path] of layers.entries()) {
      ink.strokeStyle = palette[index];
      ink.globalAlpha = 0.26 + 0.10 * index;
      ink.lineWidth = 1.9 + 0.28 * index;
      ink.stroke(path);
    }
    return image;
  }

  function drawMap() {
    const width = map.width, height = map.height;
    mapContext.clearRect(0, 0, width, height);
    const size = Math.min(width, height);
    const left = (width - size) / 2;
    const top = (height - size) / 2;
    const scale = size / (mapExtent * 2);
    if (!overview || isTilted() || spatialSettings.lines !== 'all') {
      mapContext.fillStyle = '#779cca';
      mapContext.beginPath();
      for (let i = 0; i < positions.length; i += 2) {
        mapContext.rect(left + (positions[i] + mapExtent) * scale,
          top + (positions[i + 1] + mapExtent) * scale, 0.6, 0.6);
      }
      mapContext.fill();
    } else mapContext.drawImage(overview, left, top, size, size);
    mapContext.strokeStyle = scene.accent;
    mapContext.lineWidth = 1.35;
    mapContext.strokeRect(left + (mapExtent - camera.x / camera.scale) * scale,
      top + (mapExtent - camera.y / camera.scale) * scale,
      viewport.width * scale / camera.scale, viewport.height * scale / camera.scale);
  }

  function updateOverlays() {
    activeShape = positions && active >= 0 ? sequencePath(edges[active][0], true) : null;
    relatedShape = positions && focused >= 0 ? new Path2D() : null;
    if (relatedShape) {
      if (lastFocused !== focused) {
        lastFocused = focused;
        relatedPairs = [];
        for (const key of transitions.keys()) {
          const from = Math.floor(key / words.length), to = key % words.length;
          if (from === focused || to === focused) relatedPairs.push([from, to]);
        }
      }
      for (const [from, to] of relatedPairs) addSegment(relatedShape, from, to);
    }
  }

  function centerWord() {
    if (focused < 0 || !positions) return;
    camera.scale = camera.fit * 2;
    camera.x = viewport.width / 2 - positions[2 * focused] * camera.scale;
    camera.y = viewport.height / 2 - positions[2 * focused + 1] * camera.scale;
  }

  function fit() {
    let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
    for (let index = 0; index < positions.length; index += 2) {
      xMin = Math.min(xMin, positions[index]);
      xMax = Math.max(xMax, positions[index]);
      yMin = Math.min(yMin, positions[index + 1]);
      yMax = Math.max(yMax, positions[index + 1]);
    }
    camera.fit = positions.length ? Math.min((viewport.width - 55) / Math.max(85, xMax - xMin), (viewport.height - 55) / Math.max(85, yMax - yMin)) : 1;
    camera.scale = camera.fit;
    camera.x = viewport.width / 2 - (positions.length ? (xMin + xMax) / 2 * camera.scale : 0);
    camera.y = viewport.height / 2 - (positions.length ? (yMin + yMax) / 2 * camera.scale : 0);
    redraw();
  }

  function zoom(factor, x = viewport.width / 2, y = viewport.height / 2) {
    setSpin(false);
    const target = Math.min(camera.fit * 64, Math.max(camera.fit * 0.45, camera.scale * factor));
    camera.x = x - (x - camera.x) * target / camera.scale;
    camera.y = y - (y - camera.y) * target / camera.scale;
    camera.scale = target;
    redraw();
  }

  function resize() {
    const rectangle = canvas.getBoundingClientRect();
    if (!rectangle.width || !rectangle.height) return;
    const { width, height } = rectangle;
    const density = Math.min(2, window.devicePixelRatio || 1);
    camera.x += (width - viewport.width) / 2;
    camera.y += (height - viewport.height) / 2;
    Object.assign(viewport, { width, height, density });
    updateCountKey();
    canvas.width = Math.round(width * density);
    canvas.height = Math.round(height * density);
    if (fitWhenVisible && positions) {
      fitWhenVisible = false;
      fit();
      if (!local) centerWord();
    }
    redraw();
  }

  function drawGroupList() {
    const start = page * pageSize;
    previous.disabled = page === 0;
    next.disabled = start + pageSize >= groups.length;
    paging.textContent = groups.length ? `${number.format(start + 1)}–${number.format(Math.min(groups.length, start + pageSize))} of ${number.format(groups.length)}` : 'No relations';
    const rows = groups.slice(start, start + pageSize).map(index => {
      const [members, count, folios] = edges[index];
      const item = node('li');
      const button = node('button', undefined, 'corpus-edge');
      button.type = 'button';
      button.dataset.edge = index;
      button.setAttribute('aria-pressed', String(index === active));
      const swatch = node('span', undefined, 'corpus-edge-color');
      swatch.style.backgroundColor = palette[index % palette.length];
      swatch.setAttribute('aria-hidden', 'true');
      button.append(swatch, wordLabel('code', name(members), name(members, ' ')), node('span', `${number.format(count)} × · ${number.format(folios)} ${folios === 1 ? 'folio' : 'folios'}`));
      item.append(button);
      return item;
    });
    list.replaceChildren(...rows);
  }

  function updateSelectionButtons() {
    const selected = active >= 0 || focused >= 0;
    frameSelection.disabled = !selected;
    clearSelectionButton.disabled = !selected;
  }

  function setActive(index) {
    active = index;
    updateSelectionButtons();
    updateOverlays();
    redraw();
  }

  async function selectEdge(index) {
    setSpin(false);
    setActive(index);
    if (local) {
      onGroup(index);
      return;
    }
    for (const button of list.querySelectorAll('[data-edge]')) button.setAttribute('aria-pressed', String(Number(button.dataset.edge) === index));
    const version = ++evidenceVersion;
    const [members] = edges[index];
    evidence.replaceChildren(node('h3', 'Source examples'), node('p', 'Loading examples…', 'muted'));
    try {
      const result = await read('/api/corpus-hypergraph/evidence', { ...scope, members: members.join(',') });
      if (signal.aborted || version !== evidenceVersion) return;
      const slots = node('ul');
      for (const example of result.examples) {
        const row = node('li');
        const position = data.alphabet === 'eva' && data.edition === 'ZL3b' ? example.position : null;
        row.append(wordLabel('code', example.sequence.join(' ')), folioLink(example.folio, example.locus, example.locus, position));
        slots.append(row);
      }
      evidence.replaceChildren(node('h3', 'Source examples'), slots);
    } catch (error) {
      if (!signal.aborted && version === evidenceVersion) evidence.replaceChildren(node('p', error.message, 'error'));
    }
  }

  function focusWord(word, center = true, fromGraph = false) {
    const index = dictionary.get(word);
    if (word && index === undefined) {
      message(status, `No “${word}” in this selection.`, true);
      return;
    }
    focused = index ?? -1;
    active = -1;
    groups = edgesForVertex(focused);
    page = 0;
    evidenceVersion++;
    evidence.replaceChildren();
    const selected = focused >= 0;
    if (selected) selection.replaceChildren(wordLabel('span', word), ` · ${number.format(words[focused][1])} occurrences`);
    else selection.textContent = 'All relations';
    updateSelectionButtons();
    drawGroupList();
    message(status, '');
    if (center) centerWord();
    updateOverlays();
    if (fromGraph) {
      if (selected) setSpin(false);
      onFocus(word);
    }
    redraw();
  }

  function clearSelection() {
    const previousFocus = document.activeElement;
    tooltip.hidden = true;
    if (local) {
      setActive(-1);
      onGroup(-1);
    } else focusWord('', false, true);
    if (previousFocus === clearSelectionButton || !previousFocus?.isConnected) {
      const graph = local && canvas.closest('[hidden]') ? $('#graph-visual') : canvas;
      graph.focus({ preventScroll: true });
    }
  }

  function point(event) {
    const rectangle = canvas.getBoundingClientRect();
    return [event.clientX - rectangle.left, event.clientY - rectangle.top];
  }

  function hitMarker(x, y, tolerance) {
    const size = markerScale();
    let target;
    let nearestBoundary = tolerance;
    let nearestCenter = Infinity;
    function check(index, kind, dx, dy, radius) {
      if (dx > radius + tolerance || dy > radius + tolerance) return;
      const center = Math.hypot(dx, dy);
      const boundary = Math.max(0, kind === 'group' ? (dx + dy - radius) / Math.SQRT2 : center - radius);
      if (boundary < nearestBoundary || boundary === nearestBoundary && center < nearestCenter) {
        nearestBoundary = boundary;
        nearestCenter = center;
        target = { kind, index };
      }
    }
    for (let index = 0; index < words.length; index++) {
      const dx = Math.abs(x - (positions[2 * index] * camera.scale + camera.x));
      const dy = Math.abs(y - (positions[2 * index + 1] * camera.scale + camera.y));
      check(index, 'word', dx, dy, wordRadii[index] * size);
    }
    for (const [index, hub] of hubs.entries()) {
      check(index, 'group', Math.abs(x - hub.x), Math.abs(y - hub.y), hub.radius * size);
    }
    return target;
  }

  function describeMarker(target) {
    if (target.kind === 'group') {
      const [, count] = edges[target.index];
      return [node('span', `Group ${target.index + 1}`),
        node('span', `${number.format(count)} matching ${count === 1 ? 'window' : 'windows'}`, 'corpus-count-tooltip')];
    }
    const [word, count] = words[target.index];
    const unit = count === 1 ? countBasis.slice(0, -1) : countBasis;
    return [wordLabel('span', word), node('span', `${number.format(count)} ${unit}`, 'corpus-count-tooltip')];
  }

  function frameCurrent() {
    if (!positions) return;
    setSpin(false);
    if (active < 0) {
      centerWord();
    } else {
      const members = edges[active][0];
      const xs = members.map(index => positions[index * 2]);
      const ys = members.map(index => positions[index * 2 + 1]);
      camera.scale = Math.min(camera.fit * 18, (viewport.width - 75) / Math.max(45, Math.max(...xs) - Math.min(...xs)),
        (viewport.height - 75) / Math.max(45, Math.max(...ys) - Math.min(...ys)));
      camera.x = viewport.width / 2 - (Math.min(...xs) + Math.max(...xs)) / 2 * camera.scale;
      camera.y = viewport.height / 2 - (Math.min(...ys) + Math.max(...ys)) / 2 * camera.scale;
    }
    redraw();
  }

  function syncView() {
    for (const [button, name] of [[perspectiveButton, 'perspective'], [frontButton, 'front'], [topButton, 'top'], [sideButton, 'side']]) {
      button.setAttribute('aria-pressed', String(cameraView === name));
    }
  }

  function setSpin(enabled) {
    spinEnabled = enabled;
    lastSpin = undefined;
    spinButton.setAttribute('aria-pressed', String(enabled));
    if (enabled && (cameraView !== 'perspective' || !isTilted())) rotate(spatialPose.yaw, spatialPose.pitch);
    redraw();
  }

  function setDragMode(orbits) {
    orbitEnabled = orbits;
    orbitButton.setAttribute('aria-pressed', String(orbits));
    panButton.setAttribute('aria-pressed', String(!orbits));
    canvas.dataset.orbit = String(orbits);
    const rotateLabel = orbits ? 'rotate' : 'pan';
    message($('#corpus-graph-help'), `Drag to ${rotateLabel} · Shift-drag to swap · Esc clears selection`);
  }

  listen(canvas, 'pointerdown', event => {
    if (!positions || event.button !== 0 || !event.isPrimary) return;
    setSpin(false);
    const [x, y] = point(event);
    gesture = { x, y, originX: camera.x, originY: camera.y, id: event.pointerId,
      orbital: Boolean(spatial && orbitEnabled !== event.shiftKey), yaw: orientation.yaw, pitch: orientation.pitch };
    tooltip.hidden = true;
    canvas.dataset.dragging = gesture.orbital ? 'rotate' : 'pan';
    canvas.focus({ preventScroll: true });
    canvas.setPointerCapture(event.pointerId);
  });
  listen(canvas, 'pointermove', event => {
    if (!positions) return;
    const [x, y] = point(event);
    if (gesture?.id === event.pointerId) {
      if (gesture.orbital) rotate(gesture.yaw + (x - gesture.x) * 0.008, gesture.pitch + (y - gesture.y) * 0.008, false);
      else {
        camera.x = gesture.originX + x - gesture.x;
        camera.y = gesture.originY + y - gesture.y;
        redraw();
      }
    } else if (event.pointerType === 'mouse') {
      const target = hitMarker(x, y, 5);
      tooltip.hidden = !target;
      if (target) {
        const id = `${target.kind}:${target.index}`;
        if (hoveredTarget !== id) {
          hoveredTarget = id;
          tooltip.replaceChildren(...describeMarker(target));
        }
        tooltip.style.left = Math.max(4, Math.min(x + 10, viewport.width - tooltip.offsetWidth - 4)) + 'px';
        tooltip.style.top = Math.max(4, y - tooltip.offsetHeight - 6) + 'px';
      }
    }
  });
  listen(wireCanvas, 'webglcontextlost', redraw);
  listen(wireCanvas, 'webglcontextrestored', redraw);
  listen(canvas, 'pointerleave', () => { tooltip.hidden = true; });
  listen(canvas, 'pointerup', event => {
    if (gesture?.id !== event.pointerId) return;
    const [x, y] = point(event);
    const moved = Math.hypot(x - gesture.x, y - gesture.y) > 4;
    gesture = null;
    delete canvas.dataset.dragging;
    if (moved) return;
    const target = hitMarker(x, y, event.pointerType === 'touch' ? 10 : 5);
    if (!target) return;
    if (target.kind === 'group') {
      selectEdge(target.index);
      return;
    }
    const word = words[target.index][0];
    if (local) onFocus(word);
    else focusWord(word, false, true);
  });
  listen(canvas, 'pointercancel', () => { gesture = null; delete canvas.dataset.dragging; });
  listen(canvas, 'dblclick', event => { if (positions) zoom(1.55, ...point(event)); });
  listen(canvas, 'wheel', event => {
    if (!positions || document.activeElement !== canvas && !event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    zoom(event.deltaY < 0 ? 1.18 : 1 / 1.18, ...point(event));
  }, { passive: false });
  listen(canvas, 'keydown', event => {
    const moves = { ArrowLeft: [36, 0], ArrowRight: [-36, 0], ArrowUp: [0, 36], ArrowDown: [0, -36] };
    if (!positions || !(moves[event.key] || ['+', '=', '-', '0'].includes(event.key))) return;
    event.preventDefault();
    setSpin(false);
    if (event.key === '0') fit();
    else if (moves[event.key] && orbitEnabled !== event.shiftKey) {
      const [x, y] = moves[event.key];
      rotate(orientation.yaw - x * Math.PI / 216, orientation.pitch - y * Math.PI / 216);
    } else if (moves[event.key]) {
      camera.x += moves[event.key][0];
      camera.y += moves[event.key][1];
      redraw();
    } else zoom(event.key === '-' ? 0.72 : 1.4);
  });
  listen(selectionScope, 'keydown', event => {
    if (event.defaultPrevented || event.key !== 'Escape' || clearSelectionButton.disabled) return;
    event.preventDefault();
    clearSelection();
  });
  listen($('#corpus-graph-zoom-in'), 'click', () => { if (positions) zoom(1.45); });
  listen($('#corpus-graph-zoom-out'), 'click', () => { if (positions) zoom(1 / 1.45); });
  listen($('#corpus-graph-fit'), 'click', () => { if (positions) fit(); });
  listen(frameSelection, 'click', frameCurrent);
  listen(clearSelectionButton, 'click', clearSelection);
  listen(orbitButton, 'click', () => setDragMode(true));
  listen(panButton, 'click', () => setDragMode(false));
  listen(spinButton, 'click', () => setSpin(!spinEnabled));
  listen(perspectiveButton, 'click', () => rotate(spatialPose.yaw, spatialPose.pitch));
  for (const [button, view, yaw, pitch] of [[frontButton, 'front', 0, 0], [topButton, 'top', 0, -Math.PI / 2], [sideButton, 'side', Math.PI / 2, 0]]) {
    listen(button, 'click', () => { setSpin(false); rotate(yaw, pitch, true, view); });
  }
  for (const [control, direction] of [[rotateLeft, -1], [rotateRight, 1]]) {
    listen(control, 'click', () => {
      setSpin(false);
      const pose = pendingOrientation || orientation;
      rotate(pose.yaw + direction * Math.PI / 9, isTilted() ? pose.pitch : spatialPose.pitch);
    });
  }
  listen(motion, 'change', () => { if (motion.matches) setSpin(false); });
  listen(document, 'visibilitychange', () => { lastSpin = undefined; if (!document.hidden) redraw(); });
  listen(map, 'click', event => {
    if (!positions) return;
    setSpin(false);
    const rect = map.getBoundingClientRect();
    const size = Math.min(rect.width, rect.height);
    const left = (rect.width - size) / 2, top = (rect.height - size) / 2;
    const x = (event.clientX - rect.left - left) * mapExtent * 2 / size - mapExtent;
    const y = (event.clientY - rect.top - top) * mapExtent * 2 / size - mapExtent;
    camera.x = viewport.width / 2 - x * camera.scale;
    camera.y = viewport.height / 2 - y * camera.scale;
    redraw();
  });
  if (!local) {
    listen(previous, 'click', () => { page--; drawGroupList(); });
    listen(next, 'click', () => { page++; drawGroupList(); });
    listen(list, 'click', event => {
      const button = event.target.closest('[data-edge]');
      if (button) selectEdge(Number(button.dataset.edge));
    });
  }
  const dimensions = new ResizeObserver(resize);
  dimensions.observe(canvas);
  const visibility = new IntersectionObserver(([entry]) => {
    intersecting = entry.isIntersecting;
    lastSpin = undefined;
    if (intersecting) redraw();
  });
  visibility.observe(canvas);
  const theme = new MutationObserver(redraw);
  theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-eva-glyphs'] });
  const viewControls = [orbitButton, panButton, spinButton, frontButton, topButton, sideButton, perspectiveButton, rotateLeft, rotateRight,
    $('#corpus-graph-zoom-in'), $('#corpus-graph-zoom-out'), $('#corpus-graph-fit')];
  let fitRequested = false;
  let availablePreset;

  function updateSettingsControls() {
    presetControl.value = spatialSettings.preset;
    linesControl.value = spatialSettings.lines;
    for (const [name, control] of Object.entries(layoutControls)) {
      control.value = spatialSettings[name];
      $('#corpus-graph-' + name + '-value').value = control.value + '%';
    }
    updateCountKey();
  }

  function requestLayout(initialize = false) {
    clearTimeout(layoutTimer);
    if (!worker) return;
    fitRequested ||= initialize || spatialSettings.preset !== availablePreset;
    const { preset, spacing, depth, pull } = spatialSettings;
    worker.postMessage({ request: ++layoutRequest, preset, spacing: spacing / 100, depth: depth / 100, pull: pull / 100,
      ...(initialize ? { words, edges } : {}) });
    message(overviewStatus, positions ? '' : 'Arranging words…');
  }

  listen(presetControl, 'change', () => {
    spatialSettings.preset = presetControl.value;
    requestLayout();
  });
  for (const [name, control] of Object.entries(layoutControls)) {
    listen(control, 'input', () => {
      spatialSettings[name] = Number(control.value);
      $('#corpus-graph-' + name + '-value').value = control.value + '%';
      if (name === 'size' || name === 'speed') {
        if (name === 'size') updateCountKey();
        redraw();
        return;
      }
      clearTimeout(layoutTimer);
      layoutTimer = setTimeout(requestLayout, 70);
    });
  }
  listen(linesControl, 'change', () => {
    spatialSettings.lines = linesControl.value;
    redraw();
  });
  listen($('#corpus-graph-reset-settings'), 'click', () => {
    Object.assign(spatialSettings, defaultSpatialSettings);
    updateSettingsControls();
    requestLayout();
  });

  updateSettingsControls();
  updateSelectionButtons();
  setDragMode(true);
  setSpin(spinEnabled);
  syncView();
  for (const control of viewControls) control.disabled = true;
  if (words.length) {
    transitions = buildTransitions();
    worker = new Worker($('script[data-layout-src]').dataset.layoutSrc);
    worker.onmessage = ({ data: response }) => {
      if (signal.aborted || response.request !== layoutRequest) return;
      const first = !positions;
      flat = response.positions;
      spatial = response.spatial;
      projected ??= new Float32Array(flat.length);
      layoutExtent = flat.reduce((bound, value) => Math.max(bound, Math.abs(value) + 35), 100);
      overview = null;
      positions = flat;
      pendingOrientation ??= { ...orientation };
      applyOrientation(false);
      if (!local) {
        if (wire) wire.updateCoordinates(spatial);
        else if (first && typeof createCorpusWireGL === 'function') wire = createCorpusWireGL(wireCanvas, spatial, transitions, words.length);
      }
      fitWhenVisible ||= fitRequested;
      fitRequested = false;
      availablePreset = spatialSettings.preset;
      canvas.dataset.layout = availablePreset;
      canvas.dataset.layoutVersion = String(response.request);
      for (const control of viewControls) control.disabled = false;
      resize();
      message(overviewStatus, '');
    };
    worker.onerror = () => message(overviewStatus, 'The graph layout could not load. You can still browse and export every group.', true);
    requestLayout(true);
  } else message(overviewStatus, 'No words in this selection.');
  if (!local) focusWord('');
  return {
    focusWord,
    reveal: resize,
    selectGroup(index, manual = false) {
      if (manual) setSpin(false);
      setActive(index);
    },
    coordinates() { return flat ? Array.from(flat) : undefined; },
    spatialCoordinates() { return spatial ? Array.from(spatial) : undefined; },
    dispose() {
      controller.abort();
      clearTimeout(layoutTimer);
      worker?.terminate();
      wire?.dispose();
      wireCanvas.hidden = true;
      tooltip.hidden = true;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      delete canvas.dataset.orbit;
      delete canvas.dataset.layout;
      delete canvas.dataset.layoutVersion;
      dimensions.disconnect();
      visibility.disconnect();
      theme.disconnect();
      if (frame) cancelAnimationFrame(frame);
    },
  };
}
