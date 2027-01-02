(function () {
    "use strict";

    // ── State ────────────────────────────────────────────────────────
    // One unified items list; tabs are views over it:
    //   books   = kind book
    //   videos  = kind movie/tv (Jellyfin + manual discs)
    //   music   = kind music
    //   watched = anything finished or under way, mine or not
    // Authors (authors.js), the ledger (ledger.js) and intake are pages of
    // their own.
    // Things James doesn't own (status not_owned) only show on that last tab.

    const state = {
        items: [],
        activeTab: "books",
        scanner: null,
        viewMode: localStorage.getItem("library-view-mode") || "grid",
        colorThief: null,
        selectMode: false,
        selected: new Set(),
        bulkRows: [],
        detailItem: null,
        coverPickerItem: null,
        bulkCoverRows: [],
        editingId: null,
        enriching: false,
        intakePhotos: [],
        intakeCounts: null,
        intakeReview: null,   // {photo | batch + photos, proposals} now open
        batches: [],
        batchKind: "",        // picked for the next batch, before it exists
        newBatch: null,       // that batch while its first photo uploads
        openBatchId: localStorage.getItem("library-open-batch") || "",
        resultsBatchId: "",   // batch whose results are being chosen
        uploads: { queue: [], running: false, done: 0, total: 0, failed: [] },
    };

    const $ = (id) => document.getElementById(id);
    const cardGrid = $("card-grid");
    const emptyState = $("empty-state");
    const emptyStateText = $("empty-state-text");
    const searchInput = $("search-input");
    const sortSelect = $("sort-select");
    const statusFilter = $("status-filter");
    const formatFilter = $("format-filter");
    const scanFab = $("scan-fab");
    const addFab = $("add-fab");
    const itemCount = $("item-count");
    const scannerOverlay = $("scanner-overlay");
    const selectionModal = $("selection-modal");
    const selectionOptions = $("selection-options");
    const manualModal = $("manual-modal");
    const manualForm = $("manual-form");
    const loadingOverlay = $("loading");
    const loadingText = $("loading-text");
    const toastContainer = $("toast-container");
    const towerContainer = $("tower-container");
    const towerStack = $("tower-stack");
    const towerParticles = $("tower-particles");
    const viewToggle = $("view-toggle");
    const viewToggleIcon = $("view-toggle-icon");
    const detailModal = $("detail-modal");
    const detailCoverWrap = $("detail-cover-wrap");
    const detailTitle = $("detail-title");
    const detailAuthor = $("detail-author");
    const detailMeta = $("detail-meta");
    const detailNotes = $("detail-notes");
    const selectFab = $("select-fab");
    const selectBar = $("select-bar");
    const selectCount = $("select-count");
    const selectDeleteBtn = $("select-delete-btn");
    const bulkModal = $("bulk-modal");
    const bulkResults = $("bulk-results");
    const coverPickerModal = $("cover-picker-modal");
    const coverPickerGrid = $("cover-picker-grid");
    const coverPickerSubtitle = $("cover-picker-subtitle");
    const coverPickerEmpty = $("cover-picker-empty");
    const detailFindCoverBtn = $("detail-find-cover-btn");
    const bulkCoverModal = $("bulk-cover-modal");
    const bulkCoverResults = $("bulk-cover-results");
    const bulkCoverSummary = $("bulk-cover-summary");
    const bulkCoverSaveBtn = $("bulk-cover-save-btn");
    const intakeSection = $("intake-section");
    const intakeGrid = $("intake-grid");
    const intakeEmpty = $("intake-empty");
    // Tabs drawn by a script of their own, which offers refresh() and close().
    const PAGES = ["authors", "ledger"];
    const pageFor = (tab) =>
        ({ authors: window.Authors, ledger: window.Ledger })[tab];

    const KIND_ICONS = {
        book: "fa-book", movie: "fa-film", tv: "fa-tv", music: "fa-compact-disc",
    };
    const TAB_KIND = { books: "book", videos: "movie", music: "music", watched: "movie" };
    const FINISHED_WORD = {
        book: "read", movie: "watched", tv: "watched", music: "listened",
    };
    const HISTORY_TITLE = {
        book: "Reading history", movie: "Watching history",
        tv: "Watching history", music: "Listening history",
    };
    const STATUS_WORDS = {
        owned: "owned", wishlist: "wishlist", not_owned: "not mine",
    };
    const STATUS_OPTIONS = [["", "Any status"], ["owned", "Owned"],
        ["wishlist", "Wishlist"], ["lent", "Lent out"]];
    const SEEN_OPTIONS = [["", "Mine and not"], ["owned", "Mine"],
        ["not_owned", "Not mine"]];

    function tabItems(tab) {
        if (tab === "intake" || PAGES.includes(tab)) return [];
        if (tab === "watched") {
            return state.items.filter(
                (i) => i.times_finished > 0 || i.progress === "in_progress");
        }
        return state.items.filter((i) => i.status !== "not_owned" && (
            tab === "books" ? i.kind === "book"
                : tab === "music" ? i.kind === "music"
                    : i.kind === "movie" || i.kind === "tv"));
    }

    function setStatusOptions() {
        const options = state.activeTab === "watched"
            ? SEEN_OPTIONS : STATUS_OPTIONS;
        statusFilter.innerHTML = options.map(
            ([value, label]) => `<option value="${value}">${label}</option>`)
            .join("");
    }

    // The date where James is; the server never guesses it.
    function today() {
        const now = new Date();
        const two = (n) => String(n).padStart(2, "0");
        return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
    }

    // "2026", "2026-03" or "2026-03-04", as much as is known.
    function niceDate(value) {
        if (!value) return "";
        return formatDate({ published_date: value, year: value.slice(0, 4) });
    }

    function coverSrc(item) {
        return item.cover_data || item.cover_url || "";
    }

    // ── ISBN helpers (mirror isbn_utils.py) ──────────────────────────

    function normalizeIsbn(raw) {
        const s = String(raw || "").replace(/[\s-]/g, "").toUpperCase();
        if (/^\d{13}$/.test(s)) {
            let total = 0;
            for (let i = 0; i < 13; i++) total += Number(s[i]) * (i % 2 === 0 ? 1 : 3);
            return total % 10 === 0 ? s : null;
        }
        if (/^\d{9}[\dX]$/.test(s)) {
            let total = 0;
            for (let i = 0; i < 10; i++) {
                total += (10 - i) * (s[i] === "X" ? 10 : Number(s[i]));
            }
            if (total % 11 !== 0) return null;
            const core = "978" + s.slice(0, 9);
            let sum = 0;
            for (let i = 0; i < 12; i++) sum += Number(core[i]) * (i % 2 === 0 ? 1 : 3);
            return core + String((10 - (sum % 10)) % 10);
        }
        return null;
    }

    // ── Data loading ─────────────────────────────────────────────────

    async function loadItems() {
        try {
            const res = await fetch("/api/items");
            if (!res.ok) throw new Error(res.statusText);
            state.items = await res.json();
            updateCounts();
            populateFormatFilter();
            renderView();
            ensureSpineColors(tabItems("books"));
        } catch (err) {
            showToast("Failed to load library", "error");
        }
    }

    function updateCounts() {
        const intakePending = state.intakeCounts
            ? state.intakeCounts.pending_proposals : 0;
        const intakePhotos = state.intakeCounts
            ? state.intakeCounts.total_photos : state.intakePhotos.length;
        $("intake-count").textContent = intakePending
            ? `(${intakePending} to review)` : `(${intakePhotos})`;
        $("books-count").textContent = `(${tabItems("books").length})`;
        $("videos-count").textContent = `(${tabItems("videos").length})`;
        $("music-count").textContent = `(${tabItems("music").length})`;
        $("watched-count").textContent = `(${tabItems("watched").length})`;
        $("ledger-count").textContent =
            `(${state.items.filter((i) => i.lent_to).length})`;
        const active = tabItems(state.activeTab);
        const noun = state.activeTab === "watched" ? "finished or started"
            : state.activeTab;
        itemCount.textContent = active.length ? `${active.length} ${noun}` : "";
        updateEnrichButton();
    }

    function populateFormatFilter() {
        const current = formatFilter.value;
        const formats = [...new Set(
            tabItems(state.activeTab).map((i) => i.format).filter(Boolean))].sort();
        formatFilter.innerHTML = '<option value="">Any format</option>' +
            formats.map((f) => `<option value="${esc(f)}">${esc(f)}</option>`).join("");
        formatFilter.value = formats.includes(current) ? current : "";
    }

    // ── Filtering / sorting / rendering ──────────────────────────────

    function visibleItems() {
        const q = searchInput.value.trim().toLowerCase();
        let rows = tabItems(state.activeTab).filter((item) => {
            const status = statusFilter.value;
            if (status === "lent" ? !item.lent_to
                : status && item.status !== status) return false;
            if (formatFilter.value && item.format !== formatFilter.value) return false;
            if (!q) return true;
            const fields = [item.title, item.creator, item.isbn, item.barcode,
                item.genre, item.format, item.location, item.publisher,
                item.notes, item.lent_to, String(item.year || "")];
            return fields.some((f) => f && String(f).toLowerCase().includes(q));
        });
        const sort = sortSelect.value;
        rows.sort((a, b) => {
            if (sort === "year") {
                return (a.year || 9999) - (b.year || 9999) ||
                    a.title.localeCompare(b.title);
            }
            if (sort === "rating") {
                return (b.rating || 0) - (a.rating || 0) ||
                    a.title.localeCompare(b.title);
            }
            if (sort === "creator") {
                return String(a.creator || a.title)
                    .localeCompare(String(b.creator || b.title));
            }
            if (sort === "finished") {
                return (b.finished_on || "").localeCompare(a.finished_on || "") ||
                    a.title.localeCompare(b.title);
            }
            if (sort === "added") {
                return String(b.created_at || "").localeCompare(String(a.created_at || ""));
            }
            return a.title.localeCompare(b.title);
        });
        return rows;
    }

    function emptyMessage() {
        if (searchInput.value.trim() || statusFilter.value || formatFilter.value) {
            return "Nothing matches. Try clearing the search or filters.";
        }
        return {
            books: "No books yet. Scan a barcode to add your first book!",
            videos: "No videos yet. Run the Jellyfin sync, or add a disc manually with +.",
            music: "No music yet. Scan a CD barcode, or add one manually with +.",
            watched: "Nothing read or watched yet. Press + to add something, even if you don't own it.",
            intake: "No photos yet. Pick books or DVDs to start a batch.",
        }[state.activeTab];
    }

    function renderView() {
        if (state.activeTab === "intake") {
            renderIntake();
            return;
        }
        if (PAGES.includes(state.activeTab)) {
            pageFor(state.activeTab).refresh();
            return;
        }
        if (state.activeTab === "books" && state.viewMode === "tower") {
            cardGrid.style.display = "none";
            renderTower(tabItems("books"), searchInput.value);
            return;
        }
        towerContainer.style.display = "none";
        cardGrid.style.display = "";
        renderCards(visibleItems());
    }

    function renderCards(data) {
        cardGrid.innerHTML = "";
        emptyState.style.display = data.length ? "none" : "block";
        emptyStateText.textContent = emptyMessage();
        const selectable = state.activeTab === "books" && state.selectMode;

        data.forEach((item) => {
            const card = document.createElement("div");
            card.className = "card";
            if (selectable) {
                card.classList.add("selectable");
                if (state.selected.has(item.id)) card.classList.add("selected");
            }
            const src = coverSrc(item);
            if (src) {
                const img = document.createElement("img");
                img.className = "card-cover";
                img.src = src;
                img.alt = item.title;
                img.loading = "lazy";
                img.onerror = function () {
                    this.replaceWith(makePlaceholder(KIND_ICONS[item.kind] || "fa-book"));
                };
                card.appendChild(img);
            } else {
                card.appendChild(makePlaceholder(KIND_ICONS[item.kind] || "fa-book"));
            }
            if (selectable) {
                const check = document.createElement("div");
                check.className = "card-checkmark";
                check.innerHTML = '<i class="fas fa-check"></i>';
                card.appendChild(check);
            }
            const info = document.createElement("div");
            info.className = "card-info";
            const title = document.createElement("div");
            title.className = "card-title";
            title.textContent = item.title;
            info.appendChild(title);
            const subtitle = document.createElement("div");
            subtitle.className = "card-subtitle";
            subtitle.textContent = [item.creator, item.year].filter(Boolean).join(" · ");
            info.appendChild(subtitle);

            const badges = [];
            if (item.format) badges.push(item.format);
            if (item.location) badges.push(item.location);
            if (item.status !== "owned") badges.push(STATUS_WORDS[item.status]);
            if (item.lent_to) badges.push("lent to " + item.lent_to);
            if (item.progress) badges.push(item.progress.replace("_", " "));
            if (item.times_finished > 1) badges.push("×" + item.times_finished);
            if (item.jellyfin_present === 0) badges.push("not in Jellyfin");
            badges.forEach((text) => {
                const badge = document.createElement("span");
                badge.className = "card-badge";
                badge.textContent = text;
                info.appendChild(badge);
            });

            card.appendChild(info);
            card.addEventListener("click", () => {
                if (selectable) toggleCardSelection(item, card);
                else showDetail(item);
            });
            cardGrid.appendChild(card);
        });
    }

    function makePlaceholder(iconClass) {
        const div = document.createElement("div");
        div.className = "card-placeholder";
        div.innerHTML = `<i class="fas ${iconClass}"></i>`;
        return div;
    }

    // ── Tabs ─────────────────────────────────────────────────────────

    function switchTab(tab) {
        state.activeTab = tab;
        document.querySelectorAll(".tab").forEach((t) => {
            t.classList.toggle("active", t.dataset.tab === tab);
        });
        if (tab !== "books" && state.selectMode) exitSelectMode();
        const isIntake = tab === "intake";
        const ownPage = isIntake || PAGES.includes(tab);
        intakeSection.style.display = isIntake ? "block" : "none";
        PAGES.forEach((name) => {
            $(`${name}-section`).style.display = name === tab ? "block" : "none";
            if (name !== tab) pageFor(name).close();
        });
        document.body.classList.toggle("page-mode", PAGES.includes(tab));
        $("search-bar").style.display = ownPage ? "none" : "";
        $("filter-bar").style.display = ownPage ? "none" : "";
        addFab.style.display = ownPage ? "none" : "flex";
        if (ownPage) {
            cardGrid.style.display = "none";
            towerContainer.style.display = "none";
            emptyState.style.display = "none";
        }
        scanFab.style.display = (tab === "books" || tab === "music") ? "flex" : "none";
        viewToggle.style.display = tab === "books" ? "flex" : "none";
        selectFab.style.display =
            (tab === "books" && state.viewMode === "grid") ? "flex" : "none";
        searchInput.value = "";
        setStatusOptions();
        populateFormatFilter();
        updateCounts();
        if (tab === "books" && state.viewMode === "tower") {
            document.body.classList.add("tower-mode");
            cardGrid.style.display = "none";
            renderTower(tabItems("books"), "");
            initParticles();
        } else {
            document.body.classList.remove("tower-mode");
            towerContainer.style.display = "none";
            if (!ownPage) cardGrid.style.display = "";
            stopParticles();
            if (isIntake) loadIntake();
            else renderView();
        }
    }

    // ── Scanner ──────────────────────────────────────────────────────

    const BARCODE_FORMATS = [
        Html5QrcodeSupportedFormats.EAN_13,
        Html5QrcodeSupportedFormats.EAN_8,
        Html5QrcodeSupportedFormats.UPC_A,
        Html5QrcodeSupportedFormats.UPC_E,
        Html5QrcodeSupportedFormats.CODE_128,
    ];

    function initScanner() {
        const isMusic = state.activeTab === "music";
        $("scanner-title").textContent = isMusic ? "Scan CD Barcode" : "Scan Book Barcode";
        $("bulk-entry-link").style.display = isMusic ? "none" : "";
        $("bulk-covers-link").style.display = isMusic ? "none" : "";
        scannerOverlay.style.display = "flex";
        if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) {
            showToast("No live camera — use 'Scan from photo'", "error");
            return;
        }
        const html5Qr = new Html5Qrcode("scanner-region", {
            formatsToSupport: BARCODE_FORMATS,
            useBarCodeDetectorIfSupported: true,
        });
        state.scanner = html5Qr;
        const qrboxFn = (vw, vh) => ({
            width: Math.min(Math.floor(vw * 0.9), 360),
            height: Math.min(Math.floor(vh * 0.4), 160),
        });
        html5Qr.start(
            { facingMode: "environment" },
            { fps: 15, qrbox: qrboxFn, aspectRatio: 1.7777 },
            onScanSuccess,
            () => {}
        ).catch((err) => {
            console.warn("Live scanner failed, use photo instead:", err);
            const msg = err.name || String(err);
            showToast(msg.includes("NotAllowedError")
                ? "Camera denied — use 'Scan from photo' below"
                : "Camera unavailable — use 'Scan from photo' below", "error");
            state.scanner = null;
        });
    }

    function scanFromFile(file) {
        if (!file) return;
        const html5Qr = new Html5Qrcode("scanner-region", {
            formatsToSupport: BARCODE_FORMATS,
            useBarCodeDetectorIfSupported: true,
        });
        html5Qr.scanFile(file, false)
            .then(onScanSuccess)
            .catch(() => showToast("No barcode found in photo — try again", "error"));
    }

    function stopScanner() {
        if (state.scanner) {
            state.scanner.stop().catch(() => {}).finally(() => {
                state.scanner = null;
            });
        }
        const fileInput = $("scan-file-input");
        if (fileInput) fileInput.value = "";
        scannerOverlay.style.display = "none";
    }

    function onScanSuccess(decodedText) {
        stopScanner();
        const code = decodedText.trim();
        if (state.activeTab === "music") {
            const barcode = code.replace(/\D/g, "");
            if (state.items.some((i) => i.kind === "music" && i.barcode === barcode)) {
                showToast("Already in your library!", "error");
                return;
            }
            fetchMusicMetadata(barcode);
            return;
        }
        const isbn = normalizeIsbn(code);
        if (!isbn) {
            showToast("That barcode isn't a valid ISBN — enter details manually", "error");
            openManualModal({ kind: "book" });
            return;
        }
        if (state.items.some((i) => i.isbn === isbn)) {
            showToast("Already in your library!", "error");
            return;
        }
        fetchBookMetadata(isbn);
    }

    // ── Metadata lookup ──────────────────────────────────────────────

    function setLoading(show, text) {
        loadingOverlay.style.display = show ? "flex" : "none";
        if (text) loadingText.textContent = text;
    }

    async function fetchBookMetadata(isbn) {
        setLoading(true, "Looking up book...");
        try {
            const [googleRes, olRes] = await Promise.allSettled([
                fetch(`https://www.googleapis.com/books/v1/volumes?q=isbn:${isbn}`)
                    .then((r) => r.json()),
                fetch(`https://openlibrary.org/isbn/${isbn}.json`)
                    .then((r) => r.json()),
            ]);
            const openLib = olRes.status === "fulfilled" ? olRes.value : null;
            if (openLib && Array.isArray(openLib.authors)) {
                // Open Library edition records link authors by key; fetch names.
                const names = await Promise.allSettled(
                    openLib.authors.slice(0, 3).map((a) =>
                        fetch(`https://openlibrary.org${a.key}.json`)
                            .then((r) => r.json()).then((d) => d.name || "")));
                openLib._authorNames = names
                    .filter((n) => n.status === "fulfilled" && n.value)
                    .map((n) => n.value);
            }
            const options = compileOptions(
                googleRes.status === "fulfilled" ? googleRes.value : null,
                openLib, isbn);
            setLoading(false);
            if (!options.length) {
                showToast("No results found — enter details manually", "error");
                openManualModal({ kind: "book", isbn });
            } else {
                showSelectionModal(options, "Select the correct edition");
            }
        } catch {
            setLoading(false);
            showToast("Lookup failed — enter details manually", "error");
            openManualModal({ kind: "book", isbn });
        }
    }

    function compileOptions(google, openLib, isbn) {
        const options = [];
        if (google && google.items) {
            google.items.forEach((entry) => {
                const v = entry.volumeInfo || {};
                const thumb = v.imageLinks
                    ? (v.imageLinks.thumbnail || v.imageLinks.smallThumbnail || "")
                        .replace("http:", "https:")
                    : "";
                options.push({
                    kind: "book",
                    isbn,
                    title: v.title || "",
                    creator: (v.authors || []).join(", "),
                    publisher: v.publisher || "",
                    year: (v.publishedDate || "").substring(0, 4) || null,
                    page_count: v.pageCount || null,
                    genre: (v.categories || [])[0] || "",
                    cover_url: thumb,
                    source: "google",
                });
            });
        }
        if (openLib && openLib.title) {
            options.push({
                kind: "book",
                isbn,
                title: openLib.title || "",
                creator: (openLib._authorNames || []).join(", "),
                publisher: (openLib.publishers || []).join(", "),
                year: (openLib.publish_date || "").slice(-4) || null,
                page_count: openLib.number_of_pages || null,
                cover_url: `https://covers.openlibrary.org/b/isbn/${isbn}-L.jpg`,
                source: "openlibrary",
            });
        }
        const seen = new Set();
        return options.filter((o) => {
            const key = (o.title + "|" + o.publisher).toLowerCase();
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
        });
    }

    async function fetchMusicMetadata(barcode) {
        setLoading(true, "Looking up CD...");
        try {
            const res = await fetch(
                "/api/music/lookup?barcode=" + encodeURIComponent(barcode));
            const data = await res.json();
            setLoading(false);
            const candidates = data.candidates || [];
            if (!candidates.length) {
                showToast("No MusicBrainz match — enter details manually", "error");
                openManualModal({ kind: "music", barcode, format: "CD" });
            } else {
                showSelectionModal(candidates, "Select the correct release");
            }
        } catch {
            setLoading(false);
            showToast("Lookup failed — enter details manually", "error");
            openManualModal({ kind: "music", barcode, format: "CD" });
        }
    }

    function showSelectionModal(options, heading) {
        $("selection-title").textContent = heading;
        selectionOptions.innerHTML = "";
        options.forEach((opt) => {
            const btn = document.createElement("button");
            btn.className = "option-card";
            const thumbHtml = opt.cover_url
                ? `<img class="option-thumb" src="${esc(opt.cover_url)}" alt="">`
                : `<div class="option-thumb" style="display:flex;align-items:center;justify-content:center;color:#7c8aff;"><i class="fas ${KIND_ICONS[opt.kind] || "fa-book"}"></i></div>`;
            btn.innerHTML = `
                ${thumbHtml}
                <div class="option-details">
                    <div class="option-title">${esc(opt.title)}</div>
                    <div class="option-meta">${esc(opt.creator)}</div>
                    <div class="option-meta">${esc(opt.publisher || "")} ${esc(opt.year || "")}</div>
                </div>`;
            btn.addEventListener("click", () => {
                closeModal("selection-modal");
                saveItem(opt);
            });
            selectionOptions.appendChild(btn);
        });
        selectionModal.style.display = "flex";
    }

    // ── Save / update / delete ───────────────────────────────────────

    async function saveItem(itemObj) {
        const toSave = { ...itemObj };
        delete toSave.source;
        try {
            const res = await fetch("/api/items", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(toSave),
            });
            if (res.status === 201) {
                const saved = await res.json();
                state.items.push(saved);
                updateCounts();
                populateFormatFilter();
                renderView();
                showToast("Added to library!");
                maybeExtractSpineColor(saved);
                if (needsDetails(saved)) enrichItem(saved);
                return saved;
            }
            const err = await res.json().catch(() => ({}));
            showToast(res.status === 409
                ? "Already in your library!"
                : (err.error || "Failed to save"), "error");
        } catch {
            showToast("Network error — try again", "error");
        }
        return null;
    }

    async function patchItem(id, fields) {
        const res = await fetch(`/api/items/${encodeURIComponent(id)}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(fields),
        });
        if (!res.ok) throw new Error("patch failed");
        const updated = await res.json();
        const idx = state.items.findIndex((i) => i.id === id);
        if (idx >= 0) state.items[idx] = updated;
        return updated;
    }

    // ── Filling in what a book is ────────────────────────────────────

    function needsDetails(item) {
        return item.kind === "book" && !item.enriched_at &&
            (!item.page_count || !item.genre || !item.original_year);
    }

    function replaceItem(updated) {
        const idx = state.items.findIndex((i) => i.id === updated.id);
        if (idx >= 0) state.items[idx] = updated;
    }

    async function enrichItem(item) {
        try {
            const res = await fetch(
                `/api/items/${encodeURIComponent(item.id)}/enrich`,
                { method: "POST" });
            if (!res.ok) return null;
            const data = await res.json();
            replaceItem(data.item);
            return data.filled;
        } catch {
            return null;
        }
    }

    function updateEnrichButton() {
        if (state.enriching) return;
        const waiting = tabItems("books").filter(needsDetails).length;
        $("enrich-bar").style.display =
            state.activeTab === "books" && waiting ? "" : "none";
        $("enrich-btn").textContent =
            `Fill in missing details for ${plural(waiting, "book")}`;
    }

    async function fillInDetails() {
        if (state.enriching) return;
        state.enriching = true;
        const waiting = tabItems("books").filter(needsDetails);
        let done = 0, failures = 0, improved = 0;
        for (const item of waiting) {
            $("enrich-btn").textContent =
                `Looking up ${done + 1} of ${waiting.length}…`;
            const filled = await enrichItem(item);
            failures = filled ? 0 : failures + 1;
            if (failures === 3) break;       // offline, or being rate limited
            if (filled && filled.length) improved += 1;
            done += 1;
        }
        state.enriching = false;
        updateCounts();
        renderView();
        showToast(failures === 3
            ? "The lookup services aren't answering — try again later"
            : `Filled in details for ${plural(improved, "book")}`,
            failures === 3 ? "error" : "");
    }

    async function deleteItem(item) {
        if (!window.confirm(`Delete “${item.title}”? This can't be undone.`)) return;
        try {
            const res = await fetch(`/api/items/${encodeURIComponent(item.id)}`,
                { method: "DELETE" });
            if (!res.ok) throw new Error("delete failed");
            state.items = state.items.filter((i) => i.id !== item.id);
            closeModal("detail-modal");
            updateCounts();
            populateFormatFilter();
            renderView();
            showToast("Deleted.");
        } catch {
            showToast("Delete failed — try again", "error");
        }
    }

    // ── Manual add / edit modal ──────────────────────────────────────

    function openManualModal(prefill) {
        prefill = prefill || {};
        const item = prefill.item || null;
        state.editingId = item ? item.id : null;
        const values = item || prefill;
        $("manual-title-heading").textContent = item
            ? "Edit item"
            : values.status === "not_owned"
                ? "Add something you've read or watched"
                : "Add " + ({ book: "book", movie: "movie", tv: "TV series",
                              music: "music" }[values.kind || "book"]);
        $("manual-kind").value = values.kind || "book";
        $("manual-isbn").value = values.isbn || "";
        $("manual-barcode").value = values.barcode || "";
        $("manual-title").value = values.title || "";
        $("manual-creator").value = values.creator || "";
        $("manual-year").value = values.published_date || values.year || "";
        $("manual-format").value = values.format || "";
        $("manual-genre").value = values.genre || "";
        $("manual-location").value = values.location || "";
        $("manual-status").value = values.status || "owned";
        // Reading history is edited on the item itself, not here.
        $("manual-progress").value = prefill.progress || "";
        $("manual-progress").style.display = item ? "none" : "";
        $("manual-started").value = "";
        $("manual-finished").value = "";
        $("manual-first-year").value = values.first_year || "";
        $("manual-publisher").value = values.publisher || "";
        $("manual-pages").value = values.page_count || "";
        $("manual-rating").value = values.rating ?? "";
        $("manual-cover").value = values.cover_url || "";
        $("manual-notes").value = values.notes || "";
        $("manual-save-btn").textContent = item ? "Save changes" : "Save to Library";
        syncManualKindFields();
        manualModal.style.display = "flex";
    }

    function syncManualKindFields() {
        const kind = $("manual-kind").value;
        $("manual-isbn").style.display = kind === "book" ? "" : "none";
        $("manual-lookup-row").style.display = kind === "book" ? "" : "none";
        $("manual-barcode").style.display = kind === "book" ? "none" : "";
        $("manual-publisher").style.display = kind === "book" ? "" : "none";
        $("manual-pages").style.display = kind === "book" ? "" : "none";
        $("manual-first-year").style.display = kind === "book" ? "" : "none";
        const progress = state.editingId ? "" : $("manual-progress").value;
        $("manual-dates").style.display = progress ? "" : "none";
        $("manual-finished-label").style.display =
            progress === "finished" ? "" : "none";
        $("manual-creator").placeholder = {
            book: "Author", movie: "Director", tv: "Creator / showrunner",
            music: "Artist",
        }[kind];
    }

    $("manual-kind").addEventListener("change", syncManualKindFields);
    $("manual-progress").addEventListener("change", syncManualKindFields);
    $("manual-search-btn").addEventListener("click", () => {
        const isbn = normalizeIsbn($("manual-isbn").value);
        if (!isbn) {
            showToast("Enter a valid ISBN first", "error");
            return;
        }
        closeModal("manual-modal");
        fetchBookMetadata(isbn);
    });

    manualForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const title = $("manual-title").value.trim();
        if (!title) {
            showToast("Title is required", "error");
            return;
        }
        const kind = $("manual-kind").value;
        const payload = {
            kind,
            title,
            creator: $("manual-creator").value.trim(),
            ...dateFields($("manual-year").value),
            format: $("manual-format").value.trim(),
            genre: $("manual-genre").value.trim(),
            location: $("manual-location").value.trim(),
            status: $("manual-status").value,
            publisher: $("manual-publisher").value.trim(),
            page_count: $("manual-pages").value.trim() || null,
            rating: $("manual-rating").value.trim() || null,
            cover_url: $("manual-cover").value.trim(),
            notes: $("manual-notes").value.trim(),
        };
        if (kind === "book") {
            const rawIsbn = $("manual-isbn").value.trim();
            if (rawIsbn) {
                const isbn = normalizeIsbn(rawIsbn);
                if (!isbn) {
                    showToast("That ISBN isn't valid", "error");
                    return;
                }
                payload.isbn = isbn;
            } else if (state.editingId) {
                payload.isbn = "";
            }
        }
        if (kind !== "book") {
            payload.barcode = $("manual-barcode").value.replace(/\D/g, "");
        }
        if (kind === "book") {
            payload.first_year = $("manual-first-year").value.trim() || null;
        }
        const progress = $("manual-progress").value;
        if (!state.editingId && progress) {
            payload.progress = progress === "finished"
                ? FINISHED_WORD[kind] : progress;
            payload.started_on = $("manual-started").value;
            if (progress === "finished") {
                payload.finished_on = $("manual-finished").value;
            }
        }
        closeModal("manual-modal");
        if (state.editingId) {
            try {
                const updated = await patchItem(state.editingId, payload);
                state.editingId = null;
                updateCounts();
                populateFormatFilter();
                renderView();
                showToast("Saved.");
                maybeExtractSpineColor(updated);
            } catch {
                showToast("Save failed — try again", "error");
            }
        } else {
            await saveItem(payload);
        }
    });

    // One box takes a year or a full date; the server splits it.
    function dateFields(value) {
        value = value.trim();
        return value ? { published_date: value } : { published_date: "", year: null };
    }

    function formatDate(item) {
        const [year, month, day] = (item.published_date || "").split("-");
        if (!month) return item.year ? String(item.year) : "";
        const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug",
            "Sep", "Oct", "Nov", "Dec"];
        return [day && Number(day), names[month - 1], year].filter(Boolean).join(" ");
    }

    // ── Modal helpers / toast / escaping ─────────────────────────────

    function closeModal(id) {
        $(id).style.display = "none";
    }

    document.querySelectorAll("[data-close]").forEach((btn) => {
        btn.addEventListener("click", () => {
            closeModal(btn.dataset.close);
            if (btn.dataset.close === "scanner-overlay") stopScanner();
        });
    });

    function showToast(message, type) {
        const el = document.createElement("div");
        el.className = "toast" + (type === "error" ? " error" : "");
        el.textContent = message;
        toastContainer.appendChild(el);
        setTimeout(() => el.remove(), 3000);
    }

    function esc(str) {
        if (str === null || str === undefined) return "";
        const el = document.createElement("span");
        el.textContent = String(str);
        return el.innerHTML.replace(/"/g, "&quot;");
    }

    // ── Detail modal ─────────────────────────────────────────────────

    function showDetail(item) {
        state.detailItem = item;
        const src = coverSrc(item);
        detailFindCoverBtn.style.display =
            (item.kind === "book" || item.kind === "music") ? "flex" : "none";
        detailFindCoverBtn.innerHTML = '<i class="fas fa-image"></i> ' +
            (src ? "Change cover image" : "Find cover image");
        detailCoverWrap.innerHTML = "";
        if (src) {
            const img = document.createElement("img");
            img.className = "detail-cover";
            img.src = src;
            img.alt = item.title;
            img.onerror = function () {
                this.replaceWith(makeDetailPlaceholder(item.kind));
            };
            detailCoverWrap.appendChild(img);
        } else {
            detailCoverWrap.appendChild(makeDetailPlaceholder(item.kind));
        }
        detailTitle.textContent = item.title;
        detailAuthor.textContent = [item.creator, item.publisher]
            .filter(Boolean).join(" — ");
        detailMeta.innerHTML = "";
        const tags = [];
        if (item.year) tags.push(formatDate(item));
        if (item.format) tags.push(item.format);
        if (item.genre) tags.push(item.genre);
        if (item.location) tags.push("📍 " + item.location);
        if (item.status !== "owned") tags.push(STATUS_WORDS[item.status]);
        if (item.original_year && item.kind === "book") {
            tags.push("first out " + item.original_year);
        }
        if (item.rating) tags.push(item.rating + " / 5");
        if (item.page_count) tags.push(item.page_count + " pages");
        if (item.runtime_minutes) tags.push(item.runtime_minutes + " min");
        if (item.isbn) tags.push("ISBN: " + item.isbn);
        if (item.barcode) tags.push("Barcode: " + item.barcode);
        if (item.jellyfin_present === 0) tags.push("not in Jellyfin");
        tags.forEach((t) => {
            const span = document.createElement("span");
            span.className = "detail-tag";
            span.textContent = t;
            detailMeta.appendChild(span);
        });
        detailNotes.textContent = [item.overview, item.notes]
            .filter(Boolean).join("\n\n");
        detailNotes.style.display = detailNotes.textContent ? "" : "none";
        clearRecordInputs();
        renderRecords(item);
        detailModal.style.display = "flex";
        loadRecords(item.id);
    }

    // ── Reading history and lending ──────────────────────────────────
    // The list only carries summaries; one item comes with its log and loans.

    async function loadRecords(id) {
        try {
            const res = await fetch(`/api/items/${encodeURIComponent(id)}`);
            if (!res.ok) return;
            const full = await res.json();
            if (state.detailItem && state.detailItem.id === id) {
                state.detailItem = full;
                renderRecords(full);
            }
        } catch {
            showToast("Couldn't load this item's history", "error");
        }
    }

    function clearRecordInputs() {
        ["log-started", "log-finished", "lend-to", "lend-date"]
            .forEach((id) => { $(id).value = ""; });
    }

    function recordRow(text, actions) {
        const row = document.createElement("li");
        const label = document.createElement("span");
        label.textContent = text;
        row.appendChild(label);
        actions.forEach(([caption, run]) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "link-btn";
            button.textContent = caption;
            button.addEventListener("click", run);
            row.appendChild(button);
        });
        return row;
    }

    function logText(entry) {
        const parts = [];
        if (entry.started_on) parts.push("Started " + niceDate(entry.started_on));
        if (entry.finished) {
            parts.push(entry.finished_on
                ? "Finished " + niceDate(entry.finished_on)
                : "Finished, date unknown");
        } else if (!parts.length) {
            parts.push("On it now");
        }
        return parts.join(" · ");
    }

    function loanText(loan) {
        const who = loan.borrower || "someone";
        const since = loan.lent_on ? " since " + niceDate(loan.lent_on) : "";
        if (!loan.returned) return `With ${who}${since}`;
        const when = [niceDate(loan.lent_on), niceDate(loan.returned_on)]
            .filter(Boolean).join(" to ");
        return `${who} had it${when ? ", " + when : ""}`;
    }

    function renderRecords(item) {
        $("detail-history-title").textContent = HISTORY_TITLE[item.kind];
        const log = $("detail-log");
        log.innerHTML = "";
        (item.log || []).forEach((entry) => {
            const url = `/api/log/${encodeURIComponent(entry.id)}`;
            const actions = [];
            if (!entry.finished) {
                actions.push(["Finished today", () => changeRecord(
                    url, "PATCH", { finished: true, finished_on: today() })]);
            }
            actions.push(["Remove", () => {
                if (window.confirm("Remove this entry?")) changeRecord(url, "DELETE");
            }]);
            log.appendChild(recordRow(logText(entry), actions));
        });

        const loans = $("detail-loans");
        loans.innerHTML = "";
        (item.loans || []).forEach((loan) => {
            const url = `/api/loans/${encodeURIComponent(loan.id)}`;
            const actions = loan.returned ? [] : [["Got it back", () =>
                changeRecord(url + "/return", "POST", { returned_on: today() })]];
            loans.appendChild(recordRow(loanText(loan), actions));
        });
        const canLend = item.status === "owned" && !item.lent_to;
        $("lend-form").style.display = canLend ? "" : "none";
        $("detail-lending").style.display =
            canLend || (item.loans || []).length ? "" : "none";
    }

    // Every change to the log or a loan answers with the item as it now is.
    async function changeRecord(url, method, body) {
        try {
            const res = await fetch(url, {
                method,
                headers: { "Content-Type": "application/json" },
                body: body ? JSON.stringify(body) : undefined,
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                showToast(data.error || "That didn't save", "error");
                return false;
            }
            replaceItem(data);
            if (state.detailItem && state.detailItem.id === data.id) {
                state.detailItem = data;
                clearRecordInputs();
                renderRecords(data);
            }
            updateCounts();
            renderView();
            return true;
        } catch {
            showToast("Network error — try again", "error");
            return false;
        }
    }

    function addLogEntry(finished) {
        const item = state.detailItem;
        if (!item) return;
        const body = { started_on: $("log-started").value, finished };
        if (finished) body.finished_on = $("log-finished").value;
        changeRecord(`/api/items/${encodeURIComponent(item.id)}/log`, "POST", body);
    }

    function lendItem(event) {
        event.preventDefault();
        const item = state.detailItem;
        const borrower = $("lend-to").value.trim();
        if (!item || !borrower) {
            showToast("Who is it going to?", "error");
            return;
        }
        changeRecord(`/api/items/${encodeURIComponent(item.id)}/loans`, "POST",
            { borrower, lent_on: $("lend-date").value });
    }

    function makeDetailPlaceholder(kind) {
        const div = document.createElement("div");
        div.className = "detail-cover-placeholder";
        div.innerHTML = `<i class="fas ${KIND_ICONS[kind] || "fa-book"}"></i>`;
        return div;
    }

    // ── Spine colours ────────────────────────────────────────────────
    // Extraction failure resolves null and is NOT persisted, so a later
    // load retries instead of locking in the fallback colour forever.

    function extractSpineColor(coverUrl) {
        return new Promise((resolve) => {
            if (!coverUrl || !state.colorThief) {
                resolve(null);
                return;
            }
            const img = new Image();
            img.crossOrigin = "anonymous";
            img.src = coverUrl.startsWith("data:") ? coverUrl
                : "/api/proxy-image?url=" + encodeURIComponent(coverUrl);
            let settled = false;
            const settle = (color) => {
                if (!settled) {
                    settled = true;
                    resolve(color);
                }
            };
            img.onload = function () {
                try {
                    const [r, g, b] = state.colorThief.getColor(img);
                    settle(rgbToHex(r, g, b));
                } catch (e) {
                    settle(null);
                }
            };
            img.onerror = () => settle(null);
            setTimeout(() => settle(null), 5000);
        });
    }

    function fallbackColor(title) {
        let hash = 0;
        const str = title || "book";
        for (let i = 0; i < str.length; i++) {
            hash = str.charCodeAt(i) + ((hash << 5) - hash);
        }
        return `hsl(${Math.abs(hash) % 360}, 30%, 22%)`;
    }

    function rgbToHex(r, g, b) {
        return "#" + [r, g, b].map((x) => x.toString(16).padStart(2, "0")).join("");
    }

    function hexToHsl(hex) {
        let r = 0, g = 0, b = 0;
        if (hex.startsWith("#")) {
            r = parseInt(hex.slice(1, 3), 16) / 255;
            g = parseInt(hex.slice(3, 5), 16) / 255;
            b = parseInt(hex.slice(5, 7), 16) / 255;
        } else if (hex.startsWith("hsl")) {
            const m = hex.match(/[\d.]+/g);
            if (m) return { h: +m[0], s: +m[1], l: +m[2] };
        }
        const max = Math.max(r, g, b), min = Math.min(r, g, b);
        let h = 0, s = 0;
        const l = (max + min) / 2;
        if (max !== min) {
            const d = max - min;
            s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
            if (max === r) h = ((g - b) / d + (g < b ? 6 : 0)) / 6;
            else if (max === g) h = ((b - r) / d + 2) / 6;
            else h = ((r - g) / d + 4) / 6;
        }
        return { h: Math.round(h * 360), s: Math.round(s * 100), l: Math.round(l * 100) };
    }

    function toLeatherColor(color) {
        const { h, s, l } = hexToHsl(color);
        const ls = Math.max(25, Math.min(50, Math.round(s * 0.6)));
        const ll = Math.max(18, Math.min(30, Math.round(l * 0.45)));
        return {
            base: `hsl(${h}, ${ls}%, ${ll}%)`,
            light: `hsl(${h}, ${ls}%, ${ll + 10}%)`,
            dark: `hsl(${h}, ${ls}%, ${Math.max(8, ll - 6)}%)`,
        };
    }

    function maybeExtractSpineColor(item) {
        if (!item || item.kind !== "book" || item.spine_color || !coverSrc(item)) return;
        extractSpineColor(coverSrc(item)).then((color) => {
            if (!color) return;
            item.spine_color = color;
            patchItem(item.id, { spine_color: color }).catch(() => {});
            if (state.viewMode === "tower" && state.activeTab === "books") {
                renderTower(tabItems("books"), searchInput.value);
            }
        });
    }

    async function ensureSpineColors(books) {
        const queue = books.filter((b) => !b.spine_color && coverSrc(b));
        const workers = Array.from({ length: Math.min(4, queue.length) }, async () => {
            while (queue.length) {
                const book = queue.shift();
                const color = await extractSpineColor(coverSrc(book));
                if (color) {
                    book.spine_color = color;
                    patchItem(book.id, { spine_color: color }).catch(() => {});
                }
            }
        });
        await Promise.all(workers);
    }

    // ── Tower view (deterministic layout) ────────────────────────────

    function seededRandom(seedText) {
        let h = 2166136261;
        for (let i = 0; i < seedText.length; i++) {
            h ^= seedText.charCodeAt(i);
            h = Math.imul(h, 16777619);
        }
        return function () {
            h = Math.imul(h ^ (h >>> 15), 2246822519);
            h ^= h >>> 13;
            return ((h >>> 0) % 10000) / 10000;
        };
    }

    function measureSpineTitleWidth(title, author) {
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d");
        ctx.font = 'bold 12px Georgia, "Palatino Linotype", serif';
        const titlePx = ctx.measureText(title.toUpperCase()).width * 1.04;
        let authorPx = 0;
        if (author) {
            ctx.font = '10px Georgia, "Palatino Linotype", serif';
            authorPx = ctx.measureText(author).width * 1.02;
        }
        const content = titlePx + (author ? authorPx + 8 : 0) + 32 + 20;
        return Math.max(180, Math.min(content, 460));
    }

    function renderTower(books, searchQuery) {
        towerStack.innerHTML = "";
        if (!books.length) {
            towerContainer.style.display = "none";
            emptyState.style.display = "block";
            emptyStateText.textContent = emptyMessage();
            return;
        }
        emptyState.style.display = "none";
        towerContainer.style.display = "block";
        const q = (searchQuery || "").toLowerCase().trim();
        let currentStackY = 0;
        // Drift is seeded per book, so the tower looks the same on every
        // render instead of reshuffling on each search keystroke.
        let prevRot = 0;
        let prevOffX = 0;
        books.forEach((book) => {
            const rand = seededRandom(book.id + "|" + book.title);
            prevRot = Math.max(-3, Math.min(3, prevRot + (rand() * 1.6 - 0.8)));
            prevOffX = Math.max(-8, Math.min(8, prevOffX + (rand() * 6 - 3)));
            const pageCount = book.page_count || 300;
            const spineHeight = Math.min(110, Math.max(18, 12 + pageCount * 0.1));
            const spineWidth = measureSpineTitleWidth(book.title, book.creator);
            const spine = document.createElement("div");
            spine.className = "book-spine";
            spine.title = `${book.title} — ${book.creator || "Unknown"}`;
            spine.style.setProperty("--offset-x", `calc(-50% + ${prevOffX}px)`);
            spine.style.setProperty("--rotation", prevRot + "deg");
            spine.style.height = spineHeight + "px";
            spine.style.width = spineWidth + "px";
            spine.style.bottom = currentStackY + "px";
            spine.style.transform =
                `translateX(calc(-50% + ${prevOffX}px)) rotateZ(${prevRot}deg)`;
            const leather = toLeatherColor(book.spine_color || fallbackColor(book.title));
            spine.style.setProperty("--leather-base", leather.base);
            spine.style.setProperty("--leather-light", leather.light);
            spine.style.setProperty("--leather-dark", leather.dark);
            const titleEl = document.createElement("span");
            titleEl.className = "spine-title";
            titleEl.textContent = book.title;
            spine.appendChild(titleEl);
            if (book.creator) {
                const authorEl = document.createElement("span");
                authorEl.className = "spine-author";
                authorEl.textContent = book.creator;
                spine.appendChild(authorEl);
            }
            spine.addEventListener("click", () => showDetail(book));
            if (q) {
                const fields = [book.title, book.creator, book.isbn,
                    String(book.year || "")];
                const matches = fields.some(
                    (f) => f && String(f).toLowerCase().includes(q));
                spine.classList.add(matches ? "search-match" : "search-dim");
            }
            towerStack.appendChild(spine);
            currentStackY += spineHeight;
        });
        towerStack.style.height = currentStackY + "px";
    }

    function setViewMode(mode) {
        state.viewMode = mode;
        localStorage.setItem("library-view-mode", mode);
        const isTower = mode === "tower";
        document.body.classList.toggle("tower-mode", isTower);
        viewToggleIcon.className = isTower ? "fas fa-th" : "fas fa-layer-group";
        viewToggle.title = isTower ? "Switch to grid" : "Switch to tower";
        if (isTower && state.selectMode) exitSelectMode();
        if (state.activeTab === "books") {
            selectFab.style.display = isTower ? "none" : "flex";
            if (isTower) {
                cardGrid.style.display = "none";
                ensureSpineColors(tabItems("books")).then(() => {
                    renderTower(tabItems("books"), searchInput.value);
                });
                initParticles();
            } else {
                towerContainer.style.display = "none";
                cardGrid.style.display = "";
                stopParticles();
                renderView();
            }
        }
    }

    // ── Particles ────────────────────────────────────────────────────

    let particleAnimId = null;

    function initParticles() {
        const canvas = towerParticles;
        const ctx = canvas.getContext("2d");
        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;
        const particles = Array.from({ length: 35 }, () => ({
            x: Math.random() * canvas.width,
            y: Math.random() * canvas.height,
            r: Math.random() * 2 + 0.5,
            alpha: Math.random() * 0.4 + 0.1,
            dx: (Math.random() - 0.5) * 0.3,
            dy: -Math.random() * 0.3 - 0.1,
            pulse: Math.random() * Math.PI * 2,
        }));
        stopParticles();
        function animate() {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            particles.forEach((p) => {
                p.x += p.dx;
                p.y += p.dy;
                p.pulse += 0.02;
                if (p.y < -10) p.y = canvas.height + 10;
                if (p.x < -10) p.x = canvas.width + 10;
                if (p.x > canvas.width + 10) p.x = -10;
                const a = p.alpha * (0.5 + 0.5 * Math.sin(p.pulse));
                ctx.beginPath();
                ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
                ctx.fillStyle = `rgba(212, 175, 55, ${a})`;
                ctx.fill();
            });
            particleAnimId = requestAnimationFrame(animate);
        }
        animate();
    }

    function stopParticles() {
        if (particleAnimId) {
            cancelAnimationFrame(particleAnimId);
            particleAnimId = null;
        }
        const ctx = towerParticles.getContext("2d");
        if (ctx) ctx.clearRect(0, 0, towerParticles.width, towerParticles.height);
    }

    // ── Select mode (books, by item id — no ISBN needed) ─────────────

    function enterSelectMode() {
        if (state.activeTab !== "books" || state.viewMode === "tower") return;
        state.selectMode = true;
        state.selected.clear();
        document.body.classList.add("select-mode");
        selectBar.style.display = "flex";
        updateSelectionUI();
        renderView();
    }

    function exitSelectMode() {
        state.selectMode = false;
        state.selected.clear();
        document.body.classList.remove("select-mode");
        selectBar.style.display = "none";
        if (state.activeTab === "books" && state.viewMode === "grid") renderView();
    }

    function toggleCardSelection(item, cardEl) {
        if (state.selected.has(item.id)) {
            state.selected.delete(item.id);
            cardEl.classList.remove("selected");
        } else {
            state.selected.add(item.id);
            cardEl.classList.add("selected");
        }
        updateSelectionUI();
    }

    function updateSelectionUI() {
        const n = state.selected.size;
        selectCount.textContent = n === 1 ? "1 selected" : `${n} selected`;
        selectDeleteBtn.disabled = n === 0;
    }

    async function deleteSelected() {
        const ids = Array.from(state.selected);
        if (!ids.length) return;
        if (!window.confirm(
            `Delete ${ids.length} book${ids.length === 1 ? "" : "s"}? This can't be undone.`)) {
            return;
        }
        const results = await Promise.allSettled(ids.map((id) =>
            fetch(`/api/items/${encodeURIComponent(id)}`, { method: "DELETE" })));
        const deleted = new Set();
        let failed = 0;
        results.forEach((r, i) => {
            if (r.status === "fulfilled" && r.value.ok) deleted.add(ids[i]);
            else failed += 1;
        });
        state.items = state.items.filter((i) => !deleted.has(i.id));
        updateCounts();
        exitSelectMode();
        renderView();
        if (!failed) showToast(`Deleted ${deleted.size} book${deleted.size === 1 ? "" : "s"}`);
        else if (!deleted.size) showToast("Delete failed — try again", "error");
        else showToast(`Deleted ${deleted.size}, ${failed} failed`, "error");
    }

    // ── Bulk add books ───────────────────────────────────────────────

    function openBulkModal() {
        $("bulk-isbns").value = "";
        $("bulk-step-input").style.display = "flex";
        $("bulk-step-pick").style.display = "none";
        bulkResults.innerHTML = "";
        state.bulkRows = [];
        bulkModal.style.display = "flex";
    }

    function parseIsbns(raw) {
        const out = [];
        const seen = new Set();
        raw.split(/[\s,;]+/).forEach((token) => {
            const isbn = normalizeIsbn(token);
            if (isbn && !seen.has(isbn)) {
                seen.add(isbn);
                out.push(isbn);
            }
        });
        return out;
    }

    async function bulkLookup() {
        const isbns = parseIsbns($("bulk-isbns").value);
        if (!isbns.length) {
            showToast("No valid ISBNs found (check digits count)", "error");
            return;
        }
        const existing = new Set(state.items.map((i) => i.isbn).filter(Boolean));
        const dupes = isbns.filter((i) => existing.has(i));
        const fresh = isbns.filter((i) => !existing.has(i));
        if (!fresh.length) {
            showToast("All those ISBNs are already in your library", "error");
            return;
        }
        if (dupes.length) showToast(`${dupes.length} already in library — skipping`, "error");
        setLoading(true, "Looking up books...");
        const rows = [];
        for (const isbn of fresh) {
            try {
                const [g, ol] = await Promise.allSettled([
                    fetch(`https://www.googleapis.com/books/v1/volumes?q=isbn:${isbn}`)
                        .then((r) => r.json()),
                    fetch(`https://openlibrary.org/isbn/${isbn}.json`)
                        .then((r) => r.json()),
                ]);
                const options = compileOptions(
                    g.status === "fulfilled" ? g.value : null,
                    ol.status === "fulfilled" ? ol.value : null, isbn);
                rows.push({
                    isbn, options,
                    pickedIdx: options.length === 1 ? 0 : -1,
                    skipped: options.length === 0,
                });
            } catch {
                rows.push({ isbn, options: [], pickedIdx: -1, skipped: true });
            }
        }
        setLoading(false);
        state.bulkRows = rows;
        renderBulkResults();
        $("bulk-step-input").style.display = "none";
        $("bulk-step-pick").style.display = "flex";
    }

    function renderBulkResults() {
        bulkResults.innerHTML = "";
        state.bulkRows.forEach((row) => {
            const rowEl = document.createElement("div");
            rowEl.className = "bulk-row" + (row.skipped ? " skipped" : "");
            const header = document.createElement("div");
            header.className = "bulk-row-header";
            const label = document.createElement("span");
            label.className = "bulk-row-isbn";
            label.textContent = `ISBN ${row.isbn}`;
            header.appendChild(label);
            const skipBtn = document.createElement("button");
            skipBtn.type = "button";
            skipBtn.className = "bulk-row-skip";
            skipBtn.textContent = row.skipped ? "Skipped" : "Skip";
            skipBtn.addEventListener("click", () => {
                row.skipped = !row.skipped;
                if (row.skipped) row.pickedIdx = -1;
                renderBulkResults();
            });
            header.appendChild(skipBtn);
            rowEl.appendChild(header);
            if (!row.options.length) {
                const empty = document.createElement("div");
                empty.className = "bulk-row-empty";
                empty.textContent = "No results found — skipped.";
                rowEl.appendChild(empty);
            } else {
                const opts = document.createElement("div");
                opts.className = "bulk-options";
                row.options.forEach((opt, optIdx) => {
                    const btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "bulk-option" +
                        (!row.skipped && row.pickedIdx === optIdx ? " picked" : "");
                    if (opt.cover_url) {
                        const img = document.createElement("img");
                        img.className = "bulk-option-thumb";
                        img.loading = "lazy";
                        img.src = opt.cover_url;
                        img.alt = opt.title;
                        img.onerror = function () {
                            this.replaceWith(makeBulkPlaceholder());
                        };
                        btn.appendChild(img);
                    } else {
                        btn.appendChild(makeBulkPlaceholder());
                    }
                    const t = document.createElement("div");
                    t.className = "bulk-option-title";
                    t.textContent = opt.title || "(untitled)";
                    btn.appendChild(t);
                    const m = document.createElement("div");
                    m.className = "bulk-option-meta";
                    m.textContent = [opt.creator, opt.year].filter(Boolean).join(" · ");
                    btn.appendChild(m);
                    btn.addEventListener("click", () => {
                        row.skipped = false;
                        row.pickedIdx = row.pickedIdx === optIdx ? -1 : optIdx;
                        renderBulkResults();
                    });
                    opts.appendChild(btn);
                });
                rowEl.appendChild(opts);
            }
            bulkResults.appendChild(rowEl);
        });
        const picked = state.bulkRows.filter(
            (r) => !r.skipped && r.pickedIdx >= 0).length;
        const saveBtn = $("bulk-save-btn");
        saveBtn.disabled = picked === 0;
        saveBtn.innerHTML = picked
            ? `<i class="fas fa-save"></i> Save ${picked} book${picked === 1 ? "" : "s"}`
            : '<i class="fas fa-save"></i> Save selected';
    }

    function makeBulkPlaceholder() {
        const div = document.createElement("div");
        div.className = "bulk-option-thumb-placeholder";
        div.innerHTML = '<i class="fas fa-book"></i>';
        return div;
    }

    async function saveBulkSelected() {
        const picks = state.bulkRows
            .filter((r) => !r.skipped && r.pickedIdx >= 0)
            .map((r) => r.options[r.pickedIdx]);
        if (!picks.length) return;
        closeModal("bulk-modal");
        setLoading(true, "Saving books...");
        let saved = 0, failed = 0;
        for (const opt of picks) {
            const toSave = { ...opt };
            delete toSave.source;
            try {
                const res = await fetch("/api/items", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(toSave),
                });
                if (res.status === 201) {
                    const savedBook = await res.json();
                    state.items.push(savedBook);
                    saved += 1;
                    maybeExtractSpineColor(savedBook);
                    if (needsDetails(savedBook)) await enrichItem(savedBook);
                } else {
                    failed += 1;
                }
            } catch {
                failed += 1;
            }
        }
        setLoading(false);
        updateCounts();
        renderView();
        if (!failed) showToast(`Added ${saved} book${saved === 1 ? "" : "s"}`);
        else if (!saved) showToast("All saves failed — try again", "error");
        else showToast(`Added ${saved}, ${failed} failed`, "error");
    }

    // ── Cover search / picker ────────────────────────────────────────

    async function searchCovers(item, limit) {
        const params = new URLSearchParams();
        if (item.title) params.set("title", item.title);
        if (item.creator) params.set("author", item.creator);
        params.set("kind", item.kind);
        params.set("limit", String(limit || 10));
        const res = await fetch("/api/cover-search?" + params.toString());
        if (!res.ok) throw new Error("search failed");
        return (await res.json()).covers || [];
    }

    async function openCoverPicker(item) {
        if (!item) return;
        state.coverPickerItem = item;
        coverPickerSubtitle.textContent = item.creator
            ? `${item.title} — ${item.creator}` : item.title;
        coverPickerGrid.innerHTML = '<div class="cover-picker-loading">Searching...</div>';
        coverPickerEmpty.style.display = "none";
        coverPickerModal.style.display = "flex";
        try {
            renderCoverPicker(await searchCovers(item, 10));
        } catch {
            coverPickerGrid.innerHTML = "";
            coverPickerEmpty.style.display = "block";
            coverPickerEmpty.textContent = "Cover search failed — try again.";
        }
    }

    function renderCoverPicker(covers) {
        coverPickerGrid.innerHTML = "";
        if (!covers.length) {
            coverPickerEmpty.style.display = "block";
            coverPickerEmpty.textContent =
                "No covers found. Try adjusting the title or creator.";
            return;
        }
        coverPickerEmpty.style.display = "none";
        covers.forEach((c) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "cover-pick-tile";
            const img = document.createElement("img");
            img.className = "cover-pick-img";
            img.loading = "lazy";
            img.src = c.url;
            img.alt = c.title || "cover";
            img.onerror = () => btn.remove();
            btn.appendChild(img);
            const src = document.createElement("div");
            src.className = "cover-pick-source";
            src.textContent = {
                google: "Google Books", openlibrary: "Open Library",
                musicbrainz: "Cover Art Archive",
            }[c.source] || c.source;
            btn.appendChild(src);
            btn.addEventListener("click", () => applyPickedCover(c.url));
            coverPickerGrid.appendChild(btn);
        });
    }

    async function applyPickedCover(url) {
        const item = state.coverPickerItem;
        if (!item) return;
        try {
            const updated = await patchItem(item.id, { cover_url: url });
            closeModal("cover-picker-modal");
            if (state.detailItem && state.detailItem.id === item.id) {
                showDetail(updated);
            }
            renderView();
            showToast("Cover updated!");
            maybeExtractSpineColor(updated);
        } catch {
            showToast("Network error — try again", "error");
        }
    }

    // ── Bulk missing covers ──────────────────────────────────────────

    function openBulkCoverModal() {
        const missing = state.items.filter(
            (i) => (i.kind === "book" || i.kind === "music") &&
                !i.cover_url && !i.cover_data);
        bulkCoverModal.style.display = "flex";
        bulkCoverResults.innerHTML = "";
        bulkCoverSummary.textContent = "";
        bulkCoverSaveBtn.disabled = true;
        state.bulkCoverRows = [];
        if (!missing.length) {
            bulkCoverSummary.textContent = "All books and albums already have covers.";
            return;
        }
        bulkCoverSummary.textContent =
            `Searching covers for ${missing.length} item${missing.length === 1 ? "" : "s"}...`;
        bulkCoverLookup(missing);
    }

    async function bulkCoverLookup(items) {
        setLoading(true, "Searching covers...");
        const rows = [];
        for (const item of items) {
            try {
                const covers = await searchCovers(item, 6);
                rows.push({ item, covers, pickedIdx: -1, skipped: !covers.length });
            } catch {
                rows.push({ item, covers: [], pickedIdx: -1, skipped: true });
            }
        }
        setLoading(false);
        state.bulkCoverRows = rows;
        bulkCoverSummary.textContent =
            `Pick a cover for each item, or skip ones to leave alone (${rows.length} total).`;
        renderBulkCoverResults();
    }

    function renderBulkCoverResults() {
        bulkCoverResults.innerHTML = "";
        state.bulkCoverRows.forEach((row) => {
            const rowEl = document.createElement("div");
            rowEl.className = "bulk-row" + (row.skipped ? " skipped" : "");
            const header = document.createElement("div");
            header.className = "bulk-row-header";
            const label = document.createElement("span");
            label.className = "bulk-row-isbn";
            label.textContent = row.item.creator
                ? `${row.item.title} — ${row.item.creator}` : row.item.title;
            header.appendChild(label);
            const skipBtn = document.createElement("button");
            skipBtn.type = "button";
            skipBtn.className = "bulk-row-skip";
            skipBtn.textContent = row.skipped ? "Skipped" : "Skip";
            skipBtn.addEventListener("click", () => {
                row.skipped = !row.skipped;
                if (row.skipped) row.pickedIdx = -1;
                renderBulkCoverResults();
            });
            header.appendChild(skipBtn);
            rowEl.appendChild(header);
            if (!row.covers.length) {
                const empty = document.createElement("div");
                empty.className = "bulk-row-empty";
                empty.textContent = "No covers found — skipped.";
                rowEl.appendChild(empty);
            } else {
                const opts = document.createElement("div");
                opts.className = "bulk-options";
                row.covers.forEach((c, optIdx) => {
                    const btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "bulk-option" +
                        (!row.skipped && row.pickedIdx === optIdx ? " picked" : "");
                    const img = document.createElement("img");
                    img.className = "bulk-option-thumb";
                    img.loading = "lazy";
                    img.src = c.url;
                    img.alt = c.title || row.item.title;
                    img.onerror = function () {
                        this.replaceWith(makeBulkPlaceholder());
                    };
                    btn.appendChild(img);
                    const m = document.createElement("div");
                    m.className = "bulk-option-meta";
                    m.textContent = {
                        google: "Google", openlibrary: "Open Library",
                        musicbrainz: "Cover Art",
                    }[c.source] || c.source;
                    btn.appendChild(m);
                    btn.addEventListener("click", () => {
                        row.skipped = false;
                        row.pickedIdx = row.pickedIdx === optIdx ? -1 : optIdx;
                        renderBulkCoverResults();
                    });
                    opts.appendChild(btn);
                });
                rowEl.appendChild(opts);
            }
            bulkCoverResults.appendChild(rowEl);
        });
        const picked = state.bulkCoverRows.filter(
            (r) => !r.skipped && r.pickedIdx >= 0).length;
        bulkCoverSaveBtn.disabled = picked === 0;
        bulkCoverSaveBtn.innerHTML = picked
            ? `<i class="fas fa-save"></i> Save ${picked} cover${picked === 1 ? "" : "s"}`
            : '<i class="fas fa-save"></i> Save selected';
    }

    async function saveBulkCovers() {
        const picks = state.bulkCoverRows
            .filter((r) => !r.skipped && r.pickedIdx >= 0)
            .map((r) => ({ item: r.item, url: r.covers[r.pickedIdx].url }));
        if (!picks.length) return;
        closeModal("bulk-cover-modal");
        setLoading(true, "Saving covers...");
        let saved = 0, failed = 0;
        for (const { item, url } of picks) {
            try {
                const updated = await patchItem(item.id, { cover_url: url });
                saved += 1;
                maybeExtractSpineColor(updated);
            } catch {
                failed += 1;
            }
        }
        setLoading(false);
        renderView();
        if (!failed) showToast(`Updated ${saved} cover${saved === 1 ? "" : "s"}`);
        else if (!saved) showToast("All updates failed — try again", "error");
        else showToast(`Updated ${saved}, ${failed} failed`, "error");
    }

    // ── Photo intake ─────────────────────────────────────────────────
    // A batch is all books or all DVDs: photograph -> download the folder
    // -> Claude on the desktop fills in results -> load them -> review here.
    // Loose photos (CDs, mixed shelves) wait for an agent on the API instead.
    // Nothing becomes a catalogue item until approved below.

    const BATCH_WORDS = {
        book: { name: "Books", icon: "fa-book" },
        dvd: { name: "DVDs", icon: "fa-film" },
    };

    function plural(count, word) {
        return `${count} ${word}${count === 1 ? "" : "s"}`;
    }

    async function loadIntake() {
        try {
            const res = await fetch("/api/intake/photos");
            if (!res.ok) throw new Error(res.statusText);
            const data = await res.json();
            state.intakePhotos = data.photos;
            state.intakeCounts = data.counts;
            state.batches = data.batches;
            if (!state.batches.some((b) => b.id === state.openBatchId)) setOpenBatch("");
            updateCounts();
            if (state.activeTab === "intake") renderIntake();
        } catch (err) {
            if (state.activeTab === "intake") {
                showToast("Failed to load intake photos", "error");
            }
        }
    }

    function setOpenBatch(id) {
        // Remembered across reloads: a phone may drop the page while its
        // camera is open.
        state.openBatchId = id;
        localStorage.setItem("library-open-batch", id);
    }

    function intakeStatusLabel(photo) {
        const pending = photo.proposal_counts
            ? photo.proposal_counts.pending : 0;
        if (photo.status === "pending") {
            return photo.batch_id ? "Waiting for Claude" : "Waiting for agent";
        }
        if (pending) return `${pending} to review`;
        return "Done";
    }

    function batchName(batch) {
        const date = new Date(batch.created_at).toLocaleDateString(
            undefined, { day: "numeric", month: "short" });
        return [`${BATCH_WORDS[batch.kind].name}, ${date}`, batch.location]
            .filter(Boolean).join(" · ");
    }

    function batchStatusLabel(batch) {
        if (!batch.photo_count) return "No photos";
        if (batch.to_review) return `${batch.to_review} to review`;
        if (batch.waiting) return `${batch.waiting} waiting for Claude`;
        return "Done";
    }

    function renderIntake() {
        renderBatchPanel();
        $("batch-list").replaceChildren(...state.batches.map(renderBatchCard));
        const loose = state.intakePhotos.filter((p) => !p.batch_id);
        intakeGrid.replaceChildren(...loose.map(renderIntakePhoto));
        intakeEmpty.style.display =
            (loose.length || state.batches.length) ? "none" : "block";
    }

    function renderBatchPanel() {
        const open = state.batches.find((b) => b.id === state.openBatchId);
        $("batch-new").style.display = open ? "none" : "";
        $("batch-open").style.display = open ? "" : "none";
        if (open) {
            $("batch-open-label").textContent =
                `${batchName(open)} · ${plural(open.photo_count, "photo")}`;
        }
        document.querySelectorAll(".batch-kind").forEach((btn) => {
            btn.setAttribute("aria-checked",
                String(btn.dataset.batchKind === state.batchKind));
        });
        // No photos until the batch has a kind.
        const ready = Boolean(open || state.batchKind);
        $("batch-add").classList.toggle("disabled", !ready);
        $("batch-camera-input").disabled = !ready;
        $("batch-files-input").disabled = !ready;
    }

    function renderIntakePhoto(photo) {
        const card = document.createElement("button");
        card.type = "button";
        card.className = "intake-card";
        const img = document.createElement("img");
        img.className = "intake-thumb";
        img.src = photo.file_url;
        img.alt = photo.hint || (photo.seq ? `Photo ${photo.seq}` : "Intake photo");
        img.loading = "lazy";
        card.appendChild(img);
        const badge = document.createElement("span");
        badge.className = "intake-badge intake-badge-" + photo.status;
        badge.textContent = intakeStatusLabel(photo);
        card.appendChild(badge);
        if (photo.hint) {
            const hint = document.createElement("span");
            hint.className = "intake-hint";
            hint.textContent = photo.hint;
            card.appendChild(hint);
        }
        card.addEventListener("click", () => openIntakeReview(photo.id));
        return card;
    }

    function renderBatchCard(batch) {
        const card = document.createElement("section");
        card.className = "batch-card";

        const head = document.createElement("div");
        head.className = "batch-head";
        const name = document.createElement("h3");
        name.innerHTML = `<i class="fas ${BATCH_WORDS[batch.kind].icon}"></i> `;
        name.append(batchName(batch));
        const status = document.createElement("span");
        status.className = "batch-status" + (batch.to_review ? " to-review" : "");
        status.textContent = batchStatusLabel(batch);
        head.append(name, status);
        card.appendChild(head);

        const photos = state.intakePhotos.filter((p) => p.batch_id === batch.id)
            .sort((a, b) => a.seq - b.seq);
        if (photos.length) {
            const strip = document.createElement("div");
            strip.className = "batch-strip";
            strip.append(...photos.map(renderIntakePhoto));
            card.appendChild(strip);
        }

        const actions = document.createElement("div");
        actions.className = "batch-actions";
        const button = (label, style, onClick) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "btn " + style;
            btn.textContent = label;
            btn.addEventListener("click", onClick);
            actions.appendChild(btn);
        };
        if (batch.to_review) {
            button(`Review ${batch.to_review}`, "btn-primary",
                () => openBatchReview(batch.id));
        } else if (batch.photo_count > batch.waiting) {
            button("See results", "btn-secondary", () => openBatchReview(batch.id));
        }
        if (batch.photo_count) {
            const download = document.createElement("a");
            download.className = "btn " +
                (batch.waiting && !batch.to_review ? "btn-primary" : "btn-secondary");
            download.href = `/api/intake/batches/${batch.id}/download`;
            download.textContent = "Download for Claude";
            actions.appendChild(download);
            button("Load results", "btn-secondary", () => {
                state.resultsBatchId = batch.id;
                $("batch-results-input").click();
            });
        }
        if (batch.id !== state.openBatchId) {
            button("Add photos", "btn-secondary", () => {
                setOpenBatch(batch.id);
                renderIntake();
                intakeSection.scrollIntoView({ behavior: "smooth" });
            });
        }
        button("Delete", "btn-danger", () => deleteBatch(batch));
        card.appendChild(actions);
        return card;
    }

    // ── Uploading ────────────────────────────────────────────────────
    // One photo per request, in order. A whole batch in one request would
    // lose everything to one dropped connection, and new photos can join the
    // queue while earlier ones are still going up.

    function addBatchPhotos(fileList) {
        // The batch itself is made by the first upload, so an empty one is
        // never left behind and a dropped connection is retried with the photo.
        let batch = { id: state.openBatchId };
        if (!batch.id) {
            const waiting = state.newBatch;
            batch = waiting && waiting.kind === state.batchKind ? waiting : {
                id: "", kind: state.batchKind,
                location: $("batch-location").value.trim(),
            };
            state.newBatch = batch;
        }
        queueUploads([...fileList], {}, batch);
    }

    async function startBatch(batch) {
        try {
            const res = await fetch("/api/intake/batches", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ kind: batch.kind, location: batch.location }),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) return { status: res.status, data };
            batch.id = data.id;
            state.newBatch = null;
            state.batches.unshift(data);
            setOpenBatch(data.id);
            renderIntake();
            return null;
        } catch (err) {
            return { status: 0, data: {} };
        }
    }

    function addLoosePhotos(fileList) {
        queueUploads([...fileList], {
            hint: $("intake-hint").value.trim(),
            default_kind: $("intake-kind").value,
            default_location: $("intake-location").value.trim(),
        });
    }

    function queueUploads(files, fields, batch) {
        const uploads = state.uploads;
        if (!files.length) return;
        files.forEach((file) => uploads.queue.push({ file, fields, batch }));
        uploads.total += files.length;
        if (uploads.running) return;
        runUploads();
    }

    function showUploadProgress(fraction) {
        const { running, done, total, failed } = state.uploads;
        $("intake-progress").style.display = (running || done < total) ? "" : "none";
        $("intake-progress-text").textContent =
            `Uploading photo ${Math.min(done + 1, total)} of ${total}. Keep this page open.`;
        $("intake-progress-bar").style.width =
            Math.round(((done + fraction) / (total || 1)) * 100) + "%";
        const retry = $("intake-retry-btn");
        retry.style.display = (!running && failed.length) ? "" : "none";
        retry.textContent = `Try ${plural(failed.length, "photo")} again`;
    }

    async function runUploads() {
        const uploads = state.uploads;
        uploads.running = true;
        let added = 0, duplicates = 0;
        while (uploads.queue.length) {
            showUploadProgress(0);
            const job = uploads.queue.shift();
            const { status, data } = await sendPhoto(job);
            uploads.done += 1;
            added += (data.photos || []).length;
            duplicates += (data.duplicates || []).length;
            if (status === 0 || status === 401 || status >= 500) {
                uploads.failed.push(job);     // may work next time
            } else if (status >= 400) {
                const [problem] = data.errors || [];
                showToast(problem ? `${problem.filename}: ${problem.error}`
                    : data.error || "Upload failed", "error");
            }
        }
        uploads.running = false;
        uploads.done = uploads.total = 0;
        showUploadProgress(0);
        if (added) showToast(`Added ${plural(added, "photo")}`);
        if (duplicates) showToast(`${duplicates} already uploaded — skipped`, "error");
        if (uploads.failed.length) {
            showToast(`${plural(uploads.failed.length, "photo")} didn't upload`, "error");
        }
        await loadIntake();
    }

    async function sendPhoto({ file, fields, batch }) {
        if (batch && !batch.id) {
            const failure = await startBatch(batch);
            if (failure) return failure;
        }
        const form = new FormData();
        form.append("photos", file);
        if (batch) form.append("batch_id", batch.id);
        Object.entries(fields).forEach(([k, v]) => { if (v) form.append(k, v); });
        // XHR (not fetch) so the phone shows real upload progress.
        return new Promise((resolve) => {
            const xhr = new XMLHttpRequest();
            xhr.open("POST", "/api/intake/photos");
            xhr.upload.addEventListener("progress", (e) => {
                if (e.lengthComputable) showUploadProgress(e.loaded / e.total);
            });
            xhr.addEventListener("loadend", () => {
                let data = {};
                try { data = JSON.parse(xhr.responseText); } catch (e) { /* not JSON */ }
                resolve({ status: xhr.status, data });
            });
            xhr.send(form);
        });
    }

    function retryUploads() {
        const jobs = state.uploads.failed.splice(0);
        state.uploads.queue.push(...jobs);
        state.uploads.total += jobs.length;
        if (!state.uploads.running) runUploads();
    }

    // ── Batch results ────────────────────────────────────────────────

    async function loadBatchResults(file) {
        const batchId = state.resultsBatchId;
        if (!file || !batchId) return;
        const form = new FormData();
        form.append("results", file);
        setLoading(true, "Loading results...");
        try {
            const res = await fetch(`/api/intake/batches/${batchId}/results`,
                { method: "POST", body: form });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                showToast(data.error || "Couldn't load those results", "error");
                return;
            }
            await loadIntake();
            await openBatchReview(batchId, resultsSummary(data));
        } catch (err) {
            showToast("Network error — try again", "error");
        } finally {
            setLoading(false);
        }
    }

    function resultsSummary(data) {
        const lines = [`Loaded ${plural(data.loaded, "item")}, ${data.covers} with a cover.`];
        if (data.already_decided) {
            lines.push(`Skipped ${data.already_decided} you had already decided.`);
        }
        if (data.photos_without_results.length) {
            lines.push("Nothing came back for " +
                data.photos_without_results.join(", ") + ".");
        }
        return lines.concat(data.problems).join("\n");
    }

    async function deleteBatch(batch) {
        if (!window.confirm(
                `Delete this batch and its ${plural(batch.photo_count, "photo")}? ` +
                "Items you already approved stay in your library.")) {
            return;
        }
        try {
            const res = await fetch(`/api/intake/batches/${batch.id}`,
                { method: "DELETE" });
            if (!res.ok) throw new Error(res.statusText);
            showToast("Batch deleted");
            await loadIntake();
        } catch (err) {
            showToast("Delete failed — try again", "error");
        }
    }

    // ── Review ───────────────────────────────────────────────────────

    async function openIntakeReview(photoId) {
        await showReview(`/api/intake/photos/${photoId}`);
    }

    async function openBatchReview(batchId, summary) {
        await showReview(`/api/intake/batches/${batchId}`, summary);
    }

    async function showReview(url, summary) {
        try {
            const res = await fetch(url);
            if (!res.ok) throw new Error(res.statusText);
            state.intakeReview = { ...await res.json(), url, summary };
            renderIntakeReview();
            $("intake-review-modal").style.display = "flex";
        } catch (err) {
            showToast("Failed to load the review", "error");
        }
    }

    function renderIntakeReview() {
        const { photo, batch, proposals, summary } = state.intakeReview;
        const photos = batch ? state.intakeReview.photos : [photo];
        $("intake-review-heading").textContent = batch ? "Review batch" : "Review photo";
        $("intake-review-img").style.display = batch ? "none" : "";
        if (photo) $("intake-review-img").src = photo.file_url;
        $("intake-review-hint").textContent = (batch
            ? [batchName(batch), batchStatusLabel(batch)]
            : [photo.hint, photo.default_location, intakeStatusLabel(photo)])
            .filter(Boolean).join(" · ");
        const notes = photos.filter((p) => p.agent_note).map((p) =>
            (p.seq ? `Photo ${p.seq}: ` : "Agent: ") + p.agent_note);
        if (summary) notes.unshift(summary);
        const note = $("intake-review-note");
        note.textContent = notes.join("\n");
        note.style.display = notes.length ? "block" : "none";

        const ready = proposals.filter(
            (p) => p.status === "pending" && !p.duplicate_of_item_id).length;
        $("intake-approve-all-btn").disabled = !ready;
        $("intake-approve-all-btn").textContent = `Approve all (${ready})`;
        $("intake-delete-photo-btn").style.display = batch ? "none" : "";

        const list = $("intake-proposals");
        list.innerHTML = "";
        if (!proposals.length) {
            const empty = document.createElement("p");
            empty.className = "bulk-hint";
            empty.textContent = photos.some((p) => p.status === "pending")
                ? "Nothing to review yet — suggestions will appear here."
                : "Nothing was found to add.";
            list.appendChild(empty);
            return;
        }
        // In a batch, what still needs a decision comes first.
        const photoById = new Map(photos.map((p) => [p.id, p]));
        const order = (p) => (p.status === "pending" ? 0 : 1e6) +
            (photoById.get(p.photo_id) || { seq: 0 }).seq;
        [...proposals].sort((a, b) => order(a) - order(b)).forEach((proposal) => {
            list.appendChild(renderProposal(
                proposal, batch ? photoById.get(proposal.photo_id) : null));
        });
    }

    const LOOKED_UP_LABELS = {
        title: "title", creator: "creator", year: "year", published_date: "date",
        genre: "genre", isbn: "ISBN", barcode: "barcode", format: "format",
    };

    function renderProposal(proposal, photo) {
        const el = document.createElement("div");
        el.className = "intake-proposal intake-proposal-" + proposal.status;

        const pictures = document.createElement("div");
        pictures.className = "intake-pictures";
        const addPicture = (src, caption, link) => {
            const figure = document.createElement("figure");
            const img = document.createElement("img");
            img.src = src;
            img.alt = caption;
            img.loading = "lazy";
            const label = document.createElement("figcaption");
            label.textContent = caption;
            if (link) {
                const a = document.createElement("a");
                a.href = link;
                a.target = "_blank";
                a.appendChild(img);
                figure.append(a, label);
            } else {
                figure.append(img, label);
            }
            pictures.appendChild(figure);
        };
        if (photo) addPicture(photo.file_url, `Photo ${photo.seq}`, photo.file_url);
        const cover = coverSrc(proposal);
        if (cover) {
            addPicture(cover, {
                same: "Same cover", other: "Another cover",
            }[proposal.cover_match] || "Cover");
        }
        if (pictures.childElementCount) el.appendChild(pictures);

        const line = (className, text) => {
            const div = document.createElement("div");
            div.className = className;
            div.textContent = text;
            el.appendChild(div);
        };
        line("intake-proposal-title", proposal.title);
        line("intake-proposal-meta", [proposal.kind, proposal.creator,
            formatDate(proposal), proposal.format, proposal.genre, proposal.location,
            proposal.page_count && proposal.page_count + " pages"]
            .filter(Boolean).join(" · "));
        const number = proposal.isbn ? "ISBN " + proposal.isbn
            : proposal.barcode ? "Barcode " + proposal.barcode : "";
        if (number) line("intake-evidence", number);

        const badges = document.createElement("div");
        badges.className = "intake-proposal-badges";
        const badge = (className, text) => {
            const span = document.createElement("span");
            span.className = "card-badge " + className;
            span.textContent = text;
            badges.append(span, " ");
        };
        badge("intake-confidence-" + proposal.confidence,
            proposal.confidence + " confidence");
        if (proposal.edition_match === "guess") {
            badge("intake-confidence-medium", "Edition is a guess");
        }
        if (proposal.duplicate_of) {
            badge("intake-duplicate",
                "Already in library: " + proposal.duplicate_of.title);
        }
        if (proposal.status !== "pending") badge("", proposal.status);
        el.appendChild(badges);

        if (proposal.evidence) line("intake-evidence", "Saw: " + proposal.evidence);
        if (proposal.looked_up.length) {
            let host = "";
            try {
                host = new URL(proposal.found_at).hostname.replace(/^www\./, "");
            } catch (e) { /* not an address */ }
            line("intake-evidence", "Looked up: " +
                proposal.looked_up.map((f) => LOOKED_UP_LABELS[f] || f).join(", ") +
                (host ? ` (${host})` : ""));
        }
        if (proposal.notes) line("intake-evidence", proposal.notes);

        if (proposal.status === "pending") {
            const actions = document.createElement("div");
            actions.className = "intake-proposal-actions";
            const approveBtn = document.createElement("button");
            approveBtn.className = "btn btn-primary";
            approveBtn.textContent = "Approve";
            approveBtn.addEventListener("click", () =>
                approveProposal(proposal, null, false));
            const editBtn = document.createElement("button");
            editBtn.className = "btn btn-secondary";
            editBtn.textContent = "Edit";
            editBtn.addEventListener("click", () =>
                toggleProposalEditor(el, proposal));
            const rejectBtn = document.createElement("button");
            rejectBtn.className = "btn btn-danger";
            rejectBtn.textContent = "Reject";
            rejectBtn.addEventListener("click", () => rejectProposal(proposal));
            actions.append(approveBtn, editBtn, rejectBtn);
            el.appendChild(actions);
        }
        return el;
    }

    function toggleProposalEditor(el, proposal) {
        const existing = el.querySelector(".intake-editor");
        if (existing) {
            existing.remove();
            return;
        }
        const editor = document.createElement("div");
        editor.className = "intake-editor";
        const fields = [
            ["title", "Title"], ["creator", "Creator"],
            ["date", "Year or date (1965 or 1965-08-01)"],
            ["format", "Format"], ["genre", "Genre"],
            ["location", "Location"], ["isbn", "ISBN"],
            ["barcode", "Barcode"],
        ];
        const inputs = {};
        const kindSelect = document.createElement("select");
        kindSelect.className = "form-select";
        ["book", "movie", "tv", "music"].forEach((kind) => {
            const opt = document.createElement("option");
            opt.value = kind;
            opt.textContent = kind;
            kindSelect.appendChild(opt);
        });
        kindSelect.value = proposal.kind;
        editor.appendChild(kindSelect);
        fields.forEach(([field, label]) => {
            const input = document.createElement("input");
            input.type = "text";
            input.className = "intake-input";
            input.placeholder = label;
            input.value = (field === "date"
                ? proposal.published_date || proposal.year : proposal[field]) ?? "";
            inputs[field] = input;
            editor.appendChild(input);
        });
        const useCover = document.createElement("input");
        useCover.type = "checkbox";
        useCover.checked = true;
        if (coverSrc(proposal)) {
            const label = document.createElement("label");
            label.className = "intake-use-cover";
            label.append(useCover, " Use this cover");
            editor.appendChild(label);
        }
        const saveBtn = document.createElement("button");
        saveBtn.className = "btn btn-primary";
        saveBtn.textContent = "Save & approve";
        saveBtn.addEventListener("click", () => {
            const edited = {
                kind: kindSelect.value, use_cover: useCover.checked,
                ...dateFields(inputs.date.value),
            };
            fields.forEach(([field]) => {
                if (field !== "date") edited[field] = inputs[field].value.trim();
            });
            approveProposal(proposal, edited, false);
        });
        editor.appendChild(saveBtn);
        el.appendChild(editor);
    }

    async function refreshAfterIntakeAction() {
        const review = state.intakeReview;
        await loadIntake();
        await loadItems();
        if (review && $("intake-review-modal").style.display !== "none") {
            const res = await fetch(review.url);
            if (res.ok) {
                state.intakeReview = { ...review, ...await res.json() };
                renderIntakeReview();
            }
        }
    }

    async function approveProposal(proposal, edited, force) {
        try {
            const res = await fetch(
                `/api/intake/proposals/${proposal.id}/approve`, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ ...(edited || {}), force }),
                });
            const data = await res.json().catch(() => ({}));
            if (res.status === 409 && data.duplicate_of) {
                const dupe = data.duplicate_of;
                if (window.confirm(
                        `"${dupe.title}" is already in your library. ` +
                        "Add this as another copy anyway?")) {
                    return approveProposal(proposal, edited, true);
                }
                return;
            }
            if (!res.ok) {
                showToast(data.error || "Approve failed", "error");
                return;
            }
            showToast(`Added "${data.item.title}" to your library`);
            await refreshAfterIntakeAction();
        } catch (err) {
            showToast("Network error — try again", "error");
        }
    }

    async function rejectProposal(proposal) {
        try {
            const res = await fetch(
                `/api/intake/proposals/${proposal.id}/reject`,
                { method: "POST" });
            if (!res.ok) {
                showToast("Reject failed", "error");
                return;
            }
            await refreshAfterIntakeAction();
        } catch (err) {
            showToast("Network error — try again", "error");
        }
    }

    async function approveAllIntake() {
        if (!state.intakeReview) return;
        try {
            const res = await fetch(
                state.intakeReview.url + "/approve-all", { method: "POST" });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                showToast(data.error || "Approve all failed", "error");
                return;
            }
            let msg = `Approved ${data.approved}`;
            if (data.skipped_duplicates) {
                msg += `, skipped ${data.skipped_duplicates} possible duplicate` +
                    (data.skipped_duplicates === 1 ? "" : "s");
            }
            showToast(msg);
            await refreshAfterIntakeAction();
        } catch (err) {
            showToast("Network error — try again", "error");
        }
    }

    async function deleteIntakePhoto() {
        if (!state.intakeReview) return;
        const photoId = state.intakeReview.photo.id;
        if (!window.confirm(
                "Delete this photo and its proposals? Items you already " +
                "approved stay in your library.")) {
            return;
        }
        try {
            const res = await fetch(`/api/intake/photos/${photoId}`,
                { method: "DELETE" });
            if (!res.ok) {
                showToast("Delete failed", "error");
                return;
            }
            closeModal("intake-review-modal");
            state.intakeReview = null;
            showToast("Photo deleted");
            await loadIntake();
        } catch (err) {
            showToast("Network error — try again", "error");
        }
    }

    // What the Authors and Ledger tabs need from here.
    window.Library = {
        items: () => state.items,
        reload: loadItems,
        showDetail,
        showToast,
    };

    // ── Init ─────────────────────────────────────────────────────────

    document.addEventListener("DOMContentLoaded", () => {
        if (typeof ColorThief !== "undefined") {
            state.colorThief = new ColorThief();
        }
        setStatusOptions();
        loadItems();
        loadIntake();

        let searchTimer = null;
        searchInput.addEventListener("input", () => {
            clearTimeout(searchTimer);
            searchTimer = setTimeout(renderView, 150);
        });
        sortSelect.addEventListener("change", renderView);
        statusFilter.addEventListener("change", renderView);
        formatFilter.addEventListener("change", renderView);

        document.querySelectorAll(".tab").forEach((tab) => {
            tab.addEventListener("click", () => switchTab(tab.dataset.tab));
        });

        scanFab.addEventListener("click", initScanner);
        addFab.addEventListener("click", () => {
            const prefill = { kind: TAB_KIND[state.activeTab] };
            if (state.activeTab === "videos") prefill.format = "Blu-ray";
            if (state.activeTab === "music") prefill.format = "CD";
            if (state.activeTab === "watched") {
                prefill.progress = "finished";
                prefill.status = "not_owned";
            }
            openManualModal(prefill);
        });
        $("scan-file-input").addEventListener("change", (e) => {
            scanFromFile(e.target.files[0]);
        });
        $("manual-entry-link").addEventListener("click", () => {
            stopScanner();
            openManualModal({
                kind: TAB_KIND[state.activeTab],
                format: state.activeTab === "music" ? "CD" : "",
            });
        });
        $("bulk-entry-link").addEventListener("click", () => {
            stopScanner();
            openBulkModal();
        });
        $("bulk-covers-link").addEventListener("click", () => {
            stopScanner();
            openBulkCoverModal();
        });
        $("bulk-lookup-btn").addEventListener("click", bulkLookup);
        $("bulk-save-btn").addEventListener("click", saveBulkSelected);
        bulkCoverSaveBtn.addEventListener("click", saveBulkCovers);
        detailFindCoverBtn.addEventListener("click", () => {
            if (state.detailItem) openCoverPicker(state.detailItem);
        });
        $("detail-edit-btn").addEventListener("click", () => {
            if (!state.detailItem) return;
            closeModal("detail-modal");
            openManualModal({ item: state.detailItem });
        });
        $("log-start-btn").addEventListener("click", () => addLogEntry(false));
        $("log-done-btn").addEventListener("click", () => addLogEntry(true));
        $("lend-form").addEventListener("submit", lendItem);
        $("enrich-btn").addEventListener("click", fillInDetails);
        $("detail-delete-btn").addEventListener("click", () => {
            if (state.detailItem) deleteItem(state.detailItem);
        });

        selectFab.addEventListener("click", () => {
            if (state.selectMode) exitSelectMode();
            else enterSelectMode();
        });
        $("select-cancel-btn").addEventListener("click", exitSelectMode);
        selectDeleteBtn.addEventListener("click", deleteSelected);
        if (state.activeTab === "books" && state.viewMode !== "tower") {
            selectFab.style.display = "flex";
        }

        detailModal.addEventListener("click", (e) => {
            if (e.target === detailModal) closeModal("detail-modal");
        });
        viewToggle.addEventListener("click", () => {
            setViewMode(state.viewMode === "tower" ? "grid" : "tower");
        });
        viewToggle.style.display = "flex";
        if (state.viewMode === "tower") setViewMode("tower");

        $("intake-file-input").addEventListener("change", (e) => {
            addLoosePhotos(e.target.files);
            e.target.value = "";
        });
        ["batch-camera-input", "batch-files-input"].forEach((id) => {
            $(id).addEventListener("change", (e) => {
                addBatchPhotos(e.target.files);
                e.target.value = "";
            });
        });
        document.querySelectorAll(".batch-kind").forEach((btn) => {
            btn.addEventListener("click", () => {
                state.batchKind = btn.dataset.batchKind;
                renderBatchPanel();
            });
        });
        $("batch-finish-btn").addEventListener("click", () => {
            setOpenBatch("");
            state.batchKind = "";
            $("batch-location").value = "";
            renderIntake();
        });
        $("batch-results-input").addEventListener("change", (e) => {
            loadBatchResults(e.target.files[0]);
            e.target.value = "";
        });
        $("intake-retry-btn").addEventListener("click", retryUploads);
        window.addEventListener("beforeunload", (e) => {
            if (state.uploads.running) e.preventDefault();
        });
        $("intake-approve-all-btn").addEventListener("click", approveAllIntake);
        $("intake-delete-photo-btn").addEventListener("click", deleteIntakePhoto);

        window.addEventListener("resize", () => {
            if (state.viewMode === "tower") {
                towerParticles.width = window.innerWidth;
                towerParticles.height = window.innerHeight;
            }
        });
    });
})();
