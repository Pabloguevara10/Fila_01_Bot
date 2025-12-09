import pandas as pd
import numpy as np
import os
import sys

# -----------------------------------------------------------------------------
# RUTAS
# -----------------------------------------------------------------------------
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

from tools.precision_lab_2 import PrecisionLab

class ScalpSimulatorV18:
    """
    V18.0 (15 MINUTOS): GOLDEN SNIPER (FINAL VERSION).
    
    CONFIGURACIÓN OPTIMIZADA:
    1. ENTRADA: Limit Offset 10% (Fuera de bandas).
       * Garantiza arranque positivo en el 92% de los casos.
    
    2. SALIDA (Calibrada con Telemetría V17):
       * TP1: 60% de la posición en la Media Móvil (Probabilidad > 60%).
       * TP2: 40% restante al 60% del Recorrido (Probabilidad > 50%).
         (Bajamos del 75% al 60% para asegurar la victoria).
         
    3. GESTIÓN:
       * SL: 2.0 ATR.
       * Filtros: ADX < 30, Squeeze > 2.0%.
    """
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLab()
        self.pair = pair
        
        # GESTIÓN
        self.balance = 1000.0
        self.risk_per_trade = 0.01  
        self.timeframe = '15m'       
        
        # PARÁMETROS
        self.adx_max = 30.0         
        self.min_bb_width = 2.0     
        self.atr_sl_mult = 2.0      
        
        # OFFSET (La Trampa)
        self.offset_pct = 0.10      # 10% fuera de la banda
        
        self.rsi_buy = 40           
        self.rsi_sell = 60          
        
        # COSECHA FINAL (Optimized)
        self.tp1_ratio = 0.60       # Asegurar 60% en la media
        self.tp2_target_pct = 0.60  # <--- AJUSTE CLAVE: Meta al 60% del canal (Prob > 50%)
        
        self.historial_trades = []

    def calcular_macd_interno(self, df):
        ema_fast = df['close'].ewm(span=12, adjust=False).mean()
        ema_slow = df['close'].ewm(span=26, adjust=False).mean()
        df['MACD_Line'] = ema_fast - ema_slow
        df['MACD_Signal'] = df['MACD_Line'].ewm(span=9, adjust=False).mean()
        df['MACD_Hist'] = df['MACD_Line'] - df['MACD_Signal']
        return df

    def cargar_datos(self):
        print(f"⏳ [LAB] Cargando datos {self.timeframe} para {self.pair}...")
        df = self.lab.cargar_data_pair(self.pair, self.timeframe)
        if df is not None:
            df['ADX'] = self.lab.calcular_adx(df)
            df['RSI'] = self.lab.calcular_rsi(df)
            bb = self.lab.calcular_bollinger(df) 
            df = pd.concat([df, bb], axis=1)
            df = self.calcular_macd_interno(df)
            
            # ATR
            df['H-L'] = df['high'] - df['low']
            df['H-C'] = abs(df['high'] - df['close'].shift(1))
            df['L-C'] = abs(df['low'] - df['close'].shift(1))
            df['TR'] = df[['H-L', 'H-C', 'L-C']].max(axis=1)
            df['ATR'] = df['TR'].rolling(14).mean()
            
            df.dropna(inplace=True); df.reset_index(drop=True, inplace=True)
            return df
        return None

    def simular_trade_gestionado(self, df, idx_entry, side, entry_price, sl_dist):
        # 1. Stop Loss
        sl_price = entry_price - sl_dist if side == 'LONG' else entry_price + sl_dist
        dist_to_sl_price = abs(entry_price - sl_price)
        
        # 2. Objetivo TP2 (60% del recorrido)
        bb_upper = df.iloc[idx_entry]['BB_UPPER']
        bb_lower = df.iloc[idx_entry]['BB_LOWER']
        
        if side == 'LONG':
            dist_total = bb_upper - entry_price
            tp2_price = entry_price + (dist_total * self.tp2_target_pct)
        else:
            dist_total = entry_price - bb_lower
            tp2_price = entry_price - (dist_total * self.tp2_target_pct)
            
        risk_amt = self.balance * self.risk_per_trade
        if dist_to_sl_price == 0: return 0, 'ERROR', df.iloc[idx_entry]['ts'], 0.0, 0.0
        total_qty = risk_amt / dist_to_sl_price
        
        remaining_qty = total_qty
        sl_actual = sl_price
        tp1_hit = False
        realized_pnl = 0.0
        
        max_run_pct = 0.0 
        max_adverse_pct = 0.0 
        
        limit_idx = min(idx_entry + 96, len(df)) 
        
        for i in range(idx_entry + 1, limit_idx):
            row = df.iloc[i]
            
            # --- TELEMETRÍA ---
            if side == 'LONG':
                if row['low'] < entry_price:
                    curr_dist_loss = entry_price - row['low']
                    curr_adv = (curr_dist_loss / dist_to_sl_price) * 100
                    if curr_adv > max_adverse_pct: max_adverse_pct = curr_adv
                
                if row['high'] > entry_price:
                    dist_tg = row['BB_UPPER'] - entry_price
                    if dist_tg > 0:
                        curr_run = ((row['high'] - entry_price) / dist_tg) * 100
                        if curr_run > max_run_pct: max_run_pct = curr_run

            else: 
                if row['high'] > entry_price:
                    curr_dist_loss = row['high'] - entry_price
                    curr_adv = (curr_dist_loss / dist_to_sl_price) * 100
                    if curr_adv > max_adverse_pct: max_adverse_pct = curr_adv
                
                if row['low'] < entry_price:
                    dist_tg = entry_price - row['BB_LOWER']
                    if dist_tg > 0:
                        curr_run = ((entry_price - row['low']) / dist_tg) * 100
                        if curr_run > max_run_pct: max_run_pct = curr_run
            # ------------------

            hit_sl = (side == 'LONG' and row['low'] <= sl_actual) or \
                     (side == 'SHORT' and row['high'] >= sl_actual)
            
            if hit_sl:
                loss = remaining_qty * abs(entry_price - sl_actual)
                realized_pnl -= loss 
                if abs(sl_actual - sl_price) < 0.00001: 
                     max_adverse_pct = max(max_adverse_pct, 100.0)
                return realized_pnl, 'STOP_LOSS', row['ts'], max_run_pct, max_adverse_pct

            if not tp1_hit:
                hit_mid = (side == 'LONG' and row['high'] >= row['BB_MID']) or \
                          (side == 'SHORT' and row['low'] <= row['BB_MID'])
                if hit_mid:
                    qty_close = total_qty * self.tp1_ratio
                    pnl = qty_close * abs(row['BB_MID'] - entry_price)
                    realized_pnl += pnl
                    remaining_qty -= qty_close
                    tp1_hit = True
                    sl_actual = entry_price 
            else:
                hit_final = (side == 'LONG' and row['high'] >= tp2_price) or \
                            (side == 'SHORT' and row['low'] <= tp2_price)
                if hit_final:
                    pnl = remaining_qty * abs(tp2_price - entry_price)
                    realized_pnl += pnl
                    return realized_pnl, 'TAKE_PROFIT_FULL', row['ts'], max_run_pct, max_adverse_pct

        final_price = df.iloc[limit_idx-1]['close']
        pnl_final = remaining_qty * (final_price - entry_price) if side == 'LONG' else remaining_qty * (entry_price - final_price)
        realized_pnl += pnl_final
        return realized_pnl, 'TIME_EXIT', df.iloc[limit_idx-1]['ts'], max_run_pct, max_adverse_pct

    def verificar_veto_macd(self, curr, prev, side):
        hist_now = curr['MACD_Hist']
        hist_prev = prev['MACD_Hist']
        if side == 'LONG' and hist_now < 0 and hist_now < hist_prev: return False
        if side == 'SHORT' and hist_now > 0 and hist_now > hist_prev: return False
        return True

    def ejecutar(self):
        df = self.cargar_datos()
        if df is None: return

        print(f"🏅 SIMULACIÓN V18 (GOLDEN SNIPER): {self.pair}")
        print(f"   -> Offset 10% | TP2 al 60% del Recorrido (Prob > 50%)")
        
        last_exit_ts = 0
        
        for i in range(50, len(df)):
            if df.iloc[i]['ts'] <= last_exit_ts: continue
            
            curr = df.iloc[i]; prev = df.iloc[i-1]
            
            # FILTROS
            if curr['ADX'] > self.adx_max: continue      
            if curr['BB_WIDTH'] < self.min_bb_width: continue 
            
            # OFFSET
            band_width = curr['BB_UPPER'] - curr['BB_LOWER']
            offset_price = band_width * self.offset_pct
            
            limit_buy = curr['BB_LOWER'] - offset_price
            limit_sell = curr['BB_UPPER'] + offset_price
            
            signal = None
            
            # ACTIVACIÓN
            if curr['low'] <= limit_buy and curr['RSI'] < self.rsi_buy:
                if self.verificar_veto_macd(curr, prev, 'LONG'):
                    pnl, reason, exit_ts, max_run, max_adv = self.simular_trade_gestionado(
                        df, i, 'LONG', limit_buy, curr['ATR'] * self.atr_sl_mult
                    )
                    self.balance += pnl
                    last_exit_ts = exit_ts
                    self.historial_trades.append({
                        'Date': pd.to_datetime(curr['ts'], unit='ms'),
                        'Side': 'LONG', 'Result': reason, 'PnL': round(pnl, 2),
                        'Balance': round(self.balance, 2),
                        'Max_Run_Pct': round(max_run, 2), 'Max_Adverse_Pct': round(max_adv, 2)
                    })
            
            elif curr['high'] >= limit_sell and curr['RSI'] > self.rsi_sell:
                if self.verificar_veto_macd(curr, prev, 'SHORT'):
                    pnl, reason, exit_ts, max_run, max_adv = self.simular_trade_gestionado(
                        df, i, 'SHORT', limit_sell, curr['ATR'] * self.atr_sl_mult
                    )
                    self.balance += pnl
                    last_exit_ts = exit_ts
                    self.historial_trades.append({
                        'Date': pd.to_datetime(curr['ts'], unit='ms'),
                        'Side': 'SHORT', 'Result': reason, 'PnL': round(pnl, 2),
                        'Balance': round(self.balance, 2),
                        'Max_Run_Pct': round(max_run, 2), 'Max_Adverse_Pct': round(max_adv, 2)
                    })

        if self.historial_trades:
            res = pd.DataFrame(self.historial_trades)
            print("\n" + res.to_string())
            print(f"\n💰 BALANCE FINAL: ${self.balance:.2f}")
            out_path = os.path.join(self.lab.db_path, '..', 'reporte_scalp_v18.csv')
            res.to_csv(out_path, index=False)
            print(f"✅ Reporte V18 (Final) guardado en: {out_path}")
        else:
            print("❄️ Sin operaciones.")

if __name__ == "__main__":
    sim = ScalpSimulatorV18()
    sim.ejecutar()