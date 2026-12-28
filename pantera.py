#!/usr/bin/env python3
"""Configurador do mouse Fallen Pantera Wireless (PAW3395) para Linux.

Protocolo obtido por engenharia reversa do MouseFallenPanteraWireless.exe
(ver PROTOCOLO.md). Requer o pacote `hid` (hidapi) e acesso ao /dev/hidraw*.

Comandos de leitura são seguros. Comandos de escrita gravam na EEPROM do
mouse; use por sua conta e risco (o app oficial grava os mesmos endereços).
"""
import argparse
import os
import random
import sys
import time

import hid

__version__ = "0.1.0"

VID = 0x25A7
PIDS = (0xFA7B, 0xFA7C)  # cabo / receptor 2.4G
CMD_PAGE, CMD_USAGE = 0xFF02, 0x02     # Feature report ID 0x08 (envio)
NOTIFY_PAGE = 0xFF01                   # Input report ID 0x09 (resposta)
REPORT_OUT, REPORT_IN = 0x08, 0x09

# Comandos (byte 1 do report)
CMD_HANDSHAKE = 0x01       # "CheckPsd": devolve cid/mid
CMD_SEND = 0x02            # "SendCMD"/TellDrvStatus
CMD_CONNECT = 0x03         # GetConnectStatus
CMD_POWER = 0x04           # GetPower
CMD_WRITE = 0x07           # WriteEEPROM
CMD_READ = 0x08            # ReadEEPROM
CMD_GET_PROFILE = 0x0E     # GetCurProfile
CMD_ONLINE = 0x0F          # status do mouse (online?)
CMD_SET_PROFILE = 0x10     # SetCurProfile

POLL_TO_CODE = {1000: 0x01, 500: 0x02, 250: 0x04, 125: 0x08}
CODE_TO_POLL = {v: k for k, v in POLL_TO_CODE.items()}

# Modos de LED (valor gravado em 0xA0)
LED_MODES = {
    "steady": 2, "breathing": 1, "streaming": 0, "neon": 3,
    "flow": 5, "colorful-breathing": 7, "off": 4,
}
LED_MODE_NAMES = {v: k for k, v in LED_MODES.items()}
# Tabelas do app (nível 1..10 -> byte). Modo "streaming" usa tabelas próprias.
SPEED_TBL = [0xFF, 0xE6, 0xD2, 0xBE, 0xAA, 0x96, 0x82, 0x6E, 0x46, 0x28]
BRIGHT_TBL = [0x2D, 0x32, 0x4B, 0x64, 0x7D, 0x96, 0xAF, 0xC8, 0xE1, 0xFF]
STREAM_SPEED_TBL = [0x0A, 0x09, 0x08, 0x07, 0x06, 0x05, 0x04, 0x03, 0x02, 0x01]
STREAM_BRIGHT_TBL = [0x48, 0x5C, 0x70, 0x84, 0x98, 0xAC, 0xC0, 0xD4, 0xE8, 0xFC]


def chk(data):
    """Checksum usado em todo o protocolo: 0x55 - soma (mod 256)."""
    return (0x55 - sum(data)) & 0xFF


def dpi_to_hw(dpi):
    """PAW3395: passo de 50 até 26050, acima disso passo de 100 com bit mul."""
    if dpi < 0x65F4:
        return dpi // 50 - 1, 0
    return dpi // 100 - 1, 1


def hw_to_dpi(hw, mul):
    return (hw + 1) * (100 if mul & 1 else 50)


CONFIG_SIZE = 0xB9  # bloco de configuração lido por `dump` (0x00-0xB8)
DPI_MIN, DPI_MAX, DPI_STEP = 50, 26000, 50

# Endereços de valores simples gravados como par [v, 0x55 - v]
PAIRS = {
    "polling": 0x00, "stages": 0x02, "current": 0x04, "lod": 0x0A,
    "debounce": 0xA9, "motion_sync": 0xAB, "sleep": 0xAD, "angle_snap": 0xAF,
    "ripple": 0xB1, "led_off_moving": 0xB3, "auto_sleep": 0xB5,
}
# 0xB7 = modo HP/LP do sensor. O app oficial esconde essa opção neste modelo e a
# EEPROM vem apagada (ff ff), então ela não é exposta aqui.

