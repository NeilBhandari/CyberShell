/**
 * A small point renderer for the overview. Positions and lighting are sampled
 * once from four surfaces. Only rotations, drift and transitions run per frame.
 * Coordinates use a unit half-height, with +z facing the viewer.
 */
const tau = 2 * Math.PI;
const { sin, cos, pow, sqrt, abs, exp } = Math;
const count = 58500;
const field = 11500;
const total = count + field;
type Point = [number, number, number, number];

function curve(t: number, a: number, b: number, c: number, d: number) {
  const u = 1 - t;
  return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d;
}
function peak(x: number) {
  return exp(-x * x);
}
// Convex face with an extruded bevel and a raised check.
function shield(t: number, r: number, layer: number, seed: number): Point {
  let x: number, y: number;
  const side = t < 0.5 ? 1 : -1;
  t = 2 * Math.min(t, 1 - t);
  if (t < 0.29) {
    t /= 0.29;
    x = curve(t, 0, 0.24, 0.5, 0.813);
    y = curve(t, 1.02, 0.89, 0.76, 0.708);
  } else if (t < 0.51) {
    t = (t - 0.29) / 0.22;
    x = curve(t, 0.813, 0.878, 0.87, 0.855);
    y = curve(t, 0.708, 0.697, 0.68, 0.07);
  } else {
    t = (t - 0.51) / 0.49;
    x = curve(t, 0.855, 0.82, 0.53, 0);
    y = curve(t, 0.07, -0.44, -0.79, -1.01);
  }
  if (layer < 0.115) {
    return [
      x * side,
      y,
      0.19 * (r - 0.5),
      0.1 + 0.21 * seed + 0.23 * (1 - side) + 0.18 * y,
    ];
  }
  if (layer > 0.867) {
    const a = tick(seed, r);
    return [
      a[0],
      a[1],
      0.467 - 0.25 * (a[0] * a[0] + a[1] * a[1]),
      1.03 + 0.16 * r,
    ];
  }
  const rho = layer < 0.25 ? 0.92 + 0.08 * r : sqrt(r);
  x *= rho * side;
  y *= rho;
  const edge = peak((rho - 0.951) * 24);
  const z = 0.08 + 0.29 * (1 - rho * rho) + 0.06 * edge;
  const glint = peak((x * 0.72 + y * 0.53 - 0.36) * 5);
  const light =
    0.28 -
    0.27 * x +
    0.26 * y +
    0.2 * glint +
    0.06 * sin(9 * y + 4 * x) +
    0.09 * cos(13 * x - 3 * y) +
    0.39 * edge +
    0.36 * peak((rho - 0.994) * 135) -
    0.28 * peak((rho - 0.87) * 42);
  return [x, y, z, light];
}
function tick(u: number, v: number): [number, number] {
  const w = (v - 0.5) * 0.178;
  if (u < 0.34) {
    const t = u / 0.34;
    return [-0.41 + 0.31 * t + 0.72 * w, 0.065 - 0.31 * t + 0.72 * w];
  }
  const t = (u - 0.34) / 0.66;
  return [-0.17 + 0.63 * t - 0.72 * w, -0.242 + 0.63 * t + 0.72 * w];
}
function stack(u: number, v: number, layer: number, seed: number): Point {
  const a = 2 * u - 1,
    b = 2 * v - 1;
  const band = 2 - Math.floor(layer * 3);
  const edge = seed < 0.22;
  const x = edge ? (a < 0 ? -1 : 1) : a;
  const h = edge ? (seed / 0.22 - 0.5) * 0.18 : 0.09;
  return [
    0.5 * x - 0.51 * b,
    (1 - band) * 0.51 + 0.22 * (x + b) + h * 0.65 - 0.05,
    -0.31 * (x + b),
    (edge ? 0.31 : 0.56) +
      0.13 * (1 - band) -
      0.17 * a +
      0.09 * b +
      0.32 * peak((abs(b) - 0.98) * 42),
  ];
}
function radar(u: number, r: number, layer: number, seed: number): Point {
  const theta = tau * u;
  const ring = layer < 0.31;
  const radius = ring
    ? 0.31 * Math.floor(seed * 3) + 0.33 + 0.036 * cos(tau * r)
    : sqrt(r) * 0.96;
  const x = cos(theta) * radius,
    y = sin(theta) * radius;
  const spoke = peak((theta - 0.89) * 30);
  return [
    x,
    y,
    (ring ? 0.18 + 0.036 * sin(tau * r) : 0) + spoke * 0.09,
    ring
      ? 0.93 + 0.12 * y
      : 0.24 +
        0.25 * y -
        0.15 * x +
        0.56 * spoke +
        0.29 * peak((theta - 0.52) * 3) +
        0.75 * peak(radius * 6),
  ];
}
function alert(u: number, r: number, layer: number, seed: number): Point {
  const k = (u * 3) % 1;
  const angle = (tau * Math.floor(u * 3)) / 3;
  const edge = layer < 0.32;
  if (layer > 0.883)
    return [
      (0.5 - r) * 0.145,
      seed < 0.2 ? -0.48 + (0.12 * seed) / 0.2 : -0.18 + (seed - 0.2) * 0.73,
      0.31,
      1.1,
    ];
  const radius = edge ? 0.92 + 0.09 * r : sqrt(r);
  const x = radius * (k * sin(angle) + (1 - k) * sin(angle + tau / 3)) * 1.16;
  const y =
    radius * (k * cos(angle) + (1 - k) * cos(angle + tau / 3)) * 1.14 - 0.18;
  return [
    x,
    y,
    0.18 * (1 - radius * radius) + (edge ? 0.1 : 0),
    (edge ? 0.7 : 0.28) +
      0.2 * (y - x) +
      0.1 * sin(12 * x + 3 * y) +
      0.18 * peak((radius - 0.99) * 56),
  ];
}

