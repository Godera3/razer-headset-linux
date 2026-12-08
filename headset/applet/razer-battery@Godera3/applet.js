const Applet = imports.ui.applet;
const GLib = imports.gi.GLib;
const Clutter = imports.gi.Clutter;
const Gio = imports.gi.Gio;
const Mainloop = imports.mainloop;
const PopupMenu = imports.ui.popupMenu;
const Settings = imports.ui.settings;
const Util = imports.misc.util;
const Notify = imports.gi.Notify;

const UUID = "razer-battery@Godera3";
let APPLET_DIR = "";

function RazerBatteryApplet(orientation, panel_height, instance_id) {
    this._init(orientation, panel_height, instance_id);
}

RazerBatteryApplet.prototype = {
    __proto__: Applet.TextIconApplet.prototype,

    _init: function(orientation, panel_height, instance_id) {
        Applet.TextIconApplet.prototype._init.call(this, orientation, panel_height, instance_id);

        this.instanceId = instance_id;
        this.settings = new Settings.AppletSettings(this, UUID, instance_id);
        this.settings.bindProperty(Settings.BindingDirection.IN, "poll-interval", "pollInterval", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "low-threshold", "lowThreshold", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "medium-threshold", "mediumThreshold", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "show-percentage", "showPercentage", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "show-charging-icon", "showChargingIcon", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "device-vid", "deviceVid", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "device-pid", "devicePid", this._onSettingsChanged, null);

        this.settings.bindProperty(Settings.BindingDirection.IN, "enable-notifications", "enableNotifications", this._onSettingsChanged, null);
        this.settings.bindProperty(Settings.BindingDirection.IN, "notification-thresholds", "notificationThresholds", this._onSettingsChanged, null);

        this._lastBatteryLevel = -1;
        this._notificationSent = new Set();

        this.menuManager = new PopupMenu.PopupMenuManager(this);
        this.menu = new Applet.AppletPopupMenu(this, orientation);
        this.menuManager.addMenu(this.menu);

        this._buildMenu();
        this._updateIconAndLabel("--%", false, false, 1);
        this.set_applet_tooltip(_("Razer Barracuda\nDisconnected"));

        this._updateBattery();
    },

    _buildMenu: function() {
        this.menu.removeAll();

        this._deviceLabel = new PopupMenu.PopupMenuItem(_("Razer Barracuda"), { reactive: false });
        this._deviceLabel.label.set_style("font-weight: bold; font-size: 1.1em;");
        this.menu.addMenuItem(this._deviceLabel);

        this._batteryLabel = new PopupMenu.PopupMenuItem(_("Battery: --%"), { reactive: false });
        this.menu.addMenuItem(this._batteryLabel);

        this._statusLabel = new PopupMenu.PopupMenuItem(_("Status: Unknown"), { reactive: false });
        this.menu.addMenuItem(this._statusLabel);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._refreshItem = new PopupMenu.PopupMenuItem(_("Refresh Now"));
        this._refreshItem.connect('activate', () => {
            this._batteryBasePath = null;  // Force re-discovery
            this._updateBattery();
        });
        this.menu.addMenuItem(this._refreshItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._settingsItem = new PopupMenu.PopupMenuItem(_("Settings"));
        this._settingsItem.connect('activate', () => this._openSettings());
        this.menu.addMenuItem(this._settingsItem);
    },

    _onSettingsChanged: function() {
        if (this._timeout) {
            Mainloop.source_remove(this._timeout);
        }
        this._updateBattery();
    },

    _openSettings: function() {
        try {
            Util.spawnCommandLine("xlet-settings applet razer-battery@Godera3 -i " + this.instanceId + " -t 0");
        } catch (e) {
            global.logError("Razer Battery: Failed to open settings: " + e);
        }
    },

    _updateBattery: function() {
        if (this._timeout) {
            Mainloop.source_remove(this._timeout);
            this._timeout = null;
        }

        let scriptPath = APPLET_DIR + "/cli/barracuda.py";
        let argv = ["/usr/bin/python3", scriptPath, "battery", "--json"];

        try {
            let [ok, pid, stdin_fd, stdout_fd, stderr_fd] = GLib.spawn_async_with_pipes(
                null, argv, null, GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.DO_NOT_REAP_CHILD, null
            );

            if (!ok) {
                throw new Error("Failed to spawn battery check process");
            }

            let stdout = new Gio.UnixInputStream({ fd: stdout_fd, close_fd: true });
            let stderr = new Gio.UnixInputStream({ fd: stderr_fd, close_fd: true });

            let cancellable = new Gio.Cancellable();
            let timeoutId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 5, () => {
                cancellable.cancel();
                return GLib.SOURCE_REMOVE;
            });

            stdout.read_bytes_async(4096, GLib.PRIORITY_DEFAULT, cancellable, (stream, result) => {
                GLib.source_remove(timeoutId);
                try {
                    let bytes = stream.read_bytes_finish(result);
                    let output = imports.byteArray.toString(bytes.get_data());
                    this._parseBatteryOutput(output);
                } catch (e) {
                    global.logError("Razer Battery: Read error: " + e);
                    this._setDisconnectedState(_("Read error"));
                }
                try { GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, () => {}); } catch (e) {}
            });

        } catch (e) {
            global.logError("Razer Battery: Spawn error: " + e);
            this._setDisconnectedState(_("Spawn error"));
        }

        this._timeout = Mainloop.timeout_add_seconds(this.pollInterval, this._updateBattery.bind(this));
    },

    _parseBatteryOutput: function(output) {
        try {
            let data = JSON.parse(output.trim());
            let level = data.level;
            let charging = data.charging || false;
            let connected = data.connected || false;
            let linkState = data.link_state || 1;  // 1 = dongle, 0 = Bluetooth

            if (!connected || level < 0) {
                this._setDisconnectedState(_("Headset off or disconnected"));
                return;
            }

            level = Math.max(0, Math.min(100, level));

            // Status label: "Discharging" on dongle, "Charging" only on Bluetooth
            let statusText = (linkState === 0 && charging) ? _("Charging") : _("Discharging");

            this._updateIconAndLabel(level + "%", charging, connected, linkState);
            this._batteryLabel.label.set_text(_("Battery: ") + level + "%");
            this._statusLabel.label.set_text(_("Status: ") + statusText);

            this._checkNotifications(level);

        } catch (e) {
            global.logError("Razer Battery: Parse error: " + e);
            this._setDisconnectedState(_("Parse error"));
        }
    },

    _updateIconAndLabel: function(text, charging, connected, linkState) {
        let level = parseInt(text.replace("%", "")) || 0;
        if (!this.showPercentage) {
            text = "";
        }
        this.set_applet_label(text);

        let tooltip = _("Razer Barracuda\nBattery: ") + level + "%";
        if (charging && linkState === 0) {
            tooltip += " ⚡";
        }
        this.set_applet_tooltip(tooltip);

        // Always show headset icon (audio-headset-symbolic) when connected
        // Never show battery icons
        if (!connected) {
            this.set_applet_icon_symbolic_name("audio-headset-symbolic");
        } else {
            this.set_applet_icon_symbolic_name("audio-headset-symbolic");
        }

        let labelActor = this._applet_label;
        if (labelActor) {
            if (!connected) {
                labelActor.set_style("color: #888888;");
            } else if (charging && linkState === 0) {
                labelActor.set_style("color: #8ae234; font-weight: bold;");
            } else if (level < this.lowThreshold) {
                labelActor.set_style("color: #ff5555; font-weight: bold;");
            } else if (level < this.mediumThreshold) {
                labelActor.set_style("color: #fce94f; font-weight: bold;");
            } else {
                labelActor.set_style("color: #8ae234;");
            }
        }
    },

    _setDisconnectedState: function(reason) {
        this._updateIconAndLabel("--%", false, false, 1);
        this._batteryLabel.label.set_text(_("Battery: ") + reason);
        this._statusLabel.label.set_text(_("Status: Disconnected"));
        this.set_applet_tooltip(_("Razer Barracuda\n") + reason);
    },

    _checkNotifications: function(level) {
        if (!this.enableNotifications || !Notify.is_initted()) {
            return;
        }

        for (let i = 0; i < this.notificationThresholds.length; i++) {
            let threshold = parseInt(this.notificationThresholds[i]);
            if (isNaN(threshold)) continue;

            let key = "threshold_" + threshold;
            if (level <= threshold && this._lastBatteryLevel > threshold && !this._notificationSent.has(key)) {
                this._showNotification(
                    _("Razer Barracuda Battery Low"),
                    _("Battery at %d%%").format(level),
                    "battery-caution-symbolic"
                );
                this._notificationSent.add(key);
            } else if (level > threshold) {
                this._notificationSent.delete(key);
            }
        }
        this._lastBatteryLevel = level;
    },

    _showNotification: function(summary, body, icon) {
        try {
            let notification = Notify.Notification.new(summary, body, icon);
            notification.show();
        } catch (e) {
            global.logError("Razer Battery: Notification failed: " + e);
        }
    },

    on_applet_clicked: function(event) {
        this.menu.toggle();
    },

    on_applet_removed_from_panel: function() {
        this._cleanup();
    },

    destroy: function() {
        this._cleanup();
        Applet.TextIconApplet.prototype.destroy.call(this);
    },

    _cleanup: function() {
        if (this._timeout) {
            Mainloop.source_remove(this._timeout);
            this._timeout = null;
        }
        if (this.menuManager) {
            this.menuManager.destroy();
            this.menuManager = null;
        }
        this.menu = null;
    }
};

function main(metadata, orientation, panel_height, instance_id) {
    APPLET_DIR = metadata.path;
    GLib.setenv("GSETTINGS_SCHEMA_DIR", GLib.get_home_dir() + "/.local/share/glib-2.0/schemas", true);
    if (!Notify.is_initted()) {
        Notify.init("Razer Battery Applet");
    }
    return new RazerBatteryApplet(orientation, panel_height, instance_id);
}