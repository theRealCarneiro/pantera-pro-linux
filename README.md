# pantera-pro-linux

Configurador para Linux do mouse **Fallen Pantera Pro Wireless** (sensor
PAW3395, receptor `25a7:fa7c`, cabo `25a7:fa7b`). Ele substitui o software
oficial, que só existe para Windows.

O protocolo foi obtido por engenharia reversa do app oficial e está documentado
em [PROTOCOLO.md](PROTOCOLO.md).

## O que dá para configurar

- **DPI:** até 8 estágios (50 a 26000, de 50 em 50), cor de cada estágio,
  quantos estágios ficam ativos e qual está em uso
- **Polling rate:** 125, 250, 500 ou 1000 Hz
- **Sensor:** LOD, debounce, angle snapping, ripple control e motion sync
- **LED:** efeito, cor, velocidade e brilho; opção de apagar ao mover
- **Energia:** tempo para dormir, auto sleep e leitura da bateria

## Requisitos

- Python 3
- [`hid`](https://pypi.org/project/hid/) (hidapi). Funciona tanto com o pacote
  ctypes quanto com o `hidapi` em Cython.
- Para a interface: GTK 4, libadwaita e PyGObject

No Arch: `sudo pacman -S python-hid gtk4 libadwaita python-gobject`

## Instalação

**Arch:** o PKGBUILD está em `packaging/arch/`:

```
packaging/arch/build.sh
sudo pacman -U packaging/arch/pantera-pro-linux-*.pkg.tar.zst
```

**Outras distros:**

```
sudo make install          # /usr/local; regra udev em /etc/udev/rules.d
sudo make uninstall
```

A instalação inclui uma regra udev (`data/70-pantera.rules`) que libera o
`/dev/hidraw` do mouse para o usuário logado, sem root. Reconecte o receptor
depois de instalar.

## Uso

Interface gráfica: abra **Pantera** no menu de aplicativos, ou rode
`pantera-gtk`.

Linha de comando:

```
pantera info               # handshake, conexão e bateria
pantera dump               # lê e decodifica a configuração
pantera dpi 0 1600         # estágio 1 = 1600 DPI
pantera stages 2           # 2 estágios ativos
pantera stage 0            # usa o estágio 1
pantera polling 500
pantera led steady --color 00ffff --brightness 10
pantera set debounce 4     # lod/debounce/sleep/auto-sleep/angle-snap/ripple/led-off-moving/motion-sync
pantera set auto-sleep 60  # auto sleep em segundos (10, 20, 30, 60, 120 ... 600)
pantera bar                # estado para barras, ver abaixo
```

Sem instalar, use `python3 pantera.py` e `python3 pantera_gtk.py` direto do
repositório.

## Barra (Waybar, Quickshell etc.)

`pantera bar` imprime uma linha JSON no formato de módulo custom do Waybar e
sai. Nunca termina com erro, então a barra sempre recebe um estado.

```
$ pantera bar
{"text": "35%", "alt": "discharging", "tooltip": "Bateria: 35%\nDPI: 1600 (estágio 1/2)\nPolling: 1000 Hz", "class": ["discharging"], "percentage": 35}
```

| Campo | Valores |
|---|---|
| `text` | `"35%"`, ou vazio sem mouse |
| `percentage` | 0–100 |
| `alt` | `discharging`, `charging`, `offline` (receptor sem resposta do mouse), `disconnected` (sem receptor) |
| `class` | `alt` mais `low` (≤ 20%) ou `critical` (≤ 10%) quando não está carregando |
| `tooltip` | bateria; DPI e polling só quando o mouse está acordado |

Opções: `--low N`, `--critical N`, `--no-dpi` (só bateria).

A bateria vem do receptor e não acorda o mouse, então dá para chamar a cada
30–60 s. Exemplo no Waybar:

```jsonc
"custom/mouse": {
  "exec": "pantera bar",
  "return-type": "json",
  "interval": 60,
  "format": "{icon} {text}",
  "format-icons": ["󰂎", "󰁺", "󰁼", "󰁾", "󰂀", "󰁹"]
}
```

Mexa no mouse antes de ler ou gravar. Quando ele está dormindo, só o receptor
responde e os comandos de EEPROM ficam sem resposta.

Faça um backup com `pantera dump > backup.txt` antes de gravar
qualquer coisa.

## Estrutura

| Arquivo | Conteúdo |
|---|---|
| `pantera.py` | protocolo e CLI |
| `pantera_gtk.py` | interface GTK 4 / libadwaita |
| `PROTOCOLO.md` | documentação do protocolo HID e do mapa da EEPROM |
| `ghidra_scripts/` | scripts usados para descompilar o app oficial |
| `data/` | atalho `.desktop` e regra udev |
| `Makefile` | instalação manual |
| `packaging/arch/` | PKGBUILD |

## Licença

[MIT](LICENSE)

## Aviso

Projeto não oficial, sem relação com a Fallen. Use por sua conta e risco.
