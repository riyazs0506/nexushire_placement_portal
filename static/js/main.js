// ===============================
// ANIMATED COUNTERS (ROYAL)
// ===============================
document.addEventListener("DOMContentLoaded", () => {

  const counters = document.querySelectorAll("[data-count]");

  if (!counters.length) return;

  fetch("/stats/summary")
    .then(res => res.json())
    .then(data => {

      counters.forEach(counter => {
        const key = counter.dataset.count;
        const target = data[key] || 0;

        let current = 0;
        const increment = Math.max(1, Math.floor(target / 80));

        const update = () => {
          current += increment;
          if (current >= target) {
            counter.innerText = target;
          } else {
            counter.innerText = current;
            requestAnimationFrame(update);
          }
        };

        update();
      });

    })
    .catch(() => console.warn("Stats API not reachable"));
});