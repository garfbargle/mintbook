const Applet = imports.ui.applet;
const Cairo = imports.cairo;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const Mainloop = imports.mainloop;
const PopupMenu = imports.ui.popupMenu;
const St = imports.gi.St;

const TICK_SECONDS = 2;
const SAMPLE_EVERY = 3; // run process/color walk every 6s
const HIST_MAX = 46;
const FADE_FRAC = 0.14;

const HOME = GLib.get_home_dir();
const SAMPLE_BIN = GLib.build_filenamev([HOME, '.local', 'bin', 'macbook10-1-cpu-sample']);
const MENU_BIN = GLib.build_filenamev([HOME, '.local', 'bin', 'macbook10-1-cpu-menu']);
const PREF_PATH = GLib.build_filenamev([HOME, '.config', 'mintbook', 'cpu-applet.json']);

function readFileText(path) {
  try {
    let [ok, bytes] = GLib.file_get_contents(path);
    if (!ok) return null;
    return imports.byteArray.toString(bytes);
  } catch (e) {
    return null;
  }
}

function findPkgTempPath() {
  try {
    let dir = Gio.File.new_for_path('/sys/class/thermal');
    let en = dir.enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
    let info;
    while ((info = en.next_file(null)) !== null) {
      let name = info.get_name();
      if (!name.startsWith('thermal_zone')) continue;
      let t = readFileText(`/sys/class/thermal/${name}/type`);
      if (t && t.trim() === 'x86_pkg_temp') {
        return `/sys/class/thermal/${name}/temp`;
      }
    }
  } catch (e) {
    // ignore missing thermal sysfs
  }
  return null;
}

function findPalmTempPath() {
  try {
    let dir = Gio.File.new_for_path('/sys/devices/platform/applesmc.768');
    let en = dir.enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
    let info;
    while ((info = en.next_file(null)) !== null) {
      let name = info.get_name();
      if (!name.endsWith('_label')) continue;
      let lbl = readFileText(`/sys/devices/platform/applesmc.768/${name}`);
      if (lbl && lbl.trim() === 'Ts0P') {
        return `/sys/devices/platform/applesmc.768/${name.replace('_label', '_input')}`;
      }
    }
  } catch (e) {
    // ignore missing applesmc
  }
  return null;
}

function readPkgTempC(path) {
  if (!path) return null;
  let raw = readFileText(path);
  if (!raw) return null;
  let v = parseInt(raw.trim(), 10);
  if (isNaN(v) || v <= 0) return null;
  return Math.round(v / 1000);
}

function readPowerLabel() {
  let vRaw = readFileText('/sys/class/power_supply/BAT0/voltage_now');
  let iRaw = readFileText('/sys/class/power_supply/BAT0/current_now');
  let st = (readFileText('/sys/class/power_supply/BAT0/status') || '').trim();
  if (!vRaw || !iRaw) return null;
  let v = parseInt(vRaw.trim(), 10);
  let a = Math.abs(parseInt(iRaw.trim(), 10));
  if (isNaN(v) || isNaN(a)) return null;
  let w = (v / 1e6) * (a / 1e6);
  if (w < 0.2) return st === 'Full' ? 'AC' : null;
  return st === 'Charging' ? `+${w.toFixed(1)}W` : `${w.toFixed(1)}W`;
}

function readCpuStat() {
  let text = readFileText('/proc/stat');
  if (!text) return null;
  let line = text.split('\n')[0];
  let parts = line.trim().split(/\s+/).slice(1).map(x => parseInt(x, 10));
  if (parts.length < 4 || isNaN(parts[0])) return null;
  let total = 0;
  for (let i = 0; i < parts.length; i++) total += parts[i];
  let idle = parts[3] + (parts.length > 4 ? parts[4] : 0);
  return { total, idle };
}

function loadPrefs() {
  let raw = readFileText(PREF_PATH);
  if (!raw) return { alwaysColor: true };
  try {
    let data = JSON.parse(raw);
    return { alwaysColor: data.alwaysColor !== false };
  } catch (e) {
    return { alwaysColor: true };
  }
}

