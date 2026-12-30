// Draws a slide into a .screen element, with text as large as fits.

function fitSlide(screen) {
  const slide = screen.querySelector(".slide");
  if (!slide || !screen.clientHeight) return;
  const height = screen.clientHeight;
  slide.style.setProperty("--ref-min", `${height * 0.035}px`);
  const fits = (px) => {
    slide.style.fontSize = `${px}px`;
    return slide.scrollHeight <= slide.clientHeight && slide.scrollWidth <= slide.clientWidth;
  };
  let low = 2;
  const largest = screen.dataset.position === "full" ? 0.1 : 0.07;
  let high = height * largest * (Number(screen.dataset.size) || 100) / 100;
  if (fits(high)) return;
  for (let i = 0; i < 12; i++) {
    const middle = (low + high) / 2;
    if (fits(middle)) low = middle; else high = middle;
  }
  fits(low);
}

// The image stays in place while verses change, and only appears once it has loaded.
function drawBackdrop(screen, look) {
  let backdrop = screen.querySelector(".backdrop");
  screen.style.setProperty("--dim", look.dim / 100);
  if ((screen.dataset.image || "") === look.image) return;
  screen.dataset.image = look.image;
  const clear = () => { backdrop?.remove(); screen.classList.remove("has-image"); };
  if (!look.image) return clear();
  const url = `/backgrounds/${look.image}`;
  const image = new Image();
  image.onload = () => {
    if (screen.dataset.image !== look.image) return; // another one was picked meanwhile
    if (!backdrop) {
      backdrop = document.createElement("div");
      backdrop.className = "backdrop";
      screen.prepend(backdrop);
    }
    backdrop.style.backgroundImage = `url("${url}")`;
    screen.classList.add("has-image");
  };
  image.onerror = () => {
    if (screen.dataset.image !== look.image) return;
    screen.dataset.image = ""; // so the next update tries again
    clear();
  };
  image.src = url;
}

function drawSlide(screen, slide, look) {
  drawBackdrop(screen, look);
  const key = JSON.stringify([slide, look.theme, look.size, look.numbers, look.position]);
  if (screen.dataset.key === key) return;
  screen.dataset.key = key;
  screen.dataset.theme = look.theme;
  screen.dataset.size = look.size;
  screen.dataset.position = look.position;
  screen.querySelector(".slide")?.remove();
  if (!slide) return;

  const box = document.createElement("div");
  box.className = "slide out";
  const text = document.createElement("p");
  for (const verse of slide.verses) {
    if (look.numbers && slide.verses.length > 1) {
      const number = document.createElement("sup");
      number.textContent = verse.verse;
      text.append(number);
    }
    text.append(`${verse.text} `);
  }
  const footer = document.createElement("footer");
  footer.textContent = `${slide.label} (${slide.translation || "KJV"})`;
  box.append(text, footer);
  screen.append(box);
  fitSlide(screen);
  box.offsetWidth; // start from transparent, so it fades in
  box.classList.remove("out");
}

const refit = new ResizeObserver((entries) => entries.forEach((e) => fitSlide(e.target)));
document.querySelectorAll(".screen").forEach((screen) => refit.observe(screen));

// A WebSocket that keeps reconnecting. Returns a function that sends, or returns false when offline.
function connect(path, onMessage, onStatus = () => {}) {
  let socket;
  let wait = 500;
  const open = () => {
    socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${path}`);
    socket.onopen = () => { wait = 500; onStatus(true); };
    socket.onmessage = (event) => onMessage(JSON.parse(event.data));
    socket.onclose = () => {
      onStatus(false);
      setTimeout(open, wait);
      wait = Math.min(wait * 1.6, 5000);
    };
  };
  open();
  return (message) => {
    if (socket.readyState !== WebSocket.OPEN) return false;
    socket.send(JSON.stringify(message));
    return true;
  };
}
