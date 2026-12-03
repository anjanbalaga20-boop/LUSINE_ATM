/* =====================================================================
   LUSINE ATM - withdraw + deposit input rules (the server checks again)
   Withdraw : whole rupees, 100 to 10,000, multiple of 100
   Deposit  : amount must equal  (100s x 100) + (200s x 200) + (500s x 500)
===================================================================== */
(function () {
    "use strict";

    var form = document.getElementById("cash-form");
    var amount = document.getElementById("amount");
    if (!form || !amount) { return; }

    var hint = document.getElementById("amount-hint");
    var isDeposit = !!document.getElementById("notes_100");
    var MIN = 100, WITHDRAW_MAX = 10000, DEPOSIT_MAX = 1000000;
    var noteBoxes = Array.prototype.slice.call(document.querySelectorAll(".note-input"));

    function inr(n) { return "₹" + Number(n).toLocaleString("en-IN"); }

    /* digits only in every box */
    function digitsOnly(el) {
        var clean = el.value.replace(/[^0-9]/g, "");
        if (clean !== el.value) { el.value = clean; }
    }

    /* ---------- the problem with the amount (null = fine) ---------- */
    function amountProblem() {
        var raw = amount.value;
        if (raw === "") { return "Enter the amount."; }
        var n = parseInt(raw, 10);
        if (n < MIN) { return "Minimum is " + inr(MIN) + "."; }
        if (!isDeposit && n > WITHDRAW_MAX) { return "Limit is " + inr(WITHDRAW_MAX) + " per withdrawal."; }
        if (isDeposit && n > DEPOSIT_MAX) { return "Maximum single deposit is " + inr(DEPOSIT_MAX) + "."; }
        if (n % 100 !== 0) { return inr(n) + " is not possible — use a multiple of 100 (e.g. 500, 1,200, 3,000)."; }
        return null;
    }

    function paintAmountHint() {
        var p = amountProblem();
        if (amount.value === "") {
            hint.textContent = isDeposit ? "Whole rupees, a multiple of 100."
                                         : "Enter an amount from ₹100 to ₹10,000.";
            hint.className = "field-hint";
        } else if (p) {
            hint.textContent = p; hint.className = "field-hint bad";
        } else {
            hint.textContent = "✓ " + inr(parseInt(amount.value, 10)) + " looks good.";
            hint.className = "field-hint good";
        }
    }

    /* ---------- deposit: live notes total ---------- */
    var totalBox = document.getElementById("notes-total");
    var totalVal = document.getElementById("notes-total-value");
    var totalMsg = document.getElementById("notes-total-msg");

    function notesTotal() {
        var sum = 0;
        noteBoxes.forEach(function (b) {
            sum += (parseInt(b.value, 10) || 0) * parseInt(b.getAttribute("data-value"), 10);
        });
        return sum;
    }

    function paintTotal() {
        if (!totalBox) { return; }
        var total = notesTotal();
        var entered = amount.value === "" ? null : parseInt(amount.value, 10);
        totalVal.textContent = inr(total);
        var state = "empty", msg = "Enter the amount and the notes";
        if (entered !== null && total > 0) {
            if (entered === total) { state = "ok"; msg = "✓ Notes match the amount"; }
            else {
                state = "bad";
                var gap = Math.abs(entered - total);
                msg = (total < entered ? "Short by " : "Extra by ") + inr(gap);
            }
        } else if (total > 0) { msg = "Now enter the amount above"; }
        totalBox.setAttribute("data-state", state);
        totalMsg.textContent = msg;
    }

    amount.addEventListener("input", function () { digitsOnly(amount); paintAmountHint(); paintTotal(); });
    noteBoxes.forEach(function (b) { b.addEventListener("input", function () { digitsOnly(b); paintTotal(); }); });

    /* quick-amount chips (ui.js fills the box; refresh our hints) */
    document.querySelectorAll("[data-amount]").forEach(function (chip) {
        chip.addEventListener("click", function () { setTimeout(function () { paintAmountHint(); paintTotal(); }, 0); });
    });

    /* ---------- stop obviously wrong forms before they are sent ---------- */
    form.addEventListener("submit", function (e) {
        var p = amountProblem();
        if (p) {
            e.preventDefault();
            hint.textContent = p; hint.className = "field-hint bad";
            amount.focus();
            return;
        }
        if (isDeposit) {
            var total = notesTotal();
            var entered = parseInt(amount.value, 10);
            if (total === 0 || total !== entered) {
                e.preventDefault();
                paintTotal();
                totalBox.classList.remove("shake"); void totalBox.offsetWidth; totalBox.classList.add("shake");
            }
        }
    });

    paintAmountHint();
    paintTotal();
})();
