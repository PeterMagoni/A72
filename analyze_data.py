import pandas as pd
import matplotlib.pyplot as plt
from datetime import datetime
import os

def analyze():
    xlsx_path = 'solar_monitor.xlsx'
    if not os.path.exists(xlsx_path):
        print(f"File {xlsx_path} non trovato.")
        return

    print("Caricamento dati...")
    df = pd.read_excel(xlsx_path)
    df['Timestamp'] = pd.to_datetime(df['Timestamp'])
    df = df.set_index('Timestamp')

    print(f"\n--- REPORT ANALISI ({xlsx_path}) ---")
    print(f"Punti registrati: {len(df)}")
    print(f"Intervallo: {df.index.min()} -> {df.index.max()}")

    # 1. Analisi PR
    pr_col = 'System_Performance_Ratio'
    if pr_col in df.columns:
        # Filtriamo solo ore diurne per il PR (GHI > 20) per evitare rumore
        ghi_col = 'Weather_GHI_Irradiance'
        if ghi_col in df.columns:
            day_df = df[df[ghi_col] > 20]
            if not day_df.empty:
                avg_pr = day_df[pr_col].mean()
                print(f"PR Medio Diurno: {avg_pr:.2f}%")
                
                # Check sovra-produzione anomala
                high_pr = day_df[day_df[pr_col] > 140]
                if not high_pr.empty:
                    print(f"ATTENZIONE: Rilevati {len(high_pr)} momenti con PR > 140%. Possibile sottostima kWp o errore irraggiamento meteo.")

    # 2. Analisi Stringhe
    mppt_cols = [c for c in df.columns if 'Yield_Perc' in c]
    if mppt_cols:
        print("\n--- PERFORMANCE MEDIE MPPT (%) ---")
        mppt_stats = df[mppt_cols].mean().sort_values(ascending=False)
        print(mppt_stats)
        
        # Check squilibrio costante
        low_strings = mppt_stats[mppt_stats < 5] # Stringhe che rendono meno del 5% in media
        if not low_strings.empty:
            print(f"AVVISO: Le seguenti stringhe sembrano poco produttive o disconnesse:\n{low_strings}")

    # 3. Potenze di Picco
    p_ac_cols = [c for c in df.columns if 'Active_Power' in c and 'Agg' not in c]
    if p_ac_cols:
        print("\n--- PICCHI DI POTENZA (W) ---")
        print(df[p_ac_cols].max())

    # 4. Errori di Sistema
    status_cols = [c for c in df.columns if 'Status' in c]
    for col in status_cols:
        errors = df[df[col] != 512][col].unique()
        if len(errors) > 0:
            print(f"NOTIFICHE STATO: {col} ha registrato stati non normali: {errors}")

    # --- GENERAZIONE GRAFICI ---
    print("\nGenerazione grafici di analisi...")
    
    # Setup figura multi-panel (3x2 ora)
    fig, axes = plt.subplots(3, 2, figsize=(18, 15))
    plt.subplots_adjust(hspace=0.4, wspace=0.3)

    # 1. Potenza Attiva nel tempo (15min resample)
    ax1 = axes[0, 0]
    p_ac_cols = [c for c in df.columns if 'Active_Power' in c and 'Agg' not in c and 'System' not in c]
    for col in p_ac_cols:
        label = col.replace('_Active_Power', '').replace('Inverter_', 'Inv ')
        df[col].resample('15min').mean().plot(ax=ax1, label=label)
    ax1.set_title("1. Andamento Potenza AC (W)", fontweight='bold')
    ax1.set_ylabel("Watt")
    ax1.legend(fontsize=8)
    ax1.grid(True, linestyle='--', alpha=0.6)

    # 2. Correlazione Produzione vs Irraggiamento (X-Y)
    ax2 = axes[0, 1]
    ghi_col = 'Weather_GHI_Irradiance'
    if ghi_col in df.columns and pr_col in df.columns:
        p_total = df[p_ac_cols].sum(axis=1)
        scatter = ax2.scatter(df[ghi_col], p_total, c=df[pr_col], cmap='viridis', alpha=0.6)
        plt.colorbar(scatter, ax=ax2, label='PR %')
        ax2.set_title("2. Produzione Totale vs Irraggiamento (GHI)", fontweight='bold')
        ax2.set_xlabel("GHI (W/m²)")
        ax2.set_ylabel("Produzione Totale (W)")
        ax2.grid(True, linestyle='--', alpha=0.4)

    # 3. Distribuzione Resa MPPT (Barre)
    ax3 = axes[1, 0]
    mppt_cols = [c for c in df.columns if 'Yield_Perc' in c]
    if mppt_cols:
        stats = df[mppt_cols].mean()
        stats.index = [i.replace('_Yield_Perc', '').replace('Inverter_', 'I') for i in stats.index]
        stats.plot(kind='bar', ax=ax3, color='orange', alpha=0.8)
        ax3.set_title("3. Resa Media per Stringa (%)", fontweight='bold')
        ax3.set_ylabel("% del totale DC")
        ax3.grid(axis='y', linestyle='--', alpha=0.6)
        for i, v in enumerate(stats):
            if v < 5: ax3.text(i, v + 0.5, 'KO!', color='red', ha='center', fontweight='bold')

    # 4. Efficienza Termica (Produzione vs Temperatura)
    ax4 = axes[1, 1]
    temp_cols = [c for c in df.columns if 'Internal_Temp' in c]
    if temp_cols:
        for col in temp_cols:
            label = col.replace('_Internal_Temp', '').replace('Inverter_', 'Inv ')
            ax4.plot(df.index, df[col], label=f"Temp {label}")
        ax4.set_title("4. Temperatura Interna Inverter (°C)", fontweight='bold')
        ax4.set_ylabel("Celsius")
        ax4.legend(fontsize=8)
        ax4.grid(True, linestyle='--', alpha=0.6)

    # 5. Isolamento e Sicurezza
    ax5 = axes[2, 0]
    ins_cols = [c for c in df.columns if 'Insulation' in c]
    for col in ins_cols:
        label = col.replace('_Insulation', '').replace('Inverter_', 'Inv ')
        df[col].plot(ax=ax5, label=f"R ISO {label}")
    ax5.axhline(y=0.5, color='red', linestyle='--', label='Soglia Allarme (0.5)')
    ax5.set_title("5. Resistenza Isolamento (MΩ)", fontweight='bold')
    ax5.set_ylabel("MegaOhm")
    ax5.set_ylim(0, 2)
    ax5.legend(fontsize=8)
    ax5.grid(True, linestyle='--', alpha=0.6)

    # 6. Performance Ratio Temporale (PR%)
    ax6 = axes[2, 1]
    if pr_col in df.columns:
        pr_smooth = df[df[pr_col] > 10][pr_col].resample('15min').mean()
        ax6.fill_between(pr_smooth.index, pr_smooth.values, color='green', alpha=0.3, label='PR Area')
        ax6.plot(pr_smooth.index, pr_smooth.values, color='darkgreen', linewidth=2)
        ax6.axhline(y=100, color='red', linestyle='--', alpha=0.5)
        ax6.set_title("6. Stabilità Performance Ratio (%)", fontweight='bold')
        ax6.set_ylabel("%")
        ax6.set_ylim(0, 160)
        ax6.grid(True, linestyle='--', alpha=0.6)

    plt.suptitle(f"Analisi Completa Impianto corna_monitoring - {datetime.now().strftime('%d/%m/%Y %H:%M')}", fontsize=20, fontweight='bold', y=0.95)
    output_img = "analisi_performance_completa.png"
    plt.savefig(output_img, dpi=150, bbox_inches='tight')
    print(f"[*] Dashboard avanzata salvata: {output_img}")
    plt.close()

if __name__ == "__main__":
    analyze()
