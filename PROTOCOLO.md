# Protocolo HID – Fallen Pantera Wireless (PAW3395)

Obtido por engenharia reversa de `MouseFallenPanteraWireless.exe` (MFC, x86),
extraído do instalador Inno Setup com `innoextract` e descompilado no Ghidra
(`decomp.c`). Endereços entre colchetes são funções do binário.

Legenda: **[C]** confirmado no código, **[T]** testado no mouse real,
**[I]** inferência.

## Dispositivo

| Item | Valor |
|---|---|
| VID | `0x25A7` |
| PID | `0xFA7B` (cabo) e `0xFA7C` (receptor 2.4G) [C, T para FA7C] |
| CID / MID | `0x2A` / `0x02` (devolvidos pelo handshake) [T] |

O app abre duas coleções HID da mesma interface (`FUN_0040ddd0` em `0x40de00`):

| Handle | Usage page | Usage | Report | Tamanho | Uso |
|---|---|---|---|---|---|
| `hCmd` | `0xFF02` | `0x02` | Feature, ID `0x08` | 1 + 16 | envio de comandos (`HidD_SetFeature`) |
| `hNotify` | `0xFF01` | `0x00` | Input, ID `0x09` | 1 + 16 | respostas (`ReadFile` em thread) |

No Linux as duas aparecem no mesmo `/dev/hidraw*` (interface 1). Basta
`HIDIOCSFEATURE` (ou `hid_send_feature_report`) para enviar e `read()` no mesmo
fd para receber. [T]

## Formato do pacote [C, T]

Envio (feature report, 17 bytes):

```
[0]  0x08          report ID
[1]  cmd
[2]  0x00
[3]  addr_hi       (comandos de EEPROM)
[4]  addr_lo
[5]  len
[6..15] dados
[16] checksum = (0x55 - soma(bytes[0..15])) & 0xFF
```

Resposta (input report 0x09, 17 bytes) espelha o mesmo layout:
`[09, cmd, status, addr_hi, addr_lo, len, dados..., checksum]`.
`status == 0` significa OK. O app espera até 1 s pela resposta com o mesmo
`cmd` e repete o envio até 3 vezes (`FUN_00452090`, `FUN_00450580`).

Exemplo real (bateria):
```
TX 08 04 00 00 00 00 00 00 00 00 00 00 00 00 00 00 49
RX 09 04 00 00 00 02 23 00 00 00 00 00 00 00 00 00 23   -> 0x23 = 35 %, não carregando
```

## Comandos

| cmd | Nome no app | Request | Resposta | Status |
|---|---|---|---|---|
| `0x01` | CheckPsd (handshake) | len=8, 4 bytes aleatórios em [6..9] | `cid` em [10], `mid` em [11] | [C, T] |
| `0x02` | SendCMD / TellDrvStatus | `[02,00,00,00,01,valor]` | status | [C] |
| `0x03` | GetConnectStatus | vazio | status 0 = ok | [C, T] |
| `0x04` | GetPower | vazio | [6]=bateria %, [7]=carregando | [C, T] |
| `0x07` | WriteEEPROM | addr, len ≤ 10, dados | status | [C] |
| `0x08` | ReadEEPROM | addr, len ≤ 10 | dados a partir de [6] | [C, T] |
| `0x0E` | GetCurProfile | vazio | dados a partir de [6] | [C, T] |
| `0x0F` | status (o app usa antes de ações; [6]==0 → flag=1) | vazio | [6] | [C, T]; significado [I] |
| `0x10` | SetCurProfile | `[10,00,00,00,01,perfil]` | status | [C] |

ReadEEPROM e WriteEEPROM precisam do mouse acordado. Com o mouse dormindo, os
outros comandos são respondidos pelo receptor, mas `0x08` fica sem resposta.
Mexer no mouse antes resolve. [T]

