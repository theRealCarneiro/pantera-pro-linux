# AGENTS.md

Instruções para agentes de código (opencode, Codex, Cursor etc.) neste
repositório. Converse com o mantenedor em **português do Brasil**.

Se existir um `NOTAS_AGENTE.md` na raiz, leia também. Ele fica fora do git e
tem o contexto local da máquina do mantenedor (estado do mouse dele, caminhos,
histórico da conversa).

## O que é

Configurador para Linux do mouse **Fallen Pantera Pro Wireless** (sensor
PAW3395, receptor `25a7:fa7c`, cabo `25a7:fa7b`), feito por engenharia reversa
do app oficial de Windows. Python puro, sem build.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `pantera.py` | protocolo HID e CLI (`info`, `dump`, `read`, `dpi`, `stage`, `stages`, `polling`, `led`, `set`, `bar`) |
| `pantera_gtk.py` | interface GTK 4 / libadwaita; reaproveita `encode_dpi`, `encode_led` etc. do `pantera.py` |
| `PROTOCOLO.md` | **fonte de verdade** do protocolo e do mapa da EEPROM. Marca o que está confirmado no código [C], testado no mouse [T] e inferido [I] |
| `README.md` | uso, instalação, formato do `pantera bar` |
| `Makefile` | `make install` / `uninstall` (`PREFIX`, `DESTDIR`, `UDEVDIR`) |
| `data/` | `.desktop` (`br.gabriel.Pantera`) e regra udev `70-pantera.rules` |
| `packaging/arch/` | `PKGBUILD` que constrói da working tree, `.SRCINFO`, `build.sh` |
| `ghidra_scripts/` | scripts do Ghidra usados na engenharia reversa |

Fora do git (`.gitignore`), por serem proprietários: o instalador da Fallen,
`inno/` (app extraído, `Cfg.ini`, `text.xml`), `decomp.c` (decompilação do
Ghidra, funções marcadas com `// ==== FUN_xxx @ endereço ====`) e
`ghidra_proj/`. Se estiverem na pasta, use para continuar a engenharia reversa,
mas **nunca** os adicione ao git.

## Protocolo em resumo

Tudo passa pelo `/dev/hidraw*` da interface 1. Envio por Feature report `0x08`
(usage page `0xFF02`), resposta por Input report `0x09` (`0xFF01`), 17 bytes:
`[08, cmd, 00, addr_hi, addr_lo, len, dados…, chk]`, com
`chk = (0x55 − soma) & 0xFF`. Quase todo valor da EEPROM é um par
`[v, 0x55 − v]`. Detalhes no `PROTOCOLO.md`.

Com o mouse dormindo, o receptor responde a handshake, bateria e status, mas
ReadEEPROM/WriteEEPROM (`0x08`/`0x07`) ficam sem resposta. É preciso mexer no
mouse antes.

## Convenções

- Ao descobrir algo do protocolo, atualize o `PROTOCOLO.md` com o endereço da
  função no binário e a marcação [C]/[T]/[I].
- `pantera.py` precisa funcionar com os dois pacotes Python chamados `hid`
  (ctypes `hid.Device` e cython `hid.device`). Use a classe `_HidDev`.
- A versão fica em `__version__` no `pantera.py`. O `packaging/arch/build.sh`
  sincroniza com o PKGBUILD e regenera o `.SRCINFO`.
- Textos de interface e documentação em português do Brasil.
- **`pantera bar`** é um contrato usado por barras (Waybar, Quickshell). Não
  mude os campos: uma linha JSON com `text`, `alt`, `tooltip`, `class`,
  `percentage`; `alt` ∈ `discharging | charging | offline | disconnected`;
  `class` inclui `low`/`critical`; sempre sai com código 0 e em menos de 1 s.

## Testes

Não há suíte ainda. Antes de mexer na interface, vale criar `tests/` com um
teste que carrega um dump real da EEPROM em `Window.populate()`, chama
`build_config()` e confere quais blocos mudam (aplicar sem mudanças deve gravar
0 blocos). Também confira `encode_dpi`/`decode_dpi` contra os bytes do dump.
Mínimo antes de entregar: `python -m py_compile pantera.py pantera_gtk.py`.

## Regras

- **Não grave nada no mouse sem o mantenedor pedir.** Leituras (`info`, `dump`,
  `read`, `bar`) são seguras. Antes de escrever, sugira
  `pantera dump > backup.txt`.
- Não publique código, binários ou decompilação da Fallen.
- Commits e pushes ficam com o mantenedor, a menos que ele peça.

## Pendências

1. Ordem física dos 16 slots de botão (`0x60`–`0x9F`) e remapeamento no CLI e
   na interface. O app usa uma tabela em `0x60677C`.
2. Macros (`0x100+` combinações, `0x301+` blocos de `0x180`).
3. Diferença real entre `0xAD` (sleep) e `0xB5` (auto sleep): precisa de teste.
4. Avisos espontâneos do mouse (`OnDeviceBehavior`, `FUN_004503f0`),
   provavelmente troca de DPI pelo botão.
5. Testar no mouse a escrita de LED e o botão Aplicar da interface.
