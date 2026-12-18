/* Small conveniences for the events pages (owner: Mustafa Kerem Erten). Nothing here is required:
   every form also works without JavaScript, and the server checks every value again. */
(function () {
  "use strict";

  function pad(n) { return String(n).padStart(2, "0"); }
  function toInput(d) {
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + "T" + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  // Character counters: <input data-ev-count> shows "12 / 150" below the field.
  document.querySelectorAll("[data-ev-count]").forEach(function (field) {
    var out = document.createElement("div");
    out.className = "ev-counter text-end";
    field.insertAdjacentElement("afterend", out);
    function update() {
      var max = field.maxLength > 0 ? field.maxLength : 0;
      out.textContent = field.value.length + (max ? " / " + max : "");
      out.classList.toggle("ev-near", max && field.value.length > max * 0.9);
    }
    field.addEventListener("input", update);
    update();
  });

  // Event form: when the start changes and the end is empty or not after it, propose start + 2 hours.
  var start = document.getElementById("start_time"), end = document.getElementById("end_time");
  if (start && end && !start.readOnly) {
    start.addEventListener("change", function () {
      if (!start.value) return;
      var s = new Date(start.value);
      if (!end.value || new Date(end.value) <= s) {
        end.value = toInput(new Date(s.getTime() + 2 * 3600 * 1000));
      }
    });
  }
  var duration = document.getElementById("ev-duration");
  function showDuration() {
    if (!duration || !start || !end || !start.value || !end.value) { if (duration) duration.textContent = ""; return; }
    var minutes = Math.round((new Date(end.value) - new Date(start.value)) / 60000);
    duration.textContent = minutes > 0 ? "Duration: " + Math.floor(minutes / 60) + " h " + pad(minutes % 60) + " min" : "The end must be after the start.";
  }
  if (start && end) { start.addEventListener("change", showDuration); end.addEventListener("change", showDuration); showDuration(); }

  // Buttons that fill a field: data-ev-fill="field id" data-ev-value="value" (or "now").
  document.querySelectorAll("[data-ev-fill]").forEach(function (button) {
    button.addEventListener("click", function () {
      var target = document.getElementById(button.getAttribute("data-ev-fill"));
      if (!target) return;
      var value = button.getAttribute("data-ev-value");
      target.value = value === "now" ? toInput(new Date()) : value;
      target.dispatchEvent(new Event("change"));
      target.focus();
    });
  });

  // Copy the address of the page.
  document.querySelectorAll("[data-ev-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      var url = button.getAttribute("data-ev-copy") || window.location.href;
      var label = button.textContent;
      function done() { button.textContent = "Link copied"; setTimeout(function () { button.textContent = label; }, 1800); }
      if (navigator.clipboard) { navigator.clipboard.writeText(url).then(done, function () { window.prompt("Copy this link:", url); }); }
      else { window.prompt("Copy this link:", url); }
    });
  });

  // Selects that submit their form at once (sort order on the search page).
  document.querySelectorAll("select[data-ev-autosubmit]").forEach(function (select) {
    select.addEventListener("change", function () { select.form.submit(); });
  });
})();