# Opções do auto sleep (0xB5) no app oficial, em unidades de 10 s (10 s a 10 min)
AUTO_SLEEP_VALUES = [1, 2, 3, 6, 12, 18, 24, 30, 36, 42, 48, 54, 60]


def encode_dpi(x, y=None):
    """4 bytes de um estágio de DPI (endereço 0x0C + 4*i)."""
    y = x if y is None else y
    for v in (x, y):
        if not DPI_MIN <= v <= DPI_MAX or v % DPI_STEP:
            raise ValueError(f"DPI deve ser múltiplo de {DPI_STEP} entre {DPI_MIN} e {DPI_MAX}")
    hx, mul = dpi_to_hw(x)
    hy, muly = dpi_to_hw(y)
    b0, b1 = hx & 0xFF, hy & 0xFF
    b2 = ((((hx >> 8) & 3) << 2) | mul) | (((((hy >> 8) & 3) << 2) | muly) << 4)
    return [b0, b1, b2, chk([b0, b1, b2])]


def decode_dpi(b):
    b0, b1, b2 = b[0], b[1], b[2]
    x = ((b2 & 0x0C) << 6) | b0
    y = ((b2 & 0xC0) << 2) | b1
    return hw_to_dpi(x, b2 & 0x03), hw_to_dpi(y, (b2 >> 4) & 0x03)


def led_tables(mode):
    return (STREAM_SPEED_TBL, STREAM_BRIGHT_TBL) if mode == LED_MODES["streaming"] \
        else (SPEED_TBL, BRIGHT_TBL)


def encode_led(mode, rgb, speed, brightness, current=None):
    """7 bytes do LED principal (0xA0). speed/brightness: níveis 1-10.

    No modo off o app só troca o modo e mantém o efeito guardado (`current`)."""
    if mode == LED_MODES["off"] and current is not None:
        body = [mode] + list(current[1:6])
    else:
        st, bt = led_tables(mode)
        body = [mode, *rgb, st[speed - 1], bt[brightness - 1]]
    return body + [chk(body)]


def led_levels(mode, speed_raw, bri_raw):
    """Converte bytes de velocidade/brilho em níveis 1-10 (o mais próximo)."""
    def nearest(tbl, v):
        return min(range(10), key=lambda i: abs(tbl[i] - v)) + 1
    st, bt = led_tables(mode)
    if mode == LED_MODES["off"]:  # efeito guardado pode ser de qualquer tabela
        if speed_raw in STREAM_SPEED_TBL and bri_raw in STREAM_BRIGHT_TBL:
            st, bt = STREAM_SPEED_TBL, STREAM_BRIGHT_TBL
    return nearest(st, speed_raw), nearest(bt, bri_raw)


class _HidDev:
    """Aceita os dois pacotes Python chamados `hid`:
    cython-hidapi (hid.device) e pyhidapi/ctypes (hid.Device)."""

    def __init__(self, path):
        if hasattr(hid, "device"):
            self._d = hid.device()
            self._d.open_path(path)
            self._new = False
        else:
            self._d = hid.Device(path=path)
            self._new = True

    def send_feature_report(self, data):
        return self._d.send_feature_report(bytes(data))

    def read(self, size, timeout_ms):
        if self._new:
            return list(self._d.read(size, timeout_ms))
        return self._d.read(size, timeout_ms=timeout_ms)

    def close(self):
        self._d.close()


