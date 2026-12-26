// Every genre has two colours, and the page wears those of the song that's playing. Numbers are hues: 25 red, 60 orange, 100 yellow, 150 green, 240 blue, 300 purple, 350 pink.

const HUES = {
  "for you": [355, 60], "pop": [350, 305], "chill rap": [35, 85], "trap": [305, 355], "drum and bass": [225, 180], "heavy drum and bass": [145, 110], "rock": [25, 65], "indie rock": [175, 75],
  "pop punk": [345, 110], "metal": [20, 330], "edm": [250, 325], "deep house": [285, 205], "french house": [320, 255], "techno": [165, 215], "uk garage": [150, 105], "synthwave": [330, 275],
  "funk": [340, 70], "disco": [325, 55], "r&b": [10, 310], "soul": [40, 15], "afrobeats": [150, 90], "reggaeton": [18, 340], "reggae": [148, 95], "country": [50, 85], "acoustic folk": [140, 85],
  "blues": [255, 220], "jazz": [262, 50], "bossa nova": [170, 100], "lo-fi hip hop": [295, 350], "ambient": [210, 165], "cinematic orchestral": [270, 30], "polka": [25, 100],
};

export function huesOf(genre) {
  if (HUES[genre]) return HUES[genre];
  const h = [...genre].reduce((sum, c) => (sum * 31 + c.codePointAt(0)) % 360, 7);  // one we don't know: always the same made-up pair
  return [h, (h + 60) % 360];
}

export const nameOf = genre => ({ edm: "EDM", "uk garage": "UK garage", "r&b": "R&B" })[genre] ?? genre[0].toUpperCase() + genre.slice(1);

export function tint(element, genre) {
  const [a, b] = huesOf(genre);
  element.classList.add("tint");
  element.style.setProperty("--h", a);
  element.style.setProperty("--h2", b);
  return element;
}

// The whole page. The hue takes the short way round, so blue to pink doesn't pass through green
const worn = [];
export function wear(genre, second) {
  (second ? [huesOf(genre)[0], huesOf(second)[0]] : huesOf(genre)).forEach((h, i) => {
    worn[i] = worn[i] === undefined ? h : h + 360 * Math.round((worn[i] - h) / 360);
    document.documentElement.style.setProperty(i ? "--h2" : "--h", worn[i]);
  });
}
