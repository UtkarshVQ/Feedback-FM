// Every genre has two colours, and the page wears those of the song that's playing. Numbers are hues: 25 red, 60 orange, 100 yellow, 150 green, 240 blue, 300 purple, 350 pink.

const HUES = {
  "for you": [355, 60], "pop": [350, 305], "chill rap": [35, 85], "trap": [305, 355], "drum and bass": [225, 180], "heavy drum and bass": [145, 110], "rock": [25, 65], "indie rock": [175, 75],
  "pop punk": [345, 110], "metal": [20, 330], "edm": [250, 325], "deep house": [285, 205], "french house": [320, 255], "techno": [165, 215], "uk garage": [150, 105], "synthwave": [330, 275],
  "funk": [340, 70], "disco": [325, 55], "r&b": [10, 310], "soul": [40, 15], "afrobeats": [150, 90], "reggaeton": [18, 340], "reggae": [148, 95], "country": [50, 85], "acoustic folk": [140, 85],
  "blues": [255, 220], "jazz": [262, 50], "bossa nova": [170, 100], "lo-fi hip hop": [295, 350], "ambient": [210, 165], "cinematic orchestral": [270, 30], "polka": [25, 100],
};

// Genres the listener added, and the one of ours each is closest to. Filled in by stations.js
export const nearest = {};
export function huesOf(genre) {
  if (HUES[genre]) return HUES[genre];
  const h = [...genre].reduce((sum, c) => (sum * 31 + c.codePointAt(0)) % 360, 7);  // one we don't know: always the same made-up pair
  const kin = HUES[nearest[genre]];
  if (kin) return [(kin[0] + 15 + h % 40) % 360, (kin[1] + 15 + h % 40) % 360];  // like its nearest, but not the same
  return [h, (h + 60) % 360];
}

export const nameOf = genre => (genre[0].toUpperCase() + genre.slice(1)).replace(/\b(edm|r&b|uk|mpb|ebm|idm|rpg|jrpg|aor|opm)\b/gi, x => x.toUpperCase());

export function tint(element, genre) {
  const [a, b] = huesOf(genre);
  element.classList.add("tint");
  element.style.setProperty("--h", a);
  element.style.setProperty("--h2", b);
  return element;
}

// The whole page. The hue takes the short way round, so blue to pink doesn't pass through green
const worn = [];
export const hues = () => worn;
export const wear = (genre, second) => wearHues(...(second ? [huesOf(genre)[0], huesOf(second)[0]] : huesOf(genre)));
export function wearHues(...both) {
  both.forEach((h, i) => {
    worn[i] = worn[i] === undefined ? h : h + 360 * Math.round((worn[i] - h) / 360);
    document.documentElement.style.setProperty(i ? "--h2" : "--h", worn[i]);
  });
}

// Colours mixed as light is seen, [[hue, how much]]: the result as two numbers, redness and yellowness
export function blend(parts, chroma = .2) {
  const sum = parts.reduce((s, p) => s + p[1], 0) || 1;
  return parts.reduce(([a, b], [h, w]) => [a + Math.cos(h * Math.PI / 180) * chroma * w / sum, b + Math.sin(h * Math.PI / 180) * chroma * w / sum], [0, 0]);
}
// Opposite colours would cancel out to grey, so there is always some colour left
export const css = ([a, b], light, least = .18) => `oklch(${light} ${Math.max(least, Math.hypot(a, b)).toFixed(3)} ${(Math.atan2(b, a) * 180 / Math.PI).toFixed(1)})`;

// Every instrument has its own ink, on the mixer and on the stage, and a range of sound (in Hz) where it can be heard
const INKS = {
  vocals: [350, 300, 3400], drums: [85, 5000, 12000], percussion: [60, 6000, 13000], timpani: [40, 60, 220], bass: [290, 45, 240], "upright bass": [275, 45, 260], "synth bass": [310, 40, 200],
  piano: [230, 260, 2200], "electric piano": [200, 220, 1600], organ: [20, 250, 2600], clavinet: [120, 500, 3000], accordion: [5, 350, 3200], "acoustic guitar": [65, 300, 3000], "electric guitar": [28, 250, 3600], guitar: [45, 280, 3200], "pedal steel": [175, 400, 3000],
  banjo: [105, 700, 4500], synth: [165, 500, 6000], "synth pads": [195, 200, 1500], vocoder: [325, 300, 3000], strings: [250, 500, 4500], saxophone: [50, 350, 2600], trumpet: [75, 600, 4500], horns: [55, 350, 3500], brass: [35, 300, 3500], flute: [150, 800, 5000], tuba: [265, 50, 350], harmonica: [135, 600, 4000],
  oud: [30, 200, 2000], ney: [180, 500, 3500], guzheng: [160, 400, 4000], ukulele: [95, 400, 3000], choir: [320, 250, 3000], duduk: [15, 250, 1800], taiko: [0, 50, 300], bansuri: [140, 500, 3500], cello: [335, 90, 1200],
  "music box": [185, 1200, 7000], "spanish guitar": [40, 250, 3000], violin: [240, 500, 5000], beatbox: [70, 100, 6000], mandolin: [110, 500, 4500], sitar: [80, 300, 4000], erhu: [355, 400, 3500], harp: [205, 250, 4000],
  gamelan: [90, 400, 5000], shehnai: [55, 600, 4500], dhol: [12, 80, 2000], saz: [100, 300, 3500], koto: [130, 400, 4000], dizi: [155, 700, 5000], tabla: [22, 100, 3000], shakuhachi: [170, 400, 3000],
  vibraphone: [215, 300, 4000], fiddle: [245, 500, 5000], "steel pan": [190, 400, 4000], marimba: [48, 200, 2500], darbuka: [8, 150, 4000], qanun: [120, 400, 4500], kalimba: [145, 400, 4000],
};
export const hueOfInstrument = name => INKS[name]?.[0] ?? huesOf(name)[0];
export const rangeOf = name => INKS[name]?.slice(1) ?? [300, 4000];
// The longest names first, so an upright bass isn't a bass as well
export const instrumentsIn = words => Object.keys(INKS).sort((a, b) => b.length - a.length).filter(n => { const name = new RegExp(`\\b${n.replace(/s$/, "")}(?!sichord)`, "gi"), there = name.test(words); words = words.replace(name, "_"); return there; });

// What a colour from the stylesheet is in red, green and blue
const drop = Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });
export function seen(colour) {
  drop.fillStyle = "#000";
  drop.fillStyle = colour;
  drop.fillRect(0, 0, 1, 1);
  return [...drop.getImageData(0, 0, 1, 1).data].slice(0, 3);
}
