// For whoever runs the list: what people reported, and what to do about it

const $ = id => document.getElementById(id), make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
let key = sessionStorage.key ?? "";

async function call(body) {
  const r = await fetch("/api/owner", { method: body ? "POST" : "GET", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  const out = await r.json();
  if (!r.ok) throw new Error(out.error);
  return out;
}
const row = (x, about, ...buttons) => make("li", {}, make("p", {}, x.name || x.id, make("br"), make("small", { className: "dim", textContent: about })),
  ...buttons.map(([words, what]) => make("button", { textContent: words, onclick: () => call({ id: x.id, what }).then(show, e => { $("note").textContent = e.message; }) })));
const part = (title, rows) => [make("h3", { textContent: title }), make("ul", {}, ...(rows.length ? rows : [make("li", { className: "dim", textContent: "None" })]))];

async function show() {
  const { stations, reports, verdicts } = await call();
  sessionStorage.key = key;
  $("in").hidden = true;
  $("note").textContent = "Removing one keeps it off for good, also under another name. Three reports hide a station until you decide.";
  $("all").replaceChildren(...part("Reported", reports.map(x => row(x, `${x.people} ${x.people === 1 ? "person" : "people"}, last on ${new Date(x.at).toLocaleString()}`, ["Remove", "remove"], ["It's fine", "clear"]))),
    ...part("On the air", stations.map(x => row(x, [x.about, x.genres.join(", "), `${x.listeners} listening`, x.hidden && "hidden for now"].filter(Boolean).join(" · "), ["Remove", "remove"]))),
    ...part("Decided", verdicts.map(x => row(x, x.what === "remove" ? "Removed" : "It's fine", x.what === "remove" ? ["Let it back", "clear"] : ["Remove", "remove"]))));
}
$("in").onsubmit = e => { e.preventDefault(); key = $("key").value.trim(); show().catch(x => { $("note").textContent = x.message; }); };
if (key) show().catch(() => { key = ""; });
