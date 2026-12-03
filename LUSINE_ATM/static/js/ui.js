/* =====================================================================
   LUSINE ATM - UI behaviour
   - Parts fly in from different sides and lock in place (like the portfolio)
   - Toasts, copy button, amount chips, count-up, card tilt, double-submit guard
===================================================================== */
(function () {
    "use strict";

    document.documentElement.classList.remove("no-js");

    /* ---------- 1. FLY-IN: auto-assign directions inside grids ---------- */
    var cycle = ["left", "up", "right", "down", "left", "right"];

    document.querySelectorAll("[data-fly-auto]").forEach(function (group) {
        Array.prototype.forEach.call(group.children, function (child, i) {
            child.classList.add("fly");
            child.setAttribute("data-from", cycle[i % cycle.length]);
            child.style.setProperty("--d", (i * 110) + "ms");
        });
    });

    document.querySelectorAll("[data-from]").forEach(function (el) {
        el.classList.add("fly");
    });

    var flyEls = Array.prototype.slice.call(document.querySelectorAll(".fly"));

    function reveal(el, extraDelay) {
        if (extraDelay) { el.style.setProperty("--d", extraDelay + "ms"); }
        el.classList.add("in");
    }

    // Everything already on screen flies in right away, staggered.
    var vh = window.innerHeight;
    var seq = 0;
    var later = [];
    flyEls.forEach(function (el) {
        var top = el.getBoundingClientRect().top;
        if (top < vh * 0.95) {
            var preset = el.style.getPropertyValue("--d");
            requestAnimationFrame(function () {
                setTimeout(function () { reveal(el, preset ? null : seq * 120); }, 60);
            });
            seq++;
        } else {
            later.push(el);
        }
    });

    // Everything below the fold flies in while you scroll.
    if ("IntersectionObserver" in window) {
        var io = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (entry.isIntersecting) { reveal(entry.target); io.unobserve(entry.target); }
            });
        }, { threshold: 0.12 });
        later.forEach(function (el) { io.observe(el); });
    } else {
        later.forEach(function (el) { reveal(el); });
    }

    /* ---------- 2. Toasts: click to close, auto-hide ---------- */
    document.querySelectorAll(".alert").forEach(function (alertBox, i) {
        function close() {
            alertBox.classList.add("hide");
            setTimeout(function () { alertBox.remove(); }, 450);
        }
        alertBox.addEventListener("click", close);
        setTimeout(close, 6500 + i * 600);
    });

    /* ---------- 3. Modal close buttons ---------- */
    document.querySelectorAll("[data-close-modal]").forEach(function (btn) {
        btn.addEventListener("click", function () {
            var m = btn.closest(".modal-backdrop");
            if (m) { m.hidden = true; }
        });
    });
    document.addEventListener("keydown", function (e) {
        if (e.key === "Escape") {
            document.querySelectorAll(".modal-backdrop").forEach(function (m) { m.hidden = true; });
        }
    });

    /* ---------- 4. Copy to clipboard ---------- */
    document.querySelectorAll("[data-copy]").forEach(function (btn) {
        btn.addEventListener("click", function () {
            var text = btn.getAttribute("data-copy");
            var label = btn.textContent;
            function ok() {
                btn.classList.add("done");
                btn.textContent = "✓ Copied!";
                setTimeout(function () { btn.classList.remove("done"); btn.textContent = label; }, 1800);
            }
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(text).then(ok);
            } else {
                var ta = document.createElement("textarea");
                ta.value = text; document.body.appendChild(ta); ta.select();
                try { document.execCommand("copy"); ok(); } catch (err) {}
                ta.remove();
            }
        });
    });

    /* ---------- 5. Quick amount chips ---------- */
    document.querySelectorAll("[data-amount]").forEach(function (chip) {
        chip.addEventListener("click", function () {
            var input = document.getElementById("amount");
            if (input) { input.value = chip.getAttribute("data-amount"); input.focus(); }
        });
    });

    /* ---------- 6. Count-up numbers ---------- */
    document.querySelectorAll("[data-count]").forEach(function (el) {
        var target = parseFloat(el.getAttribute("data-count"));
        if (isNaN(target)) { return; }
        var decimals = parseInt(el.getAttribute("data-decimals") || "0", 10);
        var start = null, dur = 1300;
        function fmt(v) {
            return v.toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
        }
        function step(ts) {
            if (!start) { start = ts; }
            var p = Math.min((ts - start) / dur, 1);
            var eased = 1 - Math.pow(1 - p, 4);
            el.textContent = fmt(target * eased);
            if (p < 1) { requestAnimationFrame(step); } else { el.textContent = fmt(target); }
        }
        requestAnimationFrame(step);
    });

    /* ---------- 7. 3D tilt on the ATM card ---------- */
    document.querySelectorAll(".atm-card").forEach(function (card) {
        card.addEventListener("mousemove", function (e) {
            var r = card.getBoundingClientRect();
            var x = (e.clientX - r.left) / r.width - 0.5;
            var y = (e.clientY - r.top) / r.height - 0.5;
            card.style.transform = "perspective(900px) rotateY(" + (x * 14) + "deg) rotateX(" + (-y * 14) + "deg)";
        });
        card.addEventListener("mouseleave", function () { card.style.transform = ""; });
    });

    /* ---------- 8. Stop double-clicks (no double deposits / withdrawals) ---------- */
    document.querySelectorAll("form").forEach(function (form) {
        form.addEventListener("submit", function (ev) {
            var btn = form.querySelector('button[type="submit"].primary-btn');
            if (btn && form.checkValidity()) {
                setTimeout(function () {
                    if (ev.defaultPrevented) { return; }   // our own checks stopped it - keep the button usable
                    btn.disabled = true;
                    btn.setAttribute("data-label", btn.innerHTML);
                    btn.innerHTML = "Processing…";
                }, 0);
            }
        });
    });
    window.addEventListener("pageshow", function (e) {
        if (e.persisted) {
            document.querySelectorAll('button[type="submit"][data-label]').forEach(function (b) {
                b.disabled = false; b.innerHTML = b.getAttribute("data-label");
            });
        }
    });
    /* ---------- 9. Page transition (soft fade + progress line) ---------- */
    var curtain = document.querySelector(".page-curtain");
    if (curtain) {
        document.addEventListener("click", function (e) {
            var a = e.target.closest && e.target.closest("a[href]");
            if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) { return; }
            if (a.target === "_blank" || a.hasAttribute("download")) { return; }
            var url;
            try { url = new URL(a.href, location.href); } catch (err) { return; }
            if (url.origin !== location.origin) { return; }
            if (url.pathname === location.pathname && url.search === location.search) { return; }
            e.preventDefault();
            curtain.classList.add("go");
            setTimeout(function () { location.href = url.href; }, 260);
        });
        window.addEventListener("pageshow", function (e) { if (e.persisted) { curtain.classList.remove("go"); } });
    }

    /* ---------- 10. Mouse spotlight on cards ---------- */
    document.querySelectorAll(".menu-card, .stat-card").forEach(function (card) {
        card.addEventListener("mousemove", function (e) {
            var r = card.getBoundingClientRect();
            card.style.setProperty("--mx", (e.clientX - r.left) + "px");
            card.style.setProperty("--my", (e.clientY - r.top) + "px");
        });
    });

    /* ---------- 11. Admin tabs: click a number card -> show its full details table ---------- */
    var tabBtns = document.querySelectorAll("[data-tab]");
    if (tabBtns.length) {
        var panels = document.querySelectorAll(".tab-panel");
        var showTab = function (name) {
            var found = false;
            tabBtns.forEach(function (b) {
                var on = b.getAttribute("data-tab") === name;
                b.classList.toggle("active", on);
                if (on) { found = true; }
            });
            if (!found) { return false; }
            panels.forEach(function (p) { p.classList.toggle("show", p.id === "tab-" + name); });
            return true;
        };
        tabBtns.forEach(function (b) {
            b.addEventListener("click", function () {
                var name = b.getAttribute("data-tab");
                showTab(name);
                try { history.replaceState(null, "", "#" + name); } catch (err) {}
                var target = document.getElementById("tab-" + name);
                if (target) { setTimeout(function () { target.scrollIntoView({ behavior: "smooth", block: "start" }); }, 80); }
            });
        });
        var initial = (location.hash || "").replace("#", "");
        if (!showTab(initial)) { showTab("all"); }
    }

    /* ---------- 12. Live search inside a details table ---------- */
    document.querySelectorAll("[data-filter]").forEach(function (input) {
        input.addEventListener("input", function () {
            var table = document.getElementById(input.getAttribute("data-filter"));
            if (!table) { return; }
            var q = input.value.trim().toLowerCase();
            table.querySelectorAll("tbody tr").forEach(function (tr) {
                if (tr.classList.contains("empty-row")) { return; }
                tr.style.display = tr.textContent.toLowerCase().indexOf(q) === -1 ? "none" : "";
            });
        });
    });

    /* ---------- 13. Names are ALWAYS typed in CAPITAL LETTERS ---------- */
    document.querySelectorAll('input[name="full_name"]').forEach(function (inp) {
        inp.addEventListener("input", function () {
            var pos = inp.selectionStart;
            inp.value = inp.value.toUpperCase();
            try { inp.setSelectionRange(pos, pos); } catch (err) {}
        });
    });
})();
