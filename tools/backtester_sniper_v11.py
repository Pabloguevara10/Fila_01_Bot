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

# ==========================================
# 1. LABORATORIO DE PRECISIÓN (UPDATED v2)
# ==========================================
class PrecisionLabPro:
    """Herramientas de cálculo avanzado para Sniper Pro"""
    
    def calcular_ema(self, df, period=200):
        return df['close'].ewm(span=period, adjust=False).mean()

    def calcular_rsi(self, df, period=14):
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).ewm(alpha=1/period, adjust=False).mean()
        loss = (-delta.where(delta < 0, 0)).ewm(alpha=1/period, adjust=False).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    def calcular_vwap(self, df):
        """VWAP Simplificado para Backtesting (Acumulado por bloques)"""
        df = df.copy()
        df['tp'] = (df['high'] + df['low'] + df['close']) / 3
        df['vol_tp'] = df['tp'] * df['volume']
        # En backtest simple, usamos VWAP rolling de 1 día (288 velas de 5m) aprox
        # o acumulado simple si son archivos cortos. Usaremos Rolling 1D para simular sesión.
        df['vwap'] = df['vol_tp'].rolling(window=288).sum() / df['volume'].rolling(window=288).sum()
        return df['vwap']

    def detectar_zonas_macro(self, df_macro):
        zones = []
        df = df_macro.copy()
        for i in range(2, len(df) - 2):
            # BULLISH OB
            if df.iloc[i]['close'] < df.iloc[i]['open']: 
                if df.iloc[i+1]['close'] > df.iloc[i]['high']: 
                    zones.append({'type': 'DEMANDA', 'start_ts': df.iloc[i+1]['ts'], 'top': df.iloc[i]['high'], 'bottom': df.iloc[i]['low']})
            # BEARISH OB
            elif df.iloc[i]['close'] > df.iloc[i]['open']: 
                if df.iloc[i+1]['close'] < df.iloc[i]['low']:
                    zones.append({'type': 'OFERTA', 'start_ts': df.iloc[i+1]['ts'], 'top': df.iloc[i]['high'], 'bottom': df.iloc[i]['low']})
        return zones

    def analizar_gatillo_pro(self, df_5m, idx, side, vwap_val):
        """Gatillo de Alta Probabilidad: Precio + Volumen + VWAP"""
        if idx < 20: return False
        
        row = df_5m.iloc[idx]
        vol_avg = df_5m.iloc[idx-20:idx]['volume'].mean()
        
        # 1. Filtro VWAP (Institucional)
        # Long: Precio sobre VWAP | Short: Precio bajo VWAP
        vwap_ok = (row['close'] > vwap_val) if side == 'LONG' else (row['close'] < vwap_val)
        
        # 2. Filtro Volumen (Combustible)
        # Necesitamos volumen superior al promedio (1.2x) para confirmar ruptura/rebote
        vol_ok = row['volume'] > (vol_avg * 1.2)
        
        # 3. Filtro Vela (Acción de Precio)
        # Vela envolvente o de fuerza en la dirección correcta
        candle_color = 'GREEN' if row['close'] > row['open'] else 'RED'
        candle_ok = (side == 'LONG' and candle_color == 'GREEN') or \
                    (side == 'SHORT' and candle_color == 'RED')

        return vwap_ok and vol_ok and candle_ok