Dump real de um mouse: polling 1000 Hz; DPI 800/26000/1600/2400/3200/
6400/12000/19000; debounce 4 ms; sleep 60 s; LED em OFF (`04 ff 00 ff 03 fc`,
ou seja, Streaming guardado com velocidade `03` e brilho `fc`); matriz de
botões: esquerdo, meio, direito, back, forward, DPI loop, fire, `08`, `07`,
DPI+, DPI−. Todos os checksums bateram. [T]

Ponto em aberto: `0x02` = 1 com 8 estágios válidos. Ou só um estágio está
ativo, ou o significado desse byte é outro. [I]

## Mapa da EEPROM (perfil)

Quase todo valor simples é um par `[v, 0x55 - v]`.

| Endereço | Conteúdo | Fonte |
|---|---|---|
| `0x00` | polling: `0x01`=1000 Hz, `0x02`=500, `0x04`=250, `0x08`=125 | [C] `FUN_00451e20` |
| `0x02` | número de estágios de DPI (1–8) | [C] |
| `0x04` | estágio de DPI atual | [C] |
| `0x0A` | LOD | [C] |
| `0x0C–0x2B` | 8 estágios de DPI, 4 bytes cada (ver abaixo) | [C] `FUN_00451a50` |
| `0x2C–0x4B` | cor de cada estágio: `[R, G, B, 0x55-R-G-B]` | [C] `FUN_00451930` |
| `0x4C–0x51` | efeito do DPI: `[modo,~, velocidade,~, brilho,~]` | [C] |
| `0x54–0x5D` | LED do logo: `[R,G,B,chk, modo,~, brilho,~, velocidade,~]` (só modelos com logo) | [C] |
| `0x60–0x9F` | matriz de botões: 16 × `[tipo, b1, b2, chk]` | [C] `FUN_00451ce0` |
| `0xA0–0xA6` | LED principal: `[modo, R, G, B, velocidade, brilho, chk]` | [C] `FUN_00411550` |
| `0xA9` | debounce (ms) | [C] |
| `0xAB` | motion sync (0/1) | [C] |
| `0xAD` | tempo para dormir ÷ 10 (chave `SleepTime` do Cfg) | [C] |
| `0xAF` | angle snapping | [C] |
| `0xB1` | ripple control | [C] |
| `0xB3` | apagar LED ao mover | [C] |
| `0xB5` | auto sleep, em unidades de 10 s (ver abaixo) | [C] |
| `0xB7` | modo do sensor HP/LP (1 = HP, 0 = LP); oculto neste modelo | [C] / [I] |

### Bytes que estavam sem nome

- **`0xAB` = motion sync.** O controle que grava esse byte (`+0x77c` na
  struct de configuração) é desenhado com o rótulo `tc_adv_str17`, que no
  `text.xml` é "Motion sync". O valor padrão do app é 1. [C]
- **`0xB5` = auto sleep.** O byte vem do diálogo `CAutoSleepDlg`, que só
  aparece em modelos com `ShowAutoSleep=1` no `Cfg.ini` (caso do MID 2). As
  opções são `1, 2, 3, 6, 12, 18, 24, 30, 36, 42, 48, 54, 60`. O app mostra
  `valor × 10` segundos e passa a exibir em minutos a partir de 60 s, então as
  opções vão de 10 s a 10 min. O padrão é 6 (1 min). [C]
  Qual é a diferença exata entre esse tempo e o `0xAD` não está no código do app,
  que só grava os dois. [I]
- **`0xB7` = HP/LP.** É um par de botões de rádio com os textos fixos "HP" e
  "LP" (`0x5A9F70`, `0x5A9F78`). O valor 1 marca HP e 0 marca LP; o padrão do app
  é 1. Os botões só são criados quando o modelo define uma posição para eles
  (campo `+0x660` do dispositivo), e o `Cfg.ini` do MID 2 não define. No mouse
  testado, `0xB7`/`0xB8` vêm `ff ff`, ou seja, EEPROM nunca gravada. Pelo nome
  e pelo sensor, HP/LP deve ser o modo High Performance / Low Power do PAW3395,
  mas isso é inferência. [C] / [I]
