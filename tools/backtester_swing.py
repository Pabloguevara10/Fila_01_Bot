import pandas as pd
import numpy as np
import os
import sys

# Rutas
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

from tools.precision_lab_2 import PrecisionLab

class SniperSwingSimulator:
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLab()
        self.pair = pair
        
        # --- CONFIGURACIÓN SWING ---
        self.balance = 1000.0
        self.risk_per_trade = 0.02  # 2% Riesgo (Swing permite arriesgar un poco más por la calidad del setup)
        
        # Parámetros Estratégicos
        self.min_rr_ratio = 3.0     # Buscar mínimo 1:3
        self.buffer_sl = 0.005      # 0.5% Buffer (Gráficos mayores requieren más aire)
        
        self.historial_trades = []

    def cargar_datos_swing(self):
        print("⏳ Cargando ecosistema Swing (1D, 4H, 15m)...")
        dfs = {}
        
        # 1. MACRO (Diario)
        df_1d = self.lab.cargar_data_pair(self.pair, '1d')
        if df_1d is not None:
            df_1d['EMA_200'] = self.lab.calcular_ema(df_1d, 200)
            dfs['1d'] = df_1d
            
        # 2. ESTRUCTURA (4 Horas)
        df_4h = self.lab.cargar_data_pair(self.pair, '4h')
        if df_4h is not None:
            dfs['4h'] = df_4h # Las zonas se calculan al vuelo o pre-calculadas
            
        # 3. GATILLO (15 Minutos)
        df_15m = self.lab.cargar_data_pair(self.pair, '15m')
        if df_15m is not None:
            df_15m['VWAP'] = self.lab.calcular_vwap(df_15m)
            df_15m['RSI'] = self.lab.calcular_rsi(df_15m)
            dfs['15m'] = df_15m
            
        if len(dfs) == 3: return dfs
        print("❌ Faltan archivos. Ejecuta data_downloader_swing.py")
        return None

    def simular_operacion(self, df_15m, idx, side, sl_price, target_price):
        entry_price = df_15m.iloc[idx]['close']
        
        # Sizing
        risk_amt = self.balance * self.risk_per_trade
        dist_sl = abs(entry_price - sl_price)
        if dist_sl == 0: return 0, 'ERROR', df_15m.iloc[idx]['ts']
        
        qty_usd = risk_amt / (dist_sl / entry_price)
        # Cap de apalancamiento x5 para Swing (más seguro)
        if qty_usd > self.balance * 5: qty_usd = self.balance * 5
        
        # Loop de Gestión (Puede durar días)
        # 15m * 4 * 24 * 7 = 672 velas (1 semana de holding max aprox)
        limit_idx = min(idx + 1000, len(df_15m)) 
        
        for i in range(idx + 1, limit_idx):
            row = df_15m.iloc[i]
            
            # Check SL
            hit_sl = (side == 'LONG' and row['low'] <= sl_price) or \
                     (side == 'SHORT' and row['high'] >= sl_price)
            if hit_sl:
                return -risk_amt, 'STOP_LOSS', row['ts']
            
            # Check TP
            hit_tp = (side == 'LONG' and row['high'] >= target_price) or \
                     (side == 'SHORT' and row['low'] <= target_price)
            if hit_tp:
                # Ganancia Potencial (Risk * Ratio)
                rr = abs(target_price - entry_price) / dist_sl
                return risk_amt * rr, 'TAKE_PROFIT', row['ts']
                
        return 0, 'TIME_EXIT', df_15m.iloc[limit_idx-1]['ts']

    def ejecutar(self):
        dfs = self.cargar_datos_swing()
        if not dfs: return

        print(f"🦅 SIMULACIÓN SNIPER SWING: {self.pair}")
        print("   -> Macro: 1D EMA 200")
        print("   -> Zona: 4H Order Blocks")
        print("   -> Gatillo: 15m VWAP + Estructura")
        
        # Pre-calcular Zonas en 4H
        zonas_4h = self.lab.detectar_zonas_macro(dfs['4h'])
        print(f"   -> Zonas 4H detectadas: {len(zonas_4h)}")
        
        # Sincronización
        ts_15m = dfs['15m']['ts'].values
        last_exit_ts = 0
        
        for i in range(200, len(dfs['15m'])):
            curr_ts = dfs['15m'].iloc[i]['ts']
            if curr_ts <= last_exit_ts: continue

            # 1. FILTRO MACRO (1D)
            # Buscar vela diaria correspondiente
            idx_1d = np.searchsorted(dfs['1d']['ts'], curr_ts) - 1
            if idx_1d < 0: continue
            
            row_1d = dfs['1d'].iloc[idx_1d]
            ema_macro = row_1d['EMA_200']
            
            # Si precio > EMA -> Solo buscamos LONG
            # Si precio < EMA -> Solo buscamos SHORT
            trend_mode = 'BULLISH' if row_1d['close'] > ema_macro else 'BEARISH'
            
            # 2. FILTRO ZONA (4H)
            row_15m = dfs['15m'].iloc[i]
            zona_activa = None
            
            for z in zonas_4h:
                if z['start_ts'] > curr_ts: break
                if z['start_ts'] < (curr_ts - 86400000 * 20): continue # Zonas de hasta 20 días
                
                in_zone = False
                if trend_mode == 'BULLISH' and z['type'] == 'DEMANDA':
                    # Precio entra en zona de compra
                    if row_15m['low'] <= z['top'] and row_15m['high'] >= z['bottom']: in_zone = True
                
                elif trend_mode == 'BEARISH' and z['type'] == 'OFERTA':
                    # Precio entra en zona de venta
                    if row_15m['high'] >= z['bottom'] and row_15m['low'] <= z['top']: in_zone = True
                    
                if in_zone: zona_activa = z; break
            
            if not zona_activa: continue
            
            # 3. GATILLO (15m) - Sniper Logic Adaptada
            side = 'LONG' if zona_activa['type'] == 'DEMANDA' else 'SHORT'
            vwap_val = row_15m['VWAP']
            
            # Gatillo: Precio cruza VWAP a favor de la tendencia + Volumen (Simplificado)
            es_gatillo = self.lab.analizar_gatillo_pro(dfs['15m'], i, side, vwap_val)
            
            if es_gatillo:
                # 4. GESTIÓN (SL Estructural 15m + TP Swing 4H)
                
                # SL: Debajo del mínimo local de 15m + Buffer
                if side == 'LONG':
                    sl_local = dfs['15m'].iloc[i-10:i+1]['low'].min()
                    sl_price = min(sl_local, zona_activa['bottom']) * (1 - self.buffer_sl)
                    # TP: Al siguiente bloque contrario o ratio 1:4 fijo
                    dist_sl = row_15m['close'] - sl_price
                    tp_price = row_15m['close'] + (dist_sl * 4) 
                else:
                    sl_local = dfs['15m'].iloc[i-10:i+1]['high'].max()
                    sl_price = max(sl_local, zona_activa['top']) * (1 + self.buffer_sl)
                    dist_sl = sl_price - row_15m['close']
                    tp_price = row_15m['close'] - (dist_sl * 4)
                
                pnl, reason, exit_ts = self.simular_operacion(dfs['15m'], i, side, sl_price, tp_price)
                
                self.balance += pnl
                last_exit_ts = exit_ts
                
                self.historial_trades.append({
                    'Date': pd.to_datetime(curr_ts, unit='ms'),
                    'Side': side,
                    'Result': reason,
                    'PnL': round(pnl, 2),
                    'Balance': round(self.balance, 2),
                    'Trend_1D': trend_mode
                })

        # Resultados
        if self.historial_trades:
            res = pd.DataFrame(self.historial_trades)
            print("\n" + res.to_string())
            print(f"\n💰 BALANCE FINAL SWING: ${self.balance:.2f}")
            print(f"Trades: {len(res)}")
            res.to_csv(os.path.join(self.lab.db_path, '..', 'reporte_swing.csv'), index=False)
        else:
            print("❄️ Sin operaciones Swing detectadas.")

if __name__ == "__main__":
    sim = SniperSwingSimulator()
    sim.ejecutar()