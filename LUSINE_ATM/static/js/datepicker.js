/* =====================================================================
   LUSINE big responsive calendar (replaces the tiny browser date popup)
   Usage: <input id="dob_display" class="date-trigger" readonly>
          <input type="hidden" id="dob_value" name="date_of_birth">
===================================================================== */
(function () {
    "use strict";

    var display = document.getElementById("dob_display");
    var hidden = document.getElementById("dob_value");
    if (!display || !hidden) { return; }

    var MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
    var WEEK = ["Su","Mo","Tu","We","Th","Fr","Sa"];
    var today = new Date();
    // Only 18 and above can open an account: nothing later than this date can be picked.
    var maxDate = new Date(today.getFullYear() - 18, today.getMonth(), today.getDate());
    var selected = null;
    var viewY = today.getFullYear() - 20;
    var viewM = 0;

    var backdrop = document.createElement("div");
    backdrop.className = "cal-backdrop";
    backdrop.hidden = true;
    backdrop.innerHTML =
        '<div class="cal" role="dialog" aria-label="Choose date of birth">' +
        '  <div class="cal-head">' +
        '    <button type="button" class="cal-nav" data-nav="-1" aria-label="Previous month">‹</button>' +
        '    <div class="cal-selects"><select id="cal-month"></select><select id="cal-year"></select></div>' +
        '    <button type="button" class="cal-nav" data-nav="1" aria-label="Next month">›</button>' +
        '  </div>' +
        '  <div class="cal-week"></div>' +
        '  <div class="cal-days"></div>' +
        '  <div class="cal-foot"><button type="button" data-act="clear">Clear</button><button type="button" data-act="close">Close</button></div>' +
        '</div>';
    document.body.appendChild(backdrop);

    var monthSel = backdrop.querySelector("#cal-month");
    var yearSel = backdrop.querySelector("#cal-year");
    var daysBox = backdrop.querySelector(".cal-days");

    backdrop.querySelector(".cal-week").innerHTML = WEEK.map(function (d) { return "<span>" + d + "</span>"; }).join("");
    monthSel.innerHTML = MONTHS.map(function (m, i) { return '<option value="' + i + '">' + m + "</option>"; }).join("");
    var yHtml = "";
    for (var y = maxDate.getFullYear(); y >= maxDate.getFullYear() - 92; y--) { yHtml += '<option value="' + y + '">' + y + "</option>"; }
    yearSel.innerHTML = yHtml;

    function pad(n) { return (n < 10 ? "0" : "") + n; }

    function render() {
        monthSel.value = viewM;
        yearSel.value = viewY;
        var first = new Date(viewY, viewM, 1).getDay();
        var count = new Date(viewY, viewM + 1, 0).getDate();
        var html = "";
        for (var i = 0; i < first; i++) { html += '<span class="cal-day blank"></span>'; }
        for (var d = 1; d <= count; d++) {
            var date = new Date(viewY, viewM, d);
            var future = date > maxDate;   // too young = disabled
            var cls = "cal-day";
            if (selected && selected.y === viewY && selected.m === viewM && selected.d === d) { cls += " selected"; }
            if (date.toDateString() === today.toDateString()) { cls += " today"; }
            html += '<button type="button" class="' + cls + '" data-day="' + d + '"' + (future ? " disabled" : "") + ">" + d + "</button>";
        }
        daysBox.innerHTML = html;
    }

    function open() {
        if (selected) { viewY = selected.y; viewM = selected.m; }
        if (viewY > maxDate.getFullYear()) { viewY = maxDate.getFullYear(); }
        render();
        backdrop.hidden = false;
    }
    function close() { backdrop.hidden = true; }

    function shift(n) {
        viewM += n;
        if (viewM < 0) { viewM = 11; viewY--; }
        if (viewM > 11) { viewM = 0; viewY++; }
        if (viewY > maxDate.getFullYear()) { viewY = maxDate.getFullYear(); viewM = Math.min(viewM, maxDate.getMonth()); }
        if (viewY === maxDate.getFullYear() && viewM > maxDate.getMonth()) { viewM = maxDate.getMonth(); }
        render();
    }

    display.addEventListener("click", open);
    display.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
    });

    backdrop.addEventListener("click", function (e) {
        var t = e.target;
        if (t === backdrop) { close(); return; }
        if (t.dataset.nav) { shift(parseInt(t.dataset.nav, 10)); }
        if (t.dataset.act === "close") { close(); }
        if (t.dataset.act === "clear") {
            selected = null; hidden.value = ""; display.value = ""; render(); close();
        }
        if (t.dataset.day) {
            selected = { y: viewY, m: viewM, d: parseInt(t.dataset.day, 10) };
            hidden.value = selected.y + "-" + pad(selected.m + 1) + "-" + pad(selected.d);
            display.value = selected.d + " " + MONTHS[selected.m] + " " + selected.y;
            render();
            setTimeout(close, 180);
        }
    });
    monthSel.addEventListener("change", function () { viewM = parseInt(monthSel.value, 10); render(); });
    yearSel.addEventListener("change", function () { viewY = parseInt(yearSel.value, 10); render(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") { close(); } });
})();
