import pandas as pd
import numpy as np
import os
import sys

# -----------------------------------------------------------------------------
# RUTAS (Respetando tu estructura)
# -----------------------------------------------------------------------------
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path: sys.path.append(project_root)

from tools.precision_lab_2 import PrecisionLab

class AuditorMasterV5:
    def __init__(self, pair="AAVEUSDT", timeframe="15m"):
        self.lab = PrecisionLab()
        self.pair = pair
        self.timeframe = timeframe
        self.report_path = os.path.join(self.lab.db_path, '..', 'reporte_scalp_v6.csv')
        
    def cargar_datos_cruzados(self):
        """
        Carga el reporte de trades y lo cruza con la data histórica
        para saber qué indicadores había en cada trade.
        """
        # 1. Cargar Reporte de Trades
        if not os.path.exists(self.report_path):
            print("❌ No se encuentra el archivo reporte_scalp_v5.csv")
            return None, None
            
        trades = pd.read_csv(self.report_path)
        trades['Date'] = pd.to_datetime(trades['Date'])
        
        # 2. Cargar Data de Mercado (Para contexto)
        df_market = self.lab.cargar_data_pair(self.pair, self.timeframe)
        if df_market is None: return trades, None
        
        # Recalcular indicadores clave
        df_market['ADX'] = self.lab.calcular_adx(df_market)
        df_market['RSI'] = self.lab.calcular_rsi(df_market)
        bb = self.lab.calcular_bollinger(df_market)
        df_market = pd.concat([df_market, bb], axis=1)
        
        # MACD (Interno)
        ema_fast = df_market['close'].ewm(span=12, adjust=False).mean()
        ema_slow = df_market['close'].ewm(span=26, adjust=False).mean()
        df_market['MACD_Hist'] = (ema_fast - ema_slow) - (ema_fast - ema_slow).ewm(span=9, adjust=False).mean()
        
        df_market['Date'] = pd.to_datetime(df_market['ts'], unit='ms')
        
        # 3. Cruzar (Merge) por fecha
        # Usamos merge_asof para encontrar la vela exacta o la más cercana anterior
        trades = trades.sort_values('Date')
        df_market = df_market.sort_values('Date')
        
        full_data = pd.merge_asof(trades, df_market, on='Date', direction='backward')
        
        return trades, full_data

    def ejecutar_auditoria(self):
        print(f"🕵️‍♂️ INICIANDO AUDITORÍA FORENSE V5 (Runner Mode) - {self.pair}")
        trades_raw, trades_context = self.cargar_datos_cruzados()
        
        if trades_raw is None: return

        # ---------------------------------------------------------
        # 1. ANÁLISIS DE "CALIDAD DE SALIDA" (STOP LOSS REAL VS FALSO)
        # ---------------------------------------------------------
        print("\n--- 1. DESGLOSE DE STOP LOSS (La verdad sobre la V5) ---")
        stops = trades_raw[trades_raw['Result'] == 'STOP_LOSS']
        
        # Stop Loss "Bueno": PnL >= 0 (Break Even o Profit asegurado)
        stops_profit = stops[stops['PnL'] >= 0]
        # Stop Loss "Malo": PnL < 0 (Pérdida real)
        stops_loss = stops[stops['PnL'] < 0]
        
        tp_full = trades_raw[trades_raw['Result'] == 'TAKE_PROFIT_FULL']
        
        print(f"Total Operaciones marcadas 'STOP_LOSS': {len(stops)}")
        print(f"   ✅ Stops en Ganancia/BE (Protegidos): {len(stops_profit)} (Salvaste dinero aquí)")
        print(f"   ❌ Stops en Pérdida Real:             {len(stops_loss)} (Riesgo asumido)")
        print(f"   🚀 Take Profit Full (Home Run):       {len(tp_full)}")

        # ---------------------------------------------------------
        # 2. MÉTRICAS FINANCIERAS REALES
        # ---------------------------------------------------------
        ganadoras = trades_raw[trades_raw['PnL'] > 0]
        perdedoras = trades_raw[trades_raw['PnL'] <= 0]
        
        gross_win = ganadoras['PnL'].sum()
        gross_loss = abs(perdedoras['PnL'].sum())
        pf = gross_win / gross_loss if gross_loss > 0 else 0
        
        print(f"\n--- 2. RENDIMIENTO FINANCIERO ---")
        print(f"💰 Profit Factor Real: {pf:.2f}")
        print(f"📈 Win Rate Real:      {(len(ganadoras)/len(trades_raw))*100:.2f}%")
        print(f"💎 Ganancia Promedio:  ${ganadoras['PnL'].mean():.2f}")
        print(f"🩸 Pérdida Promedio:   ${perdedoras['PnL'].mean():.2f}")
        
        # ---------------------------------------------------------
        # 3. FORENSE DE INDICADORES (Solo si hay contexto)
        # ---------------------------------------------------------
        if trades_context is not None:
            print(f"\n--- 3. DETECTIVE DE CONTEXTO (¿Dónde fallamos?) ---")
            
            # Analizar las PERDEDORAS REALES
            bad_trades = trades_context[trades_context['PnL'] < 0].copy()
            
            if not bad_trades.empty:
                avg_adx_loss = bad_trades['ADX'].mean()
                avg_rsi_loss = bad_trades['RSI'].mean()
                avg_bb_width = bad_trades['BB_WIDTH'].mean()
                
                print(f"Cuando pierdes dinero real:")
                print(f"   - ADX Promedio: {avg_adx_loss:.2f} (Si es alto, operaste contra tendencia)")
                print(f"   - RSI Promedio: {avg_rsi_loss:.2f}")
                print(f"   - Ancho Bandas: {avg_bb_width:.2f}%")
                
                # Top 3 Peores Trades
                print("\n   💀 TOP 3 PEORES TRADES (Análisis Individual):")
                bad_trades = bad_trades.sort_values('PnL').head(3)
                for _, row in bad_trades.iterrows():
                    print(f"      Fecha: {row['Date']} | PnL: ${row['PnL']:.2f} | Side: {row['Side']}")
                    print(f"      Contexto -> ADX: {row['ADX']:.1f} | RSI: {row['RSI']:.1f} | BB Width: {row['BB_WIDTH']:.2f}%")
                    print("      ------------------------------------------------")
            else:
                print("   ¡Increíble! No hay trades con pérdida neta en la data cruzada.")

        print("\n✅ Auditoría Finalizada.")

if __name__ == "__main__":
    auditor = AuditorMasterV5()
    auditor.ejecutar_auditoria()