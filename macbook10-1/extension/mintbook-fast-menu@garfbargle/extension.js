/**
 * Mintbook Fast Menu Focus (mintbook-fast-menu@garfbargle)
 *
 * When Cinnamon opens menu@cinnamon.org, PopupMenuManager._onMenuOpenState runs
 * before CinnamonMenuApplet._onOpenStateChanged and calls menu.actor.grab_key_focus().
 * Adding `:focus` to the root StBin.menu invalidates and restyles hundreds of
 * descendant StWidgets, and microseconds later _onOpenStateChanged moves focus to
 * searchEntry, stripping `:focus` from StBin.menu and restyling the tree a second time.
 *
 * Redirecting that initial grab_key_focus() directly to searchEntry eliminates both
 * full-tree style passes (cutting ~280-1080 style-changed events down to ~14).
 */
const AppletManager = imports.ui.appletManager;
const PopupMenu = imports.ui.popupMenu;

let _origOnMenuOpenState = null;
let _patchedActors = new Map();

function _isValidSearchEntry(applet) {
    return Boolean(
        applet
        && applet.searchEntry
        && !(applet.searchEntry.is_finalized && applet.searchEntry.is_finalized())
    );
}

function _patchMenuInstance(applet) {
    if (!applet || applet._uuid !== 'menu@cinnamon.org' || !applet.menu || !applet.menu.actor) {
        return;
    }
    const actor = applet.menu.actor;
    if (_patchedActors.has(actor)) {
        return;
    }
    const origGrab = actor.grab_key_focus;
    _patchedActors.set(actor, origGrab);
    actor.grab_key_focus = function () {
        if (applet.menu && applet.menu.isOpen && _isValidSearchEntry(applet)) {
            applet.searchEntry.grab_key_focus();
            return;
        }
        return origGrab.call(this);
    };
}

function init(_metadata) {
    // Nothing to initialize before enable().
}

function enable() {
    if (!_origOnMenuOpenState) {
        _origOnMenuOpenState = PopupMenu.PopupMenuManager.prototype._onMenuOpenState;
        PopupMenu.PopupMenuManager.prototype._onMenuOpenState = function (menu, open) {
            if (
                open
                && this._owner
                && this._owner._uuid === 'menu@cinnamon.org'
                && menu === this._owner.menu
                && menu.actor
                && _isValidSearchEntry(this._owner)
            ) {
                const actor = menu.actor;
                const origGrab = actor.grab_key_focus;
                const searchEntry = this._owner.searchEntry;
                actor.grab_key_focus = function () {
                    if (!(searchEntry.is_finalized && searchEntry.is_finalized())) {
                        searchEntry.grab_key_focus();
                        return;
                    }
                    return origGrab.call(this);
                };
                try {
                    return _origOnMenuOpenState.call(this, menu, open);
                } finally {
                    actor.grab_key_focus = origGrab;
                }
            }
            return _origOnMenuOpenState.call(this, menu, open);
        };
    }

    // Existing menu@cinnamon.org instances already bound the original _onMenuOpenState
    // callback via SignalManager when their PopupMenuManager called addMenu().
    if (typeof AppletManager.getRunningInstancesForUuid === 'function') {
        const instances = AppletManager.getRunningInstancesForUuid('menu@cinnamon.org');
        for (let i = 0; i < instances.length; i++) {
            _patchMenuInstance(instances[i]);
        }
    }
}

function disable() {
    if (_origOnMenuOpenState) {
        PopupMenu.PopupMenuManager.prototype._onMenuOpenState = _origOnMenuOpenState;
        _origOnMenuOpenState = null;
    }

    for (let [actor, origGrab] of _patchedActors.entries()) {
        try {
            if (!(actor.is_finalized && actor.is_finalized())) {
                actor.grab_key_focus = origGrab;
            }
        } catch (e) {
            // Actor already disposed during applet teardown.
        }
    }
    _patchedActors.clear();
}
