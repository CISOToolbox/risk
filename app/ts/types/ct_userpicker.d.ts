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
interface CtUser {
    id?: string;
    nom?: string;
    prenom?: string;
    email?: string;
    fonction?: string;
    statut?: string;
}
/** A function of the organisation: `members` are directory ids. */
interface CtFunction {
    id: string;
    nom: string;
    members?: string[];
}
interface CtUserpickerHandle {
    mode: "picker" | "input" | "none";
    getValue(): string;
    /** The value to store: a reference in refs mode, else the label. */
    getRef(): string;
    setValue(label: string): void;
}
interface CtUserpickerRenderOpts {
    id: string;
    users?: CtUser[];
    functions?: CtFunction[];
    /** The current value: a label, or (refs mode) a stored reference. */
    value?: string;
    placeholder?: string;
    refs?: boolean;
    onCreate?: ((query: string) => Promise<CtUser | null> | CtUser | null) | null;
    /** Fired with the picked user's email on selection/creation — with the
     *  reference in refs mode. Lets the picker be used inline with immediate
     *  save (e.g. _dirPicker cells). */
    onChange?: ((value: string) => void) | null;
}
/** An entry of a several-values picker. */
interface CtPickItem {
    value: string;
    label: string;
    meta?: string;
}
interface CtUserpickerMultiOpts {
    id: string;
    items: CtPickItem[];
    selected?: string[];
    placeholder?: string;
    /** Said in the dropdown when there is nothing to pick from. */
    empty?: string;
}
interface CtUserpickerMountOpts {
    slotId: string;
    pickerId?: string;
    value?: string;
    placeholder?: string;
    directoryUrl?: string;
    sourceUrl?: string | null;
    refs?: boolean;
    functionsUrl?: string;
    onCreate?: (query: string) => Promise<CtUser | null>;
}
interface CtUserpickerPromptOpts {
    query?: string;
    apiUrl?: string;
}
interface CtUserpickerApi {
    render(opts: CtUserpickerRenderOpts): string;
    renderMulti(opts: CtUserpickerMultiOpts): string;
    getValues(id: string): string[];
    mount(opts: CtUserpickerMountOpts): Promise<CtUserpickerHandle>;
    promptCreateUser(opts?: CtUserpickerPromptOpts): Promise<CtUser | null>;
    getValue(id: string): string;
    getRef(id: string): string;
    refLabel(value: string | null | undefined, users: CtUser[], functions?: CtFunction[]): string;
    setValue(id: string, label: string): void;
    setUsers(id: string, users: CtUser[]): void;
    _label(u: CtUser | null | undefined): string;
}
interface Window {
    ct_userpicker?: CtUserpickerApi;
    _ctUpFocus?: (id: string) => void;
    _ctUpSearch?: (id: string, query: string) => void;
    _ctUpPick?: (id: string, label: string, email?: string, ref?: string, ev?: Event) => void;
    _ctUpCreate?: (id: string, query: string, ev?: Event) => void;
    _ctUpAdd?: (id: string, value: string, ev?: Event) => void;
    _ctUpRemove?: (id: string, value: string) => void;
}
