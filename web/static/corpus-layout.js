'use strict';

const repulsionRange = 15;
const repulsionRangeSquared = repulsionRange ** 2;
const initialSpacing = 3.8;
const linkSpacing = 6;
const iterations = 185;
const maxStep = 3;
const closingWeight = 0.16;
const goldenAngle = Math.PI * (3 - Math.sqrt(5));

function distribute(nodes, x, y) {
  for (let i = 0; i < nodes.length; i++) {
    const radius = initialSpacing * Math.sqrt(i + 0.5);
    x[nodes[i]] = radius * Math.cos(i * goldenAngle);
    y[nodes[i]] = radius * Math.sin(i * goldenAngle);
  }
}

function shuffle(nodes) {
  let state = 2026717;
  for (let i = nodes.length - 1; i > 0; i--) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    const j = state % (i + 1);
    [nodes[i], nodes[j]] = [nodes[j], nodes[i]];
  }
}

function findComponent(parent, node) {
  while (parent[node] !== node) {
    parent[node] = parent[parent[node]];
    node = parent[node];
  }
  return node;
}

function distributeComponents(components, x, y) {
  const blocks = [...components.values()].map(nodes => ({
    nodes, width: 2 * (initialSpacing * Math.sqrt(nodes.length) + repulsionRange),
  })).sort((a, b) => b.width - a.width);
  const shelfWidth = Math.sqrt(blocks.reduce((area, block) => area + block.width ** 2, 0));
  let left = 0;
  let top = 0;
  let rowHeight = 0;
  for (const { nodes, width } of blocks) {
    if (left && left + width > shelfWidth) {
      left = 0;
      top += rowHeight;
      rowHeight = 0;
    }
    shuffle(nodes);
    distribute(nodes, x, y);
    for (const i of nodes) {
      x[i] += left + (width - shelfWidth) / 2;
      y[i] += top + (width - shelfWidth) / 2;
    }
    left += width;
    rowHeight = Math.max(rowHeight, width);
  }
}

function packComponents(components, isolated, x, y) {
  // Pack the relaxed component bounds before fitting. An outer ring wastes scale on isolated words.
  const gap = repulsionRange * 0.5;
  const blocks = [];
  for (const nodes of components.values()) {
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const i of nodes) {
      minX = Math.min(minX, x[i]);
      minY = Math.min(minY, y[i]);
      maxX = Math.max(maxX, x[i]);
      maxY = Math.max(maxY, y[i]);
    }
    blocks.push({ nodes, minX, minY, width: maxX - minX + gap, height: maxY - minY + gap });
  }
  for (const i of isolated) {
    blocks.push({ nodes: [i], minX: 0, minY: 0, width: initialSpacing, height: initialSpacing });
  }
  blocks.sort((a, b) => b.height - a.height || b.width - a.width);
  const occupiedArea = blocks.reduce((area, { width, height }) => area + width * height, 0);
  const maxWidth = blocks.reduce((maximum, { width }) => Math.max(maximum, width), 0);
  const shelfWidth = Math.max(maxWidth, Math.sqrt(1.15 * occupiedArea));
  let left = 0;
  let top = 0;
  let rowHeight = 0;
  for (const { nodes, minX, minY, width, height } of blocks) {
    if (left && left + width > shelfWidth) {
      left = 0;
      top += rowHeight;
      rowHeight = 0;
    }
    for (const i of nodes) {
      x[i] += left - minX;
      y[i] += top - minY;
    }
    left += width;
    rowHeight = Math.max(rowHeight, height);
  }
}

// Directions are kept by the renderer. One spring handles each unordered pair.
function addLink(projection, size, first, second, count, closing = false) {
  if (first === second) return;
  const key = Math.min(first, second) * size + Math.max(first, second);
  let link = projection.get(key);
  if (!link) {
    link = { count: 0, closingCount: 0 };
    projection.set(key, link);
  }
  if (closing) link.closingCount += count;
  else link.count += count;
}

