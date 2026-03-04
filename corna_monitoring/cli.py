"""CLI entry point: orchestrates all solarnet components."""

import argparse
import logging
import time
from datetime import datetime

from corna_monitoring import config
from corna_monitoring.logger_setup import setup_logging
from corna_monitoring.modbus_client import collect_data
from corna_monitoring.mqtt_service import MQTTService
from corna_monitoring.digital_twin import DigitalTwin
from corna_monitoring.storage import Storage
from corna_monitoring.alerts import AlertManager
from corna_monitoring.analytics import run_batch_analysis, compute_mppt_distribution

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Solarnet Monitoring System v2")
    cfg_modbus = config.modbus()

    parser.add_argument("host", nargs="?", default=cfg_modbus.get("host", "192.168.6.201"))
    parser.add_argument("device_id", nargs="?", type=int, default=10)
    parser.add_argument("device_ids", nargs="?", default="")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--timeout", type=float, default=cfg_modbus.get("timeout", 1.2))
    parser.add_argument("--retries", type=int, default=cfg_modbus.get("retries", 0))
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--framer", choices=["socket", "rtu"], default="socket")
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--interval", type=int, default=config.get("monitoring.interval", 5))
    parser.add_argument("--excel", type=str, default=config.get("storage.excel_file", "solar_monitor.xlsx"))
    return parser


def _process_device_ids(args) -> list[int]:
    ids_str = args.device_ids or str(args.device_id)
    ids = [int(x.strip()) for x in ids_str.split(",") if x.strip()]
    seen = set()
    return [d for d in ids if (d not in seen and not seen.add(d))]


def run_single(args, device_ids: list[int]):
    """Single-shot poll mode."""
    storage = Storage()
    mqtt_svc = MQTTService()
    mqtt_svc.start()
    twin = DigitalTwin()

    data = collect_data(
        args.host, 502, device_ids,
        timeout_s=args.timeout, retries=args.retries,
        trace=args.trace, framer=args.framer, full=args.full,
    )
    if data:
        weather = twin.get_weather()
        if weather:
            ts_weather = data[0]["Timestamp"]
            data.append({"Timestamp": ts_weather, "Device": "Weather",
                         "Parameter": "GHI_Irradiance", "Value": weather["ghi"], "Unit": "W/m2"})
            data.append({"Timestamp": ts_weather, "Device": "Weather",
                         "Parameter": "DNI_Irradiance", "Value": weather["dni"], "Unit": "W/m2"})
            data.append({"Timestamp": ts_weather, "Device": "Weather",
                         "Parameter": "DHI_Irradiance", "Value": weather["dhi"], "Unit": "W/m2"})
            data.append({"Timestamp": ts_weather, "Device": "Weather",
                         "Parameter": "Ambient_Temp", "Value": weather["temp"], "Unit": "°C"})

        wide = storage.pivot_results(data)
        if not wide.empty:
            inverters_cfg = config.inverters()
            for _, row in wide.iterrows():
                dev = row["device"]
                kwp = inverters_cfg.get(dev, {}).get("kwp", config.get("default_kwp", 6.0))
                row["expected_p"] = twin.get_theoretical_power(row["timestamp"], kwp, weather)
            storage.save_to_db(wide)

        mqtt_svc.publish(data)

        for row in data:
            addr_str = f"({row.get('Address', '????')})"
            val = row["Value"]
            val_str = f"{val:>10.2f}" if isinstance(val, (int, float)) else f"{str(val):>10}"
            logger.info("  %s | %-25s %s | %s %s", row["Device"], row["Parameter"],
                        addr_str, val_str, row["Unit"])

    mqtt_svc.stop()
    return 0