class Pantera:
    def __init__(self, path=None):
        if path is None:
            path = self._find()
        self.dev = _HidDev(path)
        self.path = path

    @staticmethod
    def _find():
        for d in hid.enumerate(VID):
            if d["product_id"] in PIDS and d["usage_page"] == CMD_PAGE and d["usage"] == CMD_USAGE:
                return d["path"]
        raise IOError("Mouse não encontrado (VID 25a7, usage page 0xFF02).")

    def close(self):
        self.dev.close()

    def _drain(self):
        while self.dev.read(17, timeout_ms=0):
            pass

    def transact(self, payload, timeout=1.0, retries=3):
        """Envia [cmd, ...15 bytes] e espera a resposta com o mesmo cmd.

        Retorna os 16 bytes depois do report ID: [cmd, status, b2..b15].
        """
        body = bytes(payload) + bytes(15 - len(payload))
        pkt = bytes([REPORT_OUT]) + body
        pkt += bytes([chk(pkt)])
        cmd = body[0]
        for _ in range(retries):
            self._drain()
            if self.dev.send_feature_report(pkt) < 0:
                time.sleep(0.05)
                continue
            end = time.time() + timeout
            while time.time() < end:
                r = self.dev.read(17, timeout_ms=50)
                if not r:
                    continue
                if r[0] != REPORT_IN:
                    r = [REPORT_IN] + r  # alguns backends removem o report ID
                if r[1] == cmd:
                    return bytes(r[1:17])
        hint = " (o mouse pode estar dormindo: mexa nele e tente de novo)" \
            if cmd in (CMD_READ, CMD_WRITE) else ""
        raise IOError(f"sem resposta para o comando 0x{cmd:02x}{hint}")

    # --- leitura -----------------------------------------------------------
    def read_eeprom(self, addr, size):
        out = bytearray()
        while size > 0:
            n = min(size, 10)
            r = self.transact([CMD_READ, 0, addr >> 8, addr & 0xFF, n])
            if r[1] != 0:
                raise IOError(f"ReadEEPROM 0x{addr:x} status=0x{r[1]:02x}")
            out += r[5:5 + n]
            addr += n
            size -= n
            time.sleep(0.005)
        return bytes(out)

    def power(self):
        r = self.transact([CMD_POWER])
        return r[5], r[6], r[1]

    def handshake(self):
        rnd = [random.randint(1, 100) for _ in range(4)]
        r = self.transact([CMD_HANDSHAKE, 0, 0, 0, 8] + rnd)
        return r[9], r[10], r[1]

    def connect_status(self):
        return self.transact([CMD_CONNECT])[1]

    def cur_profile(self):
        return self.transact([CMD_GET_PROFILE])

    # --- escrita (EEPROM) --------------------------------------------------
    def write_eeprom(self, addr, data):
        data = bytes(data)
        for i in range(0, len(data), 10):
            part = data[i:i + 10]
            a = addr + i
            r = self.transact([CMD_WRITE, 0, a >> 8, a & 0xFF, len(part)] + list(part))
            if r[1] != 0:
                raise IOError(f"WriteEEPROM 0x{a:x} status=0x{r[1]:02x}")
            time.sleep(0.01)

    def write_pair(self, addr, value):
        self.write_eeprom(addr, [value & 0xFF, (0x55 - value) & 0xFF])


# ------------------------------------------------------------------------
def decode_config(cfg):
    def pair(off):
        v, c = cfg[off], cfg[off + 1]
        return v, ((v + c) & 0xFF) == 0x55

    info = {}
    v, ok = pair(0x00)
    info["polling_hz"] = (CODE_TO_POLL.get(v, f"? (0x{v:02x})"), ok)
    info["dpi_stages"] = pair(0x02)
    info["dpi_current"] = pair(0x04)
    info["lod"] = pair(0x0A)
    dpis = []
    for i in range(8):
        b0, b1, b2, c = cfg[0x0C + 4 * i: 0x10 + 4 * i]
        x = ((b2 & 0x0C) << 6) | b0
        y = ((b2 & 0xC0) << 2) | b1
        mul = b2 & 0x03
        muly = (b2 >> 4) & 0x03
        dpis.append((hw_to_dpi(x, mul), hw_to_dpi(y, muly), chk([b0, b1, b2]) == c))
    info["dpi"] = dpis
    info["dpi_colors"] = [tuple(cfg[0x2C + 4 * i: 0x2F + 4 * i]) for i in range(8)]
    m, r, g, b, spd, bri, c = cfg[0xA0:0xA7]
    info["led"] = {
        "mode": LED_MODE_NAMES.get(m, f"0x{m:02x}"), "rgb": (r, g, b),
        "speed_raw": spd, "brightness_raw": bri,
        "checksum_ok": chk([m, r, g, b, spd, bri]) == c,
    }
    info["debounce_ms"] = pair(0xA9)
    info["motion_sync"] = pair(0xAB)
    v, ok = pair(0xAD)
    info["sleep_s"] = (v * 10, ok)
    info["angle_snap"] = pair(0xAF)
    info["ripple"] = pair(0xB1)
    info["led_off_moving"] = pair(0xB3)
    v, ok = pair(0xB5)
    info["auto_sleep_s"] = (v * 10, ok)
    info["hp_lp (oculto)"] = pair(0xB7)
    info["keys_raw"] = [cfg[0x60 + 4 * i: 0x64 + 4 * i].hex() for i in range(16)]
    return info


