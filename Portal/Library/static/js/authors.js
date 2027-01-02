// The Authors tab: one author at a time, laid out like a two-colour zine.
// What is read, owned or missing comes from /api/authors; this draws it and
// records taps.
(function () {
    "use strict";

    const root = document.getElementById("authors-section");
    const PICKED = "library-zine-author";
    const TILTS = [-2.5, 2, 1.5, -2, 2.5, -1.5];
    const TAGS = {
        reading: "ON THE GO", owned: "ON THE SHELF",
        wishlist: "HUNTING", missing: "WANTED",
    };
    const STATE_WORDS = {
        read: "read", reading: "on the go", owned: "on your shelf",
        wishlist: "hunting", missing: "still out there",
    };

    const state = {
        people: [],
        id: localStorage.getItem(PICKED) || "",
        author: null,
        busy: false,
        fetching: new Set(),
        failed: new Map(),      // author id -> why the lookup didn't work
        offOpen: false,
        ticket: 0,              // only the newest load may draw
    };

    // ── Small helpers ────────────────────────────────────────────────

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

    const plain = (text) => text.normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "").toLowerCase();

    function nameParts(name) {
        const words = name.replace(/,?\s+(jr|sr|ii|iii|iv)\.?$/i, "")
            .trim().split(/\s+/);
        const last = words[words.length - 1];
        return {
            last,
            mono: words.length > 1 ? words[0][0] + last[0] : last[0],
        };
    }

    const count = (n, noun) => `${n} ${noun}${n === 1 ? "" : "s"}`;

    // ── The picker ───────────────────────────────────────────────────

    const pickButton = button("zine-pick", "", () => setOpen(panel.hidden));
    pickButton.setAttribute("aria-expanded", "false");
    const search = el("input");
    search.type = "search";
    search.id = "zine-q";
    search.placeholder = "start typing…";
    search.autocomplete = "off";
    const results = el("div", "zine-results");
    const searchLabel = el("label", "", "search authors");
    searchLabel.htmlFor = search.id;
    const panel = el("div", "zine-panel", searchLabel, search, results);
    panel.hidden = true;

    search.addEventListener("input", renderResults);
    search.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            const first = results.querySelector("button");
            if (first) first.click();
        } else if (e.key === "Escape") {
            setOpen(false);
            pickButton.focus();
        }
    });

    function setOpen(open) {
        panel.hidden = !open;
        pickButton.setAttribute("aria-expanded", String(open));
        if (open) {
            search.value = "";
            renderResults();
        }
    }

    function renderResults() {
        const wanted = plain(search.value.trim());
        const found = state.people.filter(
            (p) => !wanted || plain(p.name).includes(wanted));
        results.replaceChildren(...found.map(result));
        if (!found.length) {
            results.append(el("div", "zine-none",
                "Nobody by that name on your shelves."));
        }
    }

    function result(person) {
        const monogram = () =>
            el("span", "zine-mono", nameParts(person.name).mono);
        const line = person.works
            ? `${person.works_read} of ${person.works} read`
            : count(person.books, "book") +
                (person.read ? ` · ${person.read} read` : "");
        const row = button("zine-result", "", () => pick(person.id));
        row.append(
            person.photo ? image(person.photo, "", monogram) : monogram(),
            el("span", "zine-who",
                el("span", "zine-who-name", person.name),
                el("span", "zine-who-line", line)));
        return row;
    }

    function pick(id) {
        state.id = id;
        state.offOpen = false;
        localStorage.setItem(PICKED, id);
        setOpen(false);
        hideUndo();
        refresh();
    }

    // ── Loading ──────────────────────────────────────────────────────

    async function refresh() {
        const ticket = ++state.ticket;
        try {
            const people = await api("/api/authors");
            if (ticket !== state.ticket) return;
            state.people = people;
            if (!people.some((p) => p.id === state.id)) {
                // Most books first: the likeliest one to be looking for.
                const most = [...people].sort((a, b) => b.books - a.books)[0];
                state.id = most ? most.id : "";
            }
            const author = state.id
                ? await api(`/api/authors/${state.id}`) : null;
            if (ticket !== state.ticket) return;
            state.author = author;
            render();
            if (author && !author.fetched && !state.failed.has(author.id)) {
                lookUp(author.id);
            }
        } catch (err) {
            Library.showToast("Couldn't load your authors", "error");
        }
    }

    // Their photo and book list, from Open Library.
    async function lookUp(id) {
        if (state.fetching.has(id)) return;
        state.fetching.add(id);
        state.failed.delete(id);
        render();
        try {
            await api(`/api/authors/${id}/fetch`, "POST");
        } catch (err) {
            state.failed.set(id, err.message);
        }
        state.fetching.delete(id);
        if (state.id === id) await refresh();
    }

    // ── Drawing ──────────────────────────────────────────────────────

    function render() {
        const author = state.author;
        pickButton.textContent = author ? author.name : "no authors yet";
        if (!panel.hidden) renderResults();
        if (!author) {
            body.replaceChildren(el("p", "zine-note",
                "Add a book with an author and they'll turn up here."));
            return;
        }
        const works = author.checklist.filter((w) => w.counts).map(fromWork);
        const others = author.other_books.map(fromItem);
        body.replaceChildren(...[
            hero(author),
            notice(author),
            works.length && progress(works),
            (works.length || others.length) &&
                el("div", "zine-hint", "tap a cover to stamp it read"),
            works.length && grid("Their books", works),
            others.length && grid(
                works.length ? "Also on your shelves" : "On your shelves",
                others, true),
            stillOut(works),
            leftOff(author.checklist.filter((w) => !w.counts).map(fromWork)),
            footer(author),
        ].filter(Boolean));
    }

    // A work on their list and a book of yours that is none of them are
    // drawn the same way.
    const fromWork = (w) => ({
        workId: w.id, title: w.title, year: w.first_year, state: w.state,
        cover: w.cover, items: w.item_ids,
    });
    const fromItem = (b) => ({
        workId: "", title: b.title, year: null, state: b.state,
        cover: b.cover, items: [b.id],
    });

    function hero(author) {
        const { last, mono } = nameParts(author.name);
        const surname = el("h2", "zine-surname", last);
        surname.style.setProperty("--letters", Math.max(last.length, 4));

        const noPhoto = () => el("div", "zine-nophoto",
            el("b", "", mono), el("span", "", "no photo yet"));
        const photo = el("div", "zine-photo", author.photo
            ? image(`/api/authors/${author.id}/portrait`,
                `Portrait of ${author.name}`, noPhoto)
            : noPhoto());
        // A long surname is set small, so the tape needs to sit clear of it.
        const portrait = el("div",
            last.length > 9 ? "zine-portrait low" : "zine-portrait",
            el("div", "zine-underlay"), photo,
            el("div", "zine-tape left"), el("div", "zine-tape right"),
            author.works > 0 && el("div", "zine-badge",
                el("span", "zine-badge-count",
                    `${author.works_read}/${author.works}`),
                el("span", "zine-badge-word", "CAUGHT")));

        const born = author.birth_year, died = author.death_year;
        const years = born && died ? `${born}–${died}`
            : born ? `born ${born}` : "";
        return el("section", "zine-hero", surname, portrait,
            el("div", "zine-nameline",
                el("span", "", author.name), el("span", "", years)));
    }

    function notice(author) {
        if (state.fetching.has(author.id)) {
            const node = el("p", "zine-note", "digging through the archives…");
            node.setAttribute("role", "status");
            return node;
        }
        if (state.failed.has(author.id)) {
            return el("p", "zine-note", state.failed.get(author.id) + " ",
                button("zine-link", "try again", () => lookUp(author.id)));
        }
        if (author.fetched && !author.checklist.length) {
            return el("p", "zine-note",
                "Open Library lists no books for them.");
        }
        return null;
    }

    function progress(works) {
        const blocks = el("div", "zine-blocks", ...works.map((w) => {
            const block = el("span", `zine-block ${w.state}`);
            block.title = `${w.title}: ${STATE_WORDS[w.state]}`;
            return block;
        }));
        blocks.setAttribute("aria-hidden", "true");
        return el("section", "zine-progress", blocks, el("div", "zine-key",
            "pink = read · blue = on your shelf · stripes = on the go · " +
            "dashed = hunting · empty = still out there"));
    }

    function grid(label, rows, titled) {
        const section = el("section", "zine-shelf",
            titled && el("h3", "zine-subhead", label.toLowerCase()),
            el("div", "zine-grid", ...rows.map(tile)));
        section.setAttribute("aria-label", label);
        return section;
    }

    function tile(row, index) {
        const titleCard = () => el("div", "zine-titlecard", row.title);
        const art = el("div", "zine-art",
            row.cover ? image(row.cover, "", titleCard) : titleCard());
        const cover = button("zine-cover", "", () =>
            row.state === "read" ? openItem(row) : stamp(row));
        cover.setAttribute("aria-label", row.state === "read"
            ? `${row.title}, read. Open it`
            : `${row.title}, ${STATE_WORDS[row.state]}. Stamp it read`);
        cover.append(art);
        if (row.state === "read") {
            cover.append(el("span", "zine-stamp", "READ"));
        } else {
            cover.append(el("span", `zine-tag ${row.state}`, TAGS[row.state]));
        }
        const figure = el("figure", `zine-tile ${row.state}`, cover,
            el("figcaption", "",
                el("span", "zine-title", row.title),
                row.year && el("span", "", String(row.year)),
                actions(row)));
        figure.style.setProperty("--tilt", TILTS[index % TILTS.length] + "deg");
        return figure;
    }

    function actions(row) {
        const links = el("span", "zine-actions");
        const link = (label, run, extra) => {
            const node = button("zine-link" + (extra || ""), label, run);
            node.setAttribute("aria-label", `${label}: ${row.title}`);
            links.append(node);
        };
        if (row.state === "wishlist" || row.state === "missing") {
            link("got it", () => shelve(row, "owned"));
        }
        if (row.items.length) {
            link("details", () => openItem(row));
        } else {
            link("want it", () => shelve(row, "wishlist"));
            link("leave off", () => setCounts(row, false), " quiet");
        }
        return links;
    }

    function stillOut(works) {
        const missing = works.filter(
            (w) => w.state === "missing" || w.state === "wishlist");
        if (!missing.length) return null;
        return el("section", "zine-still",
            el("h3", "", "Still out there"),
            el("ul", "", ...missing.map((w) => el("li", "",
                el("span", "zine-box"), el("span", "", w.title),
                w.year && el("small", "", String(w.year))))));
    }

    // Duplicates and odds and ends in Open Library's list end up here.
    function leftOff(rows) {
        if (!rows.length) return null;
        const details = el("details", "zine-off",
            el("summary", "", `left off the list (${rows.length})`),
            el("ul", "", ...rows.map((row) => {
                const back = button("zine-link", "put it back",
                    () => setCounts(row, true));
                back.setAttribute("aria-label", `put it back: ${row.title}`);
                return el("li", "", el("span", "",
                    row.year ? `${row.title} (${row.year})` : row.title), back);
            })));
        details.open = state.offOpen;
        details.addEventListener("toggle",
            () => { state.offOpen = details.open; });
        return details;
    }

    function footer(author) {
        return el("footer", "zine-foot",
            "Photos and book lists from Open Library. ",
            author.fetched && button("zine-link", "look again",
                () => lookUp(author.id)));
    }

    // ── Taps ─────────────────────────────────────────────────────────

    // The copy a tap is about: the one being read, else one that is yours.
    function preferred(row) {
        const copies = Library.items().filter((i) => row.items.includes(i.id));
        return copies.find((i) => i.progress === "in_progress")
            || copies.find((i) => i.status === "owned")
            || copies[0];
    }

    function openItem(row) {
        const item = preferred(row);
        if (item) Library.showDetail(item);
    }

    // One change at a time, then everything is redrawn from the server.
    // ``work`` may return [message, undo].
    async function change(work) {
        if (state.busy) return;
        state.busy = true;
        try {
            const done = await work();
            if (done) offerUndo(...done);
        } catch (err) {
            Library.showToast(err.message, "error");
        }
        state.busy = false;
        await Library.reload();
    }

    async function addFromList(row, status, finished) {
        const item = await api(`/api/works/${row.workId}/add`, "POST",
            { status, finished });
        // Pages and genre follow, so the tap isn't kept waiting.
        fetch(`/api/items/${item.id}/enrich`, { method: "POST" })
            .catch(() => {});
        return item;
    }

    const removeItem = (id) => () => api(`/api/items/${id}`, "DELETE");

    function stamp(row) {
        return change(async () => {
            const said = `Stamped “${row.title}” read.`;
            if (!row.items.length) {
                const added = await addFromList(row, "not_owned", true);
                return [said, removeItem(added.id)];
            }
            const copy = preferred(row);
            const item = await api(
                `/api/items/${copy ? copy.id : row.items[0]}`);
            const going = item.log.find((entry) => !entry.finished);
            if (going) {
                const url = `/api/log/${going.id}`;
                await api(url, "PATCH", { finished: true });
                return [said, () => api(url, "PATCH", { finished: false })];
            }
            const now = await api(`/api/items/${item.id}/log`, "POST",
                { finished: true });
            const entry = now.log.find(
                (e) => !item.log.some((old) => old.id === e.id));
            return [said, () => api(`/api/log/${entry.id}`, "DELETE")];
        });
    }

    // "got it" or "want it".
    function shelve(row, status) {
        return change(async () => {
            const said = status === "owned"
                ? `“${row.title}” is on your shelf.`
                : `Hunting “${row.title}”.`;
            const copy = preferred(row);
            if (copy) {
                const url = `/api/items/${copy.id}`;
                await api(url, "PATCH", { status });
                return [said, () => api(url, "PATCH", { status: copy.status })];
            }
            const added = await addFromList(row, status, false);
            return [said, removeItem(added.id)];
        });
    }

    function setCounts(row, counts) {
        return change(async () => {
            const url = `/api/works/${row.workId}`;
            await api(url, "PATCH", { counts });
            return counts ? null : [`Left “${row.title}” off the list.`,
                () => api(url, "PATCH", { counts: true })];
        });
    }

    // ── Undo ─────────────────────────────────────────────────────────

    const undoBar = el("div", "zine-undo");
    undoBar.hidden = true;
    undoBar.setAttribute("role", "status");
    let undoTimer = null;

    function offerUndo(message, undo) {
        clearTimeout(undoTimer);
        undoBar.replaceChildren(el("span", "", message),
            button("zine-undo-btn", "undo", () => {
                if (state.busy) return;
                hideUndo();
                change(async () => { await undo(); });
            }));
        undoBar.hidden = false;
        undoTimer = setTimeout(hideUndo, 8000);
    }

    function hideUndo() {
        clearTimeout(undoTimer);
        undoBar.hidden = true;
    }

    // ── Put the page together ────────────────────────────────────────

    const header = el("header", "",
        el("div", "zine-kicker", "who are we hunting?"), pickButton, panel);
    const body = el("div", "zine-body");
    root.append(el("div", "zine-page", header, body), undoBar);

    // A tap anywhere else closes the dropdown.
    document.addEventListener("click", (e) => {
        if (!panel.hidden && !header.contains(e.target)) setOpen(false);
    });

    window.Authors = {
        refresh,
        close() {
            setOpen(false);
            hideUndo();
        },
    };
})();
