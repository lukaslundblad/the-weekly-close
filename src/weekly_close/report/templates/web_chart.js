// Interactive price charts for the web edition. Progressive enhancement:
// without JavaScript the static PNG chart stays. No libraries, no network.
(function () {
  "use strict";
  var source = document.getElementById("price-series");
  if (!source) return;
  var series = JSON.parse(source.textContent);
  var NS = "http://www.w3.org/2000/svg";
  var H = 220, L = 8, R = 64, T = 12, B = 22;
  var RANGES = [["1M", 21], ["3M", 63], ["6M", 126]];
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function el(name, attrs, parent) {
    var node = document.createElementNS(NS, name);
    for (var key in attrs) node.setAttribute(key, attrs[key]);
    if (parent) parent.appendChild(node);
    return node;
  }
  function day(iso) {
    var parts = iso.split("-");
    return Number(parts[2]) + " " + MONTHS[Number(parts[1]) - 1];
  }
  function price(value, currency) {
    return value.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) +
      (currency ? " " + currency : "");
  }
  function pct(value) {
    return (value > 0 ? "+" : value < 0 ? "−" : "") + Math.abs(value * 100).toFixed(2) + "%";
  }

  function draw(figure, s, count) {
    // One SVG unit is one pixel, so the labels stay readable on a phone. 0 while the card is folded.
    var W = figure.clientWidth || 600;
    var start = count && count < s.closes.length ? s.closes.length - count - 1 : 0;
    var dates = s.dates.slice(start), closes = s.closes.slice(start);
    var low = Math.min.apply(null, closes), high = Math.max.apply(null, closes);
    var spread = high - low || 1, n = closes.length;
    var x = function (i) { return L + (i * (W - L - R)) / Math.max(n - 1, 1); };
    var y = function (v) { return T + ((high - v) * (H - T - B)) / spread; };
    var change = closes[n - 1] / closes[0] - 1;
    var css = change > 0 ? "up" : change < 0 ? "down" : "flat";

    var old = figure.querySelector("svg");
    if (old) old.remove();
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, class: "chart " + css, role: "img",
      "aria-label": s.ticker + " daily closes from " + day(dates[0]) + " to " + day(dates[n - 1]) +
        ", " + pct(change) });
    figure.insertBefore(svg, figure.querySelector("figcaption"));

    [high, (high + low) / 2, low].forEach(function (v) {
      el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "grid" }, svg);
      el("text", { x: W - R + 6, y: y(v) + 4, class: "axis" }, svg).textContent = price(v, "");
    });
    el("text", { x: L, y: H - 6, class: "axis" }, svg).textContent = day(dates[0]);
    el("text", { x: W - R, y: H - 6, class: "axis", "text-anchor": "end" }, svg).textContent = day(dates[n - 1]);
    var points = closes.map(function (v, i) { return x(i).toFixed(1) + "," + y(v).toFixed(1); }).join(" ");
    el("polyline", { points: points, class: "line" }, svg);

    var cursor = el("g", { class: "cursor", visibility: "hidden" }, svg);
    var rule = el("line", { y1: T, y2: H - B }, cursor);
    var dot = el("circle", { r: 3.5 }, cursor);
    var caption = figure.querySelector("figcaption");
    var resting = s.ticker + ": " + pct(change) + " from " + day(dates[0]) + " to " + day(dates[n - 1]) +
      ". Hover or tap the chart for a day's close.";
    caption.textContent = resting;

    function show(event) {
      var box = svg.getBoundingClientRect();
      var px = ((event.clientX - box.left) / box.width) * W;
      var i = Math.round(((px - L) * (n - 1)) / (W - L - R));
      i = Math.max(0, Math.min(n - 1, i));
      rule.setAttribute("x1", x(i)); rule.setAttribute("x2", x(i));
      dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(closes[i]));
      cursor.setAttribute("visibility", "visible");
      caption.textContent = day(dates[i]) + ": " + price(closes[i], s.currency) + " (" +
        pct(closes[i] / closes[0] - 1) + " since " + day(dates[0]) + ")";
    }
    svg.addEventListener("pointermove", show);
    svg.addEventListener("pointerdown", show);
    svg.addEventListener("pointerleave", function () {
      cursor.setAttribute("visibility", "hidden");
      caption.textContent = resting;
    });
  }

  series.forEach(function (s) {
    if (!s.closes || s.closes.length < 2) return;
    var article = document.getElementById("stock-" + s.anchor);
    if (!article) return;
    var figure = document.createElement("figure");
    figure.className = "pricechart";
    var shown = 63;
    var buttons = document.createElement("div");
    buttons.className = "ranges";
    buttons.setAttribute("role", "group");
    buttons.setAttribute("aria-label", "Chart period");
    RANGES.forEach(function (range) {
      var button = document.createElement("button");
      button.type = "button";
      button.textContent = range[0];
      button.setAttribute("aria-pressed", range[0] === "3M" ? "true" : "false");
      button.addEventListener("click", function () {
        buttons.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
        button.setAttribute("aria-pressed", "true");
        shown = range[1];
        draw(figure, s, shown);
      });
      buttons.appendChild(button);
    });
    figure.appendChild(buttons);
    figure.appendChild(document.createElement("figcaption"));

    var image = article.querySelector("img");
    var more = article.querySelector(".card-more > summary");
    if (image && image.parentElement.tagName === "P") {
      image.parentElement.replaceWith(figure);
    } else if (more) {
      // A stock card: the chart goes with the details, not over the headline.
      more.insertAdjacentElement("afterend", figure);
    } else {
      var heading = article.querySelector("h2");
      heading.insertAdjacentElement("afterend", figure);
    }
    draw(figure, s, shown);
    var details = figure.closest("details");
    if (details) details.addEventListener("toggle", function () { if (details.open) draw(figure, s, shown); });
  });
})();
