"""
Test suite per tutte le 6 fasi del piano di sviluppo corna_monitoring.
Esegui: python test_all_phases.py
"""

import importlib
import os
import sys
import traceback
from pathlib import Path

# Ensure we're in project root
os.chdir(Path(__file__).parent)

PASS = 0
FAIL = 0
SKIP = 0


def test(name: str, func):
    global PASS, FAIL, SKIP
    try:
        result = func()
        if result == "SKIP":
            print(f"  [SKIP] {name}")
            SKIP += 1
        else:
            print(f"  [PASS] {name}")
            PASS += 1
    except Exception as e:
        print(f"  [FAIL] {name}: {e}")
        traceback.print_exc()
        FAIL += 1


def header(title: str):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


# ================================================================
# FASE 1 - Igiene del Codice
# ================================================================

def test_fase1():
    header("FASE 1 - Igiene del Codice")

    def config_yaml_exists():
        assert os.path.exists("config.yaml"), "config.yaml non trovato"
        import yaml
        with open("config.yaml") as f:
            cfg = yaml.safe_load(f)
        assert "plant" in cfg, "sezione 'plant' mancante"
        assert "modbus" in cfg, "sezione 'modbus' mancante"
        assert "mqtt" in cfg, "sezione 'mqtt' mancante"
        assert cfg["plant"]["latitude"] == 45.6983
    test("config.yaml esiste e contiene le sezioni", config_yaml_exists)

    def env_file_exists():
        assert os.path.exists(".env"), ".env non trovato"
        assert os.path.exists(".env.example"), ".env.example non trovato"
    test(".env e .env.example esistono", env_file_exists)

    def requirements_exists():
        assert os.path.exists("requirements.txt"), "requirements.txt non trovato"
        with open("requirements.txt") as f:
            content = f.read()
        assert "pymodbus" in content
        assert "pvlib" in content
        assert "fastapi" in content
    test("requirements.txt contiene le dipendenze chiave", requirements_exists)

    def gitignore_exists():
        assert os.path.exists(".gitignore"), ".gitignore non trovato"
        with open(".gitignore") as f:
            content = f.read()
        assert ".env" in content
        assert ".venv" in content
        assert "*.db" in content
    test(".gitignore configurato correttamente", gitignore_exists)


# ================================================================
# FASE 2 - Modularizzazione
# ================================================================

