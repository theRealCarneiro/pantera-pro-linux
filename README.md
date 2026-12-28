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
- **Energia:** tempo para dormir e leitura da bateria

## Requisitos

- Python 3
- [`hid`](https://pypi.org/project/hid/) (hidapi). Funciona tanto com o pacote
  ctypes quanto com o `hidapi` em Cython.
- Para a interface: GTK 4, libadwaita e PyGObject

No Arch: `sudo pacman -S python-hid gtk4 libadwaita python-gobject`

### Permissão no `/dev/hidraw`

Se der erro de permissão, crie `/etc/udev/rules.d/70-pantera.rules` com:

```
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="25a7", ATTRS{idProduct}=="fa7b|fa7c", TAG+="uaccess"
```

Depois rode `sudo udevadm control --reload && sudo udevadm trigger` e
reconecte o receptor.

## Uso

Interface gráfica:

```
python3 pantera_gtk.py
```

Linha de comando:

```
python3 pantera.py info               # handshake, conexão e bateria
python3 pantera.py dump               # lê e decodifica a configuração
python3 pantera.py dpi 0 1600         # estágio 1 = 1600 DPI
python3 pantera.py stages 2           # 2 estágios ativos
python3 pantera.py stage 0            # usa o estágio 1
python3 pantera.py polling 500
python3 pantera.py led steady --color 00ffff --brightness 10
python3 pantera.py set debounce 4     # lod/debounce/sleep/angle-snap/ripple/led-off-moving
```

Mexa no mouse antes de ler ou gravar. Quando ele está dormindo, só o receptor
responde e os comandos de EEPROM ficam sem resposta.

Faça um backup com `python3 pantera.py dump > backup.txt` antes de gravar
qualquer coisa.

## Estrutura

| Arquivo | Conteúdo |
|---|---|
| `pantera.py` | protocolo e CLI |
| `pantera_gtk.py` | interface GTK 4 / libadwaita |
| `PROTOCOLO.md` | documentação do protocolo HID e do mapa da EEPROM |
| `ghidra_scripts/` | scripts usados para descompilar o app oficial |

## Aviso

Projeto não oficial, sem relação com a Fallen. Use por sua conta e risco.