let cachedGeometry: ReturnType<typeof sample> | undefined;
function sample() {
  // Identical seeds keep the composition stable across route changes.
  let state = 129775;
  const random = () => {
    state = (Math.imul(1664525, state) + 1013904223) | 0;
    return (state >>> 0) / 4294967296;
  };
  const noise = () => random() + random() + random() - 1.5;
  const surfaces = [shield, stack, radar, alert];
  const shapes = surfaces.map(() => new Float32Array(4 * total));
  const seeds = new Float32Array(4 * total);
  for (let i = 0; i < count; i++) {
    const u = random(),
      v = random(),
      s = random(),
      layer = i / count;
    const dispersed = random();
    const jitter = dispersed < 0.78 ? 0.014 : dispersed < 0.939 ? 0.056 : 0.25;
    const grain = noise() * 0.23;
    const jx = noise() * jitter,
      jy = noise() * jitter,
      jz = noise() * jitter;
    for (const [index, fn] of surfaces.entries()) {
      const [x, y, z, L] = fn(u, v, layer, s);
      shapes[index].set(
        [x + jx, y + jy, z + jz, L + grain + (jitter > 0.2 ? 0.31 : 0)],
        4 * i,
      );
    }
    seeds.set(
      [random(), random(), 0.87 + 1.95 * random(), jitter > 0.2 ? 0.55 : 0.91],
      4 * i,
    );
  }
  // A broad field of loose particles behind the object.
  for (let i = count; i < total; i++) {
    const x = random() * 10 - 5,
      angle = random() * tau,
      height = 0.16 + random() * 0.36;
    const y =
      0.33 * sin(1.9 * x + 0.4) +
      sin(angle) * height +
      0.045 * noise() +
      0.16 * x;
    const p = [x, y, cos(angle) * height - 1, 0.86 + 0.29 * noise()];
    for (const shape of shapes) shape.set(p, 4 * i);
    seeds.set(
      [random(), random(), 0.45 + random() * 1.36, -(0.17 + random() * 0.54)],
      4 * i,
    );
  }
  return { shapes, seeds };
}

const vertex = `
attribute vec4 source;
attribute vec4 target;
attribute vec4 seed;
uniform float time, morph, pixel, start;
uniform vec2 scale, shift, tilt;
varying vec4 tint;
vec3 light(float a) {
 vec3 c=mix(vec3(.016,.075,.19),vec3(.01,.28,.58),smoothstep(-.05,.37,a));
 c=mix(c,vec3(.15,.67,.99),smoothstep(.33,.68,a));
 return mix(c,vec3(.96,1.,1.),smoothstep(.62,1.01,a));
}
void main(){
 float phase=smoothstep(0.,1.,clamp(morph*1.32-seed.y*.32,0.,1.));
 vec4 p=mix(source,target,phase);
 float x=p.x,y=p.y,z=p.z;
 float a=seed.x*6.2832, b=seed.y*6.2832;
 float t=time*.52;
 float size=seed.z;
 float alpha=abs(seed.w);
 float lum=p.w;
 if(seed.w<0.){
   y+=.17*sin(t+.95*x)+.09*cos(t*1.1+b);
   x+=.07*cos(t+a);
   alpha*=.66+.29*sin(t+a);
 }else{
   float burst=sin(phase*3.14159);
   float scattered=1.-smoothstep(0.,1.,start*1.4-seed.x*.4);
   float wiggle=(seed.w<.7?.09:.007);
   x+=wiggle*cos(t+a)+burst*.35*sin(a)+scattered*.28*sin(b);
   y+=wiggle*sin(1.3*t+b)+burst*.48*cos(b)+scattered*(.58+.36*cos(a));
   z+=burst*.58*sin(b);
   float pitch=.1+.052*cos(t)+tilt.y;
   float yaw=-.4+.14*sin(.75*t)+tilt.x;
   float roll=-.115+.03*sin(.65*t);
   float x1=cos(yaw)*x+sin(yaw)*z;
   float z1=-sin(yaw)*x+cos(yaw)*z;
   float y1=cos(pitch)*y-sin(pitch)*z1;
   z=sin(pitch)*y+cos(pitch)*z1;
   float perspective=1./(1.-.17*z);
   x=(x1*cos(roll)-y1*sin(roll))*perspective;
   y=(x1*sin(roll)+y1*cos(roll))*perspective+.035*sin(t);
   lum+=.075*sin(5.*x+2.*y-1.6*t)+.12*burst;
   alpha*=1.-.36*burst-.68*scattered;
   size*=perspective;
 }
 tint=vec4(light(lum),alpha);
 gl_Position=vec4(vec2(x,y)*scale+shift,0.,1.);
 gl_PointSize=max(1.,size*pixel);
}
`;
const fragment = `
precision mediump float;
varying vec4 tint;
void main(){
 float r=length(gl_PointCoord-.5);
 gl_FragColor=vec4(tint.rgb,tint.a*(1.-smoothstep(.28,.5,r)));
}`;

