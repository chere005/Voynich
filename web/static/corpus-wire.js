'use strict';

function createCorpusWireGL(canvas, coordinates, transitions, size) {
  const gl = canvas.getContext('webgl2', {
    alpha: true, premultipliedAlpha: true, antialias: true, depth: false,
  });
  if (!gl) return null;

  const vertexSource = `#version 300 es
    precision highp float;
    layout(location = 0) in vec3 position;
    layout(location = 1) in float strength;
    uniform vec2 yaw;
    uniform vec2 pitch;
    uniform vec3 camera;
    uniform vec2 viewport;
    uniform float perspectiveAmount;
    out float wireStrength;

    void main() {
      float rx = position.x * yaw.x + position.z * yaw.y;
      float rz = -position.x * yaw.y + position.z * yaw.x;
      float ry = position.y * pitch.x - rz * pitch.y;
      float dz = position.y * pitch.y + rz * pitch.x;
      float perspective = mix(1.0, 2300.0 / (2300.0 - dz), perspectiveAmount);
      vec2 screen = vec2(rx, ry) * perspective * camera.z + camera.xy;
      vec2 clip = screen / viewport * 2.0 - 1.0;
      gl_Position = vec4(clip.x, -clip.y, 0.0, 1.0);
      wireStrength = strength;
    }`;
  const fragmentSource = `#version 300 es
    precision highp float;
    in float wireStrength;
    out vec4 color;

    void main() {
      vec3 coolBlue = vec3(0.43, 0.51, 0.74);
      vec3 paleCyan = vec3(0.53, 0.78, 0.91);
      color = vec4(mix(coolBlue, paleCyan, wireStrength), 0.052 + 0.18 * wireStrength);
    }`;

  let maxStrength = 1;
  for (const count of transitions.values()) maxStrength = Math.max(maxStrength, Math.log1p(count));
  const vertices = new Float32Array(transitions.size * 8);
  function writeCoordinates(values) {
    let offset = 0;
    for (const [pair, count] of transitions) {
      const from = Math.floor(pair / size);
      const to = pair - from * size;
      const strength = Math.log1p(count) / maxStrength;
      for (const index of [from, to]) {
        const start = index * 3;
        vertices[offset++] = values[start];
        vertices[offset++] = values[start + 1];
        vertices[offset++] = values[start + 2];
        vertices[offset++] = strength;
      }
    }
  }
  writeCoordinates(coordinates);

  function shader(type, source) {
    const compiled = gl.createShader(type);
    if (!compiled) return null;
    gl.shaderSource(compiled, source);
    gl.compileShader(compiled);
    if (gl.getShaderParameter(compiled, gl.COMPILE_STATUS)) return compiled;
    gl.deleteShader(compiled);
    return null;
  }

  function setup() {
    const vertex = shader(gl.VERTEX_SHADER, vertexSource);
    const fragment = shader(gl.FRAGMENT_SHADER, fragmentSource);
    const program = vertex && fragment && gl.createProgram();
    if (program) {
      gl.attachShader(program, vertex);
      gl.attachShader(program, fragment);
      gl.linkProgram(program);
    }
    if (vertex) gl.deleteShader(vertex);
    if (fragment) gl.deleteShader(fragment);
    if (!program) return null;
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      gl.deleteProgram(program);
      return null;
    }

    const array = gl.createVertexArray();
    const buffer = gl.createBuffer();
    if (!array || !buffer) {
      if (array) gl.deleteVertexArray(array);
      if (buffer) gl.deleteBuffer(buffer);
      gl.deleteProgram(program);
      return null;
    }
    gl.bindVertexArray(array);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.DYNAMIC_DRAW);
    const stride = 4 * Float32Array.BYTES_PER_ELEMENT;
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, stride, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 1, gl.FLOAT, false, stride, 3 * Float32Array.BYTES_PER_ELEMENT);
    gl.bindVertexArray(null);
    gl.bindBuffer(gl.ARRAY_BUFFER, null);
    gl.enable(gl.BLEND);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.clearColor(0, 0, 0, 0);
    const uniforms = Object.fromEntries(['yaw', 'pitch', 'camera', 'viewport', 'perspectiveAmount'].map(
      name => [name, gl.getUniformLocation(program, name)]));
    return { program, array, buffer, uniforms };
  }

  let resources = setup();
  let disposed = false;
  if (!resources) return null;

  function onContextLost(event) {
    event.preventDefault();
    resources = null;
  }

  function onContextRestored() {
    resources = setup();
  }

  canvas.addEventListener('webglcontextlost', onContextLost);
  canvas.addEventListener('webglcontextrestored', onContextRestored);
  return {
    updateCoordinates(values) {
      writeCoordinates(values);
      if (!resources || gl.isContextLost()) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, resources.buffer);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, vertices);
      gl.bindBuffer(gl.ARRAY_BUFFER, null);
    },
    draw(orientation, camera, viewport, orthographic) {
      if (!resources || gl.isContextLost()) return false;
      const { width, height, density } = viewport;
      if (width <= 0 || height <= 0) return false;
      const pixelWidth = Math.max(1, Math.round(width * density));
      const pixelHeight = Math.max(1, Math.round(height * density));
      if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
      if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
      gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight);
      gl.clear(gl.COLOR_BUFFER_BIT);
      const { program, array, uniforms } = resources;
      gl.useProgram(program);
      gl.bindVertexArray(array);
      gl.uniform2f(uniforms.yaw, Math.cos(orientation.yaw), Math.sin(orientation.yaw));
      gl.uniform2f(uniforms.pitch, Math.cos(orientation.pitch), Math.sin(orientation.pitch));
      gl.uniform3f(uniforms.camera, camera.x, camera.y, camera.scale);
      gl.uniform2f(uniforms.viewport, width, height);
      gl.uniform1f(uniforms.perspectiveAmount, orthographic ? 0 : 1);
      gl.drawArrays(gl.LINES, 0, vertices.length / 4);
      return true;
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      canvas.removeEventListener('webglcontextlost', onContextLost);
      canvas.removeEventListener('webglcontextrestored', onContextRestored);
      if (resources) {
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.bindVertexArray(null);
        gl.useProgram(null);
        gl.deleteVertexArray(resources.array);
        gl.deleteBuffer(resources.buffer);
        gl.deleteProgram(resources.program);
        resources = null;
      }
    },
  };
}
