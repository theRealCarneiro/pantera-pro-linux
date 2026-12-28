#!/usr/bin/env python3
"""Interface GTK 4 / libadwaita para configurar o Fallen Pantera Wireless.

Usa o protocolo implementado em pantera.py. Lê a configuração do mouse,
mostra nos controles e, ao aplicar, grava só os blocos da EEPROM que mudaram.
"""
import os
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pantera as P  # noqa: E402

APP_ID = "br.gabriel.Pantera"
POLL_OPTIONS = [125, 250, 500, 1000]
LOD_OPTIONS = [(1, "1 mm"), (2, "2 mm")]
LED_OPTIONS = [  # (rótulo, valor no mouse), na ordem do app oficial
    ("Fixo", P.LED_MODES["steady"]),
    ("Respiração", P.LED_MODES["breathing"]),
    ("Streaming", P.LED_MODES["streaming"]),
    ("Neon", P.LED_MODES["neon"]),
    ("Fluxo de uma cor", P.LED_MODES["flow"]),
    ("Respiração colorida", P.LED_MODES["colorful-breathing"]),
    ("Desligado", P.LED_MODES["off"]),
]
# Blocos da EEPROM comparados ao aplicar: (endereço, tamanho)
BLOCKS = ([(a, 2) for a in P.PAIRS.values()]
          + [(0x0C + 4 * i, 4) for i in range(8)]
          + [(0x2C + 4 * i, 4) for i in range(8)]
          + [(0xA0, 7)])


def fmt_auto_sleep(v):
    """Mesmo formato do app oficial: v em unidades de 10 s."""
    s = v * 10
    return f"{s} s" if s < 60 else f"{s // 60} min"


def to_rgba(rgb):
    c = Gdk.RGBA()
    c.red, c.green, c.blue, c.alpha = rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 1.0
    return c


def from_rgba(c):
    return [round(c.red * 255), round(c.green * 255), round(c.blue * 255)]


def color_button():
    b = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False))
    b.set_valign(Gtk.Align.CENTER)
    return b


