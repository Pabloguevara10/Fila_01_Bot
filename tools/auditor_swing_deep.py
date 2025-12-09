import pandas as pd
import numpy as np
import os
import sys

# Rutas
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

from tools.precision_lab_2 import PrecisionLab

class AuditorSwingDeep:
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLab()
        self.pair = pair
        
        # PARAMETROS DE ENTRADA (Mismos de V2)
        self.buffer_sl = 0.005
        self.rsi_daily_max_short = 50
        
        self.registros = []

    def cargar_datos(self):
        print("⏳ Cargando ecosistema Swing completo...")
        dfs = {}
        # Cargar y calcular indicadores básicos
        df_1d = self.lab.cargar_data_pair(self.pair, '1d')
        df_4h = self.lab.cargar_data_pair(self.pair, '4h')
        df_15m = self.lab.cargar_data_pair(self.pair, '15m')
        
        if df_1d is not None and df_4h is not None and df_15m is not None:
            df_1d['EMA_200'] = self.lab.calcular_ema(df_1d, 200)
            df_1d['RSI'] = self.lab.calcular_rsi(df_1d)
            
            df_15m['VWAP'] = self.lab.calcular_vwap(df_15m)
            df_15m['RSI'] = self.lab.calcular_rsi(df_15m)
            # Volumen promedio (20 periodos) para comparar
            df_15m['Vol_Avg'] = df_15m['volume'].rolling(20).mean()
            
            return {'1d': df_1d, '4h': df_4h, '15m': df_15m}
        return None

    def analizar_profundidad(self, df_15m, idx_entry, side, sl_price, tp_price):
        entry_price = df_15m.iloc[idx_entry]['close']
        entry_time = df_15m.iloc[idx_entry]['ts']
        
        # 1. ANÁLISIS DE CONTEXTO (-5 / +5 Velas)
        # Pre-Entrada (Velas i-5 a i-1)
        start_pre = max(0, idx_entry - 5)
        pre_window = df_15m.iloc[start_pre : idx_entry]
        
        # Post-Entrada (Velas i+1 a i+5)
        end_post = min(len(df_15m), idx_entry + 6)
        post_window = df_15m.iloc[idx_entry+1 : end_post]
        
        # Métricas de Indicadores
        rsi_entry = df_15m.iloc[idx_entry]['RSI']
        
        # Pendiente RSI Previa (Última - Primera de la ventana)
        rsi_slope_pre = 0
        if not pre_window.empty:
            rsi_slope_pre = pre_window.iloc[-1]['RSI'] - pre_window.iloc[0]['RSI']
            
        # Reacción de Precio Inmediata (5 velas post)
        price_reaction_post = 0
        if not post_window.empty:
            if side == 'LONG':
                price_reaction_post = (post_window.iloc[-1]['close'] - entry_price) / entry_price
            else:
                price_reaction_post = (entry_price - post_window.iloc[-1]['close']) / entry_price

        # Comportamiento Volumen (Ratio vs Promedio)
        vol_current = df_15m.iloc[idx_entry]['volume']
        vol_avg = df_15m.iloc[idx_entry]['Vol_Avg']
        vol_ratio = vol_current / vol_avg if vol_avg > 0 else 0

        # 2. SIMULACIÓN DE RECORRIDO (MAE / MFE)
        mae_pct = 0.0 # Maximo dolor
        mfe_pct = 0.0 # Maxima gloria
        result = 'OPEN'
        
        # Simulamos hasta 1000 velas
        limit_idx = min(idx_entry + 1000, len(df_15m))
        
        for i in range(idx_entry + 1, limit_idx):
            row = df_15m.iloc[i]
            
            # Calcular excursiones actuales
            if side == 'LONG':
                curr_drawdown = (entry_price - row['low']) / entry_price # Positivo es malo
                curr_profit = (row['high'] - entry_price) / entry_price
                
                # Check Salida
                if row['low'] <= sl_price: result = 'LOSS'; break
                if row['high'] >= tp_price: result = 'WIN'; break
                
            else: # SHORT
                curr_drawdown = (row['high'] - entry_price) / entry_price # Positivo es malo
                curr_profit = (entry_price - row['low']) / entry_price
                
                # Check Salida
                if row['high'] >= sl_price: result = 'LOSS'; break
                if row['low'] <= tp_price: result = 'WIN'; break
            
            # Actualizar Maximos
            if curr_drawdown > mae_pct: mae_pct = curr_drawdown
            if curr_profit > mfe_pct: mfe_pct = curr_profit

        return {
            'Result': result,
            'MAE_Pct': mae_pct * 100, # En porcentaje
            'MFE_Pct': mfe_pct * 100,
            'RSI_Entry': rsi_entry,
            'RSI_Slope_Pre5': rsi_slope_pre,
            'Vol_Ratio': vol_ratio,
            'Reaction_Post5_Pct': price_reaction_post * 100
        }

    def ejecutar(self):
        dfs = self.cargar_datos()
        if not dfs: return

        print(f"🔬 INICIANDO AUDITORÍA FORENSE SWING: {self.pair}")
        
        zonas_4h = self.lab.detectar_zonas_macro(dfs['4h'])
        ts_15m = dfs['15m']['ts'].values
        last_exit_ts = 0
        
        for i in range(200, len(dfs['15m'])):
            curr_ts = dfs['15m'].iloc[i]['ts']
            if curr_ts <= last_exit_ts: continue

            # --- LÓGICA DE ENTRADA (Replicamos V2) ---
            idx_1d = np.searchsorted(dfs['1d']['ts'], curr_ts) - 1
            if idx_1d < 0: continue
            row_1d = dfs['1d'].iloc[idx_1d]
            
            trend_mode = 'NEUTRAL'
            if row_1d['close'] > row_1d['EMA_200']: trend_mode = 'BULLISH'
            elif row_1d['close'] < row_1d['EMA_200'] and row_1d['RSI'] < self.rsi_daily_max_short: trend_mode = 'BEARISH'
            
            if trend_mode == 'NEUTRAL': continue

            row_15m = dfs['15m'].iloc[i]
            zona_activa = None
            for z in zonas_4h:
                if z['start_ts'] > curr_ts: break
                if z['start_ts'] < (curr_ts - 86400000 * 20): continue
                in_zone = False
                if trend_mode == 'BULLISH' and z['type'] == 'DEMANDA':
                    if row_15m['low'] <= z['top'] and row_15m['high'] >= z['bottom']: in_zone = True
                elif trend_mode == 'BEARISH' and z['type'] == 'OFERTA':
                    if row_15m['high'] >= z['bottom'] and row_15m['low'] <= z['top']: in_zone = True
                if in_zone: zona_activa = z; break
            
            if not zona_activa: continue
            
            side = 'LONG' if zona_activa['type'] == 'DEMANDA' else 'SHORT'
            vwap_val = row_15m['VWAP']
            rsi_15m = row_15m['RSI']
            
            gatillo_vwap = (side == 'LONG' and row_15m['close'] > vwap_val) or (side == 'SHORT' and row_15m['close'] < vwap_val)
            gatillo_mom = (side == 'LONG' and rsi_15m > 45) or (side == 'SHORT' and rsi_15m < 55)
            
            if gatillo_vwap and gatillo_mom:
                # --- MEDICIÓN FORENSE ---
                
                # Recalculamos SL/TP solo para medir
                if side == 'LONG':
                    sl_local = dfs['15m'].iloc[i-10:i+1]['low'].min()
                    sl_price = min(sl_local, zona_activa['bottom']) * (1 - self.buffer_sl)
                    tp_price = row_15m['close'] + (abs(row_15m['close'] - sl_price) * 4)
                else:
                    sl_local = dfs['15m'].iloc[i-10:i+1]['high'].max()
                    sl_price = max(sl_local, zona_activa['top']) * (1 + self.buffer_sl)
                    tp_price = row_15m['close'] - (abs(sl_price - row_15m['close']) * 4)
                
                metrics = self.analizar_profundidad(dfs['15m'], i, side, sl_price, tp_price)
                
                # Agregamos datos básicos para el CSV
                metrics['Date'] = pd.to_datetime(curr_ts, unit='ms')
                metrics['Side'] = side
                metrics['Trend_1D'] = trend_mode
                
                self.registros.append(metrics)
                
                # Avanzamos el loop artificialmente para no tomar trades solapados (simulando trade abierto)
                # En auditoria, saltamos 4 horas aprox
                last_exit_ts = curr_ts + (15 * 60 * 1000 * 16) 

        # REPORTE COMPARATIVO
        if self.registros:
            df_res = pd.DataFrame(self.registros)
            
            wins = df_res[df_res['Result'] == 'WIN']
            losses = df_res[df_res['Result'] == 'LOSS']
            
            print("\n📊 --- RADIOGRAFÍA FORENSE (GANADORAS vs PERDEDORAS) ---")
            
            print(f"\n1. RETROCESO MÁXIMO (MAE) - ¿Cuanto sufren antes de ganar?")
            print(f"   Ganadoras: Sufren un {wins['MAE_Pct'].mean():.2f}% en contra.")
            print(f"   Perdedoras: Sufren un {losses['MAE_Pct'].mean():.2f}% en contra.")
            
            print(f"\n2. POTENCIAL DESPERDICIADO (MFE en Pérdidas)")
            print(f"   En las operaciones que perdiste, el precio llegó a ir un {losses['MFE_Pct'].mean():.2f}% a tu favor.")
            print(f"   (Si este número es alto, debes tomar ganancias antes).")
            
            print(f"\n3. COMPORTAMIENTO DE VOLUMEN (Ratio)")
            print(f"   Ganadoras: Vol {wins['Vol_Ratio'].mean():.2f}x promedio.")
            print(f"   Perdedoras: Vol {losses['Vol_Ratio'].mean():.2f}x promedio.")
            
            print(f"\n4. MOMENTUM PREVIO (RSI Slope 5 velas)")
            print(f"   Ganadoras: RSI cambió {wins['RSI_Slope_Pre5'].mean():.1f} puntos.")
            print(f"   Perdedoras: RSI cambió {losses['RSI_Slope_Pre5'].mean():.1f} puntos.")
            
            # Guardar
            path = os.path.join(self.lab.db_path, '..', 'auditoria_swing_profunda.csv')
            df_res.to_csv(path, index=False)
            print(f"\n✅ Archivo detallado guardado: {path}")
        else:
            print("❌ No hay datos.")

if __name__ == "__main__":
    audit = AuditorSwingDeep()
    audit.ejecutar()