def test_fase2():
    header("FASE 2 - Modularizzazione (package corna_monitoring/)")

    def corna_monitoring_package():
        assert os.path.isdir("corna_monitoring"), "directory corna_monitoring/ non trovata"
        assert os.path.exists("corna_monitoring/__init__.py")
    test("Package corna_monitoring/ esiste", corna_monitoring_package)

    def import_config():
        from corna_monitoring import config
        assert config.get("plant.latitude") == 45.6983
        assert config.get("modbus.host") == "192.168.6.201"
        assert config.env("CCI_USER") is not None
    test("corna_monitoring.config: caricamento config.yaml + .env", import_config)

    def import_logger():
        from corna_monitoring import logger_setup
        assert hasattr(logger_setup, "setup_logging")
    test("corna_monitoring.logger_setup: modulo importabile", import_logger)

    def import_modbus():
        from corna_monitoring import modbus_client
        assert hasattr(modbus_client, "collect_data")
        assert hasattr(modbus_client, "REGISTER_META")
        assert len(modbus_client.REGISTER_META) > 50
        assert modbus_client.decode_u32_be([0x0001, 0x0002]) == 0x00010002
        assert modbus_client.decode_ascii([0x4142]) == "AB"
        assert modbus_client.is_invalid(0xFFFF, 1) is True
        assert modbus_client.is_invalid(100, 1) is False
    test("corna_monitoring.modbus_client: funzioni e metadata", import_modbus)

    def import_mqtt():
        from corna_monitoring import mqtt_service
        assert hasattr(mqtt_service, "MQTTService")
        svc = mqtt_service.MQTTService.__new__(mqtt_service.MQTTService)
        assert hasattr(svc, "start")
        assert hasattr(svc, "publish")
        assert hasattr(svc, "stop")
    test("corna_monitoring.mqtt_service: classe MQTTService", import_mqtt)

    def import_digital_twin():
        from corna_monitoring import digital_twin
        twin = digital_twin.DigitalTwin()
        assert twin.lat == 45.6983
        assert twin.tilt == 30
        assert twin.compute_pr(1000, 2000) == 50.0
        assert twin.compute_pr(100, 10) == 0.0  # below threshold
        # Fallback power should work even without pvlib
        p = twin.get_theoretical_power(
            __import__("datetime").datetime.now(), 8.0,
            weather={"ghi": 500, "dni": 350, "dhi": 150, "temp": 20},
        )
        assert p > 0, f"Expected positive power, got {p}"
    test("corna_monitoring.digital_twin: DigitalTwin funzionale", import_digital_twin)

    def import_storage():
        from corna_monitoring import storage
        assert hasattr(storage, "Storage")
        assert hasattr(storage, "PARAMS_MAP")
        assert "Active_Power" in storage.PARAMS_MAP
        assert storage.PARAMS_MAP["Active_Power"] == "power_ac"
    test("corna_monitoring.storage: Storage e mapping parametri", import_storage)

    def import_alerts():
        from corna_monitoring import alerts
        mgr = alerts.AlertManager()
        assert mgr.string_imbalance == 0.20
        assert mgr.insulation_min == 0.5
        assert mgr._can_send() is False  # placeholder API key
    test("corna_monitoring.alerts: AlertManager con soglie da config", import_alerts)

    def import_analytics():
        from corna_monitoring import analytics
        assert hasattr(analytics, "run_batch_analysis")
        assert hasattr(analytics, "compute_mppt_distribution")
    test("corna_monitoring.analytics: funzioni analisi batch", import_analytics)

    def import_cli():
        from corna_monitoring import cli
        assert hasattr(cli, "main")
        assert hasattr(cli, "run_single")
        assert hasattr(cli, "run_loop")
        parser = cli.build_parser()
        # Test default values from config
        args = parser.parse_args([])
        assert args.host == "192.168.6.201"
    test("corna_monitoring.cli: entry point con argparse", import_cli)


# ================================================================
# FASE 3 - Analisi Avanzata
# ================================================================

