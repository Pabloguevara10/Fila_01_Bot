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
# 1. ANALISIS (PULLBACK INDICATORS)
# ==========================================
class PrecisionLab:
    def __init__(self):
        pass

    def calcular_indicadores_pullback(self, df):
        df = df.copy()
        # EMAs Clave para Pullback
        df['EMA_50'] = df['close'].ewm(span=50, adjust=False).mean()
        df['EMA_200'] = df['close'].ewm(span=200, adjust=False).mean()
        
        # RSI Normal (14)
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        df['RSI'] = 100 - (100 / (1 + rs))
        
        return df

    def analizar_pullback(self, df_5m, idx, trend_bias_15m):
        """
        Busca entrada en retroceso hacia la EMA 50.
        trend_bias_15m: 'BULLISH' si precio > EMA200 en 15m, 'BEARISH' si <.
        """
        if idx < 50: return None
        
        row = df_5m.iloc[idx]
        prev_row = df_5m.iloc[idx-1]
        
        # Condiciones
        price = row['close']
        low = row['low']
        high = row['high']
        ema50 = row['EMA_50']
        rsi = row['RSI']
        
        # 1. ESTRATEGIA LONG (Comprar el Dip)
        if trend_bias_15m == 'BULLISH':
            # El precio toca o perfora ligeramente la EMA 50
            # Pero el cuerpo cierra cerca (no un crash total)
            touch_ema = (low <= ema50 * 1.001) and (price >= ema50 * 0.995)
            # RSI "enfriado" pero no muerto (30-50 es zona de pullback alcista)
            rsi_cool = (rsi < 50) and (rsi > 30)
            
            if touch_ema and rsi_cool:
                return 'LONG_PULLBACK'

        # 2. ESTRATEGIA SHORT (Vender el Rebote)
        if trend_bias_15m == 'BEARISH':
            # El precio sube a tocar la EMA 50
            touch_ema = (high >= ema50 * 0.999) and (price <= ema50 * 1.005)
            # RSI "caliente" (50-70 es zona de pullback bajista)
            rsi_hot = (rsi > 50) and (rsi < 70)
            
            if touch_ema and rsi_hot:
                return 'SHORT_PULLBACK'
                
        return None

