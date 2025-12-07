import pandas as pd
import numpy as np
import os
import sys

# ==========================================
# 0. CONFIGURACIÓN DE ENTORNO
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
# 1. MODULO DE ANALISIS (PRECISION LAB)
# ==========================================
class PrecisionLab:
    def __init__(self):
        pass

    def evaluar_dinamica(self, serie, periodo=3):
        if len(serie) < periodo + 1: return 'NEUTRAL'
        recientes = serie.iloc[-periodo:]
        delta = recientes.iloc[-1] - recientes.iloc[0]
        velocidad = delta / periodo
        
        if velocidad > 2.0: return 'ALCISTA_FUERTE'
        elif velocidad > 0: return 'ALCISTA_DEBIL'
        elif velocidad < -2.0: return 'BAJISTA_FUERTE'
        elif velocidad < 0: return 'BAJISTA_DEBIL'
        return 'PLANO'

    def detectar_zonas_macro(self, df_macro):
        zones = []
        df = df_macro.copy()
        for i in range(2, len(df) - 2):
            if df.iloc[i]['close'] < df.iloc[i]['open']: # Bullish OB
                if df.iloc[i+1]['close'] > df.iloc[i]['high']: 
                    zones.append({
                        'type': 'DEMANDA', 
                        'start_ts': df.iloc[i+1]['ts'],
                        'top': df.iloc[i]['high'],
                        'bottom': df.iloc[i]['low']
                    })
            elif df.iloc[i]['close'] > df.iloc[i]['open']: # Bearish OB
                if df.iloc[i+1]['close'] < df.iloc[i]['low']:
                    zones.append({
                        'type': 'OFERTA', 
                        'start_ts': df.iloc[i+1]['ts'],
                        'top': df.iloc[i]['high'],
                        'bottom': df.iloc[i]['low']
                    })
        return zones

    def analizar_gatillo(self, df, idx):
        if idx < 5: return None
        rsi_window = df['RSI'].iloc[idx-5:idx+1]
        dinamica_rsi = self.evaluar_dinamica(rsi_window, periodo=5)
        rsi_valor = df.iloc[idx]['RSI']
        
        row = df.iloc[idx]
        total_len = row['high'] - row['low']
        rechazo_alcista, rechazo_bajista = False, False
        
        if total_len > 0:
            body_top = max(row['open'], row['close'])
            body_bottom = min(row['open'], row['close'])
            if ((row['high'] - body_top) / total_len) > 0.4: rechazo_bajista = True
            if ((body_bottom - row['low']) / total_len) > 0.4: rechazo_alcista = True

        return {
            'rsi_val': rsi_valor,
            'rsi_dinamica': dinamica_rsi,
            'rechazo_alcista': rechazo_alcista,
            'rechazo_bajista': rechazo_bajista
        }

