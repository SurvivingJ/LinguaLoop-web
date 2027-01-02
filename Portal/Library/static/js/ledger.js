// The Ledger tab: everything lent out and everything that has come back, kept
// like an old lending library's register. The loans come from /api/loans.
(function () {
    "use strict";

    const { el, button, image, api, plain, changes } = window.UI;
    const root = document.getElementById("ledger-section");

    const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "June", "July", "Aug",
        "Sept", "Oct", "Nov", "Dec"];
    const LONG_MONTHS = ["January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December"];
    const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven",
        "eight", "nine", "ten", "eleven", "twelve"];
    const FORMS = { book: "Book", movie: "Film", tv: "Series", music: "Record" };
    const LONG_ABROAD = 180;    // days before a loan earns a note in the margin
    const PAGE = 12;            // returned entries shown before "turn back"
    const CHOICES = 6;          // items offered while choosing what to lend

    const state = {
        loans: [],
        only: null,             // one borrower's account, or everybody's
        all: false,             // every returned entry
        writing: null,          // "new", the id of a loan being amended, or null
        chosen: null,           // the item a new entry is about
        before: {},             // what an amended entry's fields first held
        ticket: 0,              // only the newest load may draw
    };

    // ── Words and dates ──────────────────────────────────────────────

    const inWords = (n) => (n < WORDS.length ? WORDS[n] : String(n));
    const capital = (text) => text[0].toUpperCase() + text.slice(1);
    const who = (loan) => loan.borrower || "someone";
    const two = (n) => String(n).padStart(2, "0");

    function today() {
        const now = new Date();
        return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
    }

    // "2026", "2026-03" or "2026-03-04" as ["4 Mar", "2026"].
    function dateParts(value) {
        const [year, month, day] = value.split("-");
        if (!month) return ["", year];
        return [`${day ? Number(day) + " " : ""}${MONTHS[month - 1]}`, year];
    }

    const written = (value) => dateParts(value).filter(Boolean).join(" ");

    function daysOut(lentOn) {
        if (lentOn.length < 10) return null;    // only part of the date is known
        const days = Math.round(
            (Date.parse(today()) - Date.parse(lentOn)) / 86400000);
        return days < 0 ? null : days;
    }

    // The latest day a part-known date could mean.
    function latest(date) {
        if (date.length === 4) return `${date}-12-31`;
        if (date.length === 7) return `${date}-28`;
        return date;
    }

    function age(days) {
        const span = (n, noun) =>
            [inWords(n), n === 1 ? noun : noun + "s"];
        if (days === null) return ["—", ""];
        if (days === 0) return ["to-", "day"];
        if (days < 14) return span(days, "day");
        if (days < 61) return span(Math.round(days / 7), "week");
        if (days < 365) return span(Math.round(days / 30.4), "month");
        const years = Math.floor(days / 365);
        return [years === 1 ? "over a" : `over ${inWords(years)}`,
            years === 1 ? "year" : "years"];
    }

    // ── The head of the page ─────────────────────────────────────────

    const plate = el("header", "ledger-plate",
        el("h2", "", "The Lending Register"),
        el("p", "", "of books, discs & other effects gone abroad"));
    const summary = el("p", "ledger-summary");
    const openButton = button("ledger-enter", "Enter a new loan",
        () => write("new"));
    const head = el("div", "ledger-head", summary, openButton);
    const body = el("div", "ledger-body");

    // ── Writing an entry ─────────────────────────────────────────────
    // One form for the life of the page, so a redraw never loses what has
    // been typed. It sits under the button for a new loan, or inside the
    // entry being amended.

    function field(label, id, type) {
        const input = el("input");
        input.id = id;
        input.type = type || "text";
        input.autocomplete = "off";
        const caption = el("label", "", label);
        caption.htmlFor = id;
        return { input, row: el("div", "ledger-field", caption, input) };
    }

    const what = field("What is going", "ledger-what", "search");
    what.input.placeholder = "title or author…";
    const choices = el("div", "ledger-choices");
    const chosen = el("div", "ledger-chosen");
    what.row.append(choices, chosen);
    const borrower = field("Lent to", "ledger-to");
    borrower.input.maxLength = 200;
    const names = el("datalist");
    names.id = "ledger-names";
    borrower.input.setAttribute("list", names.id);
    const lentOn = field("On the", "ledger-lent", "date");
    const returnedOn = field("Came back", "ledger-returned", "date");
    const remarks = field("Remarks", "ledger-remarks");
    remarks.input.maxLength = 1000;
    remarks.input.placeholder = "condition, occasion, promises made…";

    const kept = [lentOn, returnedOn].map(({ row }) => {
        const note = el("small", "ledger-kept");
        row.append(note);
        return note;
    });

    const formTitle = el("h3", "");
    const save = el("button", "ledger-save");
    save.type = "submit";
    const form = el("form", "ledger-form",
        formTitle, what.row, borrower.row, names, lentOn.row, returnedOn.row,
        remarks.row,
        el("div", "ledger-form-foot", save,
            button("ledger-link", "never mind", () => write(null))));
    form.addEventListener("submit", (e) => {
        e.preventDefault();
        if (state.writing === "new") enter();
        else amend(state.writing);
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
            const row = button("ledger-choice", "", () => choose(item));
            row.append(el("span", "", item.title),
                el("small", "", particulars(item)));
            return row;
        }));
        if (found.length > CHOICES) {
            choices.append(el("small", "ledger-more",
                `${found.length - CHOICES} more; keep writing`));
        } else if (wanted && !found.length) {
            choices.append(el("small", "ledger-more",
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
            button("ledger-link", "another", () => choose(null)));
    }

    // Open the form for a new loan or an existing entry, or put it away.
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
        formTitle.textContent = loan ? `Amend: ${loan.title}` : "A new entry";
        save.textContent = loan ? "Amend the entry" : "Enter in the register";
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

    function enter() {
        const item = state.chosen;
        const name = borrower.input.value.trim();
        if (!item) {
            window.Library.showToast("Choose what is being lent", "error");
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
            return [`Entered: “${item.title}”, to ${name}.`,
                () => api(`/api/loans/${now.loan_id}`, "DELETE")];
        });
    }

    function amend(id) {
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

    // ── The entries ──────────────────────────────────────────────────

    function title(loan) {
        const item = window.Library.items().find((i) => i.id === loan.item_id);
        return button("ledger-title", loan.title, () => {
            if (item) window.Library.showDetail(item);
        });
    }

    function acts(loan) {
        const amendLink = button("ledger-link", "amend",
            () => write(loan.id));
        amendLink.setAttribute("aria-label", `amend: ${loan.title}`);
        const strike = button("ledger-link", "strike out", () => {
            if (!window.confirm(`Strike “${loan.title}” from the register? ` +
                "The entry is removed for good.")) return;
            change(async () => { await api(`/api/loans/${loan.id}`, "DELETE"); });
        });
        strike.setAttribute("aria-label", `strike out: ${loan.title}`);
        return el("span", "ledger-links", amendLink, strike);
    }

    function datePlate(value, className) {
        if (!value) return el("span", className, "undated");
        const [day, year] = dateParts(value);
        return el("span", className,
            el("span", "", day || year), day && el("span", "", year));
    }

    // A small print of the cover, pasted beside the entry.
    function coverPrint(loan) {
        const item = window.Library.items().find((i) => i.id === loan.item_id);
        const src = item ? item.cover_data || item.cover_url : loan.cover_url;
        if (!src) return null;
        return el("span", "ledger-print",
            image(src, "", () => el("span", "")));
    }

    function account(loan, before, after) {
        const line = el("p", "ledger-who", before);
        line.append(button("ledger-name", who(loan),
            () => showOnly(who(loan))), after);
        return line;
    }

    function outEntry(loan) {
        const days = daysOut(loan.lent_on);
        const [number, unit] = age(days);
        const back = button("ledger-back", "Stamp returned",
            () => stampReturned(loan, row));
        back.setAttribute("aria-label", `Stamp returned: ${loan.title}`);
        const row = el("li", "ledger-entry out",
            el("div", "ledger-when",
                datePlate(loan.lent_on, "ledger-datestamp"), coverPrint(loan)),
            el("div", "ledger-what",
                title(loan),
                el("p", "ledger-sub", particulars(loan)),
                account(loan, "lent to ", ""),
                loan.notes && el("p", "ledger-remark", loan.notes),
                el("div", "ledger-acts", back, acts(loan))),
            el("div", "ledger-age",
                el("b", "", number), el("span", "", unit),
                daysOut(latest(loan.lent_on)) >= LONG_ABROAD &&
                    el("em", "", "long abroad")));
        if (state.writing === loan.id) row.append(form);
        return row;
    }

    function backEntry(loan) {
        const returned = loan.returned_on
            ? `came back ${written(loan.returned_on)}` : "came back";
        const row = el("li", "ledger-entry back",
            el("div", "ledger-when", datePlate(loan.lent_on, "ledger-date")),
            el("div", "ledger-what",
                title(loan),
                el("p", "ledger-sub", particulars(loan)),
                account(loan, "", " had it; " + returned),
                loan.notes && el("p", "ledger-remark", loan.notes),
                el("div", "ledger-acts", acts(loan))),
            el("div", "ledger-age",
                el("span", "ledger-returned", "Returned")));
        if (state.writing === loan.id) row.append(form);
        return row;
    }

    function stampReturned(loan, row) {
        change(async () => {
            const stamp = el("span", "ledger-thump", "Returned",
                el("small", "", written(today())));
            row.append(stamp);
            const still = window.matchMedia(
                "(prefers-reduced-motion: reduce)").matches;
            await api(`/api/loans/${loan.id}/return`, "POST",
                { returned_on: today() }).catch((err) => {
                stamp.remove();
                throw err;
            });
            // Let the stamp be seen before the entry moves down the page.
            await new Promise((done) => setTimeout(done, still ? 0 : 650));
            return [`“${loan.title}” is home.`, () => api(
                `/api/loans/${loan.id}`, "PATCH", { returned: false })];
        });
    }

    // ── The page ─────────────────────────────────────────────────────

    function showOnly(name) {
        state.only = name;
        state.all = false;
        render();
        root.scrollIntoView();
    }

    function ledger(heading, columns, rows) {
        return el("section", "ledger-list",
            el("h3", "ledger-heading", heading),
            el("div", "ledger-columns",
                ...columns.map((name) => el("span", "", name))),
            el("ol", "", ...rows));
    }

    function tell(out) {
        if (!state.loans.length) {
            return "No loans have yet been entered.";
        }
        if (!out.length) {
            return "Nothing is abroad. Every shelf is accounted for.";
        }
        const eldest = out.map((l) => l.lent_on).filter(Boolean).sort()[0];
        const things = out.length === 1 ? "thing is" : "things are";
        let text = `${capital(inWords(out.length))} ${things} presently abroad`;
        if (eldest) {
            const [year, month] = eldest.split("-");
            const since = month ? `${LONG_MONTHS[month - 1]} ${year}` : year;
            text += out.length === 1
                ? `, since ${since}` : `, the eldest since ${since}`;
        }
        return text + ".";
    }

    // Who has had what, from the back of the book.
    function borrowers() {
        const tally = new Map();
        state.loans.forEach((loan) => {
            const entry = tally.get(who(loan)) || { out: 0, all: 0 };
            entry.all += 1;
            if (!loan.returned) entry.out += 1;
            tally.set(who(loan), entry);
        });
        const sorted = [...tally].sort((a, b) => a[0].localeCompare(b[0]));
        return el("section", "ledger-index",
            el("h3", "ledger-heading", "Index of Borrowers"),
            el("ul", "", ...sorted.map(([name, n]) => {
                const row = button("", "", () => showOnly(name));
                row.append(el("span", "ledger-index-name", name),
                    el("span", "ledger-leader"),
                    el("span", "", (n.out ? `${inWords(n.out)} out` : "all home")
                        + `, ${inWords(n.all)} in all`));
                return el("li", "", row);
            })));
    }

    function render() {
        const shown = state.only
            ? state.loans.filter((l) => who(l) === state.only) : state.loans;
        const out = shown.filter((l) => !l.returned);
        const back = shown.filter((l) => l.returned);
        const amending = shown.some((l) => l.id === state.writing);
        const turned = state.all || amending ? back : back.slice(0, PAGE);

        summary.textContent = tell(state.loans.filter((l) => !l.returned));
        openButton.hidden = state.writing === "new";
        // Moving the form loses the cursor, so only move it when it has to.
        if (state.writing === "new" && !head.contains(form)) head.append(form);

        const parts = [];
        if (state.only) {
            parts.push(el("div", "ledger-account",
                el("p", "", "The account of ", el("b", "", state.only)),
                button("ledger-link", "show everyone",
                    () => showOnly(null))));
        }
        if (out.length) {
            parts.push(ledger("Presently Abroad", ["Lent", "Particulars", "Gone"],
                out.map(outEntry)));
        }
        if (back.length) {
            const list = ledger("Come Home", ["Lent", "Particulars", ""],
                turned.map(backEntry));
            if (turned.length < back.length) {
                list.append(button("ledger-link ledger-turn",
                    `turn back the pages (${back.length - turned.length} more)`,
                    () => { state.all = true; render(); }));
            }
            parts.push(list);
        }
        if (!state.loans.length) {
            parts.push(el("div", "ledger-blank"));
        } else if (!state.only) {
            parts.push(borrowers());
        }
        body.replaceChildren(...parts);
        if (!state.writing) form.remove();

        names.replaceChildren(...[...new Set(state.loans.map((l) => l.borrower))]
            .filter(Boolean).sort().map((name) => {
                const option = el("option");
                option.value = name;
                return option;
            }));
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
            window.Library.showToast("Couldn't open the ledger", "error");
        }
    }

    root.append(el("div", "ledger-book", plate,
        el("div", "ledger-page", head, body)));
    const { change, hideUndo } = changes(root, "ledger-undo");

    window.Ledger = {
        refresh,
        close() {
            state.writing = null;
            hideUndo();
        },
    };
})();
