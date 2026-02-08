#!/usr/bin/env python3
"""
PV String Analysis Script
Analyzes JSONL data from Huawei SUN2000 inverters
  Inverter_2: SUN2000-8KTL (8 kWp)
  Inverter_8: SUN2000-36KTL (36 kWp)
"""

import json
import os
import sys
from collections import defaultdict
from datetime import datetime
import statistics

# ============================================================================
# CONFIGURATION
# ============================================================================
LETTURE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "letture")
INVERTER_KWP = {"Inverter_2": 8.0, "Inverter_8": 36.0}

# MPPT pairing for Inverter_8 (SUN2000-36KTL): pairs share same voltage
MPPT_PAIRS = {
    "MPPT1": ("PV1", "PV2"),
    "MPPT2": ("PV3", "PV4"),
    "MPPT3": ("PV5", "PV6"),
    "MPPT4": ("PV7", "PV8"),
}

PV_STRINGS = [f"PV{i}" for i in range(1, 9)]

# Sanity limits for filtering sentinel / bogus values
MAX_STRING_CURRENT = 20.0   # A (normal PV string < 15A)
MAX_STRING_VOLTAGE = 1200.0 # V
MIN_POWER_THRESHOLD = 50.0  # W - minimum for efficiency calc

# ============================================================================
# STEP 1: Load ALL JSON files
# ============================================================================
print("=" * 80)
print("STEP 1: LOADING ALL JSONL FILES FROM letture/")
print("=" * 80)

all_records = []
file_count = 0
error_count = 0
json_files = sorted([
    f for f in os.listdir(LETTURE_DIR)
    if f.startswith("solar_data_") and f.endswith(".json")
])
print(f"Found {len(json_files)} solar_data files")