function savePrefs(prefs) {
  try {
    let dir = GLib.path_get_dirname(PREF_PATH);
    GLib.mkdir_with_parents(dir, 0o755);
    GLib.file_set_contents(PREF_PATH, JSON.stringify(prefs));
  } catch (e) {
    // ignore preference write failure
  }
}

class MintbookCpuApplet extends Applet.Applet {
  constructor(orientation, panelHeight, instanceId) {
    super(orientation, panelHeight, instanceId);

    this.actor.add_style_class_name('mintbook-cpu-applet');
    this.actor.set_reactive(true);
    this.actor.set_track_hover(true);

    this._prefs = loadPrefs();
    this._hovered = false;
    this._dark = true;
    this._hist = [];
    this._bands = [];
    this._other = [];
    this._top = [];
    this._pct = 0;
    this._prevStat = readCpuStat();
    this._tempPath = findPkgTempPath();
    this._palmPath = findPalmTempPath();
    this._tickCount = 0;
    this._sampling = false;
    this._timerId = 0;

    this._canvas = new St.DrawingArea({ reactive: false });
    this._updateSize(panelHeight);
    this._canvas.connect('repaint', area => this._onRepaint(area));
    this.actor.add(this._canvas, { y_align: St.Align.MIDDLE, y_fill: false });

    this._enterId = this.actor.connect('enter-event', () => {
      this._hovered = true;
      this._canvas.queue_repaint();
      return false;
    });
    this._leaveId = this.actor.connect('leave-event', () => {
      this._hovered = false;
      this._canvas.queue_repaint();
      return false;
    });

    this._colorSwitch = new PopupMenu.PopupSwitchMenuItem(
      'Always show process colors',
      this._prefs.alwaysColor
    );
    this._colorSwitch.connect('toggled', (_item, state) => {
      this._prefs.alwaysColor = Boolean(state);
      savePrefs(this._prefs);
      this._canvas.queue_repaint();
    });
    this._applet_context_menu.addMenuItem(this._colorSwitch);

    let monitorItem = new PopupMenu.PopupMenuItem('Open System Monitor');
    monitorItem.connect('activate', () => {
      GLib.spawn_command_line_async('gnome-system-monitor');
    });
    this._applet_context_menu.addMenuItem(monitorItem);

    this.set_applet_tooltip('CPU activity');
    this._runSampleAsync();
    this._timerId = Mainloop.timeout_add_seconds(TICK_SECONDS, () => this._onTick());
  }

  _updateSize(panelHeight) {
    let h = Math.max(20, panelHeight - 6);
    let w = Math.max(68, Math.round(h * 2.5));
    this._canvas.set_size(w, h);
  }

  on_panel_height_changed() {
    this._updateSize(this._panelHeight);
    this._canvas.queue_repaint();
  }

  _onTick() {
    let cur = readCpuStat();
    if (cur && this._prevStat) {
      let dt = cur.total - this._prevStat.total;
      let di = cur.idle - this._prevStat.idle;
      if (dt > 0) {
        let pct = Math.max(0, Math.min(100, (100 * (dt - di)) / dt));
        this._pct = pct;
        this._hist.push(pct);
        if (this._hist.length > HIST_MAX) {
          this._hist = this._hist.slice(this._hist.length - HIST_MAX);
        }
      }
    }
    if (cur) this._prevStat = cur;

    this._tickCount += 1;
    if (this._tickCount % SAMPLE_EVERY === 0) {
      this._runSampleAsync();
    } else {
      this._updateTooltip();
      this._canvas.queue_repaint();
    }
    return true;
  }

