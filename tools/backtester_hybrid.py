import pandas as pd
import numpy as np
import os
import sys

# Rutas
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

from tools.precision_lab_2 import PrecisionLab

class HybridSimulator:
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLab()
        self.pair = pair
        
        # --- CAPITAL UNIFICADO ---
        self.initial_balance = 2000.0 # Asignamos $2000 para operar tranquilo ambos modos
        self.current_balance = self.initial_balance
        
        # 1. Configuración INTRADÍA (Sniper V2 Blindado)
        self.intra_risk = 0.01      # 1%
        self.intra_buffer = 0.003   # 0.3%
        self.intra_fomo = 1.5       # Max 1.5% dist VWAP
        
        # 2. Configuración SWING (V3 Gestionada + BE Adelantado)
        self.swing_risk = 0.01      # 1%
        self.swing_buffer = 0.005   # 0.5%
        self.swing_be_trigger = 0.020 # Activar al 2%
        self.swing_be_offset = 0.002  # <--- NUEVO: Asegurar 0.2% (Cubre comisiones)
        
        self.trades_log = []

    # ==========================================
    # MODULO 1: SIMULACIÓN INTRADÍA
    # ==========================================
    def run_intraday(self):
        print("⚡ Ejecutando Motor Intradía (5m)...")
        # Cargar Datos
        df_1h = self.lab.cargar_data_pair(self.pair, '1h')
        df_5m = self.lab.cargar_data_pair(self.pair, '5m')
        
        if df_1h is None or df_5m is None: return
        
        # Indicadores
        df_1h['EMA_200'] = self.lab.calcular_ema(df_1h, 200)
        df_5m['VWAP'] = self.lab.calcular_vwap(df_5m)
        df_5m['RSI'] = self.lab.calcular_rsi(df_5m)
        
        zonas = self.lab.detectar_zonas_macro(df_1h)
        ts_vals = df_5m['ts'].values
        last_exit = 0
        
        count = 0
        for i in range(200, len(df_5m)):
            row = df_5m.iloc[i]
            if row['ts'] <= last_exit: continue
            
            # Filtros Intradía (Resumido para híbrido)
            idx_1h = np.searchsorted(df_1h['ts'], row['ts']) - 1
            trend = 'ALCISTA' if df_1h.iloc[idx_1h]['close'] > df_1h.iloc[idx_1h]['EMA_200'] else 'BAJISTA'
            
            zona_ok = False
            zona_type = ''
            zona_ref = 0
            
            for z in zonas:
                if z['start_ts'] > row['ts']: break
                if z['start_ts'] < (row['ts'] - 86400000*5): continue
                if trend == 'ALCISTA' and z['type'] == 'DEMANDA' and row['low'] <= z['top'] and row['high'] >= z['bottom']:
                    zona_ok = True; zona_type = 'LONG'; zona_ref = z['bottom']; break
                elif trend == 'BAJISTA' and z['type'] == 'OFERTA' and row['high'] >= z['bottom'] and row['low'] <= z['top']:
                    zona_ok = True; zona_type = 'SHORT'; zona_ref = z['top']; break
            
            if not zona_ok: continue
            
            # Gatillo
            vwap_val = row['VWAP']
            dist_vwap = abs(row['close'] - vwap_val) / row['close'] * 100
            if dist_vwap > self.intra_fomo: continue
            
            trigger = self.lab.analizar_gatillo_pro(df_5m, i, zona_type, vwap_val)
            
            if trigger:
                # Ejecución
                sl_price = zona_ref * (1 - self.intra_buffer) if zona_type == 'LONG' else zona_ref * (1 + self.intra_buffer)
                entry = row['close']
                dist = abs(entry - sl_price)
                if dist == 0: continue
                
                # Sizing sobre capital base fijo para comparar
                risk_usd = 1000 * self.intra_risk 
                qty = risk_usd / dist
                tp_price = entry + (dist * 2) if zona_type == 'LONG' else entry - (dist * 2)
                
                # Check Resultado
                pnl = 0
                res = 'OPEN'
                exit_time = row['ts']
                
                limit = min(i + 100, len(df_5m))
                for j in range(i+1, limit):
                    r_fut = df_5m.iloc[j]
                    hit_sl = (zona_type == 'LONG' and r_fut['low'] <= sl_price) or (zona_type == 'SHORT' and r_fut['high'] >= sl_price)
                    if hit_sl:
                        pnl = -risk_usd
                        res = 'STOP_LOSS'
                        exit_time = r_fut['ts']
                        break
                    
                    hit_tp = (zona_type == 'LONG' and r_fut['high'] >= tp_price) or (zona_type == 'SHORT' and r_fut['low'] <= tp_price)
                    if hit_tp:
                        pnl = risk_usd * 2
                        res = 'TAKE_PROFIT'
                        exit_time = r_fut['ts']
                        break
                
                if res != 'OPEN':
                    last_exit = exit_time
                    self.trades_log.append({
                        'ts': exit_time, # Usamos tiempo de cierre para el balance
                        'Date': pd.to_datetime(exit_time, unit='ms'),
                        'Mode': 'INTRADAY',
                        'Side': zona_type,
                        'Result': res,
                        'PnL': round(pnl, 2)
                    })
                    count += 1
        print(f"   -> Trades Intradía generados: {count}")

    # ==========================================
    # MODULO 2: SIMULACIÓN SWING
    # ==========================================
    def run_swing(self):
        print("🦅 Ejecutando Motor Swing (15m/4H)...")
        # Cargar Datos
        df_1d = self.lab.cargar_data_pair(self.pair, '1d')
        df_4h = self.lab.cargar_data_pair(self.pair, '4h')
        df_15m = self.lab.cargar_data_pair(self.pair, '15m')
        
        if not (df_1d is not None and df_4h is not None and df_15m is not None): return
        
        # Indicadores
        df_1d['EMA_200'] = self.lab.calcular_ema(df_1d, 200)
        df_1d['RSI'] = self.lab.calcular_rsi(df_1d)
        df_15m['VWAP'] = self.lab.calcular_vwap(df_15m)
        df_15m['RSI'] = self.lab.calcular_rsi(df_15m)
        
        zonas_4h = self.lab.detectar_zonas_macro(df_4h)
        ts_vals = df_15m['ts'].values
        last_exit = 0
        count = 0
        
        for i in range(200, len(df_15m)):
            curr_ts = df_15m.iloc[i]['ts']
            if curr_ts <= last_exit: continue
            
            # Filtros Macro Swing
            idx_1d = np.searchsorted(df_1d['ts'], curr_ts) - 1
            r_1d = df_1d.iloc[idx_1d]
            trend = 'NEUTRAL'
            if r_1d['close'] > r_1d['EMA_200']: trend = 'BULLISH'
            elif r_1d['close'] < r_1d['EMA_200'] and r_1d['RSI'] < 50: trend = 'BEARISH'
            
            if trend == 'NEUTRAL': continue
            
            # Zona
            row = df_15m.iloc[i]
            zona_ok = False
            zona_type = ''
            z_ref_top = 0; z_ref_bot = 0
            
            for z in zonas_4h:
                if z['start_ts'] > curr_ts: break
                if z['start_ts'] < (curr_ts - 86400000 * 20): continue
                if trend == 'BULLISH' and z['type'] == 'DEMANDA' and row['low'] <= z['top'] and row['high'] >= z['bottom']:
                    zona_ok = True; zona_type = 'LONG'; z_ref_bot = z['bottom']; break
                elif trend == 'BEARISH' and z['type'] == 'OFERTA' and row['high'] >= z['bottom'] and row['low'] <= z['top']:
                    zona_ok = True; zona_type = 'SHORT'; z_ref_top = z['top']; break
            
            if not zona_ok: continue
            
            # Gatillo Swing (VWAP + RSI Slope)
            rsi_ok = False
            if zona_type == 'LONG' and row['RSI'] > 45 and row['RSI'] > df_15m.iloc[i-1]['RSI']: rsi_ok = True
            if zona_type == 'SHORT' and row['RSI'] < 55 and row['RSI'] < df_15m.iloc[i-1]['RSI']: rsi_ok = True
            
            vwap_ok = (zona_type == 'LONG' and row['close'] > row['VWAP']) or (zona_type == 'SHORT' and row['close'] < row['VWAP'])
            
            if rsi_ok and vwap_ok:
                # Ejecución Swing
                entry = row['close']
                
                # SL Calculo
                if zona_type == 'LONG':
                    sl_local = df_15m.iloc[i-10:i+1]['low'].min()
                    sl_price = min(sl_local, z_ref_bot) * (1 - self.swing_buffer)
                    # TP fijo 1:4
                    tp_price = entry + (abs(entry - sl_price) * 4)
                else:
                    sl_local = df_15m.iloc[i-10:i+1]['high'].max()
                    sl_price = max(sl_local, z_ref_top) * (1 + self.swing_buffer)
                    tp_price = entry - (abs(sl_price - entry) * 4)
                
                dist = abs(entry - sl_price)
                if dist == 0: continue
                risk_usd = 1000 * self.swing_risk
                qty = risk_usd / dist
                
                # Gestión
                sl_actual = sl_price
                be_active = False
                pnl = 0; res = 'OPEN'; exit_time = curr_ts
                
                limit = min(i + 1000, len(df_15m))
                for j in range(i+1, limit):
                    r_fut = df_15m.iloc[j]
                    
                    # Check BE Trigger (+2%) y Mover a +0.2%
                    if not be_active:
                        if zona_type == 'LONG':
                            gain = (r_fut['high'] - entry)/entry
                            if gain >= self.swing_be_trigger:
                                sl_actual = entry * (1 + self.swing_be_offset) # <--- BE ADELANTADO
                                be_active = True
                        else:
                            gain = (entry - r_fut['low'])/entry
                            if gain >= self.swing_be_trigger:
                                sl_actual = entry * (1 - self.swing_be_offset) # <--- BE ADELANTADO
                                be_active = True
                    
                    # Check Salida
                    hit_sl = (zona_type == 'LONG' and r_fut['low'] <= sl_actual) or (zona_type == 'SHORT' and r_fut['high'] >= sl_actual)
                    if hit_sl:
                        if be_active:
                            # Ganancia pequeña por comisiones
                            pnl = qty * abs(entry - sl_actual)
                            res = 'BREAK_EVEN_PLUS'
                        else:
                            pnl = -risk_usd
                            res = 'STOP_LOSS'
                        exit_time = r_fut['ts']
                        break
                    
                    hit_tp = (zona_type == 'LONG' and r_fut['high'] >= tp_price) or (zona_type == 'SHORT' and r_fut['low'] <= tp_price)
                    if hit_tp:
                        pnl = qty * abs(tp_price - entry)
                        res = 'TAKE_PROFIT'
                        exit_time = r_fut['ts']
                        break
                
                if res != 'OPEN':
                    last_exit = exit_time
                    self.trades_log.append({
                        'ts': exit_time,
                        'Date': pd.to_datetime(exit_time, unit='ms'),
                        'Mode': 'SWING',
                        'Side': zona_type,
                        'Result': res,
                        'PnL': round(pnl, 2)
                    })
                    count += 1
        print(f"   -> Trades Swing generados: {count}")

    # ==========================================
    # COMBINACIÓN Y REPORTE
    # ==========================================
    def generar_reporte_hibrido(self):
        self.run_intraday()
        self.run_swing()
        
        if not self.trades_log:
            print("❌ No hay trades en ningún modo.")
            return
            
        # Unir y ordenar cronológicamente
        df = pd.DataFrame(self.trades_log)
        df.sort_values(by='ts', inplace=True)
        df.reset_index(drop=True, inplace=True)
        
        # Calcular Balance Acumulado
        df['Balance'] = self.initial_balance + df['PnL'].cumsum()
        
        # Reporte
        print("\n📊 === REPORTE HÍBRIDO (INTRADÍA + SWING) ===")
        print(f"Balance Inicial: ${self.initial_balance}")
        print(f"Balance Final:   ${df.iloc[-1]['Balance']:.2f}")
        print(f"PnL Total:       ${df['PnL'].sum():.2f}")
        
        # Desglose
        intra = df[df['Mode'] == 'INTRADAY']
        swing = df[df['Mode'] == 'SWING']
        
        print(f"\n--- DESGLOSE POR MODO ---")
        print(f"INTRADÍA: {len(intra)} trades | PnL: ${intra['PnL'].sum():.2f}")
        print(f"SWING:    {len(swing)} trades | PnL: ${swing['PnL'].sum():.2f}")
        
        # Drawdown Global
        peak = df['Balance'].cummax()
        dd = (peak - df['Balance']) / peak
        print(f"\nMAX DRAWDOWN COMBINADO: {dd.max()*100:.2f}%")
        
        # Guardar
        path = os.path.join(self.lab.db_path, '..', 'reporte_hibrido.csv')
        df.to_csv(path, index=False)
        print(f"✅ Reporte guardado: {path}")

if __name__ == "__main__":
    sim = HybridSimulator()
    sim.generar_reporte_hibrido()