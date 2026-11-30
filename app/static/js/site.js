// Shared behaviour: hamburger menu + "are you sure?" confirmations (no inline JS because of the CSP).
(function () {
  var burger = document.getElementById("burger");
  var drawer = document.getElementById("drawer");
  if (burger && drawer) {
    burger.addEventListener("click", function () {
      var open = drawer.hasAttribute("hidden");
      if (open) { drawer.removeAttribute("hidden"); } else { drawer.setAttribute("hidden", ""); }
      burger.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }
  document.addEventListener("submit", function (event) {
    var message = event.target.getAttribute && event.target.getAttribute("data-confirm");
    if (message && !window.confirm(message)) { event.preventDefault(); }
  });
  // Show a preview of a newly chosen image in admin forms.
  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input.matches || !input.matches("input[type=file][data-preview]")) { return; }
    var img = document.getElementById(input.getAttribute("data-preview"));
    if (img && input.files && input.files[0]) {
      img.src = URL.createObjectURL(input.files[0]);
      img.removeAttribute("hidden");
    }
  });
})();
