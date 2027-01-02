// Small pieces shared by the pages that draw themselves (Authors, Ledger).
(function () {
    "use strict";

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        children.forEach((child) => { if (child) node.append(child); });
        return node;
    }

    function button(className, label, run) {
        const node = el("button", className, label);
        node.type = "button";
        node.addEventListener("click", run);
        return node;
    }

    // An image that gives way to something else when it won't load.
    function image(src, alt, fallback) {
        const node = el("img");
        node.loading = "lazy";
        node.alt = alt;
        node.addEventListener("error", () => node.replaceWith(fallback()));
        node.src = src;
        return node;
    }

    async function api(url, method, body) {
        const res = await fetch(url, {
            method: method || "GET",
            headers: body ? { "Content-Type": "application/json" } : {},
            body: body ? JSON.stringify(body) : undefined,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || "That didn't work");
        return data;
    }

    // Lower case and without accents, for searching.
    const plain = (text) => text.normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "").toLowerCase();

    // Makes a page's changes one at a time, redraws everything from the server
    // after each, and offers to take the last one back. ``className`` styles
    // the undo bar, which is added to ``root``.
    function changes(root, className) {
        const bar = el("div", className);
        bar.hidden = true;
        bar.setAttribute("role", "status");
        root.append(bar);
        let timer = null;
        let busy = false;

        function hideUndo() {
            clearTimeout(timer);
            bar.hidden = true;
        }

        // ``work`` may return [message, undo].
        async function change(work) {
            if (busy) return;
            busy = true;
            try {
                const done = await work();
                if (done) offer(...done);
            } catch (err) {
                window.Library.showToast(err.message, "error");
            }
            busy = false;
            await window.Library.reload();
        }

        function offer(message, undo) {
            clearTimeout(timer);
            bar.replaceChildren(el("span", "", message),
                button(`${className}-btn`, "undo", () => {
                    if (busy) return;
                    hideUndo();
                    change(async () => { await undo(); });
                }));
            bar.hidden = false;
            timer = setTimeout(hideUndo, 8000);
        }

        return { change, hideUndo };
    }

    window.UI = { el, button, image, api, plain, changes };
})();