def run_loop(args, device_ids: list[int]):
    """Continuous monitoring mode."""
    storage = Storage()
    mqtt_svc = MQTTService()
    mqtt_svc.start()
    twin = DigitalTwin()
    alerts = AlertManager()

    inverters_cfg = config.inverters()
    mon = config.monitoring()
    night_start = mon.get("night_start", 17)
    night_end = mon.get("night_end", 7)
    report_hour = mon.get("report_hour", 21)

    all_data: list[dict] = []
    report_sent_today = False

    logger.info("Modalita loop: intervallo=%ds, host=%s, IDs=%s",
                args.interval, args.host, device_ids)

    try:
        while True:
            now = datetime.now()
            if now.hour == 0:
                report_sent_today = False

            # Night mode
            if now.hour < night_end or now.hour >= night_start:
                if now.hour == report_hour and now.minute == 0 and not report_sent_today:
                    logger.info("Generazione report giornaliero...")
                    _generate_daily_report(storage, twin, alerts)
                    report_sent_today = True

                if now.minute % 30 == 0 and now.second < 10:
                    logger.info("Modalita Notte: monitoraggio in pausa")
                time.sleep(10)
                continue

            t_start = time.time()

            try:
                cycle_ts = datetime.now()
                new_rows = collect_data(
                    args.host, 502, device_ids,
                    timeout_s=args.timeout, retries=args.retries,
                    trace=args.trace, framer=args.framer, full=args.full,
                )
                for r in new_rows:
                    r["Timestamp"] = cycle_ts

                if new_rows:
                    weather = twin.get_weather()
                    if weather:
                        new_rows.append({"Timestamp": cycle_ts, "Device": "Weather",
                                         "Parameter": "GHI_Irradiance", "Value": weather["ghi"], "Unit": "W/m2"})
                        new_rows.append({"Timestamp": cycle_ts, "Device": "Weather",
                                         "Parameter": "DNI_Irradiance", "Value": weather["dni"], "Unit": "W/m2"})
                        new_rows.append({"Timestamp": cycle_ts, "Device": "Weather",
                                         "Parameter": "DHI_Irradiance", "Value": weather["dhi"], "Unit": "W/m2"})
                        new_rows.append({"Timestamp": cycle_ts, "Device": "Weather",
                                         "Parameter": "Ambient_Temp", "Value": weather["temp"], "Unit": "°C"})

                    wide = storage.pivot_results(new_rows)
                    total_expected = 0.0

                    if not wide.empty:
                        for idx, row in wide.iterrows():
                            dev = row["device"]
                            kwp = inverters_cfg.get(dev, {}).get("kwp", config.get("default_kwp", 6.0))
                            expected = twin.get_theoretical_power(row["timestamp"], kwp, weather)
                            wide.at[idx, "expected_p"] = expected
                            total_expected += expected

                            if "Inverter" in dev:
                                alerts.check_anomalies(dev, row.to_dict())

                        storage.save_to_db(wide)

                        # MPPT distribution
                        mppt_rows = compute_mppt_distribution(new_rows, wide)
                        new_rows.extend(mppt_rows)

                        # Batch analysis
                        try:
                            query = "SELECT * FROM power_logs WHERE device LIKE 'Inverter_%' AND timestamp > datetime('now', '-24 hours')"
                            hist_df = storage.query_df(query)
                            if not hist_df.empty:
                                hist_df = hist_df.set_index("timestamp")
                                run_batch_analysis(hist_df)
                        except Exception as e:
                            logger.debug("Batch analysis skipped: %s", e)

                    p_ac = sum(r["Value"] for r in new_rows
                               if r["Parameter"] == "Active_Power" and r["Value"] is not None)
                    pr_inst = twin.compute_pr(p_ac, total_expected)
                    alerts.check_pr_anomaly(pr_inst)

                    if total_expected > 0:
                        new_rows.append({"Timestamp": cycle_ts, "Device": "System",
                                         "Parameter": "Expected_Power", "Value": round(total_expected, 2), "Unit": "W"})
                        new_rows.append({"Timestamp": cycle_ts, "Device": "System",
                                         "Parameter": "Performance_Ratio", "Value": round(pr_inst, 2), "Unit": "%"})

                    mqtt_svc.publish(new_rows)

                    all_data.extend(new_rows)
                    if len(all_data) > 10000:
                        all_data = all_data[-5000:]

                    logger.info("Poll OK: P_AC=%.0fW | Theo=%.0fW | PR=%.1f%%", p_ac, total_expected, pr_inst)

                    storage.save_to_excel(all_data)
                    storage.save_to_json(new_rows, cycle_ts)
                else:
                    logger.warning("Nessun dato ricevuto dal polling")

            except Exception as e:
                logger.error("Errore ciclo polling: %s", e)

            elapsed = time.time() - t_start
            time.sleep(max(0, args.interval - elapsed))

    except KeyboardInterrupt:
        logger.info("Monitoraggio interrotto dall'utente")
        mqtt_svc.stop()
        return 0


def _generate_daily_report(storage: Storage, twin: DigitalTwin, alerts: AlertManager):
    """Generate daily performance report and send via WhatsApp."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        logger.warning("matplotlib non disponibile — report grafico saltato")
        return

    try:
        query = "SELECT * FROM power_logs WHERE device LIKE 'Inverter_%' AND timestamp > datetime('now', '-24 hours')"
        df = storage.query_df(query)
        if df.empty:
            return

        df = df.set_index("timestamp")

        plt.figure(figsize=(12, 6))
        for dev in df["device"].unique():
            dev_df = df[df["device"] == dev].resample("15min").mean(numeric_only=True)
            plt.plot(dev_df.index, dev_df["power_ac"], label=f"{dev} Reale (W)")

        theo_df = df.resample("15min").mean(numeric_only=True)
        if "expected_p" in theo_df.columns:
            plt.plot(theo_df.index, theo_df["expected_p"],
                     label="Teorico (Meteo)", linestyle="--", color="red", alpha=0.7)

        plt.title(f"Performance Impianto - {datetime.now().strftime('%d/%m/%Y')}")
        plt.ylabel("Potenza (W)")
        plt.xlabel("Ora")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig("daily_report.png")
        plt.close()

        day_df = df[df["expected_p"] > 100]
        if not day_df.empty:
            real_sum = day_df["power_ac"].sum()
            theo_sum = day_df["expected_p"].sum()
            pr = (real_sum / theo_sum * 100) if theo_sum > 0 else 0
            msg = (f"📊 *Report Giornaliero Solarnet*\n"
                   f"Resa Reale: {real_sum / 1000 / 12:.1f} kWh (stimati)\n"
                   f"Efficienza Media (PR): {pr:.1f}%")
            alerts.send_whatsapp(msg)
            logger.info("Report giornaliero inviato (PR=%.1f%%)", pr)

    except Exception as e:
        logger.error("Report generation error: %s", e)


def main() -> int:
    setup_logging()
    args = build_parser().parse_args()

    if args.debug:
        setup_logging("DEBUG")

    device_ids = _process_device_ids(args)

    plant = config.plant()
    logger.info("SolarNet Monitor v2.0 Starting")
    logger.info("Target: %s:502 | IDs: %s", args.host, device_ids)
    logger.info("Impianto: %s (%.4f, %.4f)", plant.get("name", ""), plant.get("latitude"), plant.get("longitude"))

    if args.loop:
        return run_loop(args, device_ids)
    else:
        return run_single(args, device_ids)


if __name__ == "__main__":
    raise SystemExit(main())