export function renderer(canvas: HTMLCanvasElement) {
  const gl = canvas.getContext("webgl", {
    antialias: false,
    alpha: true,
    depth: false,
    powerPreference: "low-power",
  });
  if (!gl) return null;
  const program = gl.createProgram();
  if (!program) return null;
  for (const [type, code] of [
    [gl.VERTEX_SHADER, vertex],
    [gl.FRAGMENT_SHADER, fragment],
  ] as const) {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, code);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return null;
  }
  gl.useProgram(program);
  gl.enable(gl.BLEND);
  gl.blendFuncSeparate(
    gl.SRC_ALPHA,
    gl.ONE_MINUS_SRC_ALPHA,
    gl.ONE,
    gl.ONE_MINUS_SRC_ALPHA,
  );
  const { shapes, seeds } = (cachedGeometry ??= sample());
  function buffer(values: Float32Array) {
    const buf = gl!.createBuffer();
    gl!.bindBuffer(gl!.ARRAY_BUFFER, buf);
    gl!.bufferData(gl!.ARRAY_BUFFER, values, gl!.STATIC_DRAW);
    return buf;
  }
  const meshes = shapes.map(buffer),
    seedsBuffer = buffer(seeds);
  const location = (attr: string) => gl.getAttribLocation(program, attr);
  const input = location("source"),
    output = location("target");
  function bind(pos: number, buf: WebGLBuffer | null) {
    gl!.bindBuffer(gl!.ARRAY_BUFFER, buf);
    gl!.enableVertexAttribArray(pos);
    gl!.vertexAttribPointer(pos, 4, gl!.FLOAT, false, 0, 0);
  }
  bind(location("seed"), seedsBuffer);
  const uniform = (name: string) => gl.getUniformLocation(program, name);
  const uTime = uniform("time"),
    uScale = uniform("scale"),
    uShift = uniform("shift"),
    uTilt = uniform("tilt"),
    uPixel = uniform("pixel"),
    uMorph = uniform("morph"),
    uStart = uniform("start");
  let next = 0,
    from = 0,
    progress = 1,
    age = 0;
  return {
    resize() {
      const { clientWidth: w, clientHeight: h } = canvas;
      const dpr = Math.max(1.5, Math.min(window.devicePixelRatio || 1, 2));
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      gl.viewport(0, 0, canvas.width, canvas.height);
      const radius = Math.min(
        0.398 * h,
        0.254 * w,
        w >= 760 ? 0.143 * w : Infinity,
      );
      gl.uniform2f(uScale, (2 * radius) / w, (2 * radius) / h);
      gl.uniform2f(uShift, w >= 760 ? 0.08 : 0, -0.012);
      gl.uniform1f(uPixel, dpr * Math.max(0.7, radius / 122));
    },
    paint(dt: number, subject: number, still: boolean, dx: number, dy: number) {
      age += dt;
      if (still) {
        next = from = 0;
        progress = 1;
      } else if (next !== subject && progress >= 1) {
        from = next;
        next = subject;
        progress = 0;
      }
      progress = Math.min(1, progress + dt * 1.65);
      bind(input, meshes[from]);
      bind(output, meshes[next]);
      gl.uniform1f(uTime, age);
      gl.uniform1f(uMorph, progress);
      gl.uniform1f(uStart, still ? 1 : Math.min(1, 0.61 + age * 1.37));
      gl.uniform2f(uTilt, dx, dy);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.drawArrays(gl.POINTS, count, field);
      gl.drawArrays(gl.POINTS, 0, count);
    },
    dispose() {
      for (const buf of [...meshes, seedsBuffer]) gl.deleteBuffer(buf);
      gl.deleteProgram(program);
    },
  };
}