# ==========================================
# 2. MOTOR V16 (DIP HUNTER)
# ==========================================
class TrendShooterV16:
    def __init__(self, pair="AAVEUSDT"):
        print("🚀 INICIANDO TREND V16 (PULLBACK STRATEGY)...")
        print("   -> Lógica: Comprar el retroceso a EMA 50 (5m)")
        print("   -> Filtro: Tendencia EMA 200 (15m)")
        
        self.cfg = Config()
        self.lab = PrecisionLab()
        self.pair = pair
        self.data_dir = os.path.join(self.cfg.BASE_DIR, 'logs', 'data_lab')
        if not os.path.exists(self.data_dir): self.data_dir = current_dir

        self.balance = 1000.0
        self.risk_per_trade = 0.03 # 3% Riesgo
        self.sl_pct = 0.04 # 4% SL (Entrada más precisa permite SL menor que 5%)
        
        self.tp_levels = [
            {'dist': 0.03, 'qty': 0.50, 'move_sl': 'BE'},   # TP1: Volver al máximo
            {'dist': 0.06, 'qty': 0.50, 'move_sl': 'TRAIL'} # TP2: Extensión
        ]
        
        self.historial_trades = []

    def cargar_datos(self):
        try:
            f_15m = os.path.join(self.data_dir, f"history_{self.pair}_15m.csv")
            f_5m = os.path.join(self.data_dir, f"history_{self.pair}_5m.csv")
            dfs = {}
            for n, f in [('15m', f_15m), ('5m', f_5m)]:
                df = pd.read_csv(f)
                for c in ['open','high','low','close','ts']:
                    if c in df.columns: df[c] = pd.to_numeric(df[c], errors='coerce')
                dfs[n] = df
            return dfs
        except Exception as e:
            print(f"❌ Error: {e}")
            return None

    def simular_trade(self, entry_data, df_5m, start_idx):
        side = entry_data['type']
        entry_price = entry_data['entry']
        
        risk_amt = self.balance * self.risk_per_trade
        position_size_usd = risk_amt / self.sl_pct
        remaining_size = position_size_usd
        
        sl_price = entry_price * (1 - self.sl_pct) if side == 'LONG' else entry_price * (1 + self.sl_pct)
        tp1_price = entry_price * (1 + self.tp_levels[0]['dist']) if side == 'LONG' else entry_price * (1 - self.tp_levels[0]['dist'])
        trail_start = entry_price * (1 + self.tp_levels[1]['dist']) if side == 'LONG' else entry_price * (1 - self.tp_levels[1]['dist'])
        
        tp1_hit = False
        trailing_active = False
        realized_pnl = 0.0
        exit_reason = "OPEN"
        
        current_idx = start_idx + 1
        last_ts = df_5m.iloc[start_idx]['ts']
        
        max_price = entry_price if side == 'LONG' else entry_price
        min_price = entry_price if side == 'SHORT' else entry_price

        while current_idx < len(df_5m):
            row = df_5m.iloc[current_idx]
            current_idx += 1
            last_ts = row['ts']
            
            # Trailing
            if side == 'LONG':
                max_price = max(max_price, row['high'])
                if trailing_active: sl_price = max(sl_price, max_price * 0.98) # 2% trail
            else:
                min_price = min(min_price, row['low'])
                if trailing_active: sl_price = min(sl_price, min_price * 1.02)

            # SL Check
            sl_hit = (side == 'LONG' and row['low'] <= sl_price) or (side == 'SHORT' and row['high'] >= sl_price)
            if sl_hit:
                if (side=='LONG' and sl_price > entry_price) or (side=='SHORT' and sl_price < entry_price):
                    loss = remaining_size * (abs(sl_price - entry_price)/entry_price)
                    exit_reason = "TRAILING_STOP" if trailing_active else "BE_EXIT"
                else:
                    loss = (remaining_size * (abs(sl_price - entry_price)/entry_price)) * -1
                    exit_reason = "STOP_LOSS"
                realized_pnl += loss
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
                    sl_price = entry_price # BE

            # Trail Trigger
            if tp1_hit and not trailing_active:
                hit = (side == 'LONG' and row['high'] >= trail_start) or (side == 'SHORT' and row['low'] <= trail_start)
                if hit: trailing_active = True

        return realized_pnl, exit_reason, last_ts

    def ejecutar_simulacion(self):
        dfs = self.cargar_datos()
        if not dfs: return

        print("⚙️ Calculando Indicadores (EMA 50/200)...")
        dfs['5m'] = self.lab.calcular_indicadores_pullback(dfs['5m'])
        dfs['15m'] = self.lab.calcular_indicadores_pullback(dfs['15m'])
        ts_5m = dfs['5m']['ts'].values
        
        print("🚀 Ejecutando V16 (Pullbacks)...")
        last_trade_exit_ts = 0
        
        # Iterar sobre 5m (porque buscamos el dip en 5m)
        # Pero chequeamos el bias en 15m
        
        # Mapear Bias de 15m para acceso rápido
        # (Para simplificar, buscaremos el valor de 15m correspondiente en cada iteración)
        
        for i in range(200, len(dfs['5m'])): # Empezamos despues de EMA200
            ts_current = dfs['5m'].loc[i, 'ts']
            if ts_current < last_trade_exit_ts: continue
            
            # Buscar contexto en 15m
            # El ts de 15m debe ser <= ts_current
            # Buscamos la vela de 15m que contiene este momento
            # Optimizacion: Usar searchsorted en array de 15m
            idx_15m = np.searchsorted(dfs['15m']['ts'].values, ts_current, side='right') - 1
            if idx_15m < 200: continue
            
            row_15m = dfs['15m'].iloc[idx_15m]
            trend_bias = 'BULLISH' if row_15m['close'] > row_15m['EMA_200'] else 'BEARISH'
            
            # Analizar Gatillo en 5m
            signal = self.lab.analizar_pullback(dfs['5m'], i, trend_bias)
            
            if signal:
                side = 'LONG' if signal == 'LONG_PULLBACK' else 'SHORT'
                entry_px = dfs['5m'].loc[i, 'close']
                
                pnl, reason, exit_ts = self.simular_trade(
                    {'type': side, 'entry': entry_px}, dfs['5m'], i
                )
                
                self.balance += pnl
                last_trade_exit_ts = exit_ts
                
                self.historial_trades.append({
                    'Time': pd.to_datetime(ts_current, unit='ms'),
                    'Type': side,
                    'Price': entry_px,
                    'Result': reason,
                    'PnL': round(pnl, 2),
                    'Balance': round(self.balance, 2)
                })

        print("\n" + "="*60)
        print(f"📊 REPORTE TREND V16 (PULLBACK) - {self.pair}")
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
            
            df.to_csv(os.path.join(self.cfg.BASE_DIR, 'logs', 'reporte_trend_v16.csv'), index=False)
        else:
            print("⚠️ No se encontraron operaciones Pullback.")

if __name__ == "__main__":
    bot = TrendShooterV16()
    bot.ejecutar_simulacion()