function linkProjection(size, sequences, degree, parent) {
  const projection = new Map();
  for (const [members, count] of sequences) {
    if (count <= 0) continue;
    for (let i = 1; i < members.length; i++) {
      addLink(projection, size, members[i - 1], members[i], count);
    }
    // A weak closing spring shapes longer groups without inventing a text transition.
    if (members.length > 2 && new Set(members).size > 2) {
      addLink(projection, size, members[members.length - 1], members[0], count, true);
    }
  }
  const links = [];
  for (const [key, { count, closingCount }] of projection) {
    const first = Math.floor(key / size);
    const second = key % size;
    const weight = Math.log1p(count) + closingWeight * Math.log1p(closingCount);
    degree[first] += weight;
    degree[second] += weight;
    parent[findComponent(parent, second)] = findComponent(parent, first);
    links.push({ first, second, weight });
  }
  return links;
}

function pullLinks(links, x, y, forceX, forceY) {
  for (const { first, second, weight } of links) {
    const dx = x[second] - x[first];
    const dy = y[second] - y[first];
    const distance = Math.sqrt(dx * dx + dy * dy);
    if (distance <= linkSpacing) continue;
    const scale = weight * (1 - linkSpacing / distance) / distance;
    forceX[first] += dx * scale;
    forceY[first] += dy * scale;
    forceX[second] -= dx * scale;
    forceY[second] -= dy * scale;
  }
}

function repelPair(i, j, x, y, forceX, forceY) {
  let dx = x[i] - x[j];
  let dy = y[i] - y[j];
  if (dx === 0 && dy === 0) {
    dx = 0.01;
    dy = 0.01;
  }
  const distanceSquared = dx * dx + dy * dy;
  if (distanceSquared >= repulsionRangeSquared) return;
  const distance = Math.sqrt(distanceSquared);
  const fraction = 1 - distance / repulsionRange;
  const scale = 2.6 * fraction * fraction / distance;
  forceX[i] += dx * scale;
  forceY[i] += dy * scale;
  forceX[j] -= dx * scale;
  forceY[j] -= dy * scale;
}

function repelNeighbors(nodes, x, y, forceX, forceY, grid) {
  const { offset, side, head, next, occupied, neighborOffsets } = grid;
  let occupiedCount = 0;
  head.fill(-1);
  for (const i of nodes) {
    const column = Math.floor((x[i] + offset) / repulsionRange);
    const row = Math.floor((y[i] + offset) / repulsionRange);
    const cell = row * side + column;
    if (head[cell] < 0) occupied[occupiedCount++] = cell;
    next[i] = head[cell];
    head[cell] = i;
  }
  // Visit forward neighbors only so each vertex pair repels exactly once per step.
  for (let index = 0; index < occupiedCount; index++) {
    const cell = occupied[index];
    for (let i = head[cell]; i >= 0; i = next[i]) {
      for (let j = next[i]; j >= 0; j = next[j]) repelPair(i, j, x, y, forceX, forceY);
      for (const delta of neighborOffsets) {
        for (let j = head[cell + delta]; j >= 0; j = next[j]) {
          repelPair(i, j, x, y, forceX, forceY);
        }
      }
    }
  }
}

function addSpatialDepth(spatial, linked, components, links, degree) {
  if (!linked.length) return;
  const seeds = new Float64Array(degree.length);
  const depth = new Float64Array(degree.length);
  const neighborDepth = new Float64Array(degree.length);
  for (const i of linked) {
    const hash = Math.imul(i + 1, 0x9e3779b1);
    seeds[i] = depth[i] = ((hash ^ hash >>> 16) >>> 0) / 0x80000000 - 1;
  }

  // Relax depth across the same weighted links. The seeds keep each component from flattening.
  for (let pass = 0; pass < 12; pass++) {
    neighborDepth.fill(0);
    for (const { first, second, weight } of links) {
      neighborDepth[first] += weight * depth[second];
      neighborDepth[second] += weight * depth[first];
    }
    for (const i of linked) depth[i] = 0.15 * seeds[i] + 0.85 * neighborDepth[i] / degree[i];
  }

  let largest = 0;
  for (const nodes of components.values()) largest = Math.max(largest, nodes.length);
  for (const nodes of components.values()) {
    const center = nodes.reduce((sum, i) => sum + depth[i], 0) / nodes.length;
    const variance = nodes.reduce((sum, i) => sum + (depth[i] - center) ** 2, 0) / nodes.length;
    const scale = Math.max(2.2 * Math.sqrt(variance), 1e-6);
    const radius = 650 * Math.sqrt(nodes.length / largest);
    // Compress extremes smoothly so a few vertices cannot dominate the rotated bounds.
    for (const i of nodes) spatial[i * 3 + 2] = radius * Math.tanh((depth[i] - center) / scale);
  }
}

