import pandas as pd
import numpy as np
import os
import sys

# Rutas
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

from tools.precision_lab_2 import PrecisionLab

class AuditorScalpDeep:
    def __init__(self, pair="AAVEUSDT"):
        self.lab = PrecisionLab()
        self.pair = pair
        self.timeframe = '15m'
        
        # PARAMETROS DE DETECCIÓN (Filtros base para encontrar candidatos)
        self.adx_max = 30.0
        self.rsi_buy = 40  
        self.rsi_sell = 60
        
        self.registros = []

    def ejecutar_auditoria(self):
        print(f"🔬 INICIANDO AUDITORÍA DE PROFUNDIDAD: {self.pair} ({self.timeframe})")
        df = self.lab.cargar_data_pair(self.pair, self.timeframe)
        if df is None: return

        # 1. CÁLCULO DE INDICADORES
        df['ADX'] = self.lab.calcular_adx(df)
        df['RSI'] = self.lab.calcular_rsi(df)
        bb = self.lab.calcular_bollinger(df)
        df = pd.concat([df, bb], axis=1)
        
        # ATR para medir volatilidad real
        df['H-L'] = df['high'] - df['low']
        df['TR'] = df[['H-L']].max(axis=1) # Simplificado
        df['ATR'] = df['TR'].rolling(14).mean()

        df.dropna(inplace=True); df.reset_index(drop=True, inplace=True)

        print("   -> Analizando recorridos y comportamiento de indicadores...")

        for i in range(50, len(df) - 100):
            curr = df.iloc[i]
            prev = df.iloc[i-1]
            
            # FILTRO BASE (Para no auditar basura)
            if curr['ADX'] > self.adx_max: continue
            if curr['BB_WIDTH'] < 0.5: continue # Ignorar rangos microscópicos

            signal = None
            
            # DETECCIÓN WASH & RINSE
            # Long
            if (prev['low'] <= prev['BB_LOWER']) and \
               (curr['close'] > curr['BB_LOWER']) and \
               (curr['close'] > curr['open']) and \
               (curr['RSI'] < self.rsi_buy):
                signal = 'LONG'
                target_band = curr['BB_UPPER']
                start_band = curr['BB_LOWER']
            
            # Short
            elif (prev['high'] >= prev['BB_UPPER']) and \
                 (curr['close'] < curr['BB_UPPER']) and \
                 (curr['close'] < curr['open']) and \
                 (curr['RSI'] > self.rsi_sell):
                signal = 'SHORT'
                target_band = curr['BB_LOWER']
                start_band = curr['BB_UPPER']

            if signal:
                self.analizar_recorrido(df, i, signal, curr, target_band)

        # GENERAR REPORTE
        if self.registros:
            res = pd.DataFrame(self.registros)
            
            print(f"\n📊 RESULTADOS DE LA AUDITORÍA ({len(res)} casos analizados)")
            print(f"   Distancia Promedio a Banda Opuesta: {res['Potential_Profit_Pct'].mean():.2f}%")
            print(f"   Recorrido Promedio Logrado: {res['Max_Run_Pct'].mean():.1f}% del camino")
            
            print("\n📈 EFECTIVIDAD POR HITOS (¿Hasta dónde llega el precio?):")
            print(f"   Llegó al 50% del camino: {res['Hit_50'].mean()*100:.1f}%")
            print(f"   Llegó al 80% del camino: {res['Hit_80'].mean()*100:.1f}%")
            print(f"   Llegó al 100% (Banda Opuesta): {res['Hit_100'].mean()*100:.1f}%")
            
            print("\n🛡️ SIMULACIÓN DE TU ESTRATEGIA PROPUESTA (Trail 50->30, 70->50):")
            wins = res[res['Strategy_Result'] == 'WIN']
            be = res[res['Strategy_Result'] == 'BREAK_EVEN']
            loss = res[res['Strategy_Result'] == 'LOSS']
            
            print(f"   Ganadoras (TP 80%): {len(wins)} ({len(wins)/len(res)*100:.1f}%)")
            print(f"   Break Even (Sacado en retroceso): {len(be)} ({len(be)/len(res)*100:.1f}%)")
            print(f"   Stop Loss (No arrancó): {len(loss)} ({len(loss)/len(res)*100:.1f}%)")
            
            # Guardar CSV detallado para que lo revises
            csv_path = os.path.join(self.lab.db_path, '..', 'auditoria_profunda.csv')
            res.to_csv(csv_path, index=False)
            print(f"\n✅ Reporte detallado guardado en: {csv_path}")

    def analizar_recorrido(self, df, idx, side, entry_row, target_band_initial):
        entry_price = entry_row['close']
        
        # Distancia total esperada (Del precio de entrada a la banda opuesta inicial)
        # Nota: Usamos la banda inicial como referencia fija para medir el % de recorrido
        total_distance = abs(target_band_initial - entry_price)
        
        max_favorable_dist = 0.0
        max_adverse_dist = 0.0
        
        hit_50 = False
        hit_70 = False
        hit_80 = False
        hit_100 = False
        
        # Lógica de tu estrategia específica
        sl_active_dist = entry_row['ATR'] * 2.0 # SL Inicial
        sl_price = entry_price - sl_active_dist if side == 'LONG' else entry_price + sl_active_dist
        
        strategy_status = 'OPEN'
        strategy_result = 'LOSS' # Default
        
        # Niveles dinámicos de tu estrategia
        price_50 = entry_price + (total_distance * 0.5) if side == 'LONG' else entry_price - (total_distance * 0.5)
        price_70 = entry_price + (total_distance * 0.7) if side == 'LONG' else entry_price - (total_distance * 0.7)
        price_80 = entry_price + (total_distance * 0.8) if side == 'LONG' else entry_price - (total_distance * 0.8)
        
        # Stop dinámicos
        sl_at_30 = entry_price + (total_distance * 0.3) if side == 'LONG' else entry_price - (total_distance * 0.3)
        sl_at_50 = entry_price + (total_distance * 0.5) if side == 'LONG' else entry_price - (total_distance * 0.5)

        for i in range(idx + 1, min(idx + 60, len(df))):
            row = df.iloc[i]
            
            # 1. CÁLCULO DE RECORRIDOS
            if side == 'LONG':
                curr_fav = row['high'] - entry_price
                curr_adv = entry_price - row['low']
                pct_recorrido = (row['high'] - entry_price) / total_distance
            else:
                curr_fav = entry_price - row['low']
                curr_adv = row['high'] - entry_price
                pct_recorrido = (entry_price - row['low']) / total_distance
            
            max_favorable_dist = max(max_favorable_dist, curr_fav)
            max_adverse_dist = max(max_adverse_dist, curr_adv)
            
            # Hitos
            if pct_recorrido >= 0.5: hit_50 = True
            if pct_recorrido >= 0.7: hit_70 = True
            if pct_recorrido >= 0.8: hit_80 = True
            if pct_recorrido >= 1.0: hit_100 = True

            # 2. SIMULACIÓN DE TU ESTRATEGIA (Gestión de SL)
            if strategy_status == 'OPEN':
                # Chequeo SL
                sl_hit = (side == 'LONG' and row['low'] <= sl_price) or \
                         (side == 'SHORT' and row['high'] >= sl_price)
                
                if sl_hit:
                    strategy_status = 'CLOSED'
                    # Si ya habíamos movido el SL a positivo (30% o 50%), cuenta como BE/Win parcial, no Loss
                    if hit_50: strategy_result = 'BREAK_EVEN' # Ganancia parcial reducida
                    else: strategy_result = 'LOSS'
                    break
                
                # Chequeo TP Final (80%)
                tp_hit = (side == 'LONG' and row['high'] >= price_80) or \
                         (side == 'SHORT' and row['low'] <= price_80)
                
                if tp_hit:
                    strategy_status = 'CLOSED'
                    strategy_result = 'WIN'
                    break
                
                # Gestión de SL Dinámico
                # Si llegamos al 70%, movemos SL al 50%
                if hit_70:
                    sl_price = sl_at_50
                # Si llegamos al 50%, movemos SL al 30%
                elif hit_50:
                    sl_price = sl_at_30

        self.registros.append({
            'Date': entry_row['ts'],
            'Side': side,
            'RSI_Entry': entry_row['RSI'],
            'ADX_Entry': entry_row['ADX'],
            'BB_Width': entry_row['BB_WIDTH'],
            'Potential_Profit_Pct': (total_distance / entry_price) * 100,
            'Max_Run_Pct': (max_favorable_dist / total_distance) * 100,
            'Hit_50': hit_50,
            'Hit_70': hit_70,
            'Hit_80': hit_80,
            'Hit_100': hit_100,
            'Strategy_Result': strategy_result
        })

if __name__ == "__main__":
    audit = AuditorScalpDeep()
    audit.ejecutar_auditoria()