# ==========================================
# 2. SIMULADOR SNIPER PRO
# ==========================================
class SniperProSimulator:
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLabPro()
        self.pair = pair
        # Rutas originales
        self.data_dir = os.path.join(project_root, 'logs', 'data_lab')
        self.logs_dir = os.path.join(project_root, 'logs')
        
        # ESTADO DE CUENTA
        self.balance = 1000.0
        self.risk_per_trade = 0.02 # 2% por trade
        self.historial_trades = []

    def cargar_datos(self):
        try:
            # Usamos 1h como Macro y 5m como Ejecución
            f_1h = os.path.join(self.data_dir, f"history_{self.pair}_1h.csv")
            f_5m = os.path.join(self.data_dir, f"history_{self.pair}_5m.csv")
            
            dfs = {}
            # Cargar 1H
            if os.path.exists(f_1h):
                df1 = pd.read_csv(f_1h)
                for c in ['open','high','low','close','ts']: df1[c] = pd.to_numeric(df1[c])
                # Indicadores Macro
                df1['EMA_200'] = self.lab.calcular_ema(df1, 200)
                dfs['1h'] = df1
            else:
                print("❌ No data 1h"); return None

            # Cargar 5M
            if os.path.exists(f_5m):
                df5 = pd.read_csv(f_5m)
                for c in ['open','high','low','close','ts','volume']: df5[c] = pd.to_numeric(df5[c])
                # Indicadores Micro
                df5['VWAP'] = self.lab.calcular_vwap(df5)
                df5['RSI'] = self.lab.calcular_rsi(df5)
                dfs['5m'] = df5
            else:
                print("❌ No data 5m"); return None
                
            return dfs
        except Exception as e:
            print(f"❌ Error loading data: {e}"); return None

    def simular_operacion(self, df_5m, entry_idx, side, sl_price):
        """Motor de ejecución (Shooter Logic simplificada para simulación)"""
        entry_price = df_5m.iloc[entry_idx]['close']
        
        # 1. Sizing
        risk_amt = self.balance * self.risk_per_trade
        dist_sl = abs(entry_price - sl_price)
        qty_usd = risk_amt / (dist_sl / entry_price)
        
        # Cap de apalancamiento x10
        if qty_usd > self.balance * 10: qty_usd = self.balance * 10
        
        # 2. Targets (1:2 R:R)
        tp_price = entry_price + (dist_sl * 2) if side == 'LONG' else entry_price - (dist_sl * 2)
        
        # Loop de validación
        for i in range(entry_idx + 1, len(df_5m)):
            row = df_5m.iloc[i]
            
            # Check SL
            hit_sl = (side == 'LONG' and row['low'] <= sl_price) or \
                     (side == 'SHORT' and row['high'] >= sl_price)
            if hit_sl:
                return -risk_amt, 'STOP_LOSS', row['ts']
            
            # Check TP
            hit_tp = (side == 'LONG' and row['high'] >= tp_price) or \
                     (side == 'SHORT' and row['low'] <= tp_price)
            if hit_tp:
                # Ganancia = Riesgo * 2 (Ratio 1:2)
                return risk_amt * 2, 'TAKE_PROFIT', row['ts']
                
        return 0, 'OPEN_END', df_5m.iloc[-1]['ts']

    def ejecutar(self):
        dfs = self.cargar_datos()
        if not dfs: return

        print(f"🚀 INICIANDO SIMULACIÓN SNIPER PRO: {self.pair}")
        print("   -> Lógica: Tendencia Macro + Zona OB + VWAP + Volumen")
        
        # 1. Pre-calcular Zonas Macro
        zonas = self.lab.detectar_zonas_macro(dfs['1h'])
        
        # Sincronización de Tiempos
        ts_5m = dfs['5m']['ts'].values
        last_exit_ts = 0
        
        # BUCLE PRINCIPAL (Iteramos sobre 5m para precisión)
        # Empezamos con buffer para indicadores
        for i in range(300, len(dfs['5m'])):
            row_5m = dfs['5m'].iloc[i]
            curr_ts = row_5m['ts']
            
            if curr_ts <= last_exit_ts: continue

            # A. FILTRO MACRO (EMA 200 en 1H)
            # Buscamos la vela de 1H correspondiente a este momento
            # (Simplificación: buscamos por timestamp cercano)
            idx_1h = np.searchsorted(dfs['1h']['ts'], curr_ts) - 1
            if idx_1h < 0: continue
            
            row_1h = dfs['1h'].iloc[idx_1h]
            ema_macro = row_1h['EMA_200']
            trend_macro = 'ALCISTA' if row_1h['close'] > ema_macro else 'BAJISTA'

            # B. ZONA (Estamos en OB?)
            # Validamos si el precio ACTUAL de 5m está dentro de un OB detectado
            zona_activa = None
            for z in zonas:
                if z['start_ts'] > curr_ts: break # Zona futura, no la vemos
                if z['start_ts'] < (curr_ts - 86400000 * 5): continue # Zonas viejas (>5 dias) expiran
                
                # Check precio
                in_zone = False
                if z['type'] == 'DEMANDA' and trend_macro == 'ALCISTA':
                    if row_5m['low'] <= z['top'] and row_5m['high'] >= z['bottom']: in_zone = True
                elif z['type'] == 'OFERTA' and trend_macro == 'BAJISTA':
                    if row_5m['high'] >= z['bottom'] and row_5m['low'] <= z['top']: in_zone = True
                
                if in_zone: 
                    zona_activa = z; break
            
            if not zona_activa: continue
            
            # C. GATILLO (VWAP + Volumen)
            side_req = 'LONG' if zona_activa['type'] == 'DEMANDA' else 'SHORT'
            vwap_val = row_5m['VWAP']
            
            es_gatillo = self.lab.analizar_gatillo_pro(dfs['5m'], i, side_req, vwap_val)
            
            if es_gatillo:
                # D. EJECUCIÓN
                # SL Técnico: Debajo de la zona o mínimo reciente
                if side_req == 'LONG':
                    sl_price = min(row_5m['low'], zona_activa['bottom']) * 0.998 # 0.2% holgura
                else:
                    sl_price = max(row_5m['high'], zona_activa['top']) * 1.002
                
                pnl, reason, exit_ts = self.simular_operacion(dfs['5m'], i, side_req, sl_price)
                
                self.balance += pnl
                last_exit_ts = exit_ts
                
                self.historial_trades.append({
                    'Date': pd.to_datetime(curr_ts, unit='ms'),
                    'Side': side_req,
                    'Entry': row_5m['close'],
                    'Result': reason,
                    'PnL': round(pnl, 2),
                    'Balance': round(self.balance, 2)
                })
                
        # REPORTE FINAL
        if self.historial_trades:
            res_df = pd.DataFrame(self.historial_trades)
            print("\n" + res_df.to_string())
            print(f"\n💰 BALANCE FINAL: ${self.balance:.2f} (Iniciaste con $1000)")
            
            # Guardar CSV
            try:
                if not os.path.exists(self.logs_dir): os.makedirs(self.logs_dir)
                res_df.to_csv(os.path.join(self.logs_dir, 'reporte_sniper_pro.csv'), index=False)
                print("✅ Reporte guardado en logs/reporte_sniper_pro.csv")
            except: pass
        else:
            print("❄️ No se encontraron operaciones de Alta Probabilidad (El mercado no dio entrada perfecta).")

if __name__ == "__main__":
    sim = SniperProSimulator()
    sim.ejecutar()