def bar_status(path=None, low=20, critical=10, with_dpi=True):
    """Estado para barras (formato de módulo custom do Waybar).

    Só a bateria é obrigatória: o receptor responde mesmo com o mouse dormindo.
    DPI/polling vêm da EEPROM e só aparecem se o mouse estiver acordado; a leitura
    usa timeout curto para não travar a barra.
    """
    out = {"text": "", "alt": "disconnected", "tooltip": "Mouse: receptor desconectado",
           "class": ["disconnected"], "percentage": 0}
    try:
        m = Pantera(path)
    except Exception:  # noqa: BLE001 (sem receptor, sem permissão, erro do hidapi)
        return out
    try:
        try:
            r = m.transact([CMD_POWER], timeout=0.5, retries=2)
        except IOError:
            r = None
        if r is None or r[1] != 0:
            out.update(alt="offline", tooltip="Mouse: sem resposta (desligado?)",
                       **{"class": ["offline"]})
            return out
        pct, charging = r[5], bool(r[6])
        state = "charging" if charging else "discharging"
        cls = [state]
        if not charging and pct <= critical:
            cls.append("critical")
        elif not charging and pct <= low:
            cls.append("low")
        tip = [f"Bateria: {pct}%" + (" (carregando)" if charging else "")]
        if with_dpi:
            try:
                b = m.transact([CMD_READ, 0, 0, 0, 6], timeout=0.3, retries=1)
                cfg = b[5:11]
                if b[1] == 0 and ((cfg[2] + cfg[3]) & 0xFF) == 0x55 and cfg[4] < 8:
                    n, cur = cfg[2], cfg[4]
                    d = m.transact([CMD_READ, 0, 0, 0x0C + 4 * cur, 4], timeout=0.3, retries=1)
                    if d[1] == 0:
                        tip.append(f"DPI: {decode_dpi(d[5:9])[0]} (estágio {cur + 1}/{n})")
                    hz = CODE_TO_POLL.get(cfg[0])
                    if hz:
                        tip.append(f"Polling: {hz} Hz")
            except IOError:
                pass  # mouse dormindo: só a bateria
        out.update(text=f"{pct}%", alt=state, tooltip="\n".join(tip),
                   percentage=pct, **{"class": cls})
        return out
    finally:
        m.close()


def cmd_bar(a):
    import json
    print(json.dumps(bar_status(a.path.encode() if a.path else None, a.low, a.critical,
                                not a.no_dpi), ensure_ascii=False), flush=True)


def cmd_info(m, a):
    cid, mid, st = m.handshake()
    print(f"dispositivo: {m.path.decode()}  cid=0x{cid:02x} mid=0x{mid:02x} status={st}")
    print(f"conexão: status=0x{m.connect_status():02x} (0 = ok)")
    p, charging, st = m.power()
    print(f"bateria: {p}%  carregando={bool(charging)}  status={st}")


def cmd_dump(m, a):
    cfg = m.read_eeprom(0, CONFIG_SIZE)
    for i in range(0, len(cfg), 16):
        print(f"{i:04x}: {cfg[i:i + 16].hex(' ')}")
    print()
    for k, v in decode_config(cfg).items():
        if k == "dpi":
            for i, (x, y, ok) in enumerate(v):
                print(f"  dpi[{i}] = {x} x {y}  {'ok' if ok else 'chk!'}")
        else:
            print(f"  {k}: {v}")


def cmd_read(m, a):
    data = m.read_eeprom(int(a.addr, 0), int(a.size, 0))
    print(data.hex(" "))


def cmd_polling(m, a):
    m.write_pair(0x00, POLL_TO_CODE[a.hz])
    print("ok")


def cmd_dpi(m, a):
    try:
        data = encode_dpi(a.dpi, a.y)
    except ValueError as e:
        sys.exit(str(e))
    m.write_eeprom(0x0C + 4 * a.stage, data)
    print("ok")


def cmd_stage(m, a):
    n = m.read_eeprom(0x02, 1)[0]
    if not 0 <= a.index < n:
        sys.exit(f"estágio deve ser de 0 a {n - 1} (há {n} estágios ativos)")
    m.write_pair(0x04, a.index)
    print("ok")


