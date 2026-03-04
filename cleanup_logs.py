import os
import shutil
from datetime import datetime

def archive_old_logs():
    base_path = r"c:\Users\peter.CORNASRL\Documents\pi_corna\letture"
    archive_name = f"archive_{datetime.now().strftime('%Y%p%d_%H%M%S')}"
    archive_path = os.path.join(base_path, archive_name)

    if not os.path.exists(base_path):
        print("Cartella letture non trovata.")
        return

    # Crea cartella di archivio
    os.makedirs(archive_path, exist_ok=True)
    
    files = [f for f in os.listdir(base_path) if f.endswith('.json')]
    
    if not files:
        print("Nessun file JSON da pulire.")
        return

    for file in files:
        src = os.path.join(base_path, file)
        dst = os.path.join(archive_path, file)
        shutil.move(src, dst)
    
    print(f"Spostati {len(files)} file in {archive_path}")

if __name__ == "__main__":
    archive_old_logs()