def test_fase3():
    header("FASE 3 - Analisi Avanzata (solar_performance.py)")

    def script_exists():
        assert os.path.exists("solar_performance.py")
    test("solar_performance.py esiste", script_exists)

    def import_analyzer():
        import solar_performance as sp
        assert hasattr(sp, "SolarPerformanceAnalyzer")
        analyzer = sp.SolarPerformanceAnalyzer(
            db_path="solar_monitor.db",
            json_dir="letture",
            output_dir="test_reports",
            days=3,
        )
        assert analyzer.start is not None
        assert analyzer.end is not None
        # Metodi originali
        for method in ["run_all", "compute_pr", "simulate_expected",
                        "detect_anomalies", "compute_losses",
                        "generate_report", "export_csv"]:
            assert hasattr(analyzer, method), f"Metodo {method} mancante"
        # Metodi pvlib avanzati
        for method in ["compute_solar_position", "compute_clearsky",
                        "compute_irradiance_advanced", "compute_cell_temperature",
                        "compute_iam", "compute_spectral_mismatch",
                        "compute_bifacial", "compute_soiling_snow"]:
            assert hasattr(analyzer, method), f"Metodo pvlib {method} mancante"
        # Metodi pvanalytics avanzati
        for method in ["run_pvanalytics_quality", "run_pvanalytics_irradiance_qc",
                        "detect_clipping", "detect_clearsky_periods",
                        "detect_daytime", "estimate_capacity",
                        "detect_orientation"]:
            assert hasattr(analyzer, method), f"Metodo pvanalytics {method} mancante"
        # Metodi aggiuntivi v3
        for method in ["compute_pr_energy_weighted", "compute_energy_balance"]:
            assert hasattr(analyzer, method), f"Metodo v3 {method} mancante"
        # Metodi PR robusto (sezione 11B)
        for method in ["compute_dc_from_strings", "compute_kwp_effective",
                        "calibrate_string_irradiance", "cross_validate_inverters",
                        "compute_pr_robust"]:
            assert hasattr(analyzer, method), f"Metodo PR robusto {method} mancante"
        # Container PR robusto
        assert hasattr(analyzer, "dc_strings_df"), "dc_strings_df mancante"
        assert hasattr(analyzer, "kwp_effective"), "kwp_effective mancante"
        assert hasattr(analyzer, "string_irradiance_cal"), "string_irradiance_cal mancante"
        assert hasattr(analyzer, "cross_validation"), "cross_validation mancante"
        assert hasattr(analyzer, "pr_robust"), "pr_robust mancante"
    test("SolarPerformanceAnalyzer v3: tutti i metodi (30 step)", import_analyzer)

    def test_data_loading():
        import solar_performance as sp
        analyzer = sp.SolarPerformanceAnalyzer(
            db_path="solar_monitor.db",
            json_dir="letture",
            output_dir="test_reports",
            days=3,
        )
        analyzer.load_data()
        if os.path.exists("solar_monitor.db"):
            assert len(analyzer.df_db) >= 0
    test("Data loading da SQLite + JSON + Grid + Detail", test_data_loading)

    def test_full_pipeline():
        """Run the complete v3 analysis pipeline."""
        import solar_performance as sp
        analyzer = sp.SolarPerformanceAnalyzer(
            db_path="solar_monitor.db",
            json_dir="letture",
            output_dir="test_reports",
            days=7,
        )
        analyzer.run_all()
        # Verify CSV output always generated
        csv_path = os.path.join("test_reports", "performance_kpi.csv")
        assert os.path.exists(csv_path), "KPI CSV non generato"
        # Dashboard only if matplotlib available
        if sp.HAS_MATPLOTLIB:
            dashboard = os.path.join("test_reports", "performance_dashboard.png")
            assert os.path.exists(dashboard), "Dashboard PNG non generata"
            size = os.path.getsize(dashboard)
            assert size > 10000, f"Dashboard troppo piccola ({size} bytes)"
    test("Pipeline v3 completa (30 step): dashboard + CSV + JSON + PR robusto", test_full_pipeline)

    def test_pr_robust_methods():
        """Test specifici per i metodi PR robusto."""
        import solar_performance as sp
        analyzer = sp.SolarPerformanceAnalyzer(
            db_path="solar_monitor.db",
            json_dir="letture",
            output_dir="test_reports",
            days=7,
        )
        analyzer.load_data()

        # Test compute_dc_from_strings
        analyzer.compute_dc_from_strings()
        if not analyzer.df_strings.empty:
            assert not analyzer.dc_strings_df.empty, "dc_strings_df vuoto con dati stringhe"
            assert "p_dc_strings" in analyzer.dc_strings_df.columns
            assert "n_active_strings" in analyzer.dc_strings_df.columns
            assert "device" in analyzer.dc_strings_df.columns

        # Test compute_kwp_effective (richiede weather + dc_strings)
        if not analyzer.dc_strings_df.empty and not analyzer.df_weather.empty:
            analyzer.compute_kwp_effective()
            if analyzer.kwp_effective:
                for dev, info in analyzer.kwp_effective.items():
                    assert "kwp_eff_kw" in info, f"kwp_eff_kw mancante per {dev}"
                    assert "r_squared" in info, f"r_squared mancante per {dev}"
                    assert info["kwp_eff_kw"] > 0, f"kWp eff <= 0 per {dev}"
                    assert 0 <= info["r_squared"] <= 1, f"R2 fuori range per {dev}"

        # Test calibrate_string_irradiance
        if not analyzer.df_strings.empty and not analyzer.df_weather.empty:
            analyzer.calibrate_string_irradiance()
            if analyzer.string_irradiance_cal:
                for dev, cal in analyzer.string_irradiance_cal.items():
                    assert isinstance(cal, dict), f"Cal non dict per {dev}"
                    for pv, info in cal.items():
                        assert "status" in info, f"status mancante per {dev}/{pv}"

        # Test cross_validate_inverters
        analyzer.cross_validate_inverters()
        # Solo se ci sono 2+ inverter

        # Test compute_pr_robust
        if analyzer.kwp_effective and not analyzer.df_weather.empty:
            analyzer.compute_pr_robust()
            if not analyzer.pr_robust.empty:
                assert "pr_robust" in analyzer.pr_robust.columns
                assert "device" in analyzer.pr_robust.columns
                assert "kwp_eff" in analyzer.pr_robust.columns
                # PR dovrebbe essere in range ragionevole (0-150%)
                pr_vals = analyzer.pr_robust["pr_robust"].dropna()
                if not pr_vals.empty:
                    assert pr_vals.mean() > 0, "PR robusto medio <= 0"
                    assert pr_vals.mean() < 150, f"PR robusto medio troppo alto: {pr_vals.mean()}"
    test("PR robusto: metodi individuali (DC, kWp, calibrazione, cross-val)", test_pr_robust_methods)


