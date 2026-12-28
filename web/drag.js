// Putting a list in order: drag a row by its grip with a mouse or a finger, or use the arrow keys on the grip

let held = null;
export const dragging = () => !!held;

const rows = list => [...list.children].filter(li => li.dataset.id);
const order = list => rows(list).map(li => li.dataset.id);

export function grip(label) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "grip";
  b.ariaLabel = `Move ${label}. Drag, or use the up and down arrow keys`;
  b.title = "Drag to move";
  b.innerHTML = '<svg viewBox="0 0 24 24"><path d="M9 5a1.700 1.700 0 1 1 0 3.400A1.700 1.700 0 0 1 9 5zM15 5a1.700 1.700 0 1 1 0 3.400A1.700 1.700 0 0 1 15 5zM9 10.300a1.700 1.700 0 1 1 0 3.400 1.700 1.700 0 0 1 0-3.400zM15 10.300a1.700 1.700 0 1 1 0 3.400 1.700 1.700 0 0 1 0-3.400zM9 15.600A1.700 1.700 0 1 1 9 19a1.700 1.700 0 0 1 0-3.400zM15 15.600a1.700 1.700 0 1 1 0 3.400 1.700 1.700 0 0 1 0-3.400z"/></svg>';
  return b;
}

// `done` gets the ids in their new order, or null if nothing moved
export function sortable(list, done) {
  list.addEventListener("pointerdown", e => {
    const handle = e.target.closest(".grip"), row = handle?.closest("li");
    if (!row || held || e.button) return;
    e.preventDefault();
    handle.setPointerCapture(e.pointerId);
    held = { row, handle, from: order(list), y: e.clientY, pointer: e.pointerId };
    row.classList.add("held");
  });
  list.addEventListener("pointermove", e => {
    if (!held || e.pointerId !== held.pointer) return;
    const { row } = held, box = list.closest(".card")?.getBoundingClientRect();
    if (box) list.closest(".card").scrollTop += e.clientY < box.top + 40 ? -8 : e.clientY > box.bottom - 40 ? 8 : 0;
    const at = e.clientY - held.y, before = row.offsetTop, all = rows(list), i = all.indexOf(row), middle = before + at + row.offsetHeight / 2;
    const above = all[i - 1], below = all[i + 1];
    if (above && middle < above.offsetTop + above.offsetHeight / 2) above.before(row);
    else if (below && middle > below.offsetTop + below.offsetHeight / 2) below.after(row);
    held.y += row.offsetTop - before;
    row.style.transform = `translateY(${e.clientY - held.y}px)`;
  });
  const drop = keep => {
    if (!held) return;
    const { row, from } = held;
    held = null;
    row.classList.remove("held");
    row.style.transform = "";
    const now = order(list);
    done(keep && now.join() !== from.join() ? now : null);
  };
  list.addEventListener("pointerup", () => drop(true));
  list.addEventListener("pointercancel", () => drop(false));
  list.addEventListener("keydown", e => {
    const row = e.target.closest(".grip")?.closest("li"), step = { ArrowUp: -1, ArrowDown: 1 }[e.key];
    if (!row || !step) return;
    e.preventDefault();
    const ids = order(list), i = ids.indexOf(row.dataset.id), to = i + step;
    if (to < 0 || to >= ids.length) return;
    [ids[i], ids[to]] = [ids[to], ids[i]];
    done(ids, row.dataset.id);
  });
}