# ==========================================
# 2. MOTOR DE EJECUCIÓN (SHOOTER V11 - HIGH STAKES)
# ==========================================
class SniperShooterV11:
    def __init__(self, pair="AAVEUSDT"):
        print("🔫 INICIANDO SHOOTER V11 (CALIBRACIÓN FINAL)...")
        print("   -> Estrategia: Sniper Elite (1H Zona + 15m Gatillo + 5m Conf)")
        print("   -> Riesgo por Operación: 5.0% (Alto Impacto)")
        print("   -> Gestión: Interés Compuesto Activo")
        
        self.cfg = Config()
        self.lab = PrecisionLab()
        self.pair = pair
        
        self.data_dir = os.path.join(self.cfg.BASE_DIR, 'logs', 'data_lab')
        if not os.path.exists(self.data_dir): self.data_dir = current_dir

        # --- GESTIÓN DE CAPITAL ---
        self.balance = 1000.0
        self.risk_per_trade = 0.05 # <--- CAMBIO A 5%
        self.sl_pct = 0.05 # 5% SL Fijo
        
        # --- SALIDAS ESCALONADAS ---
        self.tp_levels = [
            {'dist': 0.06, 'qty': 0.30, 'move_sl': 'BE'},
            {'dist': 0.09, 'qty': 0.40, 'move_sl': 'TP1'},
            {'dist': 0.12, 'qty': 0.30, 'move_sl': 'NONE'}
        ]
        
        self.historial_trades = []

    def cargar_datos(self):
        try:
            f_1h = os.path.join(self.data_dir, f"history_{self.pair}_1h.csv")
            f_15m = os.path.join(self.data_dir, f"history_{self.pair}_15m.csv")
            f_5m = os.path.join(self.data_dir, f"history_{self.pair}_5m.csv")
            
            dfs = {}
            for n, f in [('1h', f_1h), ('15m', f_15m), ('5m', f_5m)]:
                df = pd.read_csv(f)
                for c in ['open','high','low','close','ts','RSI']:
                    if c in df.columns: df[c] = pd.to_numeric(df[c], errors='coerce')
                dfs[n] = df
            return dfs
        except Exception as e:
            print(f"❌ Error cargando datos: {e}")
            return None

    def simular_trade_5m(self, entry_data, df_5m, start_idx):
        side = entry_data['type']
        entry_price = entry_data['entry']
        
        # --- CÁLCULO DE POSICIÓN CON INTERÉS COMPUESTO ---
        # Se usa self.balance actual, que crece con cada victoria
        risk_amt = self.balance * self.risk_per_trade 
        position_size_usd = risk_amt / self.sl_pct
        
        # Verificación de margen (opcional en simulación, vital en real)
        # Si position_size > balance * leverage, ajustamos. Asumimos Leverage suficiente.
        
        remaining_size = position_size_usd
        
        sl_price = entry_price * (1 - self.sl_pct) if side == 'LONG' else entry_price * (1 + self.sl_pct)
        tp_prices = []
        for level in self.tp_levels:
            p = entry_price * (1 + level['dist']) if side == 'LONG' else entry_price * (1 - level['dist'])
            tp_prices.append(p)
            
        tp_hit_flags = [False, False, False]
        realized_pnl = 0.0
        exit_reason = "OPEN"
        
        current_idx = start_idx + 1
        last_ts = df_5m.iloc[start_idx]['ts']
        
        while current_idx < len(df_5m):
            row = df_5m.iloc[current_idx]
            current_idx += 1
            last_ts = row['ts']
            
            # SL Check
            sl_hit = (side == 'LONG' and row['low'] <= sl_price) or \
                     (side == 'SHORT' and row['high'] >= sl_price)
            
            if sl_hit:
                if (side == 'LONG' and sl_price > entry_price) or (side == 'SHORT' and sl_price < entry_price):
                    loss = remaining_size * (abs(sl_price - entry_price) / entry_price)
                    exit_reason = "TRAILING_STOP"
                else:
                    loss = (remaining_size * (abs(sl_price - entry_price) / entry_price)) * -1
                    exit_reason = "STOP_LOSS"
                
                realized_pnl += loss
                break

            # TP Check
            for i in range(3):
                if not tp_hit_flags[i]:
                    # Solo checkear si el nivel anterior fue tocado (o es el primero)
                    prev_hit = True if i == 0 else tp_hit_flags[i-1]
                    if prev_hit:
                        hit = (side == 'LONG' and row['high'] >= tp_prices[i]) or \
                              (side == 'SHORT' and row['low'] <= tp_prices[i])
                        if hit:
                            qty_pct = self.tp_levels[i]['qty']
                            # Si es el ultimo TP, cerramos lo que quede
                            qty_usd = remaining_size if i == 2 else position_size_usd * qty_pct
                            
                            gain = qty_usd * self.tp_levels[i]['dist']
                            realized_pnl += gain
                            remaining_size -= qty_usd
                            tp_hit_flags[i] = True
                            
                            # Mover SL
                            move_rule = self.tp_levels[i]['move_sl']
                            if move_rule == 'BE': sl_price = entry_price
                            elif move_rule == 'TP1': sl_price = tp_prices[0]
                            
                            if i == 2: # Full TP
                                exit_reason = "FULL_TP"
                                return realized_pnl, exit_reason, last_ts

        return realized_pnl, exit_reason, last_ts

    def ejecutar_simulacion(self):
        dfs = self.cargar_datos()
        if not dfs: return

        print("🔍 1. Mapeando Zonas Macro (1H)...")
        zonas = self.lab.detectar_zonas_macro(dfs['1h'])
        ts_5m = dfs['5m']['ts'].values
        
        print("🔬 2. Buscando Oportunidades de Alta Certeza...")
        
        last_trade_exit_ts = 0
        
        for i in range(50, len(dfs['15m'])):
            ts_15m = dfs['15m'].loc[i, 'ts']
            if ts_15m < last_trade_exit_ts: continue

            # Zona
            curr_low = dfs['15m'].loc[i, 'low']
            curr_high = dfs['15m'].loc[i, 'high']
            zona = None
            for z in zonas:
                if z['start_ts'] < ts_15m:
                    if z['type'] == 'DEMANDA' and curr_low <= z['top'] and curr_high >= z['bottom']:
                        zona = z; break
                    elif z['type'] == 'OFERTA' and curr_high >= z['bottom'] and curr_low <= z['top']:
                        zona = z; break
            if not zona: continue

            # Gatillo 15m
            analisis_15 = self.lab.analizar_gatillo(dfs['15m'], i)
            if not analisis_15: continue
            
            potential_side = None
            if zona['type'] == 'DEMANDA' and (analisis_15['rsi_val'] < 50 or analisis_15['rechazo_alcista']):
                potential_side = 'LONG'
            elif zona['type'] == 'OFERTA' and (analisis_15['rsi_val'] > 50 or analisis_15['rechazo_bajista']):
                potential_side = 'SHORT'
            if not potential_side: continue

            # Refinamiento 5m
            start_idx_5m = np.searchsorted(ts_5m, ts_15m)
            if start_idx_5m >= len(dfs['5m']): continue
            
            entry_found = False
            best_entry_idx = -1
            limit_5m = min(start_idx_5m + 12, len(dfs['5m']))
            
            for j in range(start_idx_5m, limit_5m):
                analisis_5 = self.lab.analizar_gatillo(dfs['5m'], j)
                if not analisis_5: continue
                
                valid_5m = False
                if potential_side == 'LONG':
                    if analisis_5['rechazo_alcista'] or (analisis_5['rsi_val'] < 45 and 'ALCISTA' in analisis_5['rsi_dinamica']):
                        valid_5m = True
                else:
                    if analisis_5['rechazo_bajista'] or (analisis_5['rsi_val'] > 55 and 'BAJISTA' in analisis_5['rsi_dinamica']):
                        valid_5m = True
                
                if valid_5m:
                    best_entry_idx = j
                    entry_found = True
                    break
            
            if entry_found:
                entry_px = dfs['5m'].loc[best_entry_idx, 'close']
                entry_time = dfs['5m'].loc[best_entry_idx, 'ts']
                
                pnl, reason, exit_ts = self.simular_trade_5m(
                    {'type': potential_side, 'entry': entry_px}, 
                    dfs['5m'], 
                    best_entry_idx
                )
                
                self.balance += pnl
                last_trade_exit_ts = exit_ts
                
                self.historial_trades.append({
                    'Time': pd.to_datetime(entry_time, unit='ms'),
                    'Side': potential_side,
                    'Entry': entry_px,
                    'Result': reason,
                    'PnL': round(pnl, 2),
                    'Balance': round(self.balance, 2)
                })

        print("\n" + "="*60)
        print(f"📊 REPORTE FINAL V11 (SNIPER CALIBRADO) - {self.pair}")
        print("="*60)
        
        if self.historial_trades:
            df = pd.DataFrame(self.historial_trades)
            print(df.to_string())
            
            total = len(df)
            wins = len(df[df['PnL'] > 0])
            losses = len(df[df['PnL'] <= 0])
            profit_neto = self.balance - 1000.0
            retorno_pct = (profit_neto / 1000.0) * 100
            
            print(f"\n--- ESTADÍSTICAS FINALES ---")
            print(f"Operaciones: {total}")
            print(f"✅ Ganadas: {wins}")
            print(f"❌ Perdidas: {losses}")
            print(f"💰 Balance Final: ${self.balance:.2f}")
            print(f"🚀 Retorno Total: {retorno_pct:.2f}%")
            
            csv_path = os.path.join(self.cfg.BASE_DIR, 'logs', 'reporte_sniper_v11_final.csv')
            df.to_csv(csv_path, index=False)
            print(f"\n💾 Guardado en: {csv_path}")
        else:
            print("⚠️ No se encontraron operaciones.")

if __name__ == "__main__":
    bot = SniperShooterV11()
    bot.ejecutar_simulacion()