def cmd_stages(m, a):
    cur = m.read_eeprom(0x04, 1)[0]
    m.write_pair(0x02, a.count)
    if cur >= a.count:  # estágio atual não pode ficar fora da faixa
        m.write_pair(0x04, 0)
    print("ok")


def cmd_led(m, a):
    mode = LED_MODES[a.mode]
    rgb = [int(a.color[i:i + 2], 16) for i in (0, 2, 4)]
    m.write_eeprom(0xA0, encode_led(mode, rgb, a.speed, a.brightness, m.read_eeprom(0xA0, 7)))
    print("ok")


def cmd_set(m, a):
    addrs = {"lod": 0x0A, "debounce": 0xA9, "angle-snap": 0xAF, "ripple": 0xB1,
             "led-off-moving": 0xB3, "motion-sync": 0xAB}
    if a.name == "sleep":
        m.write_pair(0xAD, a.value // 10)
    elif a.name == "auto-sleep":
        valid = [v * 10 for v in AUTO_SLEEP_VALUES]
        if a.value not in valid:
            sys.exit(f"auto-sleep em segundos deve ser um de: {valid}")
        m.write_pair(0xB5, a.value // 10)
    else:
        m.write_pair(addrs[a.name], a.value)
    print("ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--path", help="ex.: /dev/hidraw4 (padrão: detectar)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("info", help="handshake, conexão e bateria").set_defaults(f=cmd_info)
    p = sp.add_parser("bar", help="uma linha JSON no formato do Waybar (bateria, DPI)")
    p.add_argument("--low", type=int, default=20, help="%% para a classe 'low' (padrão 20)")
    p.add_argument("--critical", type=int, default=10,
                   help="%% para a classe 'critical' (padrão 10)")
    p.add_argument("--no-dpi", action="store_true", help="não lê DPI/polling (só bateria)")
    p.set_defaults(f=None, bar=True)
    sp.add_parser("dump", help="lê e decodifica a config (0x00-0xB7)").set_defaults(f=cmd_dump)
    p = sp.add_parser("read", help="lê EEPROM bruta")
    p.add_argument("addr"); p.add_argument("size"); p.set_defaults(f=cmd_read)

    p = sp.add_parser("polling", help="[escrita] polling rate")
    p.add_argument("hz", type=int, choices=sorted(POLL_TO_CODE)); p.set_defaults(f=cmd_polling)
    p = sp.add_parser("dpi", help="[escrita] DPI de um estágio (0-7)")
    p.add_argument("stage", type=int, choices=range(8)); p.add_argument("dpi", type=int)
    p.add_argument("--y", type=int, help="DPI Y diferente do X"); p.set_defaults(f=cmd_dpi)
    p = sp.add_parser("stage", help="[escrita] estágio de DPI atual")
    p.add_argument("index", type=int); p.set_defaults(f=cmd_stage)
    p = sp.add_parser("stages", help="[escrita] quantos estágios de DPI ficam ativos (1-8)")
    p.add_argument("count", type=int, choices=range(1, 9)); p.set_defaults(f=cmd_stages)
    p = sp.add_parser("led", help="[escrita] LED principal")
    p.add_argument("mode", choices=LED_MODES)
    p.add_argument("--color", default="ff0000", help="RRGGBB")
    p.add_argument("--speed", type=int, default=5, choices=range(1, 11))
    p.add_argument("--brightness", type=int, default=10, choices=range(1, 11))
    p.set_defaults(f=cmd_led)
    p = sp.add_parser("set", help="[escrita] lod/debounce/sleep/auto-sleep/angle-snap/ripple/"
                                  "led-off-moving/motion-sync")
    p.add_argument("name", choices=["lod", "debounce", "sleep", "auto-sleep", "angle-snap",
                                    "ripple", "led-off-moving", "motion-sync"])
    p.add_argument("value", type=int); p.set_defaults(f=cmd_set)

    a = ap.parse_args()
    if getattr(a, "bar", False):  # nunca falha: a barra mostra o estado
        cmd_bar(a)
        return
    try:
        m = Pantera(a.path.encode() if a.path else None)
    except IOError as e:
        sys.exit(str(e))
    try:
        a.f(m, a)
    finally:
        m.close()


if __name__ == "__main__":
    main()
