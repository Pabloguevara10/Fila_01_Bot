import pandas as pd
import numpy as np
import os
import sys

# Rutas
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

from tools.precision_lab_2 import PrecisionLab

class SniperSwingSimulatorV2:
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLab()
        self.pair = pair
        
        # --- CONFIGURACIÓN SWING V2 (REFINADA) ---
        self.balance = 1000.0
        self.risk_per_trade = 0.01  # <--- AJUSTE: 1% Riesgo (Más aguante)
        
        # Parámetros Estratégicos
        self.buffer_sl = 0.005      # 0.5% Buffer
        
        # Filtros RSI
        self.rsi_daily_max_short = 50 # No vender si RSI Diario > 50
        self.rsi_daily_min_long = 50  # Preferible comprar si RSI Diario > 50 (Opcional, lo dejaremos flexible para Longs)
        
        self.historial_trades = []

    def cargar_datos_swing(self):
        print("⏳ Cargando ecosistema Swing V2...")
        dfs = {}
        
        # 1. MACRO (Diario)
        df_1d = self.lab.cargar_data_pair(self.pair, '1d')
        if df_1d is not None:
            df_1d['EMA_200'] = self.lab.calcular_ema(df_1d, 200)
            df_1d['RSI'] = self.lab.calcular_rsi(df_1d) # <--- NUEVO: RSI Diario
            dfs['1d'] = df_1d
            
        # 2. ESTRUCTURA (4 Horas)
        df_4h = self.lab.cargar_data_pair(self.pair, '4h')
        if df_4h is not None:
            dfs['4h'] = df_4h
            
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
        if qty_usd > self.balance * 5: qty_usd = self.balance * 5
        
        # Loop de Gestión (Máx 1000 velas)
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
                rr = abs(target_price - entry_price) / dist_sl
                return risk_amt * rr, 'TAKE_PROFIT', row['ts']
                
        return 0, 'TIME_EXIT', df_15m.iloc[limit_idx-1]['ts']

    def ejecutar(self):
        dfs = self.cargar_datos_swing()
        if not dfs: return

        print(f"🦅 SIMULACIÓN SWING V2 (FILTRO RSI): {self.pair}")
        print("   -> Shorts: Requieren RSI Diario < 50")
        print("   -> Gatillo 15m: VWAP + RSI Momentum Confirmation")
        
        zonas_4h = self.lab.detectar_zonas_macro(dfs['4h'])
        ts_15m = dfs['15m']['ts'].values
        last_exit_ts = 0
        
        for i in range(200, len(dfs['15m'])):
            curr_ts = dfs['15m'].iloc[i]['ts']
            if curr_ts <= last_exit_ts: continue

            # 1. FILTRO MACRO (1D)
            idx_1d = np.searchsorted(dfs['1d']['ts'], curr_ts) - 1
            if idx_1d < 0: continue
            row_1d = dfs['1d'].iloc[idx_1d]
            
            ema_macro = row_1d['EMA_200']
            rsi_daily = row_1d['RSI']
            
            trend_mode = 'NEUTRAL'
            
            # REGLAS DE TENDENCIA REFINADAS
            if row_1d['close'] > ema_macro:
                trend_mode = 'BULLISH' # Longs siempre permitidos sobre EMA
            elif row_1d['close'] < ema_macro:
                # <--- AJUSTE: Solo Shortear si RSI Diario < 50 (Evitar shorts en rebotes)
                if rsi_daily < self.rsi_daily_max_short:
                    trend_mode = 'BEARISH'
                else:
                    trend_mode = 'NEUTRAL' # Tendencia bajista pero extendida, esperar.
            
            if trend_mode == 'NEUTRAL': continue

            # 2. FILTRO ZONA (4H)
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
            
            # 3. GATILLO REFINADO (15m)
            side = 'LONG' if zona_activa['type'] == 'DEMANDA' else 'SHORT'
            vwap_val = row_15m['VWAP']
            rsi_15m = row_15m['RSI']
            
            # Gatillo Base: Precio vs VWAP
            gatillo_vwap = False
            if side == 'LONG' and row_15m['close'] > vwap_val: gatillo_vwap = True
            if side == 'SHORT' and row_15m['close'] < vwap_val: gatillo_vwap = True
            
            # <--- AJUSTE: Confirmación Momentum RSI
            gatillo_mom = False
            if side == 'LONG' and rsi_15m > 45: gatillo_mom = True     # Fuerza subiendo
            if side == 'SHORT' and rsi_15m < 55: gatillo_mom = True    # Fuerza bajando
            
            if gatillo_vwap and gatillo_mom:
                # 4. GESTIÓN
                if side == 'LONG':
                    sl_local = dfs['15m'].iloc[i-10:i+1]['low'].min()
                    sl_price = min(sl_local, zona_activa['bottom']) * (1 - self.buffer_sl)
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

        if self.historial_trades:
            res = pd.DataFrame(self.historial_trades)
            print("\n" + res.to_string())
            print(f"\n💰 BALANCE FINAL SWING V2: ${self.balance:.2f}")
            print(f"Trades: {len(res)}")
            res.to_csv(os.path.join(self.lab.db_path, '..', 'reporte_swing_v2.csv'), index=False)
        else:
            print("❄️ Sin operaciones Swing detectadas.")

if __name__ == "__main__":
    sim = SniperSwingSimulatorV2()
    sim.ejecutar()