  _runSampleAsync() {
    if (this._sampling) return;
    if (!GLib.file_test(SAMPLE_BIN, GLib.FileTest.IS_EXECUTABLE)) return;
    this._sampling = true;
    try {
      let proc = Gio.Subprocess.new(
        [SAMPLE_BIN],
        Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE
      );
      proc.communicate_utf8_async(null, null, (sub, res) => {
        this._sampling = false;
        try {
          let [ok, stdout] = sub.communicate_utf8_finish(res);
          if (!ok || !stdout) return;
          let data = JSON.parse(stdout);
          if (typeof data.pct === 'number') this._pct = data.pct;
          if (Array.isArray(data.hist) && data.hist.length >= this._hist.length) {
            this._hist = data.hist.slice(-HIST_MAX);
          }
          if (Array.isArray(data.bands)) this._bands = data.bands;
          if (Array.isArray(data.other)) this._other = data.other;
          if (Array.isArray(data.top)) this._top = data.top;
          if (typeof data.dark === 'boolean') this._dark = data.dark;
          this._updateTooltip();
          this._canvas.queue_repaint();
        } catch (e) {
          // keep last good sample
        }
      });
    } catch (e) {
      this._sampling = false;
    }
  }

  _updateTooltip() {
    let tempC = readPkgTempC(this._tempPath);
    let palmC = readPkgTempC(this._palmPath);
    let pwr = readPowerLabel();
    let parts = [`CPU ${Math.round(this._pct)}%`];
    if (tempC !== null) parts.push(`${tempC}°C`);
    if (palmC !== null) parts.push(`Palm ${palmC}°C`);
    if (pwr) parts.push(pwr);
    let lines = [parts.join(' · ')];
    for (let i = 0; i < this._top.length; i++) {
      let p = this._top[i];
      lines.push(`• ${p.name}  ${p.label}`);
    }
    lines.push('Click for process breakdown');
    this.set_applet_tooltip(lines.join('\n'));
  }

  _onRepaint(area) {
    let cr = area.get_context();
    let [w, h] = area.get_surface_size();
    let padY = 2;
    let gh = Math.max(8, h - padY * 2);

    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    let fg = this._dark ? [1.0, 1.0, 1.0] : [0.18, 0.20, 0.24];

    // Subtle baseline pill track
    cr.setSourceRGBA(fg[0], fg[1], fg[2], this._hovered ? 0.10 : 0.05);
    let r = Math.min(6, h / 2);
    cr.newSubPath();
    cr.arc(w - r, r, r, -Math.PI / 2, 0);
    cr.arc(w - r, h - r, r, 0, Math.PI / 2);
    cr.arc(r, h - r, r, Math.PI / 2, Math.PI);
    cr.arc(r, r, r, Math.PI, (3 * Math.PI) / 2);
    cr.closePath();
    cr.fill();

    let showBands = (this._hovered || this._prefs.alwaysColor)
      && this._bands.length > 0
      && this._bands[0].values
      && this._bands[0].values.length >= 2;

    cr.pushGroup();
    if (showBands) {
      this._drawStackedBands(cr, w, padY, gh, fg);
    } else {
      this._drawSparkline(cr, w, padY, gh, fg);
    }
    let pattern = cr.popGroup();
    cr.setSource(pattern);

    // Smooth edge fade mask (signature mintbook sparkline aesthetic)
    let mask = new Cairo.LinearGradient(0, 0, w, 0);
    mask.addColorStopRGBA(0, 0, 0, 0, 0);
    mask.addColorStopRGBA(FADE_FRAC, 0, 0, 0, 1);
    mask.addColorStopRGBA(1 - FADE_FRAC, 0, 0, 0, 1);
    mask.addColorStopRGBA(1, 0, 0, 0, 0);
    cr.mask(mask);

    cr.$dispose();
  }

