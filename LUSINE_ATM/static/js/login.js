/* =====================================================================
   LUSINE ATM - ONE login page for customers AND admins

   Box 1  "ATM Card Number"
       digits only  -> customer : max 12 characters, box 2 = 4-digit PIN
       a NAME       -> admin    : max 18 characters, box 2 = 8-character password
   The first box is checked when the person leaves it (Tab / Enter / click away).
   Nothing changes on any other page.
===================================================================== */
(function () {
    "use strict";

    var form = document.getElementById("login-form");
    if (!form) { return; }

    var idBox = document.getElementById("card_number");
    var idLabel = document.getElementById("id-label");
    var idHint = document.getElementById("id-hint");
    var secretBox = document.getElementById("pin");
    var secretLabel = document.getElementById("secret-label");
    var secretHint = document.getElementById("secret-hint");
    var eye = document.getElementById("eye-btn");
    var errBox = document.getElementById("login-error");

    var CARD_LEN = 12, NAME_MAX = 18, PIN_LEN = 4, ADMIN_PASS_LEN = 8;

    var mode = "user";          // what the second box is currently set up for
    var checkedFor = "";        // the text the last check was made for
    var pending = null;         // the running check (a Promise)

    function showError(msg) {
        if (!msg) { errBox.hidden = true; errBox.textContent = ""; return; }
        errBox.textContent = msg;
        errBox.hidden = false;
        errBox.classList.remove("shake"); void errBox.offsetWidth; errBox.classList.add("shake");
    }

    /* ---------- box 1: size depends on WHAT is typed ---------- */
    function onlyDigits(v) { return /^[0-9]*$/.test(v); }   // "123 456" is NOT only digits -> treated as a name

    function fitFirstBox() {
        var v = idBox.value.replace(/^\s+/, "").replace(/\s{2,}/g, " ");   // spaces are allowed in an admin name
        if (onlyDigits(v)) {
            idBox.maxLength = CARD_LEN;                 // numbers  -> stay at 12
            if (v.length > CARD_LEN) { v = v.slice(0, CARD_LEN); }
        } else {
            idBox.maxLength = NAME_MAX;                 // characters -> up to 18
            if (v.length > NAME_MAX) { v = v.slice(0, NAME_MAX); }
        }
        if (v !== idBox.value) { idBox.value = v; }
    }

    /* ---------- box 2: set up as PIN or as admin password ---------- */
    function setMode(newMode) {
        if (newMode === mode && secretBox.maxLength === (newMode === "admin" ? ADMIN_PASS_LEN : PIN_LEN)) {
            return;
        }
        mode = newMode;
        secretBox.value = "";
        if (mode === "admin") {
            idLabel.textContent = "Admin Name";
            idHint.textContent = "Admin recognised ✓  (name can be up to 18 characters)";
            idHint.className = "field-hint good";
            secretLabel.textContent = "Admin Password";
            secretBox.placeholder = "8-character password";
            secretBox.maxLength = ADMIN_PASS_LEN;
            secretBox.minLength = ADMIN_PASS_LEN;
            secretBox.removeAttribute("inputmode");
            secretBox.setAttribute("autocomplete", "current-password");
            secretHint.textContent = "Admin password has exactly 8 characters.";
        } else {
            idLabel.textContent = "ATM Card Number";
            idHint.textContent = "Customers: enter your 12-digit card number.";
            idHint.className = "field-hint";
            secretLabel.textContent = "ATM PIN";
            secretBox.placeholder = "4-digit PIN";
            secretBox.maxLength = PIN_LEN;
            secretBox.minLength = PIN_LEN;
            secretBox.setAttribute("inputmode", "numeric");
            secretBox.setAttribute("autocomplete", "off");
            secretHint.textContent = "Your PIN has 4 digits.";
        }
        document.getElementById("secret-hint").className = "field-hint";
        var wrap = secretBox.closest(".form-group");
        if (wrap) { wrap.classList.remove("morph"); void wrap.offsetWidth; wrap.classList.add("morph"); }
    }

    /* ---------- ask the server: is this name an admin? ---------- */
    function checkIdentity() {
        var v = idBox.value.trim();
        if (v === "" || onlyDigits(v)) {
            checkedFor = v; setMode("user");
            return Promise.resolve("user");
        }
        if (v === checkedFor && pending) { return pending; }
        checkedFor = v;
        pending = fetch("/api/identity?name=" + encodeURIComponent(v), { credentials: "same-origin" })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (idBox.value.trim() !== v) { return mode; }   // changed while waiting
                setMode(d.role === "admin" ? "admin" : "user");
                return mode;
            })
            .catch(function () { setMode("user"); return "user"; });
        return pending;
    }

    /* typing: resize the box, and drop back to the 4-digit PIN as soon as the name changes */
    idBox.addEventListener("input", function () {
        fitFirstBox();
        showError("");
        if (idBox.value.trim() !== checkedFor) {
            pending = null;
            if (mode === "admin") { setMode("user"); }
        }
        if (onlyDigits(idBox.value)) { setMode("user"); }
    });

    idBox.addEventListener("blur", function () { checkIdentity(); });

    idBox.addEventListener("keydown", function (e) {
        if (e.key === "Enter") {
            e.preventDefault();
            checkIdentity().then(function () { secretBox.focus(); });
        }
    });

    secretBox.addEventListener("focus", function () { checkIdentity(); });

    /* the second box: PIN = digits only, admin password = anything up to 8 */
    secretBox.addEventListener("input", function () {
        showError("");
        if (mode === "user") {
            var d = secretBox.value.replace(/[^0-9]/g, "").slice(0, PIN_LEN);
            if (d !== secretBox.value) { secretBox.value = d; }
        } else if (secretBox.value.length > ADMIN_PASS_LEN) {
            secretBox.value = secretBox.value.slice(0, ADMIN_PASS_LEN);
        }
    });

    /* show / hide the secret */
    eye.addEventListener("click", function () {
        var show = secretBox.type === "password";
        secretBox.type = show ? "text" : "password";
        eye.classList.toggle("on", show);
        secretBox.focus();
    });

    /* ---------- submit: re-check, validate the lengths, then send ---------- */
    form.addEventListener("submit", function (e) {
        e.preventDefault();
        checkIdentity().then(function (role) {
            var id = idBox.value.trim();
            var secret = secretBox.value;

            if (!id) { showError("Please enter your card number (or admin name)."); idBox.focus(); return; }

            if (role === "admin") {
                if (secret.length !== ADMIN_PASS_LEN) {
                    showError("Admin password must be exactly 8 characters."); secretBox.focus(); return;
                }
            } else if (onlyDigits(id)) {
                if (id.length !== CARD_LEN) {
                    showError("Card number must have exactly 12 digits."); idBox.focus(); return;
                }
                if (!/^[0-9]{4}$/.test(secret)) {
                    showError("PIN must have exactly 4 digits."); secretBox.focus(); return;
                }
            } else {
                showError("This name is not an admin. Customers must enter their 12-digit card number.");
                idBox.focus(); return;
            }

            var btn = form.querySelector(".login-submit");
            if (btn) { btn.disabled = true; btn.firstElementChild.textContent = "SIGNING IN…"; }
            form.submit();
        });
    });

    fitFirstBox();
    if (idBox.value) { checkIdentity(); }

    window.addEventListener("pageshow", function (e) {
        if (e.persisted) {
            var btn = form.querySelector(".login-submit");
            if (btn) { btn.disabled = false; btn.firstElementChild.textContent = "LOGIN SECURELY"; }
        }
    });
})();
