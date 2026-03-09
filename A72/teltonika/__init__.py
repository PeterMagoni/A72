"""
teltonika — Pacchetto Python per integrazione router Teltonika (RUT230, RUT240, RUT241)

Struttura:
    base.py     → SMSMessage, LinkBudget, TeltonikaRouter (ABC)
    legacy.py   → TeltonikaLegacy    (RUT230/RUT240 fw<7.0, CGI HTTP GET/POST)
    modern.py   → TeltonikaModern    (RUT241/RUT240 fw≥7.0, Web API REST + JWT/Basic)
    lowlevel.py → TeltonikaLowLevel  (Universale via SSH + gsmctl)
    webhook.py  → TeltonikaWebhookReceiver (Flask push receiver)
    factory.py  → RouterFactory      (auto-detection + from_config)

Utilizzo rapido:

    from teltonika import RouterFactory, LinkBudget

    # Istanza automatica dalla configurazione YAML
    import yaml
    with open("teledistacco_config.yaml") as f:
        cfg = yaml.safe_load(f)
    router = RouterFactory.from_config(cfg)

    # Invio SMS
    router.send_sms("+393471234567", "Alert impianto fotovoltaico")

    # Lettura SMS
    for msg in router.read_sms():
        print(msg)

    # Link Budget
    quality = router.get_signal_quality()
    print(f"{quality['quality']} — {quality['dbm']} dBm")

    # Oppure calcolo diretto da CSQ
    budget = LinkBudget.analyze(csq=20)
    # → {'csq': 20, 'dbm': -73, 'quality': 'Ottima', 'signal_ok': True}
"""

from .base import LinkBudget, SMSMessage, TeltonikaRouter
from .factory import RouterFactory
from .legacy import TeltonikaLegacy
from .lowlevel import TeltonikaLowLevel
from .modern import TeltonikaModern
from .webhook import TeltonikaWebhookReceiver

__all__ = [
    # Strutture dati
    "SMSMessage",
    "LinkBudget",
    # Base class
    "TeltonikaRouter",
    # Implementazioni
    "TeltonikaLegacy",
    "TeltonikaModern",
    "TeltonikaLowLevel",
    "TeltonikaWebhookReceiver",
    # Factory
    "RouterFactory",
]