| `0x100–0x2FF` | dados de teclas combinadas | [C] |
| `0x301+` | macros, blocos de `0x180` bytes | [C] |

### Codificação do DPI (PAW3395) [C]

```
se dpi < 26100: hw = dpi/50 - 1,  mul = 0
senão:          hw = dpi/100 - 1, mul = 1

byte0 = hwX & 0xFF
byte1 = hwY & 0xFF
byte2 = ((hwX>>8 & 3) << 2 | mulX) | ((hwY>>8 & 3) << 2 | mulY) << 4
byte3 = 0x55 - byte0 - byte1 - byte2
```

Decodificação (`FUN_0040d4b0`): `x = ((b2 & 0x0C) << 6) | b0` e
`dpi = (x + 1) * (mul ? 100 : 50)`.

### LED principal (`0xA0`) [C]

| Modo no app | Byte |
|---|---|
| Steady | `2` |
| Breathing | `1` |
| Streaming | `0` |
| Neon | `3` |
| Single color flow | `5` |
| Colorful breathing | `7` |
| OFF | `4` (o app relê o bloco e só troca o modo) |

Valores de velocidade e brilho para os níveis 1 a 10 do app (tabelas em `0x5DE59C` e `0x5DE5A8`):

- velocidade: `FF E6 D2 BE AA 96 82 6E 46 28`
- brilho: `2D 32 4B 64 7D 96 AF C8 E1 FF`
- Streaming usa outras tabelas:
  - velocidade: `0A 09 08 07 06 05 04 03 02 01`
  - brilho: `48 5C 70 84 98 AC C0 D4 E8 FC`

### Códigos de botão (`0x60`) [C], `FUN_00410a50`

Cada entrada tem 3 bytes, com o tipo no primeiro:

| Função | Bytes |
|---|---|
| Esquerdo | `01 01 00` |
| Direito | `01 04 00` |
| Meio | `01 02 00` |
| Forward | `01 10 00` |
| Back | `01 08 00` |
| Desativado | `00 00 00` |
| DPI loop / + / − | `02 01 00` / `02 02 00` / `02 03 00` |
| Fire key | `04 <intervalo> <repetições>` |
| Duplo / triplo clique | `04 32 02` / `04 32 03` |
| Tecla de teclado / combo | tipo `05` (dados em `0x100+`) |
| Macro | `06 00 <índice>` |
| Polling rate switch | `07 ...` [I] |
| DPI lock | `0A <hwdpi> 00` |

A ordem física dos 16 índices da matriz ainda não foi mapeada. O app usa uma
tabela em `0x60677C`.

## Ferramenta

`pantera.py` implementa o protocolo:

```
python3 pantera.py info               # handshake, conexão, bateria (testado)
python3 pantera.py dump               # lê e decodifica 0x00-0xB7
python3 pantera.py read 0xa0 7        # leitura bruta
python3 pantera.py polling 1000       # [escrita]
python3 pantera.py dpi 0 1600         # [escrita] estágio 0 = 1600 DPI
python3 pantera.py stages 2           # [escrita] quantos estágios ficam ativos (0x02)
python3 pantera.py stage 1            # [escrita] estágio atual (0x04)
python3 pantera.py led steady --color 00ffff --brightness 10   # [escrita]
python3 pantera.py set debounce 4     # [escrita] lod/debounce/sleep/auto-sleep/angle-snap/ripple/led-off-moving/motion-sync
python3 pantera.py set auto-sleep 60  # [escrita] auto sleep em segundos (10, 20, 30, 60, 120 ... 600)
```

Os comandos de escrita gravam os mesmos endereços que o app oficial, mas ainda
não foram testados. Antes de usar qualquer um deles, rode `dump` e guarde a
saída como backup.
