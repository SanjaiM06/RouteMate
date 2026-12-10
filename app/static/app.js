const csrf = document.querySelector('meta[name="csrf"]').content;

document.querySelectorAll("form[data-confirm]").forEach(f =>
  f.addEventListener("submit", e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));

document.querySelectorAll("form[data-once]").forEach(f =>
  f.addEventListener("submit", () => f.querySelector("button").disabled = true));

const map = document.getElementById("seatmap");
if (map) {
  const selected = new Set(), btn = document.getElementById("continue"),
        summary = document.getElementById("summary"), error = document.getElementById("seat-error");
  const render = () => {
    summary.textContent = selected.size
      ? `Seats ${[...selected].join(", ")} · ₹${selected.size * map.dataset.fare}` : "No seats selected";
    btn.disabled = !selected.size;
  };
  map.addEventListener("click", e => {
    const seat = e.target.closest("[data-seat]");
    if (!seat || seat.disabled) return;
    const n = seat.dataset.seat;
    error.textContent = "";
    if (selected.has(n)) selected.delete(n);
    else if (selected.size < 6) selected.add(n);
    else error.textContent = "You can book up to 6 seats.";
    seat.classList.toggle("selected", selected.has(n));
    render();
  });
  const refresh = async () => {
    const res = await fetch(`${map.dataset.base}/status`);
    if (!res.ok) return;
    const taken = await res.json();
    map.querySelectorAll("[data-seat]").forEach(s => {
      const state = taken[s.dataset.seat], blocked = state === "taken" || state === "female";
      s.disabled = blocked;
      s.classList.toggle("taken", state === "taken");
      s.classList.toggle("female", state === "female");
      if (blocked) { selected.delete(s.dataset.seat); s.classList.remove("selected"); }
    });
    render();
  };
  setInterval(refresh, 5000);
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    const res = await fetch(`${map.dataset.base}/lock`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify({ seats: [...selected] }) });
    const data = await res.json().catch(() => ({}));
    if (res.ok) location.href = data.redirect;
    else { error.textContent = data.error || "Could not hold seats."; await refresh(); }
  });
}

const timer = document.getElementById("timer");
if (timer) {
  const tick = () => {
    const left = Math.max(0, Math.floor(timer.dataset.expires - Date.now() / 1000));
    timer.textContent = left ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : "expired, go back and select again";
  };
  tick(); setInterval(tick, 1000);
}

// City autocomplete
document.querySelectorAll("input[data-city]").forEach(input => {
  const box = document.createElement("ul");
  box.className = "suggest"; box.hidden = true;
  input.after(box);
  let timer, active = -1;
  const pick = name => { input.value = name; box.hidden = true; };
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const typed = input.value;
      const res = await fetch(`/api/cities?q=${encodeURIComponent(typed)}`);
      if (!res.ok || typed !== input.value) return;
      const names = await res.json();
      active = -1;
      box.replaceChildren(...names.map(name => {
        const li = document.createElement("li");
        li.textContent = name;
        li.addEventListener("mousedown", e => { e.preventDefault(); pick(name); });
        return li;
      }));
      box.hidden = !names.length;
    }, 150);
  });
  input.addEventListener("keydown", e => {
    if (box.hidden) return;
    const items = [...box.children];
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      items.forEach((li, i) => li.classList.toggle("active", i === active));
    } else if (e.key === "Enter" && active >= 0) { e.preventDefault(); pick(items[active].textContent); }
    else if (e.key === "Escape") box.hidden = true;
  });
  input.addEventListener("blur", () => box.hidden = true);
});

// Chat assistant
const chat = document.getElementById("chat");
if (chat) {
  const logBox = document.getElementById("chat-log"), field = document.getElementById("chat-input");
  const add = (cls, text) => {
    const p = document.createElement("p");
    p.className = cls; p.textContent = text;
    logBox.append(p); logBox.scrollTop = logBox.scrollHeight;
  };
  document.getElementById("chat-open").onclick = () => { chat.hidden = false; field.focus(); };
  document.getElementById("chat-close").onclick = () => chat.hidden = true;
  document.getElementById("chat-form").addEventListener("submit", async e => {
    e.preventDefault();
    const message = field.value.trim();
    if (!message) return;
    add("me", message); field.value = "";
    try {
      const res = await fetch("/chat", { method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify({ message }) });
      const data = await res.json();
      add("bot", data.reply || data.error);
    } catch { add("bot", "I couldn't reach the server. Please try again."); }
  });
}
