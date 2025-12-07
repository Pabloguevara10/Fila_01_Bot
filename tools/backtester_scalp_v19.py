import pandas as pd
import numpy as np
import os
import sys

# ==========================================
# 0. CONFIGURACIÓN
# ==========================================
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path:
    sys.path.append(project_root)

try:
    from config.config import Config
except ImportError:
    class Config:
        BASE_DIR = project_root
        LOG_PATH = os.path.join(project_root, 'logs')

# ==========================================
# 1. ANALISIS (CASCADE LAB)
# ==========================================
class PrecisionLab:
    def __init__(self):
        pass

    def calcular_bollinger(self, df):
        df = df.copy()
        df['SMA_20'] = df['close'].rolling(window=20).mean()
        df['STD_20'] = df['close'].rolling(window=20).std()
        df['BB_UPPER'] = df['SMA_20'] + (df['STD_20'] * 2)
        df['BB_LOWER'] = df['SMA_20'] - (df['STD_20'] * 2)
        return df

    def analizar_mechas_30m(self, df_30m):
        """Calcula ratios de mecha para velas de 30m."""
        df = df_30m.copy()
        df['body_top'] = df[['open', 'close']].max(axis=1)
        df['body_bottom'] = df[['open', 'close']].min(axis=1)
        df['range'] = df['high'] - df['low']
        
        # Evitar división por cero
        df = df[df['range'] > 0].copy()
        
        df['wick_upper_pct'] = (df['high'] - df['body_top']) / df['range']
        df['wick_lower_pct'] = (df['body_bottom'] - df['low']) / df['range']
        
        return df