function layOut(size, inputEdges) {
  const spatial = new Float32Array(size * 3);
  if (size < 2) return { spatial, links: [], degree: new Float64Array(size) };

  const x = new Float64Array(size);
  const y = new Float64Array(size);
  const forceX = new Float64Array(size);
  const forceY = new Float64Array(size);
  const degree = new Float64Array(size);
  const parent = Int32Array.from({ length: size }, (_, i) => i);
  const links = linkProjection(size, inputEdges, degree, parent);

  const linked = [];
  const isolated = [];
  const components = new Map();
  for (let i = 0; i < size; i++) {
    if (degree[i] > 0) {
      linked.push(i);
      const component = findComponent(parent, i);
      if (!components.has(component)) components.set(component, []);
      components.get(component).push(i);
    } else {
      isolated.push(i);
    }
  }
  if (linked.length) {
    distributeComponents(components, x, y);
    let extent = 0;
    for (const i of linked) extent = Math.max(extent, Math.abs(x[i]), Math.abs(y[i]));
    // A vertex moves at most maxStep per iteration. Leave an extra cell for neighbor lookups.
    const offset = extent + iterations * maxStep + repulsionRange * 2;
    const side = Math.ceil(offset * 2 / repulsionRange);
    const grid = {
      offset, side, head: new Int32Array(side * side), next: new Int32Array(size),
      occupied: new Int32Array(linked.length), neighborOffsets: [1, side - 1, side, side + 1],
    };
    for (let iteration = 0; iteration < iterations; iteration++) {
      forceX.fill(0);
      forceY.fill(0);
      pullLinks(links, x, y, forceX, forceY);
      for (const i of linked) {
        // Normalize weighted attraction so common words do not overwhelm local spacing.
        const attraction = 2 / degree[i];
        forceX[i] *= attraction;
        forceY[i] *= attraction;
      }
      repelNeighbors(linked, x, y, forceX, forceY, grid);
      const step = maxStep * (1 - 0.95 * iteration / (iterations - 1));
      for (const i of linked) {
        const scale = step / Math.sqrt(Math.max(1, forceX[i] ** 2 + forceY[i] ** 2));
        x[i] += forceX[i] * scale;
        y[i] += forceY[i] * scale;
      }
    }
  }
  packComponents(components, isolated, x, y);

  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (let i = 0; i < size; i++) {
    minX = Math.min(minX, x[i]);
    minY = Math.min(minY, y[i]);
    maxX = Math.max(maxX, x[i]);
    maxY = Math.max(maxY, y[i]);
  }
  const centerX = (minX + maxX) / 2;
  const centerY = (minY + maxY) / 2;
  const scale = 2000 / Math.max(maxX - minX, maxY - minY, 1);
  for (let i = 0; i < size; i++) {
    spatial[i * 3] = (x[i] - centerX) * scale;
    spatial[i * 3 + 1] = (y[i] - centerY) * scale;
  }
  addSpatialDepth(spatial, linked, components, links, degree);
  return { spatial, links, degree };
}

function rankRings(order, result) {
  const size = order.length;
  const ringCount = Math.min(14, Math.max(2, Math.ceil(Math.cbrt(size))));
  let previous = 1;
  for (let ring = 1; ring <= ringCount; ring++) {
    const end = Math.min(size, Math.max(previous + 1, Math.ceil(size * (ring / ringCount) ** 2)));
    const radius = ring / ringCount * 840;
    for (let rank = previous; rank < end; rank++) {
      const angle = 2 * Math.PI * (rank - previous) / (end - previous) + ring * 0.618;
      const offset = order[rank] * 3;
      result[offset] = Math.cos(angle) * radius;
      result[offset + 1] = Math.sin(angle) * radius;
      result[offset + 2] = (ring / ringCount - 0.5) * 980;
    }
    previous = end;
  }
  result[order[0] * 3 + 2] = -490;
}

