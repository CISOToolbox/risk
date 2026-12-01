// -----------------------------------------------------------------------------
// Generated file - do not edit.
// It is overwritten at every release; a change made here is lost.
// See CONTRIBUTING.md.
// -----------------------------------------------------------------------------
/**
 * Directory Picker — shared component for user/personnel selection.
 *
 * Fetches the directory source setting and caches the personnel list.
 * Provides _dirPicker(fieldId, currentValue, onChangeHandler, onChangeArgs)
 * that renders either a text input (local mode) or a dropdown (pilot mode).
 *
 * Load AFTER cisotoolbox.js and the module's *_api.js.
 *
 * Ported from the module's original JavaScript implementation.
 * (identical ×5: risk, vendor, compliance, asset, access).
 */
(function () {
    "use strict";
    /** A person still with the organisation: the pickers offer only them, while
     *  the names of those who left keep resolving (FEAT-76). */
    function _dirActive(p) { return p.statut !== "inactif"; }
    var _dirSource = "local"; // "local" or "pilot"
    var _dirPeople = []; // cached personnel list
    var _dirFunctions = []; // cached functions of the organisation (FEAT-76)
    var _dirLoaded = false;
    var _dirPilotAvailable = false;
    var _dirLocalWritable = false; // module exposes a writable local personnel base
    function _dirInit() {
        fetch("api/settings/directory-source", { credentials: "same-origin" })
            .then(function (r) { return r.ok ? r.json() : { source: "local", pilot_available: false }; })
            .then(function (data) {
            _dirSource = data.source || "local";
            _dirPilotAvailable = data.pilot_available || false;
            _dirLocalWritable = data.local_writable || false;
            // Both pilot and a writable local directory have a people list to load.
            if (_dirSource === "pilot" || _dirLocalWritable)
                _dirFetchPeople();
        })
            .catch(function () { });
    }
    function _dirFetchList(url) {
        return fetch(url, { credentials: "same-origin" })
            .then(function (r) { return r.ok ? r.json() : []; })
            .then(function (list) { return Array.isArray(list) ? list : []; })
            .catch(function () { return []; });
    }
    /** People and functions; once both are in, the page is told (event
     *  `ct:directory`) so it can re-render the names its references resolve to. */
    function _dirFetchPeople() {
        Promise.all([_dirFetchList("api/directory?include_inactive=true"), _dirFetchList("api/directory/functions")]).then(function (lists) {
            _dirPeople = lists[0];
            _dirFunctions = lists[1];
            _dirLoaded = true;
            document.dispatchEvent(new CustomEvent("ct:directory"));
        });
    }
    var _dpCounter = 0;
    /**
     * Render a person picker for an inline cell. Thin adapter over the shared
     * ct_userpicker (the SAME search component used by the measure modals): it is
     * fed with the cached directory and saves the picked EMAIL immediately via the
     * app's data-change handler (onChange). Falls back to a text input when there
     * is no directory or ct_userpicker isn't loaded.
     *
     * @param currentValue - current email
     * @param handler - app save handler name (called as handler(...args, email))
     * @param argsJson - _da() encoded args for the handler
     */
    window._dirPicker = function (currentValue, handler, argsJson, refs) {
        var writable = _dirSource === "pilot" || _dirLocalWritable;
        var up = window.ct_userpicker;
        if ((!_dirPeople.length && !writable) || !up || !up.render) {
            // No directory / ct_userpicker not loaded → plain text input.
            return '<input type="text" value="' + esc(currentValue || "") + '" data-change="' + handler + '" data-args=\'' + argsJson + '\' data-pass-value style="width:100%;padding:6px 10px;border:1px solid var(--ct-line);border-radius:4px;font-size:0.85em">';
        }
        var uid = "dp" + (_dpCounter++);
        var args = JSON.parse((argsJson || "[]").replace(/&#39;/g, "'"));
        // FEAT-15 option B: identity creation is centralised in Access. "+ Create"
        // stays only for a writable LOCAL directory (standalone), not the Pilot hub.
        var canCreate = _dirLocalWritable;
        var display = refs ? (currentValue || "") : (window._dirResolve ? window._dirResolve(currentValue) : (currentValue || ""));
        return up.render({
            id: uid,
            users: _dirPeople,
            functions: refs ? _dirFunctions : [],
            refs: !!refs,
            value: display,
            placeholder: t("misc.search"),
            onCreate: canCreate
                ? function (q) { return up.promptCreateUser({ query: q, apiUrl: "api/directory" }); }
                : null,
            onChange: function (value) {
                var fn = window[handler];
                if (typeof fn === "function")
                    fn.apply(null, args.concat([value]));
            }
        });
    };
    /**
     * An owner or responsible picker (FEAT-76): _dirPicker that also offers the
     * functions of the organisation and saves a reference (`pp:<id>` for a
     * person, `fn:<id>` for a function) instead of an email.
     */
    window._dirRefPicker = function (currentValue, handler, argsJson) {
        return window._dirPicker(currentValue, handler, argsJson, true);
    };
    /**
     * Render a multi-person picker (for reviewers, etc.)
     * @param currentIds - current list of emails
     * @param addHandler - data-click handler for adding
     * @param removeHandler - data-click handler for removing
     * @returns HTML
     */
    window._dirMultiPicker = function (currentIds, addHandler, removeHandler) {
        var ids = currentIds || [];
        var h = '';
        if (_dirSource === "pilot" && _dirPeople.length) {
            // A reviewer is stored as `pp:<id>` (FEAT-76), or as the email an
            // older version wrote: both resolve to the person.
            var held = {};
            ids.forEach(function (email) {
                var p = _dirPerson(email);
                if (p && p.id)
                    held[p.id] = true;
                var label = p ? (p.prenom + " " + p.nom).trim() : window._dirResolve(email);
                if (p && p.fonction)
                    label += " (" + p.fonction + ")";
                h += '<div style="display:flex;align-items:center;gap:6px;padding:3px 0;font-size:0.85em">';
                h += '<span style="font-weight:600">' + esc(label) + '</span>';
                h += '<span style="cursor:pointer;color:var(--ct-critical);font-weight:700;margin-left:auto" data-click="' + removeHandler + '" data-args=\'' + _da(email) + '\'>&times;</span>';
                h += '</div>';
            });
            h += '<select style="margin-top:6px;padding:4px 8px;border:1px solid var(--ct-line);border-radius:4px;font-size:0.82em" data-change="' + addHandler + '" data-pass-value>';
            h += '<option value="">+ ' + esc(t("btn_add")) + '</option>';
            _dirPeople.forEach(function (p) {
                if ((p.id && held[p.id]) || ids.indexOf(p.email) >= 0 || !_dirActive(p))
                    return;
                var label = (p.prenom + " " + p.nom).trim();
                if (p.fonction)
                    label += " (" + p.fonction + ")";
                h += '<option value="' + esc(p.id ? "pp:" + p.id : p.email) + '">' + esc(label) + '</option>';
            });
            h += '</select>';
        }
        else {
            // Local mode: comma-separated text
            h += '<input type="text" value="' + esc(ids.join(", ")) + '" placeholder="' + esc(t("dir.names_placeholder")) + '" data-change="' + addHandler + '" data-pass-value style="width:100%;padding:6px 10px;border:1px solid var(--ct-line);border-radius:4px;font-size:0.85em">';
        }
        return h;
    };
    /** The person behind a stored value: `pp:<id>` or an email. */
    function _dirPerson(value) {
        var v = String(value || "");
        if (v.indexOf("pp:") === 0)
            return _dirPeople.find(function (x) { return x.id === v.slice(3); });
        return _dirPeople.find(function (x) { return !!x.email && x.email.toLowerCase() === v.toLowerCase(); });
    }
    /**
     * The name to show for a stored owner or responsible: a reference to a
     * person or a function (FEAT-76), an email of the directory, else the value
     * as is. Before the directory is loaded a reference shows "…" (the page
     * re-renders on `ct:directory`).
     */
    window._dirResolve = function (value) {
        if (!value)
            return "";
        var v = String(value);
        var isRef = v.indexOf("pp:") === 0 || v.indexOf("fn:") === 0;
        if (isRef && !_dirLoaded)
            return "…";
        var up = window.ct_userpicker;
        if (up && up.refLabel)
            return up.refLabel(v, _dirPeople, _dirFunctions);
        var p = _dirPerson(v);
        return p ? (p.prenom + " " + p.nom).trim() : v;
    };
    /** The functions of the organisation, as loaded (FEAT-76). */
    window._dirGetFunctions = function () { return _dirFunctions; };
    /**
     * Admin toggle HTML for the settings panel.
     */
    window._dirAdminToggle = function () {
        if (!_dirPilotAvailable)
            return '';
        var h = '<div style="margin:16px 0;padding:12px;background:var(--ct-canvas);border:1px solid var(--ct-line);border-radius:8px">';
        h += '<label style="font-weight:600;font-size:0.85em;display:block;margin-bottom:8px">' + esc(t("dir.source")) + '</label>';
        h += '<select data-change="_dirSetSource" data-pass-value data-pass-el style="padding:6px 10px;border:1px solid var(--ct-line);border-radius:4px;font-size:0.85em">';
        h += '<option value="local"' + (_dirSource === "local" ? ' selected' : '') + '>' + esc(t("dir.source_local")) + '</option>';
        h += '<option value="pilot"' + (_dirSource === "pilot" ? ' selected' : '') + '>' + esc(t("dir.source_pilot")) + '</option>';
        h += '</select>';
        if (_dirSource === "pilot")
            h += '<div style="font-size:0.78em;color:var(--ct-ink-2);margin-top:4px">' + esc(t("dir.pilot_count", { n: _dirPeople.filter(_dirActive).length })) + '</div>';
        h += '</div>';
        return h;
    };
    window._dirSetSource = function (val, el) {
        // Switching the source changes whom every picker of the module offers:
        // confirmed, and the select is put back when declined.
        if ((val !== "local" && val !== "pilot") || val === _dirSource
            || !confirm(t(val === "pilot" ? "dir.source_confirm_pilot" : "dir.source_confirm_local"))) {
            if (el)
                el.value = _dirSource;
            return;
        }
        fetch("api/settings/directory-source", {
            method: "PUT", credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ source: val })
        }).then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (body) {
                if (!r.ok)
                    throw new Error((body && body.detail) || ("HTTP " + r.status));
                return body;
            });
        }).then(function (data) {
            _dirSource = data.source;
            if (typeof showStatus === "function")
                showStatus(t(_dirSource === "pilot" ? "dir.source_set_pilot" : "dir.source_set_local"));
            // The owner references were carried over to the new directory on the
            // server: reload, so a save from this page does not send the old ones back.
            if (data.references_carried_over) {
                setTimeout(function () { location.reload(); }, 800);
                return;
            }
            _dirFetchPeople();
            if (typeof renderAll === "function")
                setTimeout(renderAll, 300);
            else if (typeof renderPanel === "function")
                setTimeout(renderPanel, 300);
        }).catch(function (e) {
            if (el)
                el.value = _dirSource;
            if (typeof showStatus === "function")
                showStatus(e.message, true);
        });
    };
    // ── Local functions, in the settings drawer (FEAT-76) ────────────
    // Without Pilot, a module keeps its own functions ("CISO"), held by people of
    // its local directory. In the suite they are Pilot's: no section here.
    var FN_HOLDER = "ct-dir-functions";
    function _dirPersonName(p) {
        return ((p.prenom || "") + " " + (p.nom || "")).trim() || p.email;
    }
    function _dirFunctionsList() {
        var h = _dirFunctions.length
            ? '<div class="fs-sm">' + _dirFunctions.map(function (f) {
                var names = (f.members || []).map(function (id) { var p = _dirPeople.find(function (x) { return x.id === id; }); return p ? _dirPersonName(p) : ""; })
                    .filter(Boolean).join(", ");
                return '<div class="ct-row ct-row-between ct-gap-2 ct-py-1" data-function="' + esc(f.nom) + '"><span><strong>' + esc(f.nom) + '</strong> '
                    + '<span class="ct-muted">' + esc(names || t("ct.userpicker.holders").replace("{n}", "0")) + '</span></span>'
                    + '<button class="ct-btn" data-size="xs" data-write data-click="_dirFnEdit" data-args=\'' + _da(f.id) + '\'>' + esc(t("dir.fn.edit")) + '</button></div>';
            }).join("") + '</div>'
            : '<p class="ct-muted fs-sm">' + esc(t("dir.fn.empty")) + '</p>';
        return '<p class="ct-muted fs-xs">' + esc(t("dir.fn.help")) + '</p>' + h
            + '<div class="ct-actions mt-8"><button class="ct-btn" data-write data-click="_dirFnEdit" data-args=\'' + _da("") + '\'>' + esc(t("dir.fn.add")) + '</button></div>';
    }
    window._dirFunctionsSettingsHTML = function () {
        if (_dirSource === "pilot")
            return "";
        // Saved at once by its own buttons, never by the drawer's Save.
        return '<div class="settings-section" data-settings-immediate>'
            + '<div class="settings-label">' + esc(t("dir.fn.title")) + '</div>'
            + '<div id="' + FN_HOLDER + '">' + _dirFunctionsList() + '</div></div>';
    };
    window._dirFunctionsSettingsLoad = function () {
        var holder = document.getElementById(FN_HOLDER);
        if (holder)
            holder.innerHTML = _dirFunctionsList();
    };
    function _dirFnReload() {
        return _dirFetchList("api/directory/functions").then(function (list) {
            _dirFunctions = list;
            window._dirFunctionsSettingsLoad();
            document.dispatchEvent(new CustomEvent("ct:directory"));
        });
    }
    function _dirFnSend(method, url, body) {
        return fetch(url, { method: method, credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined })
            .then(function (r) {
            if (r.ok)
                return true;
            return r.json().catch(function () { return {}; }).then(function (b) {
                showStatus(String((b && b.detail) || ("HTTP " + r.status)), true);
                return false;
            });
        });
    }
    window._dirFnEdit = function (id) {
        var f = _dirFunctions.find(function (x) { return x.id === id; }) || { id: "", nom: "", members: [], description: "" };
        var members = f.members || [];
        var body = '<div class="ct-form"><div class="ct-field"><label class="ct-label" for="dirfn-nom">' + esc(t("dir.fn.name")) + '</label>'
            + '<input type="text" class="ct-input" id="dirfn-nom" maxlength="255" value="' + esc(f.nom) + '"></div>'
            + '<div class="ct-field"><span class="ct-label">' + esc(t("dir.fn.holders")) + '</span>'
            + window.ct_userpicker.renderMulti({ id: "dirfn-members", selected: members, empty: t("dir.fn.no_people"),
                items: _dirPeople.filter(function (p) { return _dirActive(p) || members.indexOf(p.id || "") >= 0; }).map(function (p) { return { value: p.id || "", label: _dirPersonName(p), meta: p.email || "" }; }) })
            + '</div></div>';
        var buttons = [];
        if (f.id)
            buttons.push({ id: "delete", label: t("dir.fn.delete"), danger: true, result: function () { return { __delete: true }; } });
        buttons.push({ id: "cancel", label: t("btn_cancel") });
        buttons.push({ id: "save", primary: true, label: t("dir.fn.save"), result: function () {
                var nom = (document.getElementById("dirfn-nom") || { value: "" }).value.trim();
                if (!nom) {
                    showStatus(t("dir.fn.name_required"), true);
                    return false;
                }
                return { nom: nom, members: window.ct_userpicker.getValues("dirfn-members") };
            } });
        window.ct_modal.open({ title: f.id ? f.nom : t("dir.fn.add"), body: body, size: "md", buttons: buttons }).then(function (result) {
            if (!result)
                return;
            var done = result.__delete
                ? window.ct_modal.confirm({ title: t("dir.fn.delete"), message: t("dir.fn.delete_confirm").replace("{name}", f.nom), danger: true })
                    .then(function (ok) { return ok ? _dirFnSend("DELETE", "api/directory/functions/" + encodeURIComponent(f.id)) : false; })
                : (f.id ? _dirFnSend("PATCH", "api/directory/functions/" + encodeURIComponent(f.id), result) : _dirFnSend("POST", "api/directory/functions", result));
            done.then(function (ok) { if (ok)
                _dirFnReload(); });
        });
    };
    window._dirGetSource = function () { return _dirSource; };
    window._dirGetPeople = function () { return _dirPeople; };
    // Init on load
    if (document.readyState === "loading")
        document.addEventListener("DOMContentLoaded", _dirInit);
    else
        _dirInit();
})();
