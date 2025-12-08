import pandas as pd
import numpy as np
import os
import sys

class PrecisionLab:
    """
    LABORATORIO DE PRECISIÓN V3.0
    Herramientas para Sniper (VWAP, Zonas) y Swing (Indicadores Macro).
    """
    def __init__(self):
        # Rutas dinámicas basadas en la ubicación del archivo
        self.current_dir = os.path.dirname(os.path.abspath(__file__))
        self.project_root = os.path.abspath(os.path.join(self.current_dir, '..'))
        self.db_path = os.path.join(self.project_root, 'logs', 'data_lab')

    # --- DATOS ---
    def cargar_data_pair(self, pair, timeframe):
        """Carga CSV histórico para análisis."""
        filename = f"history_{pair.replace('/', '')}_{timeframe}.csv"
        filepath = os.path.join(self.db_path, filename)
        if not os.path.exists(filepath): return None
        try:
            df = pd.read_csv(filepath)
            df.columns = df.columns.str.strip().str.lower()
            cols = ['open', 'high', 'low', 'close', 'volume']
            for c in cols: 
                if c in df.columns: df[c] = pd.to_numeric(df[c], errors='coerce')
            return df
        except: return None

    # --- INDICADORES ---
    def calcular_ema(self, df, period=200):
        return df['close'].ewm(span=period, adjust=False).mean()

    def calcular_rsi(self, df, period=14):
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).ewm(alpha=1/period, adjust=False).mean()
        loss = (-delta.where(delta < 0, 0)).ewm(alpha=1/period, adjust=False).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    def calcular_vwap(self, df):
        df = df.copy()
        df['tp'] = (df['high'] + df['low'] + df['close']) / 3
        df['vol_tp'] = df['tp'] * df['volume']
        window = 288 # Aprox 1 dia en 5m
        vwap = df['vol_tp'].rolling(window=window).sum() / df['volume'].rolling(window=window).sum()
        return vwap.fillna(df['tp'])

    # --- LÓGICA ESTRUCTURAL ---
    def analizar_filtro_macro(self, df_macro):
        if df_macro is None or len(df_macro) < 200: return 'NEUTRAL'
        ema = df_macro.iloc[-1]['EMA_200'] if 'EMA_200' in df_macro else self.calcular_ema(df_macro).iloc[-1]
        return 'ALCISTA' if df_macro.iloc[-1]['close'] > ema else 'BAJISTA'

    def detectar_zonas_macro(self, df_macro):
        zones = []
        # Lógica simplificada de Order Blocks para producción
        for i in range(2, len(df_macro) - 2):
            if df_macro.iloc[i]['close'] < df_macro.iloc[i]['open']: # Roja
                if df_macro.iloc[i+1]['close'] > df_macro.iloc[i]['high']: # Rompimiento Verde
                    zones.append({'type': 'DEMANDA', 'top': df_macro.iloc[i]['high'], 'bottom': df_macro.iloc[i]['low']})
            elif df_macro.iloc[i]['close'] > df_macro.iloc[i]['open']: # Verde
                if df_macro.iloc[i+1]['close'] < df_macro.iloc[i]['low']: # Rompimiento Rojo
                    zones.append({'type': 'OFERTA', 'top': df_macro.iloc[i]['high'], 'bottom': df_macro.iloc[i]['low']})
        return zones

    # --- GATILLOS ---
    def analizar_gatillo_pro(self, df, idx, side, vwap_val):
        """Gatillo Sniper Intradía."""
        row = df.iloc[idx]
        if side == 'LONG' and row['close'] <= vwap_val: return False
        if side == 'SHORT' and row['close'] >= vwap_val: return False
        
        # Volumen (1.2x promedio)
        vol_avg = df.iloc[idx-20:idx]['volume'].mean()
        if row['volume'] < (vol_avg * 1.2): return False
        
        return True