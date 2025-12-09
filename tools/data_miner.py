import pandas as pd
import time
import os
import sys
from binance.client import Client
from binance.enums import HistoricalKlinesType # <--- IMPORTANTE: Necesario para especificar Futures
from datetime import datetime, timedelta

# Ajuste de rutas para importación
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path:
    sys.path.append(project_root)

from config.config import Config

class DataMiner:
    def __init__(self):
        self.client = Client(Config.API_KEY, Config.API_SECRET)
        
        # --- CORRECCIÓN 1: URL Base limpia (sin /v1) ---
        if Config.MODE == 'TESTNET':
            self.client.API_URL = 'https://testnet.binancefuture.com/fapi' 
            
        self.symbol = Config.SYMBOL
        self.data_path = os.path.join(Config.BASE_DIR, 'logs', 'data_lab')
        if not os.path.exists(self.data_path):
            os.makedirs(self.data_path)

    def descargar_historia_masiva(self, dias=180):
        print(f"⛏️  MINERO: Iniciando descarga profunda ({dias} días) para {self.symbol}...")
        
        interval = Client.KLINE_INTERVAL_1MINUTE
        start_str = f"{dias} days ago UTC"
        
        try:
            # --- CORRECCIÓN 2: Especificar klines_type=FUTURES ---
            # Esto fuerza a la librería a usar la ruta 'v1/klines' en lugar de 'v3/klines'
            klines = self.client.get_historical_klines(
                symbol=self.symbol, 
                interval=interval, 
                start_str=start_str, 
                klines_type=HistoricalKlinesType.FUTURES
            )
            print(f"✅ Descarga completada: {len(klines)} velas de 1m recuperadas.")
            return klines
        except Exception as e:
            print(f"❌ Error en descarga: {e}")
            return []

    def generar_dataset_maestro(self, klines_raw):
        if not klines_raw: return
        
        print("⚙️  Procesando Dataset Maestro...")
        # Nota: Futures devuelve menos columnas que Spot, ajustamos si es necesario
        # Estructura típica: [Open Time, Open, High, Low, Close, Volume, Close Time, ...]
        df = pd.DataFrame(klines_raw, columns=[
            'ts', 'open', 'high', 'low', 'close', 'vol', 
            'close_time', 'quote_av', 'trades', 'tb_base_av', 'tb_quote_av', 'ignore'
        ])
        
        # Limpieza y Tipos
        df = df[['ts', 'open', 'high', 'low', 'close', 'vol']]
        for col in ['open', 'high', 'low', 'close', 'vol']:
            df[col] = pd.to_numeric(df[col], errors='coerce')
        
        # Guardar Base 1m
        path_1m = os.path.join(self.data_path, f"history_{self.symbol}_1m.csv")
        df.to_csv(path_1m, index=False)
        print(f"💾 Guardado: {path_1m}")
        
        # Resampling para otros Timeframes
        df['datetime'] = pd.to_datetime(df['ts'], unit='ms')
        df.set_index('datetime', inplace=True)
        
        timeframes = {
            '5m': '5min',
            '15m': '15min', 
            '1h': '1h',
            '4h': '4h'
        }
        
        for tf_name, rule in timeframes.items():
            # Lógica de resampleo OHLCV
            df_res = df.resample(rule).agg({
                'open': 'first',
                'high': 'max',
                'low': 'min',
                'close': 'last',
                'vol': 'sum',
                'ts': 'first'
            }).dropna()
            
            # Recalcular RSI para referencia
            delta = df_res['close'].diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
            rs = gain / loss
            df_res['RSI'] = 100 - (100 / (1 + rs))

            out_path = os.path.join(self.data_path, f"history_{self.symbol}_{tf_name}.csv")
            df_res.to_csv(out_path)
            print(f"💾 Resampled & Guardado: {tf_name}")

if __name__ == "__main__":
    miner = DataMiner()
    raw = miner.descargar_historia_masiva(dias=180) 
    miner.generar_dataset_maestro(raw)