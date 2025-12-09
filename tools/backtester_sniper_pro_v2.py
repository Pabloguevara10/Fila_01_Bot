import pandas as pd
import numpy as np
import os
import sys

# Ajuste de rutas
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

# Importamos las herramientas (asegúrate de que precision_lab_2.py exista en tools)
# Si prefieres que este archivo sea 100% independiente, avísame. 
# Por ahora asumimos que precision_lab_2 tiene las funciones de VWAP y EMA.
try:
    from tools.precision_lab_2 import PrecisionLab
except ImportError:
    # Fallback si no encuentra el archivo externo, definimos la clase mínima aquí
    class PrecisionLab:
        def calcular_ema(self, df, period=200):
            return df['close'].ewm(span=period, adjust=False).mean()
        def calcular_vwap(self, df):
            df = df.copy()
            df['tp'] = (df['high'] + df['low'] + df['close']) / 3
            df['vol_tp'] = df['tp'] * df['volume']
            df['vwap'] = df['vol_tp'].rolling(window=288).sum() / df['volume'].rolling(window=288).sum()
            return df['vwap']
        def detectar_zonas_macro(self, df):
            zones = []
            for i in range(2, len(df) - 2):
                if df.iloc[i]['close'] < df.iloc[i]['open']: 
                    if df.iloc[i+1]['close'] > df.iloc[i]['high']: 
                        zones.append({'type': 'DEMANDA', 'start_ts': df.iloc[i+1]['ts'], 'top': df.iloc[i]['high'], 'bottom': df.iloc[i]['low']})
                elif df.iloc[i]['close'] > df.iloc[i]['open']: 
                    if df.iloc[i+1]['close'] < df.iloc[i]['low']:
                        zones.append({'type': 'OFERTA', 'start_ts': df.iloc[i+1]['ts'], 'top': df.iloc[i]['high'], 'bottom': df.iloc[i]['low']})
            return zones
        def analizar_gatillo_pro(self, df, idx, side, vwap_val):
             # Lógica simplificada para backtest
             row = df.iloc[idx]
             vol_avg = df.iloc[idx-20:idx]['volume'].mean()
             if row['volume'] < (vol_avg * 1.2): return False
             if side == 'LONG' and row['close'] <= vwap_val: return False
             if side == 'SHORT' and row['close'] >= vwap_val: return False
             return True

