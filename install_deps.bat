@echo off
cd /d "C:\Users\peter.CORNASRL\Documents\pi_corna"
call .venv\Scripts\activate.bat
pip install pyyaml python-dotenv pandas numpy matplotlib requests pvlib openpyxl scipy scikit-learn fastapi uvicorn websockets jinja2 paho-mqtt pymodbus pvanalytics amqtt apscheduler
echo INSTALL DONE
pip list > pip_installed.txt
echo LIST DONE
