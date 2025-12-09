import pandas as pd
import numpy as np
import os
import sys

# Rutas
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

from tools.precision_lab_2 import PrecisionLab

class SniperSwingSimulatorV3:
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLab()
        self.pair = pair
        
        # --- CONFIGURACIÓN V3 (OPTIMIZADA X FORENSE) ---
        self.balance = 1000.0
        self.risk_per_trade = 0.01  # 1% Riesgo
        
        # AJUSTES TÉCNICOS
        self.buffer_sl = 0.005      # <--- CORRECCIÓN: 0.5% Buffer Estructural
        
        # AJUSTES DERIVADOS DE LA AUDITORÍA
        self.max_sl_pct = 0.015     # MAE Winners es 1.12%, damos margen hasta 1.5%
        self.be_trigger_pct = 0.020 # MFE Losers es 2.93%, aseguramos en 2.0%
        
        # Filtros
        self.rsi_daily_max_short = 50 
        
        self.historial_trades = []

    def cargar_datos_swing(self):
        print("⏳ Cargando ecosistema Swing V3...")
        dfs = {}
        # Cargar datos
        df_1d = self.lab.cargar_data_pair(self.pair, '1d')
        if df_1d is not None:
            df_1d['EMA_200'] = self.lab.calcular_ema(df_1d, 200)
            df_1d['RSI'] = self.lab.calcular_rsi(df_1d)
            dfs['1d'] = df_1d
            
        df_4h = self.lab.cargar_data_pair(self.pair, '4h')
        if df_4h is not None: dfs['4h'] = df_4h
            
        df_15m = self.lab.cargar_data_pair(self.pair, '15m')
        if df_15m is not None:
            df_15m['VWAP'] = self.lab.calcular_vwap(df_15m)
            df_15m['RSI'] = self.lab.calcular_rsi(df_15m)
            dfs['15m'] = df_15m
            
        if len(dfs) == 3: return dfs
        return None

    def simular_operacion_gestionada(self, df_15m, idx, side, sl_price, tp_price):
        entry_price = df_15m.iloc[idx]['close']
        
        # 1. Validación de SL Máximo (Regla del MAE 1.12%)
        dist_sl_pct = abs(entry_price - sl_price) / entry_price
        
        # Si el SL estructural es > 1.5%, lo recortamos al 1.5%
        if dist_sl_pct > self.max_sl_pct:
            sl_price = entry_price * (1 - self.max_sl_pct) if side == 'LONG' else entry_price * (1 + self.max_sl_pct)
            dist_sl_pct = self.max_sl_pct
            
        # Sizing
        risk_amt = self.balance * self.risk_per_trade
        qty_usd = risk_amt / dist_sl_pct
        if qty_usd > self.balance * 5: qty_usd = self.balance * 5 # Cap Leverage
        
        # Estado
        sl_actual = sl_price
        be_active = False
        
        limit_idx = min(idx + 1000, len(df_15m)) 
        
        for i in range(idx + 1, limit_idx):
            row = df_15m.iloc[i]
            
            # A. CHECK BREAK EVEN TRIGGER (+2.0%)
            if not be_active:
                if side == 'LONG':
                    gain_pct = (row['high'] - entry_price) / entry_price
                    if gain_pct >= self.be_trigger_pct:
                        sl_actual = entry_price * 1.001 # BE + pelito
                        be_active = True
                else:
                    gain_pct = (entry_price - row['low']) / entry_price
                    if gain_pct >= self.be_trigger_pct:
                        sl_actual = entry_price * 0.999
                        be_active = True

            # B. CHECK SALIDAS (SL o TP)
            hit_sl = (side == 'LONG' and row['low'] <= sl_actual) or \
                     (side == 'SHORT' and row['high'] >= sl_actual)
            
            if hit_sl:
                # Si nos saca en BE, es empate (o pequeña ganancia/pérdida por slippage)
                if be_active: return 0, 'BREAK_EVEN', row['ts']
                else: return -risk_amt, 'STOP_LOSS', row['ts']
            
            hit_tp = (side == 'LONG' and row['high'] >= tp_price) or \
                     (side == 'SHORT' and row['low'] <= tp_price)
            
            if hit_tp:
                # Ganancia Total
                # Ajuste: El RR real puede variar si movimos SL, pero el profit target es el mismo
                profit = abs(tp_price - entry_price) * (qty_usd / entry_price)
                return profit, 'TAKE_PROFIT', row['ts']
                
        return 0, 'TIME_EXIT', df_15m.iloc[limit_idx-1]['ts']

    def ejecutar(self):
        dfs = self.cargar_datos_swing()
        if not dfs: return

        print(f"🦅 SIMULACIÓN SWING V3 (GESTIONADA): {self.pair}")
        print(f"   -> SL Max: {self.max_sl_pct*100}% | BE Trigger: {self.be_trigger_pct*100}%")
        print("   -> Filtro Extra: RSI Slope Positivo")
        
        zonas_4h = self.lab.detectar_zonas_macro(dfs['4h'])
        ts_15m = dfs['15m']['ts'].values
        last_exit_ts = 0
        
        for i in range(200, len(dfs['15m'])):
            curr_ts = dfs['15m'].iloc[i]['ts']
            if curr_ts <= last_exit_ts: continue

            # 1. FILTRO MACRO
            idx_1d = np.searchsorted(dfs['1d']['ts'], curr_ts) - 1
            if idx_1d < 0: continue
            row_1d = dfs['1d'].iloc[idx_1d]
            
            trend_mode = 'NEUTRAL'
            if row_1d['close'] > row_1d['EMA_200']: trend_mode = 'BULLISH'
            elif row_1d['close'] < row_1d['EMA_200'] and row_1d['RSI'] < self.rsi_daily_max_short: trend_mode = 'BEARISH'
            
            if trend_mode == 'NEUTRAL': continue

            # 2. ZONA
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
            
            # 3. GATILLO V3 (Con Slope)
            side = 'LONG' if zona_activa['type'] == 'DEMANDA' else 'SHORT'
            vwap_val = row_15m['VWAP']
            rsi_curr = row_15m['RSI']
            rsi_prev = dfs['15m'].iloc[i-1]['RSI']
            
            # Check Slope (Pendiente)
            # Long: RSI subiendo | Short: RSI bajando
            slope_ok = (side == 'LONG' and rsi_curr > rsi_prev) or \
                       (side == 'SHORT' and rsi_curr < rsi_prev)
            
            # Check Niveles
            level_ok = (side == 'LONG' and rsi_curr > 45) or \
                       (side == 'SHORT' and rsi_curr < 55)
                       
            # Check VWAP
            vwap_ok = (side == 'LONG' and row_15m['close'] > vwap_val) or \
                      (side == 'SHORT' and row_15m['close'] < vwap_val)
            
            if vwap_ok and level_ok and slope_ok:
                # 4. EJECUCIÓN GESTIONADA
                if side == 'LONG':
                    sl_local = dfs['15m'].iloc[i-10:i+1]['low'].min()
                    sl_price = min(sl_local, zona_activa['bottom']) * (1 - self.buffer_sl)
                    tp_price = row_15m['close'] + (abs(row_15m['close'] - sl_price) * 4)
                else:
                    sl_local = dfs['15m'].iloc[i-10:i+1]['high'].max()
                    sl_price = max(sl_local, zona_activa['top']) * (1 + self.buffer_sl)
                    tp_price = row_15m['close'] - (abs(sl_price - row_15m['close']) * 4)
                
                pnl, reason, exit_ts = self.simular_operacion_gestionada(dfs['15m'], i, side, sl_price, tp_price)
                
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
            print(f"\n💰 BALANCE FINAL SWING V3: ${self.balance:.2f}")
            print(f"Trades: {len(res)}")
            res.to_csv(os.path.join(self.lab.db_path, '..', 'reporte_swing_v3.csv'), index=False)
        else:
            print("❄️ Sin operaciones Swing detectadas.")

if __name__ == "__main__":
    sim = SniperSwingSimulatorV3()
    sim.ejecutar()