// A question in the page itself, instead of the browser's own grey box

const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };

function put(question, yes, field) {
  return new Promise(answer => {
    const no = make("button", { type: "button", textContent: "Cancel", onclick: () => box.close() });
    const box = make("dialog", { className: "ask" }, make("form", { method: "dialog" }, make("p", { textContent: question }), ...(field ? [field] : []), make("footer", {}, no, make("button", { className: "primary", value: "yes", textContent: yes }))));
    box.onclose = () => { answer(box.returnValue === "yes" ? field?.value.trim() || !field : null); box.remove(); };
    document.body.append(box);
    box.showModal();
    field?.select();
  });
}

export const sure = (question, yes) => put(question, yes);
export const name = (question, value, yes) => put(question, yes, make("input", { value, maxLength: 80, autocomplete: "off", ariaLabel: question }));
