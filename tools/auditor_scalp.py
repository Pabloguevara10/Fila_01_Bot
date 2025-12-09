import pandas as pd
import numpy as np
import os
import sys

# Rutas
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

from tools.precision_lab_2 import PrecisionLab

class ScalpSimulatorV3:
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLab()
        self.pair = pair
        
        # --- CONFIGURACIÓN V3 (INSTITUCIONAL) ---
        self.balance = 1000.0
        self.risk_per_trade = 0.005  # 0.5% Riesgo por operación
        self.timeframe = '15m'       # Subimos a 15m para menos ruido
        
        # Parámetros Técnicos
        self.adx_max = 30.0          # Un poco más flexible en 15m
        self.rsi_buy = 35            # RSI < 35
        self.rsi_sell = 65           # RSI > 65
        self.atr_sl_mult = 2.5       # SL = 2.5 veces la volatilidad (ATR)
        
        self.historial_trades = []

    def cargar_datos(self):
        print(f"⏳ Cargando datos {self.timeframe} para {self.pair}...")
        df = self.lab.cargar_data_pair(self.pair, self.timeframe)
        
        if df is not None:
            # Calcular Indicadores
            df['ADX'] = self.lab.calcular_adx(df)
            df['RSI'] = self.lab.calcular_rsi(df)
            
            # Bandas de Bollinger
            bb = self.lab.calcular_bollinger(df)
            df = pd.concat([df, bb], axis=1)
            
            # ATR para Stop Loss Dinámico
            df['H-L'] = df['high'] - df['low']
            df['H-C'] = abs(df['high'] - df['close'].shift(1))
            df['L-C'] = abs(df['low'] - df['close'].shift(1))
            df['TR'] = df[['H-L', 'H-C', 'L-C']].max(axis=1)
            df['ATR'] = df['TR'].rolling(14).mean()
            
            df.dropna(inplace=True); df.reset_index(drop=True, inplace=True)
            return df
        return None

    def simular_trade_gestionado(self, df, idx, side, atr):
        entry_price = df.iloc[idx]['close']
        
        # 1. Definir Stop Loss Dinámico (ATR)
        sl_dist = atr * self.atr_sl_mult
        sl_price = entry_price - sl_dist if side == 'LONG' else entry_price + sl_dist
        
        # Sizing
        risk_amt = self.balance * self.risk_per_trade
        # Cantidad total (Shares/Monedas)
        dist_price = abs(entry_price - sl_price)
        total_qty = risk_amt / dist_price
        
        # Estado de la posición
        remaining_qty = total_qty
        sl_actual = sl_price
        tp1_hit = False
        
        # Métricas de salida
        realized_pnl = 0.0
        exit_reason = 'TIME_LIMIT'
        
        limit_idx = min(idx + 96, len(df)) # Max 24 horas (96 velas de 15m)
        
        for i in range(idx + 1, limit_idx):
            row = df.iloc[i]
            
            # A. VERIFICAR STOP LOSS
            hit_sl = (side == 'LONG' and row['low'] <= sl_actual) or \
                     (side == 'SHORT' and row['high'] >= sl_actual)
            
            if hit_sl:
                loss = remaining_qty * abs(entry_price - sl_actual) if not tp1_hit else remaining_qty * abs(row['open'] - sl_actual) # Simplificado
                # Calculo exacto PnL restante
                exit_price = sl_actual
                pnl_rest = (exit_price - entry_price) * remaining_qty if side == 'LONG' else (entry_price - exit_price) * remaining_qty
                
                realized_pnl += pnl_rest
                exit_reason = 'STOP_LOSS' if not tp1_hit else 'BREAK_EVEN_STOP'
                return realized_pnl, exit_reason, row['ts']

            # B. GESTIÓN DE TAKE PROFITS
            
            # -> TP1: BANDA CENTRAL (MEDIA MÓVIL)
            if not tp1_hit:
                # Cruzamos la media?
                hit_mid = (side == 'LONG' and row['high'] >= row['BB_MID']) or \
                          (side == 'SHORT' and row['low'] <= row['BB_MID'])
                
                if hit_mid:
                    # Vender 50%
                    qty_to_close = total_qty * 0.5
                    exit_price = row['BB_MID']
                    pnl_tp1 = (exit_price - entry_price) * qty_to_close if side == 'LONG' else (entry_price - exit_price) * qty_to_close
                    
                    realized_pnl += pnl_tp1
                    remaining_qty -= qty_to_close
                    tp1_hit = True
                    
                    # MOVER SL A BREAK EVEN
                    sl_actual = entry_price 
            
            # -> TP2: BANDA OPUESTA (RUNNER)
            else: # Ya cobramos TP1, buscamos TP2
                hit_band = (side == 'LONG' and row['high'] >= row['BB_UPPER']) or \
                           (side == 'SHORT' and row['low'] <= row['BB_LOWER'])
                
                if hit_band:
                    # Cerrar resto
                    exit_price = row['BB_UPPER'] if side == 'LONG' else row['BB_LOWER']
                    pnl_tp2 = (exit_price - entry_price) * remaining_qty if side == 'LONG' else (entry_price - exit_price) * remaining_qty
                    
                    realized_pnl += pnl_tp2
                    return realized_pnl, 'TAKE_PROFIT_FULL', row['ts']

        # Cierre por tiempo
        final_price = df.iloc[limit_idx-1]['close']
        pnl_final = (final_price - entry_price) * remaining_qty if side == 'LONG' else (entry_price - final_price) * remaining_qty
        realized_pnl += pnl_final
        
        return realized_pnl, 'TIME_EXIT', df.iloc[limit_idx-1]['ts']

    def ejecutar(self):
        df = self.cargar_datos()
        if df is None: return

        print(f"🌀 SIMULACIÓN V3 (WASH & RINSE - 15m): {self.pair}")
        print("   -> Lógica: Salida de Banda -> Retorno Confirmado")
        print("   -> Gestión: TP1 (Mid) + BE + TP2 (Band)")
        
        last_exit_ts = 0
        
        for i in range(50, len(df)):
            if df.iloc[i]['ts'] <= last_exit_ts: continue
            
            # DATOS
            curr = df.iloc[i]     # Vela Actual (Gatillo)
            prev = df.iloc[i-1]   # Vela Anterior (Alerta)
            
            # 1. FILTRO LATERAL
            if curr['ADX'] > self.adx_max: continue
            
            signal = None
            
            # 2. PATRÓN "WASH & RINSE" (CONFIRMACIÓN)
            
            # --- LONG ---
            # Condición A: Vela previa rompió o tocó banda inferior
            prev_out = prev['low'] <= prev['BB_LOWER']
            # Condición B: Vela actual cierra DENTRO (Rechazo) y es verde
            curr_in = curr['close'] > curr['BB_LOWER'] and curr['close'] > curr['open']
            # Condición C: RSI confirma sobreventa (o cerca)
            rsi_ok = curr['RSI'] < self.rsi_buy
            
            if prev_out and curr_in and rsi_ok:
                signal = 'LONG'
                
            # --- SHORT ---
            # Condición A: Vela previa rompió o tocó banda superior
            prev_out = prev['high'] >= prev['BB_UPPER']
            # Condición B: Vela actual cierra DENTRO y es roja
            curr_in = curr['close'] < curr['BB_UPPER'] and curr['close'] < curr['open']
            # Condición C: RSI confirma sobrecompra
            rsi_ok = curr['RSI'] > self.rsi_sell
            
            if prev_out and curr_in and rsi_ok:
                signal = 'SHORT'
            
            if signal:
                pnl, reason, exit_ts = self.simular_trade_gestionado(df, i, signal, curr['ATR'])
                
                self.balance += pnl
                last_exit_ts = exit_ts
                
                self.historial_trades.append({
                    'Date': pd.to_datetime(curr['ts'], unit='ms'),
                    'Side': signal,
                    'Result': reason,
                    'PnL': round(pnl, 2),
                    'Balance': round(self.balance, 2)
                })

        # Resultados
        if self.historial_trades:
            res = pd.DataFrame(self.historial_trades)
            print("\n" + res.to_string())
            print(f"\n💰 BALANCE FINAL: ${self.balance:.2f}")
            print(f"Trades: {len(res)}")
            
            path = os.path.join(self.lab.db_path, '..', 'reporte_scalp_v3.csv')
            res.to_csv(path, index=False)
            print(f"✅ Reporte guardado: {path}")
        else:
            print("❄️ Sin operaciones. Verifica si tienes data de 15m descargada.")

if __name__ == "__main__":
    sim = ScalpSimulatorV3()
    sim.ejecutar()