function rankLayers(order, result) {
  const size = order.length;
  const planes = Math.min(9, Math.max(2, Math.ceil(Math.cbrt(size))));
  const perPlane = Math.ceil(size / planes);
  for (let rank = 0; rank < size; rank++) {
    const layer = Math.floor(rank / perPlane);
    const position = rank % perPlane;
    const count = Math.min(perPlane, size - layer * perPlane);
    const turn = position * Math.PI * (3 - Math.sqrt(5)) + layer * 0.7;
    const radius = Math.sqrt(position / Math.max(1, count - 1)) * 695;
    const offset = order[rank] * 3;
    result[offset] = Math.cos(turn) * radius + (layer / (planes - 1) - 0.5) * 300;
    result[offset + 1] = Math.sin(turn) * radius;
    result[offset + 2] = (layer / (planes - 1) - 0.5) * 1020;
  }
}

function wordGrid(order, result) {
  const size = order.length;
  const columns = Math.max(2, Math.ceil(Math.cbrt(size)));
  const rows = Math.min(columns, Math.ceil(size / columns));
  const layers = Math.ceil(size / (columns * rows));
  for (let rank = 0; rank < size; rank++) {
    const offset = order[rank] * 3;
    const column = rank % columns;
    const row = Math.floor(rank / columns) % rows;
    const layer = Math.floor(rank / (columns * rows));
    result[offset] = (column / (columns - 1) - 0.5) * 1420;
    result[offset + 1] = rows > 1 ? (row / (rows - 1) - 0.5) * 1420 : 0;
    result[offset + 2] = layers > 1 ? (layer / (layers - 1) - 0.5) * 1040 : (column / (columns - 1) - 0.5) * 310;
  }
}

function linkedCenters(coordinates, links, degree) {
  const centers = new Float64Array(coordinates.length);
  for (const { first, second, weight } of links) {
    for (let axis = 0; axis < 3; axis++) {
      centers[first * 3 + axis] += coordinates[second * 3 + axis] * weight;
      centers[second * 3 + axis] += coordinates[first * 3 + axis] * weight;
    }
  }
  for (let i = 0; i < degree.length; i++) for (let axis = 0; axis < 3; axis++) {
    const index = i * 3 + axis;
    centers[index] = degree[i] ? centers[index] / degree[i] : coordinates[index];
  }
  return centers;
}

let layout;

self.onmessage = ({ data }) => {
  const { request, preset, spacing, depth, pull } = data;
  if (data.words) {
    const { words } = data;
    const base = layOut(words.length, data.edges);
    const order = words.map((_, index) => index);
    layout = {
      ...base, poses: new Map(),
      rank: order.slice().sort((a, b) => words[b][1] - words[a][1] || a - b),
      lexical: order.sort((a, b) => words[a][0].localeCompare(words[b][0], 'en') || a - b),
    };
  }
  const size = layout.rank.length;
  let pose = layout.poses.get(preset);
  if (!pose) {
    const coordinates = preset === 'clusters' ? layout.spatial : new Float32Array(size * 3);
    if (size > 1 && preset === 'rings') rankRings(layout.rank, coordinates);
    if (size > 1 && preset === 'layers') rankLayers(layout.rank, coordinates);
    if (size > 1 && preset === 'grid') wordGrid(layout.lexical, coordinates);
    pose = { coordinates, centers: linkedCenters(coordinates, layout.links, layout.degree) };
    layout.poses.set(preset, pose);
  }

  const positions = new Float32Array(size * 2);
  const spatial = new Float32Array(size * 3);
  const reach = 0.75 + spacing * 0.5;
  const attraction = pull * 0.42;
  for (let i = 0; i < size; i++) for (let axis = 0; axis < 3; axis++) {
    const index = i * 3 + axis;
    const value = pose.coordinates[index] * (1 - attraction) + pose.centers[index] * attraction;
    spatial[index] = value * (axis === 2 ? depth * 1.35 : reach);
    if (axis < 2) positions[i * 2 + axis] = spatial[index];
  }
  self.postMessage({ request, positions, spatial }, [positions.buffer, spatial.buffer]);
};