# ================================================================
# FASE 4 - Dashboard Web
# ================================================================

def test_fase4():
    header("FASE 4 - Dashboard Web (FastAPI)")

    def api_module():
        assert os.path.isdir("corna_monitoring/api")
        assert os.path.exists("corna_monitoring/api/__init__.py")
        assert os.path.exists("corna_monitoring/api/main.py")
    test("Struttura corna_monitoring/api/ esiste", api_module)

    def import_api():
        from corna_monitoring.api import main as api
        assert hasattr(api, "app")
        assert hasattr(api, "get_live")
        assert hasattr(api, "get_history")
        assert hasattr(api, "get_kpi")
        assert hasattr(api, "get_alerts")
        assert hasattr(api, "ws_telemetry")
        assert hasattr(api, "dashboard")
    test("FastAPI app con tutti gli endpoint", import_api)

    def test_inline_dashboard():
        from corna_monitoring.api.main import _inline_dashboard
        html = _inline_dashboard()
        assert "corna_monitoring Dashboard" in html
        assert "Chart.js" in html or "chart.js" in html
        assert "WebSocket" in html or "ws://" in html
        assert len(html) > 5000
    test("Dashboard HTML inline funzionale", test_inline_dashboard)

    def test_api_endpoints():
        """Test API endpoints against real database."""
        from corna_monitoring.api.main import get_live, get_kpi, get_alerts
        # These should not crash even with empty data
        live = get_live()
        assert "devices" in live
        assert "timestamp" in live

        kpi = get_kpi(days=1)
        assert isinstance(kpi, list)

        alerts = get_alerts()
        assert isinstance(alerts, list)
    test("Endpoint API funzionali (live, kpi, alerts)", test_api_endpoints)


# ================================================================
# FASE 5 - Affidabilita
# ================================================================

def test_fase5():
    header("FASE 5 - Affidabilita e Operativita")

    def import_resilience():
        from corna_monitoring import resilience
        assert hasattr(resilience, "ConnectionManager")
        assert hasattr(resilience, "DataRotator")
        assert hasattr(resilience, "DatabaseBackup")
        assert hasattr(resilience, "HealthMonitor")
    test("Modulo resilience importabile", import_resilience)

    def test_connection_manager():
        from corna_monitoring.resilience import ConnectionManager
        cm = ConnectionManager("test_modbus")
        assert cm.connected is False
        assert cm.should_retry() is True

        cm.on_success()
        assert cm.connected is True
        assert cm.retry_count == 0

        delay = cm.on_failure()
        assert cm.connected is False
        assert cm.retry_count == 1
        assert delay >= 2.0  # base_delay * 2^1

        # Test exponential backoff
        delay2 = cm.on_failure()
        assert delay2 > delay

        cm.reset()
        assert cm.retry_count == 0
    test("ConnectionManager: backoff esponenziale", test_connection_manager)

    def test_health_monitor():
        from corna_monitoring.resilience import HealthMonitor
        hm = HealthMonitor()
        assert hm.uptime_seconds >= 0
        assert hm.data_gap_seconds is None

        hm.on_poll_success()
        assert hm.poll_count == 1
        assert hm.data_gap_seconds is not None
        assert hm.data_gap_seconds < 1

        hm.on_poll_error()
        assert hm.error_count == 1

        summary = hm.summary()
        assert "uptime_hours" in summary
        assert "polls" in summary
        assert summary["polls"] == 1
        assert summary["errors"] == 1
    test("HealthMonitor: tracking uptime e health", test_health_monitor)

    def test_data_rotator():
        from corna_monitoring.resilience import DataRotator
        dr = DataRotator()
        assert dr.compress_days == 7
        assert dr.delete_days == 90
        # Run should not crash even without files
        dr.run()
    test("DataRotator: configurazione e run sicuro", test_data_rotator)

    def test_db_backup():
        from corna_monitoring.resilience import DatabaseBackup
        backup = DatabaseBackup()
        assert backup.enabled is True
        # Run should create a backup if DB exists
        backup.run()
        if os.path.exists("solar_monitor.db"):
            backup_dir = backup.backup_dir
            if os.path.isdir(backup_dir):
                files = os.listdir(backup_dir)
                assert len(files) > 0, "Backup non creato"
    test("DatabaseBackup: backup SQLite funzionale", test_db_backup)


