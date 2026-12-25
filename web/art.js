// Pictures drawn from a song's title: the same title always gives the same cover.

const PALETTES = [
  ["#1d1a2f", "#5b2f4c", "#c8553d", "#f28f3b", "#ffd5a1"], ["#0f2027", "#1f4e4a", "#4a9079", "#e9b44c", "#fbf3d5"], ["#241023", "#6b0504", "#a3320b", "#e6af2e", "#f6e7cb"],
  ["#10182b", "#28456b", "#5d87a1", "#e8a87c", "#f7e3cf"], ["#1a1423", "#3d314a", "#684756", "#ec9f5a", "#ffe2bc"], ["#122017", "#2c5530", "#739e5f", "#f0b752", "#f8efd0"],
];

function dice(text) {
  let h = 2166136261;
  for (const c of text) h = Math.imul(h ^ c.codePointAt(0), 16777619);
  return () => { h = Math.imul(h ^ h >>> 15, 2246822507) + 0x6D2B79F5 | 0; return ((h ^ h >>> 13) >>> 0) / 4294967296; };
}

const ridge = (r, base, rough, fill) => {
  let y = base, d = `M0 200V${base}`;
  for (let x = 0; x <= 200; x += 25) { const next = base + (r() - .5) * rough; d += `Q${x - 12} ${y} ${x} ${next}`; y = next; }
  return `<path fill="${fill}" d="${d}V200z"/>`;
};

const SCENES = [
  (r, [a, b, c, d, e]) => {  // a low sun behind hills
    const x = 50 + r() * 100;
    return `<rect width="200" height="200" fill="${c}"/><rect width="200" height="80" fill="${b}"/><circle cx="${x}" cy="${88 + r() * 20}" r="${28 + r() * 18}" fill="${e}"/>`
      + ridge(r, 120, 40, d) + ridge(r, 145, 36, b) + ridge(r, 172, 24, a);
  },
  (r, [a, b, c, d, e]) => {  // a town at night, some people still up
    let s = `<rect width="200" height="200" fill="${b}"/><circle cx="${35 + r() * 130}" cy="42" r="${14 + r() * 10}" fill="${e}"/>`;
    for (let x = -6; x < 200;) {
      const w = 24 + r() * 26, h = 50 + r() * 85;
      s += `<rect x="${x}" y="${200 - h}" width="${w + 1}" height="${h}" fill="${r() < .5 ? a : c}"/>`;
      for (let y = 210 - h; y < 192; y += 15) for (let i = x + 5; i < x + w - 7; i += 11) if (r() < .34) s += `<rect x="${i}" y="${y}" width="5" height="8" fill="${d}"/>`;
      x += w;
    }
    return s;
  },
  (r, [a, b, c, d, e]) => {  // a record, half out of its sleeve
    const x = 104 + r() * 30, y = 86 + r() * 28;
    let s = `<rect width="200" height="200" fill="${d}"/><rect width="${70 + r() * 40}" height="200" fill="${c}"/><circle cx="${x}" cy="${y}" r="76" fill="${a}"/>`;
    for (let i = 68; i > 34; i -= 7) s += `<circle cx="${x}" cy="${y}" r="${i}" fill="none" stroke="${b}" stroke-width="1.5"/>`;
    return s + `<circle cx="${x}" cy="${y}" r="26" fill="${e}"/><circle cx="${x}" cy="${y}" r="4" fill="${a}"/>`;
  },
  (r, [a, b, c, d, e]) => {  // a lit window with a plant on the sill
    const x = 48 + r() * 24;
    let s = `<rect width="200" height="200" fill="${a}"/><rect x="${x}" y="30" width="88" height="112" fill="${d}"/><rect x="${x}" y="30" width="88" height="${40 + r() * 40}" fill="${e}"/>`
      + `<path d="M${x + 44} 30v112M${x} 84h88" stroke="${b}" stroke-width="5"/><rect x="${x - 9}" y="142" width="106" height="9" fill="${c}"/><path fill="${c}" d="M${x + 58} 118h26l-4 24h-18z"/>`;
    for (let i = 0; i < 6; i++) s += `<ellipse cx="${x + 71}" cy="98" rx="5" ry="21" fill="${b}" transform="rotate(${-75 + i * 30 + r() * 10} ${x + 71} 119)"/>`;
    return s;
  },
  (r, [a, b, c, d, e]) => {  // a road going somewhere
    const x = 60 + r() * 80;
    let s = `<rect width="200" height="200" fill="${d}"/><rect width="200" height="60" fill="${c}"/><circle cx="${x + (r() - .5) * 60}" cy="70" r="19" fill="${e}"/>${ridge(r, 92, 22, b)}<rect y="104" width="200" height="96" fill="${b}"/>`
      + `<path fill="${a}" d="M${x - 3} 100h6L175 200H25z"/>`;
    for (let i = 0; i < 5; i++) { const y = 106 + i * i * 5, w = 1 + i * 1.3; s += `<rect x="${x + (100 - x) * (y - 100) / 100 - w / 2}" y="${y}" width="${w}" height="${4 + i * 3}" fill="${e}"/>`; }
    return s;
  },
];

export function cover(title) {
  const r = dice(title);
  r();
  const palette = PALETTES[Math.floor(r() * PALETTES.length)], scene = SCENES[Math.floor(r() * SCENES.length)];
  return `<svg viewBox="0 0 200 200" preserveAspectRatio="xMidYMid slice">${scene(r, palette)}</svg>`;
}

const HEAD = (skin, hair, extra) => `<rect width="100" height="100" fill="#6d3f1b"/><path d="M14 100c2-20 16-28 36-28s34 8 36 28z" fill="#241a13"/><rect x="42" y="58" width="16" height="20" fill="${skin}"/>${hair}
  <ellipse cx="50" cy="45" rx="17" ry="21" fill="${skin}"/>${extra}<path d="M28 48c-3-40 47-40 44 0" fill="none" stroke="#14100d" stroke-width="4"/><rect x="24" y="40" width="9" height="17" rx="4" fill="#f2a33a"/><rect x="67" y="40" width="9" height="17" rx="4" fill="#f2a33a"/>`;
const FACES = {
  Rakim: HEAD("#a56a43", "", `<path d="M33 40c0-22 34-22 34 0-8-6-26-6-34 0z" fill="#3c4a4f"/><path d="M33 48c0 26 34 26 34 0-2 7-8 8-17 8s-15-1-17-8z" fill="#241610"/><path d="M45 59h10" stroke="#d99a77" stroke-width="2.5"/><path d="M39 44h7M54 44h7" stroke="#1a0f09" stroke-width="2.5"/>`),
  Luna: HEAD("#d99f78", `<path d="M26 74c-6-60 54-60 48 0z" fill="#7c2f21"/>`, `<path d="M32 40c2-22 34-22 36 0-10-2-18-6-22-10-3 5-8 9-14 10z" fill="#7c2f21"/><circle cx="43" cy="45" r="2.2" fill="#1a0f09"/><circle cx="57" cy="45" r="2.2" fill="#1a0f09"/><path d="M42 55q8 8 16 0z" fill="#fff"/>`),
};
export const face = name => `<svg viewBox="0 0 100 100" data-host="${name}">${FACES[name] ?? ""}</svg>`;
