// -----------------------------------------------------------------------------
// Generated file - do not edit.
// It is overwritten at every release; a change made here is lost.
// See CONTRIBUTING.md.
// -----------------------------------------------------------------------------
/**
 * ct_userpicker — Shared user assignment widget for CISO Toolbox.
 *
 * Single entry point for "pick a user or create one if missing", used
 * by every measure add/edit modal across modules.
 *
 * Public API:
 *   ct_userpicker.mount(opts)           → Promise<handle>
 *     Smart mount: detects Pilot reachability via opts.sourceUrl, then
 *     replaces opts.slotId with either a full picker (Pilot mode) or a
 *     plain text input (local mode). The browser-only edition (no backend)
 *     always gets the plain input, without any request. Returns a handle
 *     exposing a uniform getValue()/setValue() regardless of the branch.
 *
 *   ct_userpicker.render(opts)          → HTML string
 *     Low-level: emit the picker HTML + register the instance. Prefer
 *     mount() — use render() only if you need to inline the HTML.
 *
 *   ct_userpicker.promptCreateUser(opts) → Promise<user|null>
 *     Opens a ct_modal to create a user (last name*, first name*, email*, role?)
 *     then POSTs to opts.apiUrl. Handles 409 (duplicate email) by fetching
 *     the existing user and returning it. Rejects silently to null on
 *     user cancel.
 *
 *   ct_userpicker.getValue(id) / setValue(id, label) / setUsers(id, users)
 *   ct_userpicker.getRef(id)    — the value to store in `refs` mode
 *   ct_userpicker.refLabel(value, users, functions) — the name to show
 *   ct_userpicker._label(user)  — canonical label helper
 *
 * References (FEAT-76): with `refs: true` the picker also offers the
 * functions of the organisation and stores a reference, `pp:<id>` for a
 * person or `fn:<id>` for a function, read back by getRef() / onChange.
 * The name shown is resolved each time, so a person who changes their email
 * or name, or a renamed function, never leaves a stale value behind. A typed
 * text that matches nobody is stored as typed. Without `refs`, the picker
 * behaves as before (a label, the email to onChange).
 *
 * Several values (`renderMulti`): the same field and dropdown, the picked
 * values shown as tags above it, from a list the caller gives (the functions
 * of a person, the holders of a function). Picking keeps the list open to
 * pick another; read the choice with getValues(id).
 *
 * Mount opts:
 *   slotId          — id of a <div> placeholder to be replaced (required)
 *   pickerId        — unique id for the picker instance (required in Pilot mode)
 *   value           — initial selected label
 *   placeholder     — the picker's search-box placeholder (the plain field,
 *                     free text, has none)
 *   directoryUrl    — GET endpoint returning the user list (default "api/directory")
 *   sourceUrl       — GET endpoint returning {source, pilot_available}
 *                     (default "api/settings/directory-source"). Pass
 *                     null to skip detection and always render the picker
 *                     (e.g. in Pilot itself, which is the native directory).
 *   refs            — store references and offer the functions (see above)
 *   functionsUrl    — GET endpoint returning the functions, in refs mode
 *                     (default "api/directory/functions")
 *   onCreate        — callback(query) → Promise<user|null>. Enables the
 *                     "+ Create" option. Caller is responsible for the
 *                     snapshot-and-reopen pattern around promptCreateUser()
 *                     since ct_modal is a single overlay — see
 *                     ct_measure_modal for a reference implementation.
 *
 * Depends on esc(), _da() from cisotoolbox.js and ct_modal.
 */