def scale_row(title):
    row = Adw.ActionRow(title=title)
    s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 10, 1)
    s.set_digits(0)
    s.set_draw_value(True)
    s.set_hexpand(True)
    s.set_size_request(220, -1)
    s.set_valign(Gtk.Align.CENTER)
    row.add_suffix(s)
    return row, s


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Pantera", default_width=560, default_height=720)
        self.cfg = None
        self.loaded_led = None
        self.busy = False
        self.lock = threading.Lock()

        self.toasts = Adw.ToastOverlay()
        stack = Adw.ViewStack()
        stack.add_titled_with_icon(self._page_dpi(), "dpi", "DPI", "input-mouse-symbolic")
        stack.add_titled_with_icon(self._page_led(), "led", "Iluminação",
                                   "display-brightness-symbolic")
        stack.add_titled_with_icon(self._page_perf(), "perf", "Desempenho",
                                   "preferences-system-symbolic")
        self.toasts.set_child(stack)
        self.stack = stack

        header = Adw.HeaderBar()
        header.set_title_widget(Adw.ViewSwitcher(stack=stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        self.reload_btn = Gtk.Button(icon_name="view-refresh-symbolic",
                                     tooltip_text="Ler de novo do mouse")
        self.reload_btn.connect("clicked", lambda *_: self.load())
        header.pack_start(self.reload_btn)
        self.apply_btn = Gtk.Button(label="Aplicar")
        self.apply_btn.add_css_class("suggested-action")
        self.apply_btn.connect("clicked", lambda *_: self.apply())
        header.pack_end(self.apply_btn)
        bat = Gtk.Box(spacing=4)
        self.bat_icon = Gtk.Image(icon_name="battery-missing-symbolic")
        self.bat_label = Gtk.Label(label="–")
        bat.append(self.bat_icon)
        bat.append(self.bat_label)
        header.pack_start(bat)

        bar = Adw.ToolbarView()
        bar.add_top_bar(header)
        bar.set_content(self.toasts)
        self.set_content(bar)

        self.stack.set_sensitive(False)
        self.load()
        GLib.timeout_add_seconds(60, self._battery_tick)

    # --- páginas ---------------------------------------------------------
    def _page_dpi(self):
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(
            title="Estágios de DPI",
            description="O botão de DPI do mouse alterna entre os estágios ativos, em ordem.")
        self.stages_row = Adw.SpinRow.new_with_range(1, 8, 1)
        self.stages_row.set_title("Estágios ativos")
        self.stages_row.connect("notify::value", lambda *_: self._sync_stages())
        g.add(self.stages_row)
        self.current_row = Adw.SpinRow.new_with_range(1, 8, 1)
        self.current_row.set_title("Estágio atual")
        g.add(self.current_row)
        page.add(g)

        g = Adw.PreferencesGroup(title="Valores",
                                 description="Múltiplos de 50, de 50 a 26000. A cor é a do LED de DPI.")
        self.dpi_rows, self.dpi_colors = [], []
        for i in range(8):
            row = Adw.SpinRow.new_with_range(P.DPI_MIN, P.DPI_MAX, P.DPI_STEP)
            row.set_title(f"Estágio {i + 1}")
            row.set_snap_to_ticks(True)
            cb = color_button()
            row.add_suffix(cb)
            g.add(row)
            self.dpi_rows.append(row)
            self.dpi_colors.append(cb)
        page.add(g)
        return page

    def _page_led(self):
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(title="LED")
        self.led_mode = Adw.ComboRow(title="Efeito",
                                     model=Gtk.StringList.new([n for n, _ in LED_OPTIONS]))
        self.led_mode.connect("notify::selected", lambda *_: self._sync_led())
        g.add(self.led_mode)
        self.led_color_row = Adw.ActionRow(title="Cor")
        self.led_color = color_button()
        self.led_color_row.add_suffix(self.led_color)
        g.add(self.led_color_row)
        self.led_speed_row, self.led_speed = scale_row("Velocidade")
        g.add(self.led_speed_row)
        self.led_bri_row, self.led_bri = scale_row("Brilho")
        g.add(self.led_bri_row)
        page.add(g)

        g = Adw.PreferencesGroup()
        self.led_off_moving = Adw.SwitchRow(title="Apagar LED ao mover",
                                            subtitle="Economiza bateria")
        g.add(self.led_off_moving)
        page.add(g)
        return page

    def _page_perf(self):
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(title="Sensor")
        self.polling = Adw.ComboRow(
            title="Polling rate", subtitle="Valores menores economizam bateria",
            model=Gtk.StringList.new([f"{hz} Hz" for hz in POLL_OPTIONS]))
        g.add(self.polling)
        self.lod = Adw.ComboRow(title="LOD", subtitle="Altura em que o sensor para de ler",
                                model=Gtk.StringList.new([n for _, n in LOD_OPTIONS]))
        g.add(self.lod)
        self.debounce = Adw.SpinRow.new_with_range(0, 30, 1)
        self.debounce.set_title("Debounce (ms)")
        self.debounce.set_subtitle("Abaixo de 8 ms pode causar clique duplo")
        g.add(self.debounce)
        self.angle = Adw.SwitchRow(title="Angle snapping")
        g.add(self.angle)
        self.ripple = Adw.SwitchRow(title="Ripple control")
        g.add(self.ripple)
        self.motion = Adw.SwitchRow(title="Motion sync")
        g.add(self.motion)
        page.add(g)

        g = Adw.PreferencesGroup(title="Energia")
        self.sleep = Adw.SpinRow.new_with_range(10, 2550, 10)
        self.sleep.set_title("Dormir após (segundos)")
        g.add(self.sleep)
        self.auto_sleep = Adw.ComboRow(
            title="Auto sleep",
            model=Gtk.StringList.new([fmt_auto_sleep(v) for v in P.AUTO_SLEEP_VALUES]))
        g.add(self.auto_sleep)
        page.add(g)
        return page

    # --- sincronização de controles --------------------------------------
    def _sync_stages(self):
        n = int(self.stages_row.get_value())
        for i, row in enumerate(self.dpi_rows):
            row.set_visible(i < n)
        cur = min(int(self.current_row.get_value()), n)
        self.current_row.set_range(1, n)
        self.current_row.set_value(cur)

    def _sync_led(self):
        mode = LED_OPTIONS[self.led_mode.get_selected()][1]
        on = mode != P.LED_MODES["off"]
        self.led_color_row.set_sensitive(on and mode != P.LED_MODES["streaming"])
        self.led_speed_row.set_sensitive(on and mode != P.LED_MODES["steady"])
        self.led_bri_row.set_sensitive(on)

    def _led_ui(self):
        return (LED_OPTIONS[self.led_mode.get_selected()][1], tuple(from_rgba(self.led_color.get_rgba())),
                int(self.led_speed.get_value()), int(self.led_bri.get_value()))

    def populate(self, cfg):
        self.cfg = bytes(cfg)
        pair = lambda name: cfg[P.PAIRS[name]]  # noqa: E731
        self.stages_row.set_value(max(1, min(8, pair("stages"))))
        self.current_row.set_range(1, 8)
        self.current_row.set_value(pair("current") + 1)
        for i in range(8):
            x, _ = P.decode_dpi(cfg[0x0C + 4 * i: 0x10 + 4 * i])
            self.dpi_rows[i].set_value(x)
            self.dpi_colors[i].set_rgba(to_rgba(cfg[0x2C + 4 * i: 0x2F + 4 * i]))
        self._sync_stages()

        hz = P.CODE_TO_POLL.get(pair("polling"), 1000)
        self.polling.set_selected(POLL_OPTIONS.index(hz))
        lods = [v for v, _ in LOD_OPTIONS]
        self.lod.set_selected(lods.index(pair("lod")) if pair("lod") in lods else 0)
        self.debounce.set_value(pair("debounce"))
        self.angle.set_active(bool(pair("angle_snap")))
        self.ripple.set_active(bool(pair("ripple")))
        self.motion.set_active(bool(pair("motion_sync")))
        self.sleep.set_value(max(10, pair("sleep") * 10))
        self.led_off_moving.set_active(bool(pair("led_off_moving")))
        av = pair("auto_sleep")
        self.auto_sleep.set_selected(
            P.AUTO_SLEEP_VALUES.index(av) if av in P.AUTO_SLEEP_VALUES else 3)

        mode, r, g, b, spd, bri = cfg[0xA0:0xA6]
        modes = [v for _, v in LED_OPTIONS]
        self.led_mode.set_selected(modes.index(mode) if mode in modes else 0)
        self.led_color.set_rgba(to_rgba((r, g, b)))
        s_lvl, b_lvl = P.led_levels(mode, spd, bri)
        self.led_speed.set_value(s_lvl)
        self.led_bri.set_value(b_lvl)
        self._sync_led()
        self.loaded_led = self._led_ui()
        self.stack.set_sensitive(True)

    def build_config(self):
        """Config nova = config lida + o que está nos controles."""
        new = bytearray(self.cfg)

        def put_pair(name, v):
            a = P.PAIRS[name]
            new[a], new[a + 1] = v & 0xFF, (0x55 - v) & 0xFF

        n = int(self.stages_row.get_value())
        put_pair("stages", n)
        put_pair("current", min(int(self.current_row.get_value()), n) - 1)
        for i in range(8):
            a = 0x0C + 4 * i
            v = int(self.dpi_rows[i].get_value())
            if v != P.decode_dpi(self.cfg[a:a + 4])[0]:
                new[a:a + 4] = bytes(P.encode_dpi(v))
            a = 0x2C + 4 * i
            rgb = from_rgba(self.dpi_colors[i].get_rgba())
            if bytes(rgb) != self.cfg[a:a + 3]:
                new[a:a + 4] = bytes(rgb + [P.chk(rgb)])

        put_pair("polling", P.POLL_TO_CODE[POLL_OPTIONS[self.polling.get_selected()]])
        put_pair("lod", LOD_OPTIONS[self.lod.get_selected()][0])
        put_pair("debounce", int(self.debounce.get_value()))
        put_pair("angle_snap", int(self.angle.get_active()))
        put_pair("ripple", int(self.ripple.get_active()))
        put_pair("motion_sync", int(self.motion.get_active()))
        put_pair("sleep", int(self.sleep.get_value()) // 10)
        put_pair("led_off_moving", int(self.led_off_moving.get_active()))
        put_pair("auto_sleep", P.AUTO_SLEEP_VALUES[self.auto_sleep.get_selected()])

        led = self._led_ui()
        if led != self.loaded_led:
            mode, rgb, spd, bri = led
            new[0xA0:0xA7] = bytes(P.encode_led(mode, list(rgb), spd, bri, self.cfg[0xA0:0xA7]))
        return bytes(new)

    # --- E/S em thread ----------------------------------------------------
    def run(self, job, done, busy=True):
        """Roda `job(mouse)` numa thread e chama `done(resultado, erro)` no GTK."""
        if busy:
            self.busy = True
            self.reload_btn.set_sensitive(False)
            self.apply_btn.set_sensitive(False)

        def worker():
            res, err = None, None
            with self.lock:
                try:
                    m = P.Pantera()
                    try:
                        res = job(m)
                    finally:
                        m.close()
                except Exception as e:  # noqa: BLE001 (erro vai para a interface)
                    err = e
            GLib.idle_add(finish, res, err)

        def finish(res, err):
            if busy:
                self.busy = False
                self.reload_btn.set_sensitive(True)
                self.apply_btn.set_sensitive(True)
            done(res, err)
            return False

        threading.Thread(target=worker, daemon=True).start()

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text, timeout=4))

    def show_battery(self, pwr):
        pct, charging, _ = pwr
        level = max(0, min(100, pct // 10 * 10))
        self.bat_icon.set_from_icon_name(
            f"battery-level-{level}{'-charging' if charging else ''}-symbolic")
        self.bat_label.set_label(f"{pct}%")

    def load(self):
        def job(m):
            return m.read_eeprom(0, P.CONFIG_SIZE), m.power()

        def done(res, err):
            if err:
                self.toast(f"Não consegui ler o mouse ({err}). Mexa nele e recarregue.")
                return
            cfg, pwr = res
            self.populate(cfg)
            self.show_battery(pwr)

        self.run(job, done)

    def apply(self):
        if self.cfg is None:
            return
        try:
            new = self.build_config()
        except ValueError as e:
            self.toast(str(e))
            return
        changes = [(a, new[a:a + n]) for a, n in BLOCKS if new[a:a + n] != self.cfg[a:a + n]]
        if not changes:
            self.toast("Nada mudou.")
            return

        def job(m):
            for a, data in changes:
                m.write_eeprom(a, data)
            return m.read_eeprom(0, P.CONFIG_SIZE)

        def done(cfg, err):
            if err:
                self.toast(f"Erro ao gravar: {err}. Mexa no mouse e tente de novo.")
                return
            self.populate(cfg)
            self.toast(f"Gravado ({len(changes)} bloco(s)).")

        self.run(job, done)

    def _battery_tick(self):
        if not self.busy:
            self.run(lambda m: m.power(), lambda r, e: e is None and self.show_battery(r),
                     busy=False)
        return True


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):
        win = self.props.active_window or Window(self)
        win.present()


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
