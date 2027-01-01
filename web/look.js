// Light or dark, before anything is drawn. A file of its own, because the page for friends doesn't allow scripts inside it
{ const l = localStorage.look ?? "dark"; document.documentElement.dataset.look = l === "auto" ? matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark" : l }
