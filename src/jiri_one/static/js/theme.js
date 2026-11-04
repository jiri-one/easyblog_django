// Runs in <head> to avoid a theme flash; "theme" and "auto" match Django admin.
(function () {
    var themes = ["auto", "light", "dark"];
    var root = document.documentElement;
    var stored = null;
    try {
        stored = localStorage.getItem("theme");
    } catch (error) {
        // Storage may be blocked even when localStorage exists.
    }
    root.dataset.theme = themes.indexOf(stored) >= 0 ? stored : "auto";

    document.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll(".theme-toggle").forEach(function (button) {
            button.addEventListener("click", function () {
                var theme = themes[(themes.indexOf(root.dataset.theme) + 1) % themes.length];
                root.dataset.theme = theme;
                try {
                    localStorage.setItem("theme", theme);
                } catch (error) {
                    // Blocked storage must not prevent switching themes.
                }
            });
        });
    });
})();
