// The host's own script: it listens to the reader's events, as a host with its own scan
// viewer would.
const out = document.getElementById("events");
for (const name of ["grabar-word", "grabar-line", "grabar-correct", "grabar-error"]) {
  document.addEventListener(name, (e) => {
    out.textContent = `${name} ${JSON.stringify(e.detail).slice(0, 400)}\n` + out.textContent;
  });
}
