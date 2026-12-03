/* On-screen ATM keypad for any .pin-input field */
(function () {
    "use strict";

    var activePinInput = document.querySelector(".pin-input");
    var pinInputs = document.querySelectorAll(".pin-input");

    pinInputs.forEach(function (input) {
        input.addEventListener("focus", function () { activePinInput = this; });
        input.addEventListener("click", function () { activePinInput = this; });
    });

    document.querySelectorAll(".key-button").forEach(function (button) {
        button.addEventListener("click", function () {
            if (!activePinInput) { return; }
            var key = this.dataset.key;

            if (key === "clear") {
                activePinInput.value = "";
            } else if (key === "back") {
                activePinInput.value = activePinInput.value.slice(0, -1);
            } else if (/^[0-9]$/.test(key) && activePinInput.value.length < 4) {
                activePinInput.value += key;
                activePinInput.dispatchEvent(new Event("input", { bubbles: true }));
            }
            activePinInput.focus();
        });
    });
})();
