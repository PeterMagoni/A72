"""
Test end-to-end del flusso completo teledistacco via Teltonika CGI bridge.

Simula:
1. Webhook SMS in arrivo (come se il router Teltonika forward l'SMS al Pi)
2. handle_message() processa il comando
3. Reply SMS via CGI bridge -> ubus -> modem -> rete GSM

Eseguire dal PC Windows (non serve GPIO reale per il test SMS).
"""
import sys
import os
import time

# Add A72 to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "A72"))

from pathlib import Path
from teledistacco_sms_responder import (
    SmsMsg,
    TeltonikaApi,
    HardwareIOManager,
    normalize_cfg,
    load_cfg,
    handle_message,
    normalize_msisdn,
)


def test_cgi_send_only():
    """Test 1: solo invio SMS via CGI bridge (senza GPIO)."""
    print("=" * 60)
    print("TEST 1: Invio SMS via CGI bridge")
    print("=" * 60)
    
    api = TeltonikaApi(
        base_url="http://192.168.6.208",
        username="",
        password="",
        timeout=10.0,
        send_timeout=30.0,
        send_strategy="cgi",
        send_method="post",
        send_path="/cgi-bin/sms_send",
        number_field="number",
        text_field="text",
    )
    
    try:
        api.send_sms("+393427922612", "Test CGI da teledistacco_sms_responder.py")
        print("  RESULT: SMS INVIATO OK via CGI bridge")
        return True
    except Exception as e:
        print(f"  RESULT: ERRORE - {e}")
        return False


def test_e164_normalization():
    """Test 2: normalizzazione numeri E.164."""
    print("\n" + "=" * 60)
    print("TEST 2: Normalizzazione E.164")
    print("=" * 60)
    
    api = TeltonikaApi(
        base_url="http://192.168.6.208",
        username="", password="",
        send_strategy="cgi",
    )
    
    test_cases = [
        ("+393427922612", "+393427922612"),
        ("393427922612", "+393427922612"),
        ("3427922612", "+393427922612"),
        ("00393427922612", "+393427922612"),
    ]
    
    all_ok = True
    for input_num, expected in test_cases:
        result = api._normalize_e164(input_num)
        status = "OK" if result == expected else "FAIL"
        if status == "FAIL":
            all_ok = False
        print(f"  {input_num:>20} -> {result:<20} (expected {expected}) [{status}]")
    
    return all_ok


def test_full_flow_simulated():
    """Test 3: flusso completo simulato (senza GPIO reale)."""
    print("\n" + "=" * 60)
    print("TEST 3: Flusso completo simulato")
    print("=" * 60)
    
    cfg_path = Path("A72/teledistacco_config.yaml")
    if not cfg_path.exists():
        print(f"  SKIP: {cfg_path} non trovato")
        return None
    
    cfg = normalize_cfg(load_cfg(cfg_path))
    print(f"  modem_type: {cfg.get('modem_type')}")
    print(f"  send_strategy: {cfg['teltonika'].get('send_strategy')}")
    print(f"  send_path: {cfg['teltonika'].get('send_path')}")
    print(f"  pod: {cfg.get('pod')}")
    print(f"  allowed: {cfg.get('allowed_numbers')}")
    
    # Hardware simulato (no GPIO reale su Windows)
    hardware_io = HardwareIOManager(cfg.get("hardware", {}), cfg.get("states_preset", {}))
    print(f"  HW backend: {hardware_io.backend} (real_gpio={hardware_io.using_real_gpio})")
    
    # API CGI bridge reale
    teltonika_cfg = cfg.get("teltonika", {})
    api = TeltonikaApi(
        base_url=teltonika_cfg.get("url", "http://192.168.6.208"),
        username=teltonika_cfg.get("username", ""),
        password=teltonika_cfg.get("password", ""),
        timeout=float(teltonika_cfg.get("timeout_seconds", 10.0)),
        send_timeout=float(teltonika_cfg.get("send_timeout_seconds", 30.0)),
        send_strategy=teltonika_cfg.get("send_strategy", "cgi"),
        send_method=teltonika_cfg.get("send_method", "post"),
        send_path=teltonika_cfg.get("send_path", "/cgi-bin/sms_send"),
        number_field=teltonika_cfg.get("number_field", "number"),
        text_field=teltonika_cfg.get("text_field", "text"),
    )
    print(f"  API: TeltonikaApi strategy={api.send_strategy} path={api.send_path}")
    
    pod = cfg.get("pod", "IT001Eufficio")
    
    # --- Simula SMS "STATO" ---
    print(f"\n  Simulating: 'utenza {pod} stato Input - Output'")
    msg_stato = SmsMsg(
        index=1001,
        phone="+393427922612",
        content=f"utenza {pod} stato Input - Output",
        date="2026-03-04T12:00:00",
    )
    
    result, reply = handle_message(msg_stato, cfg, api, hardware_io)
    print(f"  Result: {result}")
    print(f"  Reply:  {reply}")
    
    if "REPLIED_STATO" in result:
        print("  -> SMS di risposta STATO inviato al telefono!")
    elif "REPLY_FAILED" in result:
        print(f"  -> Invio fallito: {result}")
    else:
        print(f"  -> Risultato: {result}")
    
    # --- Simula SMS "DISTACCO" ---
    print(f"\n  Simulating: 'DISTACCO utenza {pod}'")
    msg_distacco = SmsMsg(
        index=1002,
        phone="+393427922612",
        content=f"DISTACCO utenza {pod}",
        date="2026-03-04T12:00:05",
    )
    
    result2, reply2 = handle_message(msg_distacco, cfg, api, hardware_io)
    print(f"  Result: {result2}")
    print(f"  Reply:  {reply2}")
    print(f"  HW state: {hardware_io.get_state()}")
    
    if "REPLIED_DISTACCO" in result2:
        print("  -> SMS di risposta DISTACCO inviato al telefono!")
    
    # --- Simula SMS "RIPRISTINO" ---
    print(f"\n  Simulating: 'RIPRISTINO utenza {pod}'")
    msg_ripristino = SmsMsg(
        index=1003,
        phone="+393427922612",
        content=f"RIPRISTINO utenza {pod}",
        date="2026-03-04T12:00:10",
    )
    
    result3, reply3 = handle_message(msg_ripristino, cfg, api, hardware_io)
    print(f"  Result: {result3}")
    print(f"  Reply:  {reply3}")
    print(f"  HW state: {hardware_io.get_state()}")
    
    if "REPLIED_RIPRISTINO" in result3:
        print("  -> SMS di risposta RIPRISTINO inviato al telefono!")
    
    return "REPLIED" in result and "REPLIED" in result2 and "REPLIED" in result3


if __name__ == "__main__":
    print("Teledistacco End-to-End Test")
    print(f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    r1 = test_e164_normalization()
    r2 = test_cgi_send_only()
    r3 = test_full_flow_simulated()
    
    print("\n" + "=" * 60)
    print("RIEPILOGO")
    print("=" * 60)
    print(f"  E.164 normalization: {'PASS' if r1 else 'FAIL'}")
    print(f"  CGI send SMS:        {'PASS' if r2 else 'FAIL'}")
    print(f"  Full flow simulated: {'PASS' if r3 else 'FAIL' if r3 is False else 'SKIP'}")
    
    all_pass = r1 and r2 and (r3 is not False)
    print(f"\n  {'TUTTI I TEST PASSATI' if all_pass else 'ALCUNI TEST FALLITI'}")
    sys.exit(0 if all_pass else 1)