# ==========================================
# 2. MOTOR V19 (CASCADA)
# ==========================================
class ScalpShooterV19:
    def __init__(self, pair="AAVEUSDT"):
        print("🚀 INICIANDO SCALPER V19 (CASCADA)...")
        print("   -> 30m: Detección de Mecha (Rechazo)")
        print("   -> 15m: Filtro de Banda (Zona)")
        print("   -> 1m:  Gatillo de Banda (Ejecución)")
        
        self.cfg = Config()
        self.lab = PrecisionLab()
        self.pair = pair
        self.data_dir = os.path.join(self.cfg.BASE_DIR, 'logs', 'data_lab')
        if not os.path.exists(self.data_dir): self.data_dir = current_dir

        self.balance = 1000.0
        self.risk_per_trade = 0.02 # 2% Riesgo
        self.sl_pct = 0.02 # 2% SL Estándar
        
        # Salidas Scalping
        self.tp_levels = [
            {'dist': 0.015, 'qty': 0.50, 'move_sl': 'BE'}, 
            {'dist': 0.030, 'qty': 0.50, 'move_sl': 'NONE'}
        ]
        
        self.historial_trades = []

    def cargar_datos(self):
        try:
            f_15m = os.path.join(self.data_dir, f"history_{self.pair}_15m.csv")
            f_1m = os.path.join(self.data_dir, f"history_{self.pair}_1m.csv")
            if not os.path.exists(f_1m): f_1m = os.path.join(self.data_dir, f"AAVEUSDT_1m.csv")

            dfs = {}
            for n, f in [('15m', f_15m), ('1m', f_1m)]:
                df = pd.read_csv(f)
                if 'timestamp' in df.columns and 'ts' not in df.columns:
                    df['ts'] = pd.to_datetime(df['timestamp']).astype('int64') // 10**6
                for c in ['open','high','low','close','ts']:
                    if c in df.columns: df[c] = pd.to_numeric(df[c], errors='coerce')
                dfs[n] = df
            return dfs
        except Exception as e:
            print(f"❌ Error: {e}")
            return None

    def simular_trade(self, entry_data, df_1m, start_idx):
        side = entry_data['type']
        entry_price = entry_data['entry']
        
        risk_amt = self.balance * self.risk_per_trade
        position_size_usd = risk_amt / self.sl_pct
        remaining_size = position_size_usd
        
        sl_price = entry_price * (1 - self.sl_pct) if side == 'LONG' else entry_price * (1 + self.sl_pct)
        tp1_price = entry_price * (1 + self.tp_levels[0]['dist']) if side == 'LONG' else entry_price * (1 - self.tp_levels[0]['dist'])
        tp2_price = entry_price * (1 + self.tp_levels[1]['dist']) if side == 'LONG' else entry_price * (1 - self.tp_levels[1]['dist'])
        
        tp1_hit = False
        realized_pnl = 0.0
        exit_reason = "OPEN"
        
        limit_idx = min(start_idx + 180, len(df_1m)) # 3 horas max
        current_idx = start_idx + 1
        last_ts = df_1m.iloc[start_idx]['ts']
        
        while current_idx < limit_idx:
            row = df_1m.iloc[current_idx]
            current_idx += 1
            last_ts = row['ts']
            
            # SL Check
            sl_hit = (side == 'LONG' and row['low'] <= sl_price) or (side == 'SHORT' and row['high'] >= sl_price)
            if sl_hit:
                if side=='LONG': loss = remaining_size * (sl_price - entry_price)/entry_price
                else: loss = remaining_size * (entry_price - sl_price)/entry_price
                realized_pnl += loss
                exit_reason = "BE_EXIT" if tp1_hit else "STOP_LOSS"
                break

            # TP1 Check
            if not tp1_hit:
                hit = (side == 'LONG' and row['high'] >= tp1_price) or (side == 'SHORT' and row['low'] <= tp1_price)
                if hit:
                    qty = position_size_usd * self.tp_levels[0]['qty']
                    gain = qty * self.tp_levels[0]['dist']
                    realized_pnl += gain
                    remaining_size -= qty
                    tp1_hit = True
                    sl_price = entry_price 

            # TP2 Check
            if tp1_hit:
                hit = (side == 'LONG' and row['high'] >= tp2_price) or (side == 'SHORT' and row['low'] <= tp2_price)
                if hit:
                    gain = remaining_size * self.tp_levels[1]['dist']
                    realized_pnl += gain
                    exit_reason = "FULL_TP"
                    break
        
        if exit_reason == "OPEN":
            curr_price = df_1m.iloc[current_idx-1]['close']
            if side=='LONG': pnl = remaining_size * (curr_price - entry_price)/entry_price
            else: pnl = remaining_size * (entry_price - curr_price)/entry_price
            realized_pnl += pnl
            exit_reason = "TIME_EXIT"

        return realized_pnl, exit_reason, last_ts

    def ejecutar_simulacion(self):
        dfs = self.cargar_datos()
        if not dfs: return

        print("⚙️ Generando Data 30m y Calculando Indicadores...")
        # 1. Crear 30m desde 15m
        dfs['15m']['datetime'] = pd.to_datetime(dfs['15m']['ts'], unit='ms')
        dfs['30m'] = dfs['15m'].set_index('datetime').resample('30min').agg({
            'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'ts': 'last' # ts al final del periodo
        }).dropna().reset_index()
        
        # 2. Indicadores
        dfs['30m'] = self.lab.analizar_mechas_30m(dfs['30m'])
        dfs['15m'] = self.lab.calcular_bollinger(dfs['15m'])
        dfs['1m'] = self.lab.calcular_bollinger(dfs['1m'])
        
        # Arrays de tiempo para búsqueda rápida
        ts_30m = dfs['30m']['ts'].values
        ts_15m = dfs['15m']['ts'].values
        
        print("🚀 Ejecutando Scalper V19...")
        last_trade_exit_ts = 0
        
        # Iteramos en 1m (Ejecución)
        for i in range(100, len(dfs['1m'])):
            ts_current = dfs['1m'].loc[i, 'ts']
            if ts_current < last_trade_exit_ts: continue
            
            # --- PASO 1: CONTEXTO 30m (Rechazo) ---
            # Buscamos la última vela CERRADA de 30m
            # El tiempo actual debe ser mayor que el cierre de la vela de 30m
            idx_30m = np.searchsorted(ts_30m, ts_current, side='right') - 1
            if idx_30m < 1: continue
            
            # Verificar si la vela 30m (idx_30m) acaba de cerrar hace poco (máx 30 min)
            # Si ts_current es mucho mayor que ts_30m, la señal expiró.
            time_diff = ts_current - ts_30m[idx_30m]
            if time_diff > 30 * 60 * 1000: continue # Más de 30 mins, señal vieja
            
            row_30m = dfs['30m'].iloc[idx_30m]
            bias = None
            if row_30m['wick_lower_pct'] >= 0.40: bias = 'LONG' # Mecha abajo -> Sube
            elif row_30m['wick_upper_pct'] >= 0.40: bias = 'SHORT' # Mecha arriba -> Baja
            
            if not bias: continue
            
            # --- PASO 2: CONTEXTO 15m (Toque Banda) ---
            idx_15m = np.searchsorted(ts_15m, ts_current, side='right') - 1
            if idx_15m < 20: continue
            row_15m = dfs['15m'].iloc[idx_15m]
            
            valid_15m = False
            if bias == 'LONG' and row_15m['low'] <= row_15m['BB_LOWER']: valid_15m = True
            elif bias == 'SHORT' and row_15m['high'] >= row_15m['BB_UPPER']: valid_15m = True
            
            if not valid_15m: continue
            
            # --- PASO 3: GATILLO 1m (Toque Banda) ---
            row_1m = dfs['1m'].iloc[i]
            trigger = False
            
            if bias == 'LONG' and row_1m['low'] <= row_1m['BB_LOWER']: trigger = True
            elif bias == 'SHORT' and row_1m['high'] >= row_1m['BB_UPPER']: trigger = True
            
            if trigger:
                entry_px = row_1m['close']
                pnl, reason, exit_ts = self.simular_trade(
                    {'type': bias, 'entry': entry_px}, dfs['1m'], i
                )
                
                self.balance += pnl
                last_trade_exit_ts = exit_ts
                
                self.historial_trades.append({
                    'Time': pd.to_datetime(ts_current, unit='ms'),
                    'Type': bias,
                    'Price': entry_px,
                    'Result': reason,
                    'PnL': round(pnl, 2),
                    'Balance': round(self.balance, 2)
                })

        print("\n" + "="*60)
        print(f"📊 REPORTE SCALPER V19 (CASCADA) - {self.pair}")
        print("="*60)
        if self.historial_trades:
            df = pd.DataFrame(self.historial_trades)
            print(df.to_string())
            
            total = len(df)
            wins = len(df[df['PnL'] > 0])
            losses = len(df[df['PnL'] <= 0])
            profit = self.balance - 1000.0
            
            print(f"\nOperaciones: {total}")
            print(f"✅ Ganadas: {wins} ({wins/total*100:.1f}%)")
            print(f"❌ Perdidas: {losses}")
            print(f"💰 Balance Final: ${self.balance:.2f}")
            print(f"🚀 Retorno: {(profit/1000)*100:.2f}%")
            
            df.to_csv(os.path.join(self.cfg.BASE_DIR, 'logs', 'reporte_scalp_v19.csv'), index=False)
        else:
            print("⚠️ No se encontraron operaciones V19.")

if __name__ == "__main__":
    bot = ScalpShooterV19()
    bot.ejecutar_simulacion()