class SniperSimulatorV2:
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLab()
        self.pair = pair
        self.data_dir = os.path.join(project_root, 'logs', 'data_lab')
        self.logs_dir = os.path.join(project_root, 'logs')
        
        # --- CONFIGURACIÓN BLINDADA ---
        self.balance = 1000.0
        self.risk_per_trade = 0.015  # 1% Riesgo
        self.buffer_sl = 0.003      # 0.3% Buffer Anti-Violinazos
        self.max_dist_vwap = 1.5    # 1.5% Filtro Anti-FOMO
        
        self.historial_trades = []

    def cargar_datos(self):
        try:
            f_1h = os.path.join(self.data_dir, f"history_{self.pair}_1h.csv")
            f_5m = os.path.join(self.data_dir, f"history_{self.pair}_5m.csv")
            
            dfs = {}
            if os.path.exists(f_1h):
                df1 = pd.read_csv(f_1h)
                df1.columns = df1.columns.str.strip().str.lower()
                df1['EMA_200'] = self.lab.calcular_ema(df1, 200)
                dfs['1h'] = df1
            
            if os.path.exists(f_5m):
                df5 = pd.read_csv(f_5m)
                df5.columns = df5.columns.str.strip().str.lower()
                for c in ['open','high','low','close','ts','volume']: df5[c] = pd.to_numeric(df5[c])
                df5['VWAP'] = self.lab.calcular_vwap(df5)
                dfs['5m'] = df5
            
            return dfs if dfs.get('1h') is not None and dfs.get('5m') is not None else None
        except: return None

    def simular_operacion(self, df_5m, entry_idx, side, sl_price):
        entry_price = df_5m.iloc[entry_idx]['close']
        
        # Sizing con riesgo al 1%
        risk_amt = self.balance * self.risk_per_trade
        dist_sl = abs(entry_price - sl_price)
        qty_usd = risk_amt / (dist_sl / entry_price)
        if qty_usd > self.balance * 10: qty_usd = self.balance * 10 # Max Lev x10
        
        # TP Targets (1:2)
        tp_price = entry_price + (dist_sl * 2) if side == 'LONG' else entry_price - (dist_sl * 2)
        
        for i in range(entry_idx + 1, len(df_5m)):
            row = df_5m.iloc[i]
            
            # SL Check
            hit_sl = (side == 'LONG' and row['low'] <= sl_price) or \
                     (side == 'SHORT' and row['high'] >= sl_price)
            if hit_sl:
                return -risk_amt, 'STOP_LOSS', row['ts']
            
            # TP Check
            hit_tp = (side == 'LONG' and row['high'] >= tp_price) or \
                     (side == 'SHORT' and row['low'] <= tp_price)
            if hit_tp:
                return risk_amt * 2, 'TAKE_PROFIT', row['ts'] # Ganamos 2R
                
        return 0, 'OPEN', df_5m.iloc[-1]['ts']

    def ejecutar(self):
        dfs = self.cargar_datos()
        if not dfs: print("❌ Error cargando datos."); return

        print(f"🛡️ SIMULACIÓN V2 (BLINDADA): {self.pair}")
        print(f"   -> Buffer SL: {self.buffer_sl*100}% | Max VWAP Dist: {self.max_dist_vwap}%")
        
        zonas = self.lab.detectar_zonas_macro(dfs['1h'])
        ts_5m = dfs['5m']['ts'].values
        last_exit_ts = 0
        
        for i in range(300, len(dfs['5m'])):
            row_5m = dfs['5m'].iloc[i]
            curr_ts = row_5m['ts']
            if curr_ts <= last_exit_ts: continue

            # 1. Macro Trend
            idx_1h = np.searchsorted(dfs['1h']['ts'], curr_ts) - 1
            if idx_1h < 0: continue
            row_1h = dfs['1h'].iloc[idx_1h]
            trend_macro = 'ALCISTA' if row_1h['close'] > row_1h['EMA_200'] else 'BAJISTA'

            # 2. Zona
            zona_activa = None
            for z in zonas:
                if z['start_ts'] > curr_ts: break
                if z['start_ts'] < (curr_ts - 86400000 * 5): continue
                in_zone = False
                if z['type'] == 'DEMANDA' and trend_macro == 'ALCISTA':
                    if row_5m['low'] <= z['top'] and row_5m['high'] >= z['bottom']: in_zone = True
                elif z['type'] == 'OFERTA' and trend_macro == 'BAJISTA':
                    if row_5m['high'] >= z['bottom'] and row_5m['low'] <= z['top']: in_zone = True
                if in_zone: zona_activa = z; break
            
            if not zona_activa: continue
            
            # 3. Gatillo PRO + Filtros Nuevos
            side_req = 'LONG' if zona_activa['type'] == 'DEMANDA' else 'SHORT'
            vwap_val = row_5m['VWAP']
            
            # A. Gatillo Base (VWAP + Vol)
            es_gatillo = self.lab.analizar_gatillo_pro(dfs['5m'], i, side_req, vwap_val)
            
            # B. FILTRO ANTI-FOMO (Nuevo)
            dist_vwap_pct = abs(row_5m['close'] - vwap_val) / row_5m['close'] * 100
            if dist_vwap_pct > self.max_dist_vwap:
                es_gatillo = False # Anulado por FOMO

            if es_gatillo:
                # 4. Cálculo SL Blindado (Buffer)
                base_sl = min(row_5m['low'], zona_activa['bottom']) if side_req == 'LONG' else max(row_5m['high'], zona_activa['top'])
                
                if side_req == 'LONG':
                    sl_price = base_sl * (1 - self.buffer_sl)
                else:
                    sl_price = base_sl * (1 + self.buffer_sl)
                
                pnl, reason, exit_ts = self.simular_operacion(dfs['5m'], i, side_req, sl_price)
                
                self.balance += pnl
                last_exit_ts = exit_ts
                
                self.historial_trades.append({
                    'Date': pd.to_datetime(curr_ts, unit='ms'),
                    'Side': side_req,
                    'Result': reason,
                    'PnL': round(pnl, 2),
                    'Balance': round(self.balance, 2),
                    'Dist_VWAP': round(dist_vwap_pct, 2)
                })

        # Resultados
        if self.historial_trades:
            df = pd.DataFrame(self.historial_trades)
            print("\n" + df.to_string())
            print(f"\n💰 BALANCE FINAL: ${self.balance:.2f}")
            df.to_csv(os.path.join(self.logs_dir, 'reporte_sniper_v2_blindado.csv'), index=False)
        else:
            print("❄️ Sin operaciones (El mercado no dio entradas perfectas).")

if __name__ == "__main__":
    sim = SniperSimulatorV2()
    sim.ejecutar()