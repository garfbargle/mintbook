const Applet = imports.ui.applet;
const GLib = imports.gi.GLib;
const PopupMenu = imports.ui.popupMenu;
const Util = imports.misc.util;

class MintbookDropApplet extends Applet.IconApplet {
    constructor(metadata, orientation, panelHeight, instanceId) {
        super(orientation, panelHeight, instanceId);
        this.set_applet_icon_symbolic_name('send-to-symbolic');
        this.set_applet_tooltip('Mintdrop · Quick Share\nClick to send files or receive from phone');

        this._binDir = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin']);
        this._menuBin = GLib.build_filenamev([this._binDir, 'mintdrop-menu']);
        this._visBin = GLib.build_filenamev([this._binDir, 'mintdrop-visible']);

        this._openItem = new PopupMenu.PopupMenuItem('Open Mintdrop (Send / Receive)');
        this._openItem.connect('activate', () => this._openMenu());
        this._applet_context_menu.addMenuItem(this._openItem);

        this._visOnItem = new PopupMenu.PopupMenuItem('Receive from phone (5 min)');
        this._visOnItem.connect('activate', () => this._runVisible('on'));
        this._applet_context_menu.addMenuItem(this._visOnItem);

        this._visOffItem = new PopupMenu.PopupMenuItem('Stop phone discoverability');
        this._visOffItem.connect('activate', () => this._runVisible('off'));
        this._applet_context_menu.addMenuItem(this._visOffItem);

        this._dlItem = new PopupMenu.PopupMenuItem('Open Downloads');
        this._dlItem.connect('activate', () => {
            const dl = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
                || GLib.build_filenamev([GLib.get_home_dir(), 'Downloads']);
            Util.spawn(['xdg-open', dl]);
        });
        this._applet_context_menu.addMenuItem(this._dlItem);
    }

    _openMenu() {
        Util.spawn([this._menuBin]);
    }

    _runVisible(action) {
        try {
            Util.spawn([this._visBin, action]);
            if (action === 'on') {
                this.set_applet_tooltip('Mintdrop · Quick Share\nVisible to nearby phones (5 min)');
            } else {
                this.set_applet_tooltip('Mintdrop · Quick Share\nClick to send files or receive from phone');
            }
        } catch (e) {
            global.logError('mintbook-drop: ' + e);
        }
    }

    on_applet_clicked() {
        this._openMenu();
    }
}

function main(metadata, orientation, panelHeight, instanceId) {
    return new MintbookDropApplet(metadata, orientation, panelHeight, instanceId);
}
