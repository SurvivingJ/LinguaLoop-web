// The Lent tab: everything out on loan writes home on a postcard, what has
// come back is the old post, and the borrowers fill an address book. The loans
// come from /api/loans.
(function () {
    "use strict";

    const { el, button, image, api, plain, changes } = window.UI;
    const root = document.getElementById("lent-section");

    const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "June", "July", "Aug",
        "Sept", "Oct", "Nov", "Dec"];
    const FORMS = { book: "Book", movie: "Film", tv: "Series", music: "Record" };
    const TILTS = [-1, 1.3, -1.2, 0.9, -1.4];
    const LONG_GONE = 180;      // days before the card says so
    const PAGE = 12;            // returned loans shown before "older post"
    const CHOICES = 6;          // items offered while choosing what to lend

    // What a thing writes home, by what it is and how long it has been away.
    // The lines are only talk: none of them claims anything about the loan.
    const STAGES = [30, 180, 365];  // days at which the tone changes
    const SCREEN = [
        ["Arrived safe. There is talk of watching me this weekend.",
            "Still in my case, where I belong. For now.",
            "The sofa here is comfortable. The remote is nowhere."],
        ["I am next to the player, waiting for the right evening.",
            "They say they will watch me. Then they watch something else.",
            "Plenty of snacks have gone by. No opening credits yet."],
        ["I have watched them scroll past a thousand other things.",
            "I live under the telly now. I know every cable by name.",
            "Press eject on this whole arrangement."],
        ["I am part of the furniture now. Rescue me.",
            "I have probably been remade since you saw me.",
            "Tell the shelf I never stopped thinking of it."],
    ];
    const LINES = {
        book: [
            ["Arrived safe. A nice shelf, but not our shelf.",
                "So far nobody has bent a page. I am watching closely.",
                "New lamp, new bedside table. Fingers crossed I get read."],
            ["I am somewhere in a pile. Send help, or a text.",
                "My bookmark and I have had a lot of time to talk.",
                "I have made friends with a coffee mug. Not by choice."],
            ["I am starting to forget what home looks like.",
                "Nobody has mentioned finishing me in quite some time.",
                "I hear I am coming back next time. Which time?"],
            ["Do you still remember my spine?",
                "They think I live here. Please tell them I do not.",
                "If this reaches you, come and get me."],
        ],
        movie: SCREEN,
        tv: SCREEN,
        music: [
            ["Landed safely. Somebody has already turned me up.",
                "New speakers. I am trying to sound my best.",
                "All tracks present and correct."],
            ["I think they only like track one.",
                "Somebody sings along. Not well.",
                "I am in a stack with strangers. Some are compilations."],
            ["I have been on so often I am tired of myself.",
                "It is very quiet on this side of the trip.",
                "They hum me at work now. Bring me home."],
            ["My case misses its shelf.",
                "I believe I have been adopted.",
                "Play something sad. I cannot walk home."],
        ],
    };
    const UNDATED = ["Having an interesting time. Wish you were here.",
        "The shelf here is fine. It is not our shelf.",
        "Weather mild. No idea what day it is."];
    const HOME_LINE =
        "Never mind all that. I am back on the shelf and I am not leaving again.";

    const state = {
        loans: [],
        only: null,             // one borrower's cards, or everybody's
        all: false,             // every returned loan
        writing: null,          // "new", the id of a loan being edited, or null
        chosen: null,           // the item a new card is about
        before: {},             // what an edited card's fields first held
        faces: new Map(),       // loan id -> is its written side up
        posted: null,           // a loan just made, to bring into view
        ticket: 0,              // only the newest load may draw
    };

    // ── Words and dates ──────────────────────────────────────────────

    const who = (loan) => loan.borrower || "someone";
    const two = (n) => String(n).padStart(2, "0");

    function today() {
        const now = new Date();
        return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
    }

    // "2026", "2026-03" or "2026-03-04" as "2026", "Mar 2026" or "4 Mar 2026".
    function written(value) {
        const [year, month, day] = value.split("-");
        if (!month) return year;
        return `${day ? Number(day) + " " : ""}${MONTHS[month - 1]} ${year}`;
    }

    function daysSince(date) {
        if (date.length < 10) return null;      // only part of the date is known
        const days = Math.round(
            (Date.parse(today()) - Date.parse(date)) / 86400000);
        return days < 0 ? null : days;
    }

    // Days it has certainly been away: a part-known date counts from the
    // latest day it could mean.
    function surelyAway(loan) {
        let date = loan.lent_on;
        if (date.length === 4) date += "-12-31";
        if (date.length === 7) date += "-28";
        return daysSince(date) || 0;
    }

    function dayLine(loan) {
        if (!loan.lent_on) return "no date on it";
        const days = daysSince(loan.lent_on);
        let line = `day ${days}`;
        if (days === null) line = `since ${written(loan.lent_on)}`;
        else if (days === 0) line = "sent today";
        return surelyAway(loan) >= LONG_GONE ? `${line} · long gone` : line;
    }

    // The same loan always writes the same line, until it has been away longer.
    function message(loan) {
        const stages = LINES[loan.kind];
        const lines = stages && loan.lent_on
            ? stages[STAGES.filter((from) => surelyAway(loan) >= from).length]
            : UNDATED;
        let n = 0;
        for (const c of loan.id) n = (n * 31 + c.charCodeAt(0)) >>> 0;
        return lines[n % lines.length];
    }

    const initials = (name) => name.split(/\s+/).filter(Boolean).slice(0, 2)
        .map((word) => word[0].toUpperCase()).join("") || "?";

    const itemFor = (loan) =>
        window.Library.items().find((i) => i.id === loan.item_id);

    // ── The head of the page ─────────────────────────────────────────

    const summary = el("p", "post-summary");
    const head = el("header", "post-head",
        el("h2", "", "Wish you were here"), summary);
    const sendButton = button("post-send", "Send something off",
        () => write("new"));
    const desk = el("div", "post-desk", sendButton);
    const body = el("div", "post-body");

    // ── Writing a card ───────────────────────────────────────────────
    // One form for the life of the page, so a redraw never loses what has
    // been typed. It sits under the button for a new loan, or under the card
    // being edited.

    function field(label, id, type) {
        const input = el("input");
        input.id = id;
        input.type = type || "text";
        input.autocomplete = "off";
        const caption = el("label", "", label);
        caption.htmlFor = id;
        return { input, row: el("div", "post-field", caption, input) };
    }

    const what = field("What are you sending?", "post-what", "search");
    what.input.placeholder = "title or author…";
    const choices = el("div", "post-choices");
    const chosen = el("div", "post-chosen");
    what.row.append(choices, chosen);
    const borrower = field("Off to", "post-to");
    borrower.input.maxLength = 200;
    const names = el("datalist");
    names.id = "post-names";
    borrower.input.setAttribute("list", names.id);
    const lentOn = field("Sent on", "post-sent", "date");
    const returnedOn = field("Came home", "post-returned", "date");
    const remarks = field("P.S.", "post-remarks");
    remarks.input.maxLength = 1000;
    remarks.input.placeholder = "condition, occasion, promises made…";

    const kept = [lentOn, returnedOn].map(({ row }) => {
        const note = el("small", "");
        row.append(note);
        return note;
    });

    const formTitle = el("h3", "");
    const save = el("button", "post-save");
    save.type = "submit";
    const form = el("form", "post-form",
        formTitle, what.row, borrower.row, names, lentOn.row, returnedOn.row,
        remarks.row,
        el("div", "post-form-foot", save,
            button("zine-link", "never mind", () => write(null))));
    form.addEventListener("submit", (e) => {
        e.preventDefault();
        if (state.writing === "new") send();
        else edit(state.writing);
    });
    form.addEventListener("keydown", (e) => {
        if (e.key === "Escape") write(null);
    });

    what.input.addEventListener("input", renderChoices);
    what.input.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        const first = choices.querySelector("button");
        if (first) first.click();
    });

    const lendable = () => window.Library.items().filter(
        (item) => item.status === "owned" && !item.lent_to);

    const particulars = (item) =>
        [item.creator, item.format || FORMS[item.kind]]
            .filter(Boolean).join(" · ");

    function renderChoices() {
        const wanted = plain(what.input.value.trim());
        const found = wanted ? lendable().filter((item) =>
            plain(`${item.title} ${item.creator || ""}`).includes(wanted)) : [];
        choices.replaceChildren(...found.slice(0, CHOICES).map((item) => {
            const row = button("post-choice", "", () => choose(item));
            row.append(el("span", "", item.title),
                el("small", "", particulars(item)));
            return row;
        }));
        if (found.length > CHOICES) {
            choices.append(el("small", "",
                `${found.length - CHOICES} more; keep typing`));
        } else if (wanted && !found.length) {
            choices.append(el("small", "",
                "Nothing on your shelves answers to that."));
        }
    }

    function choose(item) {
        state.chosen = item;
        showChosen();
        if (item) borrower.input.focus();
        else what.input.focus();
    }

    function showChosen() {
        const item = state.chosen;
        what.input.hidden = !!item;
        choices.hidden = !!item;
        chosen.hidden = !item;
        if (!item) return;
        chosen.replaceChildren(
            el("span", "", el("b", "", item.title),
                el("small", "", particulars(item))),
            button("zine-link", "another", () => choose(null)));
    }

    // Open the form for a new loan or an existing one, or put it away.
    function write(target) {
        state.writing = target;
        form.reset();
        choices.replaceChildren();
        state.chosen = null;
        if (target) {
            fill();
            showChosen();
        }
        render();
        if (target === "new") what.input.focus();
        else if (target) borrower.input.focus();
    }

    function fill() {
        const loan = state.loans.find((l) => l.id === state.writing);
        formTitle.textContent = loan
            ? `Change the card: ${loan.title}` : "A new card";
        save.textContent = loan ? "Save the card" : "Post it";
        what.row.hidden = !!loan;
        returnedOn.row.hidden = !(loan && loan.returned);
        [loan && loan.lent_on, loan && loan.returned_on].forEach((date, i) => {
            const partly = !!date && date.length < 10;
            kept[i].hidden = !partly;
            kept[i].textContent = partly
                ? `Written as ${written(date)}, and kept unless you give a day.`
                : "";
        });
        if (loan) {
            // A date input holds whole dates only, so a part-known date shows
            // blank and is left alone unless something is written over it.
            borrower.input.value = loan.borrower;
            lentOn.input.value = loan.lent_on.length === 10 ? loan.lent_on : "";
            returnedOn.input.value =
                loan.returned_on.length === 10 ? loan.returned_on : "";
            remarks.input.value = loan.notes;
            state.before = {
                borrower: borrower.input.value, lent_on: lentOn.input.value,
                returned_on: returnedOn.input.value, notes: remarks.input.value,
            };
        } else {
            lentOn.input.value = today();
        }
    }

    function send() {
        const item = state.chosen;
        const name = borrower.input.value.trim();
        if (!item) {
            window.Library.showToast("Choose what you're sending", "error");
            what.input.focus();
            return;
        }
        if (!name) {
            window.Library.showToast("Who is it going to?", "error");
            borrower.input.focus();
            return;
        }
        change(async () => {
            const now = await api(`/api/items/${item.id}/loans`, "POST", {
                borrower: name, lent_on: lentOn.input.value,
                notes: remarks.input.value,
            });
            state.writing = null;
            state.only = null;
            state.faces.set(now.loan_id, true);
            state.posted = now.loan_id;
            return [`Posted: “${item.title}” is off to ${name}.`,
                () => api(`/api/loans/${now.loan_id}`, "DELETE")];
        });
    }

    function edit(id) {
        const now = {
            borrower: borrower.input.value, lent_on: lentOn.input.value,
            returned_on: returnedOn.input.value, notes: remarks.input.value,
        };
        const altered = Object.fromEntries(Object.entries(now).filter(
            ([name, value]) => value !== state.before[name]));
        change(async () => {
            if (Object.keys(altered).length) {
                await api(`/api/loans/${id}`, "PATCH", altered);
            }
            state.writing = null;
        });
    }

    // ── The cards ────────────────────────────────────────────────────

    function titleLink(loan) {
        return button("post-title", loan.title, () => {
            const item = itemFor(loan);
            if (item) window.Library.showDetail(item);
        });
    }

    function links(loan) {
        const amend = button("zine-link", "edit", () => write(loan.id));
        amend.setAttribute("aria-label", `edit: ${loan.title}`);
        const tear = button("zine-link", "tear up", () => {
            if (!window.confirm(`Tear up the card for “${loan.title}”? ` +
                "The loan is deleted for good.")) return;
            change(async () => { await api(`/api/loans/${loan.id}`, "DELETE"); });
        });
        tear.setAttribute("aria-label", `tear up: ${loan.title}`);
        return el("span", "post-links", amend, tear);
    }

    // The picture side: the cover, and where it is writing from.
    function picture(loan) {
        const item = itemFor(loan);
        const src = item ? item.cover_data || item.cover_url : loan.cover_url;
        const words = () => el("span", "post-picture-title", loan.title);
        const art = el("div", "post-picture",
            src ? image(src, `Cover of ${loan.title}`, words) : words());
        const name = loan.borrower;
        const place = button(name.length > 7 ? "post-place small" : "post-place",
            name ? `${name}’s` : "parts unknown", () => showOnly(who(loan)));
        place.setAttribute("aria-label", `Cards from ${who(loan)}`);
        return [art, el("div", "post-greeting",
            el("span", "post-hello", "greetings from"), place,
            el("span", "post-day", dayLine(loan)))];
    }

    // The written side: the message, the stamp and the postmark.
    function letter(loan) {
        const item = itemFor(loan);
        return [
            el("div", "post-letter",
                el("span", "", "Dear shelf,"),
                el("span", "post-message", message(loan)),
                el("span", "post-sign", `love, ${loan.title} x`),
                loan.notes && el("span", "post-ps", `P.S. ${loan.notes}`)),
            el("div", "post-side",
                el("span", "post-stamp", initials(loan.borrower)),
                el("span", "post-mark", el("span", "", "sent"),
                    el("span", "",
                        loan.lent_on ? written(loan.lent_on) : "no date")),
                el("span", "post-address", el("span", "", "my shelf"),
                    el("span", "", (item && item.location) || "home"))),
        ];
    }

    function card(loan) {
        const over = state.faces.get(loan.id);
        const face = el("article",
            over ? "post-card post-back" : "post-card post-front",
            ...(over ? letter(loan) : picture(loan)));
        const turn = button("post-btn post-turn", "Turn it over",
            () => flip(loan));
        turn.setAttribute("aria-label", `Turn over the card: ${loan.title}`);
        const home = button("post-btn home", "Bring me home",
            () => bringHome(loan, face));
        home.setAttribute("aria-label", `Bring me home: ${loan.title}`);
        const row = el("li", "post-item", face,
            el("div", "post-buttons", turn, home),
            el("div", "post-under", titleLink(loan), links(loan)));
        row.dataset.loan = loan.id;
        if (state.writing === loan.id) {
            row.classList.add("editing");
            row.append(form);
        }
        return row;
    }

    function flip(loan) {
        state.faces.set(loan.id, !state.faces.get(loan.id));
        const old = body.querySelector(`[data-loan="${loan.id}"]`);
        const turned = card(loan);
        turned.style.cssText = old.style.cssText;
        turned.querySelector(".post-card").classList.add("turning");
        old.replaceWith(turned);
        turned.querySelector(".post-turn").focus({ preventScroll: true });
    }

    function bringHome(loan, face) {
        change(async () => {
            const stamp = el("span", "post-safe", "Home safe");
            const words = face.querySelector(".post-message");
            const said = words && words.textContent;
            face.append(stamp);
            if (words) words.textContent = HOME_LINE;
            await api(`/api/loans/${loan.id}/return`, "POST",
                { returned_on: today() }).catch((err) => {
                stamp.remove();
                if (words) words.textContent = said;
                throw err;
            });
            // Let the stamp be seen before the card moves to the old post.
            await new Promise((done) => setTimeout(done, 900));
            return [`“${loan.title}” is home.`, () => api(
                `/api/loans/${loan.id}`, "PATCH", { returned: false })];
        });
    }

    function oldPost(loan) {
        const sent = loan.lent_on ? `sent ${written(loan.lent_on)}` : "no date sent";
        const came = loan.returned_on
            ? `home ${written(loan.returned_on)}` : "came home";
        const line = el("p", "post-old-line");
        line.append(
            button("post-name", who(loan), () => showOnly(who(loan))),
            ` had it · ${sent} · ${came}`);
        const row = el("li", "", titleLink(loan), line,
            loan.notes && el("p", "post-old-note", loan.notes), links(loan));
        if (state.writing === loan.id) row.append(form);
        return row;
    }

    // ── The page ─────────────────────────────────────────────────────

    function showOnly(name) {
        state.only = name;
        state.all = false;
        render();
        root.scrollIntoView();
    }

    function tell(out) {
        if (!state.loans.length) return "nothing has left the house yet.";
        if (!out.length) return "no new post. they are all home.";
        if (out.length === 1) return "a postcard from your one thing abroad";
        return `postcards from your ${out.length} things abroad`;
    }

    function addressBook() {
        const tally = new Map();
        state.loans.forEach((loan) => {
            const entry = tally.get(who(loan)) || { out: 0, all: 0 };
            entry.all += 1;
            if (!loan.returned) entry.out += 1;
            tally.set(who(loan), entry);
        });
        const sorted = [...tally].sort((a, b) => a[0].localeCompare(b[0]));
        return el("section", "post-book",
            el("h3", "", "Address book"),
            el("ul", "", ...sorted.map(([name, n]) => {
                const row = button("", "", () => showOnly(name));
                row.append(el("span", "", name), el("span", "",
                    `${n.out ? `${n.out} away` : "all home"} · ${n.all} in all`));
                return el("li", "", row);
            })));
    }

    function render() {
        const shown = state.only
            ? state.loans.filter((l) => who(l) === state.only) : state.loans;
        const out = shown.filter((l) => !l.returned);
        const back = shown.filter((l) => l.returned);
        const editing = back.some((l) => l.id === state.writing);
        const recent = state.all || editing ? back : back.slice(0, PAGE);

        summary.textContent = tell(state.loans.filter((l) => !l.returned));
        sendButton.hidden = state.writing === "new";
        // Moving the form loses the cursor, so only move it when it has to.
        if (state.writing === "new" && !desk.contains(form)) desk.append(form);

        const parts = [];
        if (state.only) {
            parts.push(el("div", "post-account",
                el("span", "", `Cards from ${state.only}`),
                button("zine-link", "show everyone", () => showOnly(null))));
        }
        if (out.length) {
            parts.push(el("ol", "post-cards", ...out.map((loan, i) => {
                // Every other card starts with its written side up.
                if (!state.faces.has(loan.id)) {
                    state.faces.set(loan.id, i % 2 === 0);
                }
                const row = card(loan);
                row.style.setProperty("--tilt", `${TILTS[i % TILTS.length]}deg`);
                return row;
            })));
        }
        if (!state.loans.length) {
            parts.push(el("p", "post-blank",
                "Lend something and it will write home."));
        }
        if (back.length) {
            const list = el("section", "post-old",
                el("h3", "", "Old post"),
                el("ol", "", ...recent.map(oldPost)));
            if (recent.length < back.length) {
                list.append(button("zine-link",
                    `older post (${back.length - recent.length} more)`,
                    () => { state.all = true; render(); }));
            }
            parts.push(list);
        }
        if (state.loans.length && !state.only) parts.push(addressBook());
        body.replaceChildren(...parts);
        if (!state.writing) form.remove();

        names.replaceChildren(...[...new Set(state.loans.map((l) => l.borrower))]
            .filter(Boolean).sort().map((name) => {
                const option = el("option");
                option.value = name;
                return option;
            }));

        const posted = state.posted &&
            body.querySelector(`[data-loan="${state.posted}"]`);
        if (posted) {
            posted.scrollIntoView({ block: "center" });
            state.posted = null;
        }
    }

    async function refresh() {
        const ticket = ++state.ticket;
        try {
            const loans = await api("/api/loans");
            if (ticket !== state.ticket) return;
            state.loans = loans;
            if (state.only && !loans.some((l) => who(l) === state.only)) {
                state.only = null;
            }
            if (state.writing && state.writing !== "new" &&
                !loans.some((l) => l.id === state.writing)) {
                state.writing = null;
            }
            render();
        } catch (err) {
            window.Library.showToast("Couldn't fetch the post", "error");
        }
    }

    root.append(el("div", "post-page", head, desk, body));
    const { change, hideUndo } = changes(root, "zine-undo");

    window.Postcards = {
        refresh,
        close() {
            state.writing = null;
            hideUndo();
        },
    };
})();
