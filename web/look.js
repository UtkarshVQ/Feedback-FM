// Light or dark, the size of the words and the rest of the look, before anything is drawn. A file of its own, because the page for friends doesn't allow scripts inside it
{ const l = localStorage.look ?? "dark", set = document.documentElement.dataset; set.look = l === "auto" ? matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark" : l;
  if (localStorage.text) set.text = localStorage.text;
  if (localStorage.contrast) set.contrast = localStorage.contrast;
  if (localStorage.motion) set.still = ""; }
