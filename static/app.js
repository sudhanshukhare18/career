// Light interactions: scroll reveal, count-up numbers, safe mini-markdown.
(function () {
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // ---- Reveal on scroll (also triggers progress bar fills) ----
    var targets = Array.prototype.slice.call(document.querySelectorAll(".reveal, .bar"));
    if (!("IntersectionObserver" in window) || reduce) {
        targets.forEach(function (t) { t.classList.add("in"); });
    } else {
        var io = new IntersectionObserver(function (entries) {
            entries.forEach(function (e) {
                if (e.isIntersecting) {
                    e.target.classList.add("in");
                    io.unobserve(e.target);
                }
            });
        }, { threshold: 0.12 });
        targets.forEach(function (t) { io.observe(t); });
    }

    // ---- Count-up numbers ----
    document.querySelectorAll("[data-count]").forEach(function (el) {
        var end = parseFloat(el.getAttribute("data-count")) || 0;
        var suffix = el.getAttribute("data-suffix") || "";
        if (reduce || end === 0) { el.textContent = end + suffix; return; }
        var start = null, dur = 900;
        function tick(ts) {
            if (!start) start = ts;
            var p = Math.min((ts - start) / dur, 1);
            var eased = 1 - Math.pow(1 - p, 3);
            el.textContent = Math.round(end * eased) + suffix;
            if (p < 1) requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
    });

    // ---- Safe mini markdown (escapes HTML first) ----
    function esc(s) {
        return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }
    function inline(s) {
        return esc(s)
            .replace(/`([^`]+)`/g, "<code>$1</code>")
            .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
            .replace(/(^|[\s(])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    }
    window.renderMarkdown = function (text) {
        var lines = String(text || "").replace(/\r/g, "").split("\n");
        var html = "", list = null;
        function close() { if (list) { html += "</" + list + ">"; list = null; } }
        lines.forEach(function (raw) {
            var l = raw.trim(), m;
            if (!l) { close(); return; }
            if (/^\|?[\s:\-|]+\|[\s:\-|]*$/.test(l)) { return; }
            if ((m = l.match(/^#{1,6}\s+(.*)/))) { close(); html += "<h4>" + inline(m[1]) + "</h4>"; }
            else if ((m = l.match(/^[-*\u2022]\s+(.*)/))) {
                if (list !== "ul") { close(); html += "<ul>"; list = "ul"; }
                html += "<li>" + inline(m[1]) + "</li>";
            } else if ((m = l.match(/^\d+[.)]\s+(.*)/))) {
                if (list !== "ol") { close(); html += "<ol>"; list = "ol"; }
                html += "<li>" + inline(m[1]) + "</li>";
            } else { close(); html += "<p>" + inline(l) + "</p>"; }
        });
        close();
        return html;
    };

    document.querySelectorAll("[data-md]").forEach(function (el) {
        el.innerHTML = window.renderMarkdown(el.textContent);
    });
})();
