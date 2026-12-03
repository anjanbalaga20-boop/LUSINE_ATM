/* =====================================================================
   LUSINE ATM - CURSOR
   A small dot + a normal circle that smoothly follows it.
   (No stars, no trail, no crosshair, no ripple.)
   Touch screens keep their normal behaviour.
===================================================================== */
(function () {
    "use strict";

    var root = document.documentElement;
    var fine = window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
    if (!fine) { return; }

    var dot = document.createElement("div");
    var ring = document.createElement("div");
    dot.className = "cursor-dot";
    ring.className = "cursor-ring";
    document.body.appendChild(ring);
    document.body.appendChild(dot);
    root.classList.add("has-cursor");

    var HOVER_SEL = "a, button, [data-tab], [data-copy], [data-amount], .menu-card, .chip, .key-button, .language-option, .cal-day, label, summary";
    var TEXT_SEL = "input, textarea, select, .addr-scroll";

    var tx = -100, ty = -100, rx = -100, ry = -100, shown = false;

    document.addEventListener("mousemove", function (e) {
        tx = e.clientX; ty = e.clientY;
        dot.style.transform = "translate3d(" + tx + "px," + ty + "px,0) translate(-50%,-50%)";
        if (!shown) { rx = tx; ry = ty; shown = true; root.classList.add("cursor-on"); }
    }, { passive: true });

    document.addEventListener("mouseover", function (e) {
        var t = e.target;
        if (!t || !t.closest) { return; }
        var text = !!t.closest(TEXT_SEL);
        root.classList.toggle("cursor-text", text);
        root.classList.toggle("cursor-link", !text && !!t.closest(HOVER_SEL));
    }, { passive: true });

    document.addEventListener("mouseleave", function () { shown = false; root.classList.remove("cursor-on"); });
    document.addEventListener("mouseenter", function () { shown = true; root.classList.add("cursor-on"); });
    document.addEventListener("mousedown", function () { root.classList.add("cursor-down"); });
    document.addEventListener("mouseup", function () { root.classList.remove("cursor-down"); });

    (function follow() {
        rx += (tx - rx) * 0.2;
        ry += (ty - ry) * 0.2;
        ring.style.transform = "translate3d(" + rx.toFixed(2) + "px," + ry.toFixed(2) + "px,0) translate(-50%,-50%)";
        requestAnimationFrame(follow);
    })();
})();