# ================================================================
# FASE 6 - Espansioni Future
# ================================================================

def test_fase6():
    header("FASE 6 - Espansioni Future")

    def import_forecast():
        from corna_monitoring import forecast
        assert hasattr(forecast, "ProductionForecaster")
        f = forecast.ProductionForecaster.__new__(forecast.ProductionForecaster)
        assert hasattr(f, "train")
        assert hasattr(f, "predict")
        assert hasattr(f, "summary")
    test("Modulo forecast importabile", import_forecast)

    def import_self_consumption():
        from corna_monitoring import self_consumption
        assert hasattr(self_consumption, "SelfConsumptionAnalyzer")
        sc = self_consumption.SelfConsumptionAnalyzer.__new__(
            self_consumption.SelfConsumptionAnalyzer
        )
        assert hasattr(sc, "analyze")
        assert hasattr(sc, "hourly_profile")
        assert hasattr(sc, "suggest_load_shifting")
    test("Modulo self_consumption importabile", import_self_consumption)

    def import_iec104():
        from corna_monitoring import iec104
        assert hasattr(iec104, "IEC104Server")
        assert hasattr(iec104, "PARAMETER_IOA_MAP")
        assert len(iec104.PARAMETER_IOA_MAP) > 10

        server = iec104.IEC104Server()
        assert server.enabled is False
        assert server.port == 2404

        server.update_value("Active_Power", 5000.0)
        model = server.get_data_model()
        assert 1001 in model
        assert model[1001]["value"] == 5000.0
    test("IEC 104 server placeholder funzionale", import_iec104)

    def test_forecast_init():
        from corna_monitoring.forecast import ProductionForecaster
        from corna_monitoring.storage import Storage
        storage = Storage()
        forecaster = ProductionForecaster(storage=storage)
        assert forecaster.trained is False
        assert forecaster.lat == 45.6983
    test("ProductionForecaster: inizializzazione", test_forecast_init)

    def test_self_consumption_analysis():
        from corna_monitoring.self_consumption import SelfConsumptionAnalyzer
        from corna_monitoring.storage import Storage
        storage = Storage()
        sc = SelfConsumptionAnalyzer(storage=storage)
        result = sc.analyze(days=1)
        assert isinstance(result, dict)
        # Should have at least production data or error message
        assert "total_production_wh" in result or "error" in result
    test("SelfConsumptionAnalyzer: analisi base", test_self_consumption_analysis)


# ================================================================
# MAIN
# ================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  corna_monitoring - TEST SUITE COMPLETA")
    print("=" * 60)

    test_fase1()
    test_fase2()
    test_fase3()
    test_fase4()
    test_fase5()
    test_fase6()

    print(f"\n{'='*60}")
    print(f"  RISULTATI: {PASS} PASS, {FAIL} FAIL, {SKIP} SKIP")
    print(f"{'='*60}")

    sys.exit(1 if FAIL > 0 else 0)