  _drawSparkline(cr, w, padY, gh, fg) {
    let hist = this._hist;
    if (hist.length < 2) return;
    let n = hist.length;
    let step = w / (n - 1);
    let pts = [];
    for (let i = 0; i < n; i++) {
      let x = i * step;
      let v = Math.max(0, Math.min(100, hist[i]));
      let y = padY + gh - (v / 100) * (gh - 1) - 0.5;
      pts.push([x, y]);
    }
    cr.moveTo(0, padY + gh);
    for (let i = 0; i < n; i++) cr.lineTo(pts[i][0], pts[i][1]);
    cr.lineTo(w, padY + gh);
    cr.closePath();
    cr.setSourceRGBA(fg[0], fg[1], fg[2], 0.28);
    cr.fill();

    cr.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < n; i++) cr.lineTo(pts[i][0], pts[i][1]);
    cr.setSourceRGBA(fg[0], fg[1], fg[2], 0.85);
    cr.setLineWidth(1.4);
    cr.setLineJoin(Cairo.LineJoin.ROUND);
    cr.stroke();
  }

  _drawStackedBands(cr, w, padY, gh, fg) {
    let n = this._bands[0].values.length;
    let xs = [];
    for (let i = 0; i < n; i++) xs.push((i * w) / (n - 1));

    let toY = v => padY + gh - (Math.max(0, Math.min(100, v)) / 100) * (gh - 1) - 0.5;
    let baseline = new Array(n).fill(0);
    let layers = [];

    let addLayer = (rgb, values, isOther) => {
      let bot = baseline.slice();
      let top = new Array(n);
      for (let i = 0; i < n; i++) {
        top[i] = bot[i] + (values[i] || 0);
      }
      layers.push({ rgb, bot, top, isOther });
      baseline = top;
    };

    if (this._other.length === n) {
      addLayer([fg[0] * 255, fg[1] * 255, fg[2] * 255], this._other, true);
    }
    for (let b = 0; b < this._bands.length; b++) {
      let band = this._bands[b];
      if (band.values && band.values.length === n) {
        addLayer(band.color, band.values, false);
      }
    }

    let bandAlpha = this._hovered ? 0.90 : 0.72;
    let otherAlpha = this._hovered ? 0.24 : 0.16;

    for (let l = 0; l < layers.length; l++) {
      let layer = layers[l];
      cr.moveTo(xs[0], toY(layer.bot[0]));
      for (let i = 1; i < n; i++) cr.lineTo(xs[i], toY(layer.bot[i]));
      for (let i = n - 1; i >= 0; i--) cr.lineTo(xs[i], toY(layer.top[i]));
      cr.closePath();
      cr.setSourceRGBA(
        layer.rgb[0] / 255,
        layer.rgb[1] / 255,
        layer.rgb[2] / 255,
        layer.isOther ? otherAlpha : bandAlpha
      );
      cr.fill();
    }

    // Crisp top envelope stroke
    cr.moveTo(xs[0], toY(baseline[0]));
    for (let i = 1; i < n; i++) cr.lineTo(xs[i], toY(baseline[i]));
    cr.setSourceRGBA(fg[0], fg[1], fg[2], this._hovered ? 0.65 : 0.42);
    cr.setLineWidth(1.2);
    cr.setLineJoin(Cairo.LineJoin.ROUND);
    cr.stroke();
  }

  on_applet_clicked(_event) {
    if (!GLib.file_test(MENU_BIN, GLib.FileTest.IS_EXECUTABLE)) {
      GLib.spawn_command_line_async('gnome-system-monitor');
      return;
    }
    let scale = global.ui_scale || 1;
    let [ax, ay] = this.actor.get_transformed_position();
    let [aw, ah] = this.actor.get_transformed_size();
    let anchorX = Math.round((ax + aw / 2) / scale);
    let anchorY = Math.round((ay + ah / 2) / scale);

    let launcher = new Gio.SubprocessLauncher({
      flags: Gio.SubprocessFlags.NONE,
    });
    launcher.setenv('MINTBOOK_ANCHOR', `${anchorX},${anchorY}`, true);
    try {
      launcher.spawnv([MENU_BIN]);
    } catch (e) {
      GLib.spawn_command_line_async(MENU_BIN);
    }
  }

  on_applet_removed_from_panel() {
    if (this._timerId) {
      Mainloop.source_remove(this._timerId);
      this._timerId = 0;
    }
    if (this._enterId) {
      this.actor.disconnect(this._enterId);
      this._enterId = 0;
    }
    if (this._leaveId) {
      this.actor.disconnect(this._leaveId);
      this._leaveId = 0;
    }
  }
}

function main(metadata, orientation, panelHeight, instanceId) {
  return new MintbookCpuApplet(orientation, panelHeight, instanceId);
}