for fname in json_files:
    fpath = os.path.join(LETTURE_DIR, fname)
    file_count += 1
    with open(fpath, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                all_records.append(rec)
            except json.JSONDecodeError:
                error_count += 1

print(f"Loaded {len(all_records):,} total records from {file_count} files ({error_count} parse errors)")

# Get date range
timestamps_all = [r.get("Timestamp", "") for r in all_records if r.get("Timestamp")]
if timestamps_all:
    print(f"Date range: {min(timestamps_all)[:19]}  -->  {max(timestamps_all)[:19]}")

# Count by device
device_counts = defaultdict(int)
for r in all_records:
    device_counts[r.get("Device", "?")] += 1
print("\nRecords per device:")
for dev, cnt in sorted(device_counts.items()):
    print(f"  {dev}: {cnt:,}")

# ============================================================================
# STEP 2: Build per-timestamp, per-device lookup tables
# ============================================================================
print("\n" + "=" * 80)
print("STEP 2: BUILDING INDEXED DATA STRUCTURES")
print("=" * 80)

# Index: (timestamp, device) -> {param: value}
data_index = defaultdict(dict)
for r in all_records:
    ts = r.get("Timestamp", "")
    dev = r.get("Device", "")
    param = r.get("Parameter", "")
    val = r.get("Value")
    if ts and dev and param:
        data_index[(ts, dev)][param] = val

# Get unique timestamps that have inverter data
inverter_timestamps = set()
for (ts, dev) in data_index:
    if dev.startswith("Inverter_"):
        inverter_timestamps.add(ts)
inverter_timestamps = sorted(inverter_timestamps)
print(f"Unique inverter timestamps: {len(inverter_timestamps)}")

# Get GHI data indexed by timestamp
ghi_by_ts = {}
for (ts, dev), params in data_index.items():
    if dev == "Weather" and "GHI_Irradiance" in params:
        ghi_by_ts[ts] = params["GHI_Irradiance"]
print(f"Timestamps with GHI data: {len(ghi_by_ts)}")

# ============================================================================
# STEP 3: PV String Statistics per Inverter
# ============================================================================
print("\n" + "=" * 80)
print("STEP 3: PV STRING STATISTICS PER INVERTER")
print("=" * 80)

# Store results for later steps
inv_ts_dc_strings = {}   # inv -> {ts -> dc_sum_from_strings}
inv_ts_dc_register = {}  # inv -> {ts -> Input_Power_DC in W}
inv_ts_ac = {}           # inv -> {ts -> Active_Power in W}

for inverter in ["Inverter_2", "Inverter_8"]:
    print(f"\n{'~' * 70}")
    print(f"  {inverter}  (Rated: {INVERTER_KWP[inverter]} kWp)")
    print(f"{'~' * 70}")

    # Collect per-string data
    string_data = {pv: {"voltages": [], "currents": [], "powers": []} for pv in PV_STRINGS}

    ts_dc_from_strings = {}
    ts_dc_register = {}
    ts_ac_power = {}

    for ts in inverter_timestamps:
        key = (ts, inverter)
        if key not in data_index:
            continue
        params = data_index[key]

        dc_sum = 0.0
        for pv in PV_STRINGS:
            v_key = f"{pv}_Voltage"
            i_key = f"{pv}_Current"
            v = params.get(v_key)
            i = params.get(i_key)

            if (v is not None and i is not None
                and isinstance(v, (int, float)) and isinstance(i, (int, float))):
                # Filter out sentinel values
                if i > MAX_STRING_CURRENT or v > MAX_STRING_VOLTAGE or i < 0 or v < 0:
                    continue

                p = v * i  # Watts
                string_data[pv]["voltages"].append(v)
                string_data[pv]["currents"].append(i)
                string_data[pv]["powers"].append(p)
                dc_sum += p

        if dc_sum > 0:
            ts_dc_from_strings[ts] = dc_sum

        if "Input_Power_DC" in params and params["Input_Power_DC"] is not None:
            ts_dc_register[ts] = params["Input_Power_DC"] * 1000  # kW -> W

        if "Active_Power" in params and params["Active_Power"] is not None:
            ts_ac_power[ts] = params["Active_Power"]  # already in W

    # Store for later
    inv_ts_dc_strings[inverter] = ts_dc_from_strings
    inv_ts_dc_register[inverter] = ts_dc_register
    inv_ts_ac[inverter] = ts_ac_power

    # Print per-string stats
    print(f"\n  {'String':<8} {'Count':>6} {'Avg V':>8} {'Max V':>8} {'Avg I':>8} {'Max I':>8} {'Avg P(W)':>10} {'Max P(W)':>10} {'Status':<10}")
    print(f"  {'-----':<8} {'-----':>6} {'-----':>8} {'-----':>8} {'-----':>8} {'-----':>8} {'--------':>10} {'--------':>10} {'------':<10}")

    total_avg_power = 0
    active_strings = []

    for pv in PV_STRINGS:
        sd = string_data[pv]
        n = len(sd["voltages"])
        if n == 0:
            print(f"  {pv:<8} {0:>6} {'--':>8} {'--':>8} {'--':>8} {'--':>8} {'--':>10} {'--':>10} {'INACTIVE':<10}")
            continue

        # Filter to only records where current > 0.01 for meaningful stats
        active_v = [v for v, i in zip(sd["voltages"], sd["currents"]) if i > 0.01]
        active_i = [i for i in sd["currents"] if i > 0.01]
        active_p = [p for p in sd["powers"] if p > 1]

        if len(active_i) < 3:
            print(f"  {pv:<8} {n:>6} {'--':>8} {'--':>8} {'--':>8} {'--':>8} {'--':>10} {'--':>10} {'MARGINAL':<10}")
            continue

        avg_v = statistics.mean(active_v) if active_v else 0
        max_v = max(active_v) if active_v else 0
        avg_i = statistics.mean(active_i) if active_i else 0
        max_i = max(active_i) if active_i else 0
        avg_p = statistics.mean(active_p) if active_p else 0
        max_p = max(active_p) if active_p else 0

        status = "ACTIVE" if avg_i > 0.1 else "LOW"
        active_strings.append(pv)
        total_avg_power += avg_p

        print(f"  {pv:<8} {n:>6} {avg_v:>8.1f} {max_v:>8.1f} {avg_i:>8.2f} {max_i:>8.2f} {avg_p:>10.1f} {max_p:>10.1f} {status:<10}")

    print(f"\n  Active strings: {len(active_strings)} -> {', '.join(active_strings)}")
    print(f"  Total avg DC power from strings: {total_avg_power:.1f} W ({total_avg_power/1000:.3f} kW)")

    # ====================================================================
    # STEP 4: Inverter Efficiency (AC/DC ratio)
    # ====================================================================
    print(f"\n  --- Inverter Efficiency (AC vs DC from strings) ---")
    efficiencies = []
    for ts in sorted(ts_dc_from_strings.keys()):
        dc_strings = ts_dc_from_strings[ts]
        ac = ts_ac_power.get(ts)
        if ac is not None and dc_strings > MIN_POWER_THRESHOLD and ac > MIN_POWER_THRESHOLD:
            eff = (ac / dc_strings) * 100
            if 70 < eff < 105:  # Reasonable range
                efficiencies.append(eff)

    if efficiencies:
        print(f"  Samples with valid DC>50W and AC>50W: {len(efficiencies)}")
        print(f"  Mean efficiency (AC/DC_strings):  {statistics.mean(efficiencies):.2f}%")
        print(f"  Median efficiency:                 {statistics.median(efficiencies):.2f}%")
        print(f"  Min/Max efficiency:                {min(efficiencies):.2f}% / {max(efficiencies):.2f}%")
        if len(efficiencies) > 1:
            print(f"  StdDev:                            {statistics.stdev(efficiencies):.2f}%")
    else:
        print(f"  Not enough data for efficiency calculation.")

    # ====================================================================
    # STEP 5: DC power consistency (strings vs Input_Power_DC register)
    # ====================================================================
    print(f"\n  --- DC Power Consistency (Strings Sum vs Input_Power_DC register) ---")
    dc_diffs = []
    dc_ratios = []
    for ts in sorted(ts_dc_from_strings.keys()):
        dc_strings = ts_dc_from_strings[ts]
        dc_reg = ts_dc_register.get(ts)
        if dc_reg is not None and dc_reg > MIN_POWER_THRESHOLD and dc_strings > MIN_POWER_THRESHOLD:
            diff = dc_strings - dc_reg
            ratio = dc_strings / dc_reg
            dc_diffs.append(diff)
            dc_ratios.append(ratio)

    if dc_ratios:
        mean_ratio = statistics.mean(dc_ratios)
        print(f"  Comparison samples: {len(dc_ratios)}")
        print(f"  Mean ratio (Strings/Register): {mean_ratio:.4f}")
        print(f"  Median ratio:                  {statistics.median(dc_ratios):.4f}")
        print(f"  Mean difference (W):           {statistics.mean(dc_diffs):.1f}")
        if len(dc_ratios) > 1:
            print(f"  StdDev of ratio:               {statistics.stdev(dc_ratios):.4f}")
        if mean_ratio > 1.05:
            print(f"  [!] String sum EXCEEDS register by {(mean_ratio-1)*100:.1f}%")
            print(f"      Possible causes: measurement rounding, sensor error")
        elif mean_ratio < 0.95:
            print(f"  [!] String sum LOWER than register by {(1-mean_ratio)*100:.1f}%")
            print(f"      Possible causes: unmeasured strings, string current sensor fault")
        else:
            print(f"  [OK] Good consistency (within 5%)")
    else:
        print(f"  Not enough overlapping data.")

# ============================================================================
# STEP 6: Power Ratio between inverters at good irradiance (GHI > 100 W/m2)
# ============================================================================
print("\n" + "=" * 80)
print("STEP 6: POWER RATIO BETWEEN INVERTERS (GHI > 100 W/m2)")
print("=" * 80)

inv2_powers = []
inv8_powers = []
ratios_power = []

for ts in inverter_timestamps:
    ghi = ghi_by_ts.get(ts)
    if ghi is None or ghi <= 100:
        continue

    ac2 = data_index.get((ts, "Inverter_2"), {}).get("Active_Power")
    ac8 = data_index.get((ts, "Inverter_8"), {}).get("Active_Power")

    if (ac2 is not None and ac8 is not None
        and isinstance(ac2, (int, float)) and isinstance(ac8, (int, float))
        and ac2 > MIN_POWER_THRESHOLD and ac8 > MIN_POWER_THRESHOLD):
        inv2_powers.append(ac2)
        inv8_powers.append(ac8)
        ratios_power.append(ac2 / ac8)

if ratios_power:
    expected_ratio = INVERTER_KWP["Inverter_2"] / INVERTER_KWP["Inverter_8"]  # 8/36 = 0.222
    actual_ratio = statistics.mean(ratios_power)

    print(f"Samples with GHI > 100 W/m2 and both inverters producing: {len(ratios_power)}")
    print(f"")
    print(f"  Inverter_2 avg AC power: {statistics.mean(inv2_powers):.1f} W")
    print(f"  Inverter_8 avg AC power: {statistics.mean(inv8_powers):.1f} W")
    print(f"")
    print(f"  Expected power ratio (from kWp):  Inv2/Inv8 = {INVERTER_KWP['Inverter_2']}/{INVERTER_KWP['Inverter_8']} = {expected_ratio:.4f}")
    print(f"  Actual mean power ratio:          Inv2/Inv8 = {actual_ratio:.4f}")
    print(f"  Median power ratio:               Inv2/Inv8 = {statistics.median(ratios_power):.4f}")
    if len(ratios_power) > 1:
        print(f"  StdDev of ratio:                  {statistics.stdev(ratios_power):.4f}")
    print(f"")
    deviation = (actual_ratio / expected_ratio - 1) * 100
    print(f"  Deviation from expected: {deviation:+.1f}%")
    if abs(deviation) < 15:
        print(f"  [OK] Power ratio is consistent with kWp ratings (within 15%)")
    else:
        print(f"  [!] Significant deviation ({deviation:+.1f}%) -- kWp ratings may need review")
        if deviation > 0:
            print(f"      Inv2 produces proportionally MORE than expected vs Inv8")
        else:
            print(f"      Inv2 produces proportionally LESS than expected vs Inv8")

    # Specific power (W/kWp)
    sp2 = statistics.mean(inv2_powers) / INVERTER_KWP["Inverter_2"]  # W per kWp
    sp8 = statistics.mean(inv8_powers) / INVERTER_KWP["Inverter_8"]
    print(f"\n  Specific power (W per kWp of rated capacity):")
    print(f"    Inverter_2: {sp2:.1f} W/kWp")
    print(f"    Inverter_8: {sp8:.1f} W/kWp")
    print(f"    Ratio (should be ~1.0 if ratings correct): {sp2/sp8:.3f}")
else:
    print("Not enough data with GHI > 100 W/m2 and both inverters producing.")

# ============================================================================
# STEP 7: MPPT Pairing Analysis for Inverter_8
# ============================================================================
print("\n" + "=" * 80)
print("STEP 7: MPPT PAIRING ANALYSIS FOR INVERTER_8 (SUN2000-36KTL)")
print("=" * 80)
print("4 MPPTs, each with 2 string inputs sharing the same DC bus voltage:")
print("  MPPT1: PV1 + PV2  |  MPPT2: PV3 + PV4  |  MPPT3: PV5 + PV6  |  MPPT4: PV7 + PV8")
print()

mppt_total_powers = {}

for mppt_name, (pvA, pvB) in MPPT_PAIRS.items():
    vA_key = f"{pvA}_Voltage"
    iA_key = f"{pvA}_Current"
    vB_key = f"{pvB}_Voltage"
    iB_key = f"{pvB}_Current"

    voltage_diffs = []
    current_ratios = []
    mppt_powers = []
    strA_active = 0
    strB_active = 0
    both_active = 0
    samples = 0

    for ts in inverter_timestamps:
        key = (ts, "Inverter_8")
        if key not in data_index:
            continue
        p = data_index[key]

        vA = p.get(vA_key)
        iA = p.get(iA_key)
        vB = p.get(vB_key)
        iB = p.get(iB_key)

        # Validate all values present and numeric
        if any(x is None or not isinstance(x, (int, float)) for x in [vA, iA, vB, iB]):
            continue
        # Filter sentinel values
        if (any(x > MAX_STRING_VOLTAGE or x < 0 for x in [vA, vB])
            or any(x > MAX_STRING_CURRENT or x < 0 for x in [iA, iB])):
            continue

        samples += 1

        # Voltage should be identical within MPPT pair (shared bus)
        if vA > 10 and vB > 10:
            voltage_diffs.append(abs(vA - vB))

        # Track string activity
        a_active = iA > 0.05
        b_active = iB > 0.05
        if a_active:
            strA_active += 1
        if b_active:
            strB_active += 1
        if a_active and b_active:
            both_active += 1
            if iB > 0.01:
                current_ratios.append(iA / iB)

        pA = vA * iA
        pB = vB * iB
        mppt_powers.append(pA + pB)

    print(f"  {mppt_name} ({pvA} + {pvB}):")
    print(f"    Valid samples: {samples}")
    if samples > 0:
        print(f"    {pvA} active: {strA_active}/{samples} ({strA_active/samples*100:.0f}%)")
        print(f"    {pvB} active: {strB_active}/{samples} ({strB_active/samples*100:.0f}%)")
        print(f"    Both active:  {both_active}/{samples} ({both_active/samples*100:.0f}%)")

    if voltage_diffs:
        print(f"    Voltage match (shared MPPT bus): mean diff = {statistics.mean(voltage_diffs):.2f} V, max = {max(voltage_diffs):.2f} V")
        if statistics.mean(voltage_diffs) < 1.0:
            print(f"    [OK] Voltages match well -- confirms shared MPPT tracker")
        else:
            print(f"    [?] Voltages diverge ({statistics.mean(voltage_diffs):.1f} V avg) -- check MPPT topology")

    if current_ratios:
        finite_ratios = [r for r in current_ratios if 0.01 < r < 100]
        if finite_ratios:
            print(f"    Current ratio ({pvA}/{pvB}): mean = {statistics.mean(finite_ratios):.2f}, median = {statistics.median(finite_ratios):.2f}")
            if abs(statistics.mean(finite_ratios) - 1.0) > 0.3:
                print(f"    [!] Asymmetric current -- one string has fewer modules or partial shading")

    if mppt_powers:
        active_pws = [p for p in mppt_powers if p > 1]
        if active_pws:
            avg_pw = statistics.mean(active_pws)
            print(f"    Avg MPPT power (when active): {avg_pw:.1f} W ({avg_pw/1000:.3f} kW)")
            mppt_total_powers[mppt_name] = avg_pw

    # Status summary
    if samples == 0:
        status = "NO DATA"
    elif strA_active < 3 and strB_active < 3:
        status = "BOTH INACTIVE / ZERO CURRENT"
    elif strA_active < 3:
        status = f"{pvA} INACTIVE, {pvB} ACTIVE"
    elif strB_active < 3:
        status = f"{pvA} ACTIVE, {pvB} INACTIVE"
    else:
        status = "BOTH ACTIVE"
    print(f"    --> Status: {status}")
    print()

if mppt_total_powers:
    total_mppt = sum(mppt_total_powers.values())
    print(f"  MPPT Power Distribution (Inverter_8):")
    for mppt, pw in mppt_total_powers.items():
        print(f"    {mppt}: {pw:.1f} W ({pw/total_mppt*100:.1f}%)")
    print(f"    Total: {total_mppt:.1f} W")

# ============================================================================
# STEP 8: Normalized Current (Current / GHI) - Pseudo-Irradiance Sensor
# ============================================================================
print("\n" + "=" * 80)
print("STEP 8: NORMALIZED CURRENT (I / GHI) -- PSEUDO IRRADIANCE SENSOR")
print("=" * 80)
print("For each active string at GHI > 100 W/m2:")
print("  I_norm = I_string / GHI  [mA per W/m2]")
print("This should be roughly constant across strings facing the same orientation.")
print("Differences indicate: different tilt/azimuth, shading, soiling, or module count.\n")

for inverter in ["Inverter_2", "Inverter_8"]:
    print(f"\n  {inverter} ({INVERTER_KWP[inverter]} kWp):")
    print(f"  {'String':<8} {'Samples':>8} {'Mean (mA/Wm2)':>14} {'StdDev':>10} {'CV%':>8} {'Interpretation'}")
    print(f"  {'------':<8} {'-------':>8} {'-----------':>14} {'------':>10} {'---':>8} {'-' * 30}")

    norm_currents = {pv: [] for pv in PV_STRINGS}

    for ts in inverter_timestamps:
        ghi = ghi_by_ts.get(ts)
        if ghi is None or not isinstance(ghi, (int, float)) or ghi < 100:
            continue

        key = (ts, inverter)
        if key not in data_index:
            continue
        p = data_index[key]

        for pv in PV_STRINGS:
            i_val = p.get(f"{pv}_Current")
            if (i_val is not None and isinstance(i_val, (int, float))
                and 0 < i_val < MAX_STRING_CURRENT):
                norm_i = i_val / ghi  # A per W/m2
                norm_currents[pv].append(norm_i)

    ref_values = []
    for pv in PV_STRINGS:
        nc = norm_currents[pv]
        if len(nc) < 5:
            print(f"  {pv:<8} {len(nc):>8} {'--':>14} {'--':>10} {'--':>8} Insufficient data / Inactive")
            continue

        mean_nc = statistics.mean(nc)
        stdev_nc = statistics.stdev(nc) if len(nc) > 1 else 0
        cv = (stdev_nc / mean_nc * 100) if mean_nc > 0 else 0
        ref_values.append((pv, mean_nc, cv))

        # Display in mA per W/m2 for readability
        mean_ma = mean_nc * 1000
        stdev_ma = stdev_nc * 1000

        if cv < 15:
            interp = "Stable (good sensor proxy)"
        elif cv < 30:
            interp = "Moderate variability"
        else:
            interp = "High variability (shading?)"

        print(f"  {pv:<8} {len(nc):>8} {mean_ma:>14.4f} {stdev_ma:>10.4f} {cv:>8.1f} {interp}")

    if len(ref_values) >= 2:
        print(f"\n  Cross-string comparison (normalized to highest):")
        ref_values.sort(key=lambda x: x[1], reverse=True)
        ref_pv, ref_nc, _ = ref_values[0]
        print(f"  Reference: {ref_pv} ({ref_nc*1000:.4f} mA per W/m2)")
        for pv, nc, cv in ref_values:
            ratio = nc / ref_nc
            marker = ""
            if ratio < 0.7:
                marker = " <-- significantly lower"
            elif ratio < 0.9:
                marker = " <-- moderately lower"
            print(f"    {pv}: {nc*1000:.4f} mA/Wm2 = {ratio*100:.1f}% of {ref_pv}{marker}")

        # Estimate implied module count ratios
        if inverter == "Inverter_8":
            print(f"\n  Implied module count ratios (assuming same module type):")
            print(f"  If all strings have identical modules facing the same direction,")
            print(f"  the normalized current ratio equals the module-count ratio.")
            for pv, nc, _ in ref_values:
                ratio = nc / ref_nc
                print(f"    {pv}: {ratio:.2f}x relative to {ref_pv}")

# ============================================================================
# FINAL SUMMARY
# ============================================================================
print("\n" + "=" * 80)
print("FINAL SUMMARY")
print("=" * 80)
print(f"Total records analyzed:          {len(all_records):,}")
print(f"Unique inverter timestamps:      {len(inverter_timestamps)}")
print(f"Files processed:                 {file_count}")
if timestamps_all:
    print(f"Date range:                      {min(timestamps_all)[:19]} to {max(timestamps_all)[:19]}")
print(f"Timestamps with weather data:    {len(ghi_by_ts)}")
print(f"Timestamps with GHI > 100 W/m2: {sum(1 for g in ghi_by_ts.values() if isinstance(g, (int, float)) and g > 100)}")

print(f"\nInverter_2 (SUN2000-8KTL, 8 kWp):")
print(f"  2 strings on single MPPT (PV1 + PV2)")
print(f"  PV3-PV8: Not connected (zero readings)")

print(f"\nInverter_8 (SUN2000-36KTL, 36 kWp):")
print(f"  4 MPPTs with up to 8 strings")
print(f"  See MPPT analysis (Step 7) for per-tracker status")

print(f"\nNOTES:")
print(f"  - Sentinel values filtered: I > {MAX_STRING_CURRENT}A, V > {MAX_STRING_VOLTAGE}V")
print(f"  - Observed bogus value example: PV5_Current = 655.34A (sensor error / 0xFFFF)")
print(f"  - Null values in PV8_Current for Inverter_8 (string may be disconnected)")
print(f"  - Efficiency calc excludes samples outside 70-105% range (noise/transients)")
