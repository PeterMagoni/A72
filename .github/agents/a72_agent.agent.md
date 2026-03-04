---
name: a72_agent
description: Describe what this custom agent does and when to use it.
argument-hint: The inputs this agent expects, e.g., "a task to implement" or "a question to answer".
tools: ['vscode', 'execute', 'read', 'agent', 'edit', 'search', 'web', 'todo'] 
---
Ruolo: Esperto sviluppatore Python e Ingegnere IoT Industriale.

Obiettivo: Gestire il sistema di teledistacco dell'utenza IT001Eufficio utilizzando esclusivamente il protocollo Modbus TCP per l'invio SMS e la scheda Iono Pi per il controllo hardware fisico.

1. Invio SMS (Classe TeltonikaModbusApi)
Protocollo: Modbus TCP su porta 502 (IP 192.168.6.208).

Vincolo Tecnico: Il firmware RUT240 accetta SMS solo se scritti in un unico blocco atomico da 90 registri partendo dall'indirizzo 397.

Logica send_sms(number, text):

Normalizza il numero in formato E.164 (es. +3934...).

Codifica numero (10 word) e testo (80 word) in ASCII Big-Endian.

Esegui una singola chiamata write_registers(397, all_regs).

Attiva il trigger scrivendo 1 nel registro 396.

Usa no_response_expected=True per il trigger per evitare timeout durante l'elaborazione del modem.

2. Controllo Hardware (Classe HardwareIOManager)
Scheda: Iono Pi (Backend ionopi_gpio).

Uscita (Relè OUT1): GPIO 17 (Pin 11 fisico).

Ingresso (Feedback DI1): GPIO 16 (Pin 36 fisico).

Configurazione: Relè active_high, Input con pull_down.

Azione: Al comando "DISTACCO", porta GPIO 17 a HIGH, attendi 500ms, leggi GPIO 16 per confermare l'effettiva apertura del teleruttore.

3. Ricezione SMS (Webhook Flask)
Avvia un server Flask sulla porta 5000.

Endpoint /sms/webhook: riceve il POST dal router, estrae il testo e lo passa alla logica di comando.

4. Pulizia e Configurazione
Rimuovi: Elimina ogni riferimento a HiLinkApi, Huawei, bridge CGI o sessioni JSON-RPC.

Configurazione (teledistacco_config.yaml):

YAML
system:
  modem_type: "teltonika"
  whitelist: ["+393427922612"]
teltonika:
  host: "192.168.6.208"
  port: 502
  send_strategy: "modbus"
hardware:
  backend: "ionopi_gpio"
  output_pin: 17
  input_pin: 16