(function () {
    "use strict";
    // pickerId → { users, value, onCreate, onChange } — registered by render()
    var _instances = {};
    var PERSON = "pp:", FUNCTION = "fn:";
    /** The name to show for a stored value: a person's current name, a
     *  function's name, a marker for a reference that no longer resolves,
     *  the person behind an older email, else the value as is. */
    function _refLabel(value, users, functions) {
        var v = String(value || "").trim();
        if (!v)
            return "";
        if (v.indexOf(FUNCTION) === 0) {
            var f = (functions || []).find(function (x) { return x.id === v.slice(FUNCTION.length); });
            return f ? f.nom : _i18n("ct.userpicker.deleted_function", "Deleted function");
        }
        if (v.indexOf(PERSON) === 0) {
            var p = (users || []).find(function (x) { return x.id === v.slice(PERSON.length); });
            return p ? _userLabel(p) : _i18n("ct.userpicker.unknown_person", "Unknown person");
        }
        var byMail = v.indexOf("@") > 0 ? (users || []).find(function (x) { return (x.email || "").toLowerCase() === v.toLowerCase(); }) : null;
        return byMail ? _userLabel(byMail) : v;
    }
    function _userLabel(u) {
        if (!u)
            return "";
        return ((u.prenom || "") + " " + (u.nom || "")).trim() || u.email || u.id || "";
    }
    function _i18n(key, fallback) {
        try {
            if (typeof t === "function") {
                var v = t(key);
                if (v && v !== key)
                    return v;
            }
        }
        catch (e) { }
        return fallback;
    }
    // ──────────────────────────────────────────────────────────────
    // Low-level render — emit HTML + register instance
    // ──────────────────────────────────────────────────────────────
    function render(opts) {
        opts = opts || {};
        var id = opts.id;
        if (!id)
            throw new Error("ct_userpicker.render: id is required");
        var users = Array.isArray(opts.users) ? opts.users : [];
        var functions = opts.refs && Array.isArray(opts.functions) ? opts.functions : [];
        var shown = opts.refs ? _refLabel(opts.value, users, functions) : (opts.value || "");
        _instances[id] = {
            users: users,
            functions: functions,
            value: shown,
            ref: opts.value || "",
            mounted: { label: shown, ref: opts.value || "" },
            refs: !!opts.refs,
            onCreate: opts.onCreate || null,
            onChange: opts.onChange || null
        };
        var ph = opts.placeholder || "";
        return ''
            + '<div class="ct-userpicker" id="' + esc(id) + '-wrap" style="position:relative">'
            + '<input type="text" id="' + esc(id) + '-search" autocomplete="off"'
            + ' value="' + esc(shown) + '"'
            + ' placeholder="' + esc(ph) + '"'
            + ' data-input="_ctUpSearch" data-args=\'' + _da(id) + '\' data-pass-value'
            + ' data-click="_ctUpFocus"  data-args=\'' + _da(id) + '\' data-stop>'
            + '<div id="' + esc(id) + '-dd" class="ct-userpicker-dd" hidden></div>'
            + '</div>';
    }
    function renderMulti(opts) {
        var id = opts.id;
        if (!id)
            throw new Error("ct_userpicker.renderMulti: id is required");
        var items = Array.isArray(opts.items) ? opts.items : [];
        var known = {};
        items.forEach(function (i) { known[i.value] = true; });
        _instances[id] = {
            users: [], functions: [], value: "", ref: "", mounted: { label: "", ref: "" }, refs: false, onCreate: null, onChange: null,
            multi: { items: items, selected: (opts.selected || []).filter(function (v) { return known[v]; }),
                empty: opts.empty || _i18n("ct.userpicker.empty", "No users") }
        };
        return ''
            + '<div class="ct-userpicker" id="' + esc(id) + '-wrap">'
            + '<div class="ct-userpicker-tags" id="' + esc(id) + '-tags">' + _tagsHtml(id) + '</div>'
            + '<input type="text" id="' + esc(id) + '-search" autocomplete="off"'
            + ' placeholder="' + esc(opts.placeholder || _i18n("ct.userpicker.search_among", "Search among {n}…").replace("{n}", String(items.length))) + '"'
            + ' data-input="_ctUpSearch" data-args=\'' + _da(id) + '\' data-pass-value'
            + ' data-click="_ctUpFocus"  data-args=\'' + _da(id) + '\' data-stop>'
            + '<div id="' + esc(id) + '-dd" class="ct-userpicker-dd" hidden></div>'
            + '</div>';
    }
    function _tagsHtml(id) {
        var m = _instances[id] && _instances[id].multi;
        if (!m)
            return "";
        if (!m.selected.length)
            return '<span class="ct-userpicker-none">' + esc(_i18n("ct.userpicker.none", "None selected")) + '</span>';
        return m.selected.map(function (v) {
            var item = m.items.find(function (i) { return i.value === v; });
            var lbl = item ? item.label : v;
            return '<span class="ct-userpicker-tag" data-value="' + esc(v) + '">' + esc(lbl)
                + '<button type="button" class="ct-userpicker-untag" aria-label="' + esc(_i18n("ct.userpicker.remove", "Remove {name}").replace("{name}", lbl)) + '"'
                + ' data-click="_ctUpRemove" data-args=\'' + _da(id, v) + '\' data-stop>×</button></span>';
        }).join("");
    }
    function _renderMultiDropdown(id, query, dd) {
        var m = _instances[id].multi;
        var q = (query || "").toLowerCase().trim();
        var h = m.items.filter(function (i) {
            return m.selected.indexOf(i.value) < 0 && (!q || (i.label + " " + (i.meta || "")).toLowerCase().indexOf(q) >= 0);
        }).map(function (i) {
            return '<div class="ct-userpicker-item" data-value="' + esc(i.value) + '" data-click="_ctUpAdd" data-args=\''
                + _da(id, i.value) + '\' data-stop data-pass-event>'
                + '<div class="fw-600">' + esc(i.label) + '</div>'
                + (i.meta ? '<div class="fs-xs text-muted">' + esc(i.meta) + '</div>' : '') + '</div>';
        }).join("");
        dd.innerHTML = h || '<div class="ct-userpicker-empty">' + esc(m.items.length ? _i18n("ct.userpicker.no_match", "No match") : m.empty) + '</div>';
        dd.hidden = false;
        _positionDropdown(id);
    }
    function _renderDropdown(id, query) {
        var inst = _instances[id];
        if (!inst)
            return;
        var dd = document.getElementById(id + "-dd");
        if (!dd)
            return;
        if (inst.multi)
            return _renderMultiDropdown(id, query, dd);
        var q = (query || "").toLowerCase().trim();
        // No slice — show every matching user. The dropdown has its own
        // max-height + scroll so very large directories stay usable.
        var matches = inst.users.filter(function (u) {
            if (u.statut === "inactif")
                return false; // kept to show their name, not offered
            if (!q)
                return true;
            var lbl = _userLabel(u).toLowerCase();
            return lbl.indexOf(q) >= 0 || (u.email || "").toLowerCase().indexOf(q) >= 0;
        });
        var h = "";
        // The functions first (refs mode): a role the organisation names
        // ("CISO") before the people who may hold it.
        inst.functions.filter(function (f) { return !q || f.nom.toLowerCase().indexOf(q) >= 0; }).forEach(function (f) {
            var n = (f.members || []).length;
            h += '<div class="ct-userpicker-item" data-function="' + esc(f.id) + '" data-click="_ctUpPick" data-args=\''
                + _da(id, f.nom, "", FUNCTION + f.id) + '\' data-stop data-pass-event>'
                + '<div class="fw-600">' + esc(f.nom) + ' <span class="ct-badge" data-tone="info">' + esc(_i18n("ct.userpicker.function", "Function")) + '</span></div>'
                + '<div class="fs-xs text-muted">' + esc(_i18n(n === 1 ? "ct.userpicker.holder_one" : "ct.userpicker.holders", "{n} holder(s)").replace("{n}", String(n))) + '</div>'
                + '</div>';
        });
        matches.forEach(function (u) {
            var lbl = _userLabel(u);
            // `data-pass-event`: the picker is mounted inside the field's
            // <label>, so a click on an item is forwarded by the label to the
            // input it labels — a second click that reopened the list right
            // after the pick. The handler cancels that default action.
            h += '<div class="ct-userpicker-item" data-click="_ctUpPick" data-args=\''
                + _da(id, lbl, u.email || "", u.id ? PERSON + u.id : (u.email || lbl)) + '\' data-stop data-pass-event>'
                + '<div style="font-weight:600">' + esc(lbl) + '</div>'
                + (u.email ? '<div style="font-size:0.75em;color:var(--ct-ink-2)">' + esc(u.email) + '</div>' : '')
                + '</div>';
        });
        // "+ Create" only when onCreate is wired AND the query doesn't
        // exactly match an existing entry.
        var exact = inst.users.some(function (u) {
            return _userLabel(u).toLowerCase() === q || (u.email || "").toLowerCase() === q;
        }) || inst.functions.some(function (f) { return f.nom.toLowerCase() === q; });
        if (inst.onCreate && q && !exact) {
            var tmpl = _i18n("ct.userpicker.create", "Create \"{q}\"");
            h += '<div class="ct-userpicker-create" data-click="_ctUpCreate" data-args=\''
                + _da(id, query) + '\' data-stop data-pass-event>'
                + '<span style="font-size:1.1em;color:var(--ct-ink);font-weight:700">+</span> '
                + esc(tmpl.replace("{q}", query))
                + '</div>';
        }
        if (!h) {
            h = '<div class="ct-userpicker-empty">'
                + esc(_i18n("ct.userpicker.empty", "No users"))
                + '</div>';
        }
        dd.innerHTML = h;
        dd.hidden = false;
        _positionDropdown(id);
    }
    // Position the dropdown as an overlay-floating panel so it can escape
    // parent containers with overflow:auto (e.g. the measure modal body).
    // Uses position:fixed + coords computed from the search input's
    // bounding rect. Called on render, on window scroll, and on resize.
    function _positionDropdown(id) {
        var inp = document.getElementById(id + "-search");
        var dd = document.getElementById(id + "-dd");
        if (!inp || !dd || dd.hidden)
            return;
        var rect = inp.getBoundingClientRect();
        dd.style.position = "fixed";
        dd.style.left = rect.left + "px";
        dd.style.top = (rect.bottom + 2) + "px";
        dd.style.width = rect.width + "px";
        // Clamp height to the available space below the input; if it
        // wouldn't fit below, flip above.
        var spaceBelow = window.innerHeight - rect.bottom - 16;
        var spaceAbove = rect.top - 16;
        if (spaceBelow < 200 && spaceAbove > spaceBelow) {
            // Flip above: anchor the dropdown's BOTTOM to the input top so a
            // short list hugs the input — anchoring the top at (rect.top -
            // maxHeight) left short lists floating at the top of the window.
            dd.style.top = "auto";
            dd.style.bottom = (window.innerHeight - rect.top + 2) + "px";
            dd.style.maxHeight = Math.min(400, spaceAbove) + "px";
        }
        else {
            dd.style.bottom = "auto";
            dd.style.maxHeight = Math.min(400, spaceBelow) + "px";
        }
    }
    // Re-position any open dropdown on viewport change so it stays anchored
    // to its input (useful when the modal scrolls or the window resizes).
    window.addEventListener("scroll", function () {
        for (var id in _instances)
            _positionDropdown(id);
    }, true);
    window.addEventListener("resize", function () {
        for (var id in _instances)
            _positionDropdown(id);
    });
    // Close every open dropdown when the click is outside any picker wrap.
    document.addEventListener("click", function (e) {
        // A pick in a several-values list redraws it: the item clicked is gone
        // from the page by now, and is no click outside.
        if (e.target instanceof Node && !document.contains(e.target))
            return;
        for (var id in _instances) {
            var wrap = document.getElementById(id + "-wrap");
            if (wrap && wrap.contains(e.target))
                return;
        }
        for (var id2 in _instances) {
            var dd = document.getElementById(id2 + "-dd");
            if (dd)
                dd.hidden = true;
        }
    });
    // Event dispatchers (CSP-safe) ───────────────────────────────
    window._ctUpFocus = function (id) {
        var inp = document.getElementById(id + "-search");
        _renderDropdown(id, inp ? inp.value : "");
    };
    window._ctUpSearch = function (id, query) {
        var inst = _instances[id];
        // On free input the "value" is the typed query — will be kept
        // if the user confirms without clicking an item (useful in
        // standalone / local mode where there's no directory to pick
        // from and the typed string IS the answer).
        if (inst && !inst.multi) {
            inst.value = inst.ref = (query || "").trim();
            // Typed back to the name it opened with: still that reference.
            if (inst.refs && inst.mounted.label && inst.value === inst.mounted.label)
                inst.ref = inst.mounted.ref;
        }
        _renderDropdown(id, query || "");
    };
    window._ctUpPick = function (id, label, email, ref, ev) {
        // The field's <label> would forward this click to the search input and
        // reopen the list we are about to close.
        if (ev && typeof ev.preventDefault === "function")
            ev.preventDefault();
        var inst = _instances[id];
        if (!inst)
            return;
        inst.value = label;
        inst.ref = ref || email || label;
        var inp = document.getElementById(id + "-search");
        if (inp)
            inp.value = label;
        var dd = document.getElementById(id + "-dd");
        if (dd)
            dd.hidden = true;
        // Inline usage (e.g. _dirPicker cells): emit the selected email (the
        // reference in refs mode) so the caller can save immediately. Modal
        // callers don't pass onChange.
        if (inst.onChange)
            inst.onChange(inst.refs ? inst.ref : (email || ""));
    };
    // Several values: a pick joins the tags, the search empties and the list
    // stays open for the next one.
    window._ctUpAdd = function (id, value, ev) {
        if (ev && typeof ev.preventDefault === "function")
            ev.preventDefault();
        var m = _instances[id] && _instances[id].multi;
        if (!m)
            return;
        if (m.selected.indexOf(value) < 0)
            m.selected.push(value);
        var tags = document.getElementById(id + "-tags");
        if (tags)
            tags.innerHTML = _tagsHtml(id);
        var inp = document.getElementById(id + "-search");
        if (inp) {
            inp.value = "";
            inp.focus();
        }
        _renderDropdown(id, "");
    };
    window._ctUpRemove = function (id, value) {
        var m = _instances[id] && _instances[id].multi;
        if (!m)
            return;
        m.selected = m.selected.filter(function (v) { return v !== value; });
        var tags = document.getElementById(id + "-tags");
        if (tags)
            tags.innerHTML = _tagsHtml(id);
        var dd = document.getElementById(id + "-dd");
        if (dd && !dd.hidden) {
            var inp = document.getElementById(id + "-search");
            _renderDropdown(id, inp ? inp.value : "");
        }
    };
    window._ctUpCreate = function (id, query, ev) {
        if (ev && typeof ev.preventDefault === "function")
            ev.preventDefault();
        var inst = _instances[id];
        if (!inst || !inst.onCreate)
            return;
        var dd = document.getElementById(id + "-dd");
        if (dd)
            dd.hidden = true;
        Promise.resolve(inst.onCreate(query)).then(function (created) {
            // onCreate's promise resolves with the created user OR null
            // if cancelled. The caller's onCreateReopen is responsible
            // for re-opening its parent modal — here we only sync the
            // instance state so that if it survives (e.g. onCreate did
            // not close the surrounding modal) the picker reflects the
            // selection.
            if (!created)
                return;
            inst.users.push(created);
            var lbl = _userLabel(created);
            inst.value = lbl;
            inst.ref = created.id ? PERSON + created.id : (created.email || lbl);
            var inp = document.getElementById(id + "-search");
            if (inp)
                inp.value = lbl;
            if (inst.onChange)
                inst.onChange(inst.refs ? inst.ref : (created.email || ""));
        }).catch(function (e) {
            if (typeof showStatus === "function")
                showStatus(e.message || _i18n("misc.error", "Error"), true);
        });
    };
    // ──────────────────────────────────────────────────────────────
    // Smart mount — swap slot with picker or plain input
    // ──────────────────────────────────────────────────────────────
    function _pickerHandle(pickerId) {
        return {
            mode: "picker",
            getValue: function () {
                var inst = _instances[pickerId];
                return inst ? inst.value : "";
            },
            getRef: function () {
                var inst = _instances[pickerId];
                return inst ? (inst.refs ? inst.ref : inst.value) : "";
            },
            setValue: function (label) {
                var inst = _instances[pickerId];
                if (inst)
                    inst.value = label;
                var inp = document.getElementById(pickerId + "-search");
                if (inp)
                    inp.value = label;
            }
        };
    }
    function _plainHandle(inputId) {
        return {
            mode: "input",
            getValue: function () {
                var el = document.getElementById(inputId);
                return el ? el.value : "";
            },
            getRef: function () {
                var el = document.getElementById(inputId);
                return el ? el.value : "";
            },
            setValue: function (val) {
                var el = document.getElementById(inputId);
                if (el)
                    el.value = val || "";
            }
        };
    }
    function _mountPicker(opts, users, functions) {
        var pickerId = opts.pickerId || "ct-userpicker";
        var slot = document.getElementById(opts.slotId);
        if (!slot) {
            // No slot — nothing to mount. Return a static handle so the
            // caller's getValue() stays safe.
            return { mode: "none", getValue: function () { return opts.value || ""; }, getRef: function () { return opts.value || ""; }, setValue: function () { } };
        }
        slot.outerHTML = render({
            id: pickerId,
            value: opts.value || "",
            placeholder: opts.placeholder || "",
            users: users || [],
            functions: functions || [],
            refs: !!opts.refs,
            onCreate: typeof opts.onCreate === "function" ? opts.onCreate : null
        });
        return _pickerHandle(pickerId);
    }
    function _mountPlain(opts) {
        var slot = document.getElementById(opts.slotId);
        if (!slot)
            return { mode: "none", getValue: function () { return opts.value || ""; }, getRef: function () { return opts.value || ""; }, setValue: function () { } };
        var inputId = (opts.pickerId || "ct-userpicker") + "-plain";
        slot.outerHTML = '<input type="text" id="' + esc(inputId) + '"'
            + ' autocomplete="off" class="ct-userpicker-plain"'
            + ' value="' + esc(opts.value || "") + '">';
        return _plainHandle(inputId);
    }
    function mount(opts) {
        opts = opts || {};
        // The browser-only edition has no backend, hence no directory: a free
        // text field, without asking a server that does not exist.
        if (((window.CT_CONFIG || {}).edition || "opensource") === "opensource") {
            return Promise.resolve(_mountPlain(opts));
        }
        var directoryUrl = opts.directoryUrl || "api/directory";
        var sourceUrl = opts.sourceUrl === null
            ? null
            : (opts.sourceUrl || "api/settings/directory-source");
        function fetchList(url) {
            return fetch(url, { credentials: "same-origin" })
                .then(function (r) { return r.ok ? r.json() : []; })
                .catch(function () { return []; });
        }
        function mountWith(o) {
            return Promise.all([
                // the people who left too in refs mode, so a reference to one still shows the name
                fetchList(o.refs ? directoryUrl + (directoryUrl.indexOf("?") >= 0 ? "&" : "?") + "include_inactive=true" : directoryUrl),
                o.refs ? fetchList(o.functionsUrl || "api/directory/functions") : Promise.resolve([])
            ]).then(function (lists) { return _mountPicker(o, lists[0], lists[1]); });
        }
        if (sourceUrl === null) {
            return mountWith(opts);
        }
        return fetch(sourceUrl, { credentials: "same-origin" })
            .then(function (r) { return r.ok ? r.json() : { pilot_available: false }; })
            .catch(function () { return { pilot_available: false }; })
            .then(function (meta) {
            // Picker only makes sense when there's a writable directory
            // behind the proxy: the Pilot central directory (source=pilot)
            // OR the module's own local personnel base (local_writable, the
            // standalone case). Otherwise fall back to a plain text input.
            var effective = (meta && meta.source) || "local";
            if (effective === "pilot" || (meta && meta.local_writable)) {
                // FEAT-15 Lot 5: when the directory is the central Pilot hub,
                // identities are owned by Access (the source). Consuming
                // modules may search/select but NOT create here — drop the
                // "+ Create" affordance. Local-writable directories keep it.
                var mountOpts = effective === "pilot"
                    ? Object.assign({}, opts, { onCreate: undefined })
                    : opts;
                return mountWith(mountOpts);
            }
            return _mountPlain(opts);
        });
    }
    // ──────────────────────────────────────────────────────────────
    // User creation modal (last name*, first name*, email*, role?)
    // ──────────────────────────────────────────────────────────────
    function promptCreateUser(opts) {
        opts = opts || {};
        var query = (opts.query || "").trim();
        var apiUrl = opts.apiUrl || "api/directory";
        // Pre-fill: if query looks like an email → email; else split
        // "first-name last-name" into prenom+nom.
        var prefEmail = "", prefNom = "", prefPrenom = "";
        if (query.indexOf("@") > 0) {
            prefEmail = query;
        }
        else if (query) {
            var parts = query.split(/\s+/);
            prefPrenom = parts.shift() || "";
            prefNom = parts.join(" ");
        }
        var body = ''
            + '<div class="ct-measure-form">'
            + '<div class="ct-measure-form__row">'
            + '<label>' + esc(_i18n("ct.userpicker.prenom", "First name")) + ' *'
            + '<input type="text" id="ctup-prenom" value="' + esc(prefPrenom) + '">'
            + '</label>'
            + '<label>' + esc(_i18n("ct.userpicker.nom", "Last name")) + ' *'
            + '<input type="text" id="ctup-nom" value="' + esc(prefNom) + '">'
            + '</label>'
            + '</div>'
            + '<label>' + esc(_i18n("ct.userpicker.email", "Email")) + ' *'
            + '<input type="email" id="ctup-email" value="' + esc(prefEmail) + '" placeholder="name@example.com">'
            + '</label>'
            + '<label>' + esc(_i18n("ct.userpicker.fonction", "Job title"))
            + '<input type="text" id="ctup-fonction">'
            + '</label>'
            + '</div>';
        return window.ct_modal.open({
            title: _i18n("ct.userpicker.new_title", "New user"),
            body: body,
            size: "md",
            onOpen: function () {
                var target = prefEmail ? "ctup-prenom" : (prefPrenom ? "ctup-nom" : "ctup-prenom");
                var el = document.getElementById(target);
                if (el) {
                    try {
                        el.focus();
                        el.select();
                    }
                    catch (e) { }
                }
            },
            buttons: [
                { id: "cancel", label: _i18n("btn_cancel", "Cancel") },
                { id: "save", primary: true,
                    label: _i18n("ct.userpicker.create_btn", "Create the user"),
                    result: function () {
                        var prenom = ((document.getElementById("ctup-prenom") || {}).value || "").trim();
                        var nom = ((document.getElementById("ctup-nom") || {}).value || "").trim();
                        var email = ((document.getElementById("ctup-email") || {}).value || "").trim();
                        var fonction = ((document.getElementById("ctup-fonction") || {}).value || "").trim();
                        if (!email || email.indexOf("@") < 1) {
                            if (typeof showStatus === "function")
                                showStatus(_i18n("ct.userpicker.email_required", "A valid email is required"), true);
                            return false;
                        }
                        if (!nom && !prenom) {
                            if (typeof showStatus === "function")
                                showStatus(_i18n("ct.userpicker.name_required", "A first or last name is required"), true);
                            return false;
                        }
                        return { email: email, nom: nom, prenom: prenom, fonction: fonction };
                    } }
            ]
        }).then(function (result) {
            if (!result)
                return null;
            var formData = result;
            return fetch(apiUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(formData)
            }).then(function (resp) {
                if (resp.status === 409) {
                    // Duplicate email — fetch existing and return it so
                    // the caller still gets a usable user object.
                    return fetch(apiUrl, { credentials: "same-origin" })
                        .then(function (r) { return r.ok ? r.json() : []; })
                        .then(function (all) {
                        var existing = (all || []).find(function (p) {
                            return (p.email || "").toLowerCase() === formData.email.toLowerCase();
                        });
                        if (typeof showStatus === "function") {
                            showStatus(_i18n("ct.userpicker.email_exists", "This email already exists: {email}").replace("{email}", formData.email));
                        }
                        return existing || null;
                    });
                }
                if (!resp.ok)
                    throw new Error("HTTP " + resp.status);
                return resp.json();
            }).catch(function (e) {
                if (typeof showStatus === "function")
                    showStatus(_i18n("ct.userpicker.create_error", "Could not create the user: {msg}")
                        .replace("{msg}", e.message || e), true);
                return null;
            });
        });
    }
    // ──────────────────────────────────────────────────────────────
    // Public API
    // ──────────────────────────────────────────────────────────────
    window.ct_userpicker = {
        render: render,
        renderMulti: renderMulti,
        getValues: function (id) {
            var m = _instances[id] && _instances[id].multi;
            return m ? m.selected.slice() : [];
        },
        mount: mount,
        promptCreateUser: promptCreateUser,
        getValue: function (id) {
            var inst = _instances[id];
            return inst ? inst.value : "";
        },
        getRef: function (id) {
            var inst = _instances[id];
            return inst ? (inst.refs ? inst.ref : inst.value) : "";
        },
        refLabel: _refLabel,
        setValue: function (id, label) {
            var inst = _instances[id];
            if (inst)
                inst.value = label;
            var inp = document.getElementById(id + "-search");
            if (inp)
                inp.value = label;
        },
        setUsers: function (id, users) {
            var inst = _instances[id];
            if (inst)
                inst.users = Array.isArray(users) ? users : [];
        },
        _label: _userLabel
    };
})();
