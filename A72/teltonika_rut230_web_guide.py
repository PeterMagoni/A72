#!/usr/bin/env python3
"""
Configurazione Teltonika RUT230 via UI Web (alternativa a SSH).

Se SSH non è disponibile o disabilitato, usa questa GUI per:
1. Accedere al pannello di controllo tramite browser
2. Abilitare webhook SMS
3. Configurare numeri bianchi
4. Test invio SMS

Questo script apre il browser con le istruzioni passo-passo.
"""

import webbrowser
import time
from typing import Optional


class RUT230WebConfig:
    """Istruzioni passo-passo per configurazione via web."""

    def __init__(self, host: str = "192.168.1.1"):
        self.host = host
        self.base_url = f"http://{host}"

    def print_instructions(self):
        """Stampa istruzioni di configurazione via web."""
        instructions = f"""
╔════════════════════════════════════════════════════════════════════════════╗
║              CONFIGURAZIONE TELTONIKA RUT230 - VIA WEB UI                  ║
╚════════════════════════════════════════════════════════════════════════════╝

1. ACCESSO AL PANNELLO DI CONTROLLO
   └─ Apri browser: {self.base_url}
   └─ Username: admin
   └─ Password: admin (default)

2. NAVIGAZIONE MENU (UI della versione HW: RUT230 v2.20+)
   └─ Menu principale → Services → SMS Gateway
   └─ Oppure: Status → Services → SMS Gateway
   └─ Oppure: Administration → Services → SMS

3. CONFIGURAZIONE SMS WEBHOOK
   ┌─────────────────────────────────────────────────────────────────────────┐
   │ SEZIONE: SMS Gateway / Incoming SMS                                     │
   ├─────────────────────────────────────────────────────────────────────────┤
   │ ☑ Enable Webhook: ON                                                    │
   │ ☑ Enable Rules: ON                                                      │
   │                                                                          │
   │ Webhook Method: POST                                                    │
   │ Webhook URL: http://<TUO_IP>:5000/sms/webhook                          │
   │              (Esempio: http://192.168.1.100:5000/sms/webhook)          │
   │                                                                          │
   │ Webhook Content Type: application/json                                  │
   │ Webhook Timeout: 10 (secondi)                                           │
   └─────────────────────────────────────────────────────────────────────────┘

4. WHITELIST NUMERI (FACOLTATIVO)
   ┌─────────────────────────────────────────────────────────────────────────┐
   │ SEZIONE: SMS Rules / Incoming SMS Rules                                 │
   ├─────────────────────────────────────────────────────────────────────────┤
   │ Crea regola:                                                            │
   │   Name: "Allow +393427922612"                                           │
   │   Sender Number: +393427922612 (oppure * per accettare tutti)          │
   │   Action: Accept (oppure "Forward to webhook")                          │
   │                                                                          │
   │ Poi aggiungi altre regole per altri numeri bianchi...                  │
   └─────────────────────────────────────────────────────────────────────────┘

5. SALVA CONFIGURAZIONE
   └─ Clicca "Save" oppure "Apply"
   └─ Attendi riavvio servizi SMS (~10 secondi)

6. VERIFICA FUNZIONAMENTO
   ┌─────────────────────────────────────────────────────────────────────────┐
   │ Invia SMS di prova dal tuo telefono al numero della SIM del RUT230:    │
   │                                                                          │
   │   Messaggio: "DISTACCO"                                                 │
   │                                                                          │
   │ Se il webhook è configurato correttamente, il server Flask riceverà     │
   │ una POST e attiverà il relè GPIO 17 per il teledistacco.              │
   └─────────────────────────────────────────────────────────────────────────┘

7. VISIBILITA' IN LOGS (Monitoraggio)
   └─ Menu: Status → System Logs → SMS Gateway Log
   └─ Verifica che gli SMS in arrivo siano registrati
   └─ Controlla anche il log del webhook (Flask) sul PC remoto

╔════════════════════════════════════════════════════════════════════════════╗
║                     PARAMETRI WEBHOOK - EXPECTED FORMAT                    ║
╚════════════════════════════════════════════════════════════════════════════╝

Il RUT230 invierà POST in JSON con questo payload:

{{
  "from": "+393427922612",
  "text": "DISTACCO",
  "timestamp": "2026-03-05T14:32:10+00:00",
  "sim_slot": 1
}}

Oppure (variant):

{{
  "from": "3427922612",
  "message": "DISTACCO",
  "token": "abc123"
}}

Adatta il Flask endpoint per gestire ambo i formati.

╔════════════════════════════════════════════════════════════════════════════╗
║                      TROUBLESHOOTING                                       ║
╚════════════════════════════════════════════════════════════════════════════╝

[PROBLEMA] Webhook non riceve POST
├─ ✓ Verifica che Flask sia in ascolto: python -m flask run --host 0.0.0.0
├─ ✓ Verifica firewall: ping 192.168.1.100 dal router
├─ ✓ Test manuale: curl -X POST http://192.168.1.100:5000/sms/webhook -d...
└─ ✓ Abilita SMS Log nel RUT230 per debug

[PROBLEMA] SMS non arrivano al router
├─ ✓ Verifica che SIM abbia segnale GSM (LED sul router)
├─ ✓ Test: invia SMS da un altro numero
├─ ✓ Verifica quota Incoming SMS sul RUT230 non piena
└─ ✓ Restart del servizio SMS: reboot router

[PROBLEMA] Accesso web 192.168.1.1 non funziona
├─ ✓ Verifica che il router sia acceso e raggiungibile: ping 192.168.1.1
├─ ✓ Prova con browser diverso (Safari/Chrome/Firefox)
├─ ✓ Svuota cache browser (Ctrl+Shift+Del)
└─ ✓ Reset factory (tasto "Reset" sul retro per 15 sec)

╔════════════════════════════════════════════════════════════════════════════╗
║                 VIDEO GUIDE (NON DISPONIBILE VIDEO)                        ║
╚════════════════════════════════════════════════════════════════════════════╝

Consulta la documentazione ufficiale Teltonika:
https://wiki.teltonika-networks.com/view/RUT230_Webhook

"""
        print(instructions)

    def open_browser(self):
        """Apri il browser al pannello di controllo."""
        print(f"\n→ Apertura {self.base_url} nel browser...")
        time.sleep(1)
        webbrowser.open(self.base_url)
        print(f"✓ Browser aperto!")


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Configurazione Teltonika RUT230 - Guida Web"
    )
    parser.add_argument(
        "--host",
        default="192.168.1.1",
        help="IP del RUT230",
    )
    parser.add_argument(
        "--open-browser",
        action="store_true",
        help="Apri browser automaticamente",
    )

    args = parser.parse_args()

    config = RUT230WebConfig(host=args.host)
    config.print_instructions()

    if args.open_browser:
        config.open_browser()


if __name__ == "__main__":
    main()
