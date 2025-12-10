import pandas as pd
import numpy as np
from tools.precision_lab import PrecisionLab 

class Brain:
    """
    CEREBRO V1.0 (PRODUCCIÓN INTEGRADA)
    Estrategias Activas: SNIPER (V11) y TREND (V12.2)
    """
    def __init__(self, config):
        self.cfg = config
        self.lab = PrecisionLab()
        self.zonas_macro = []
        
        # --- INTERRUPTORES MAESTROS ---
        self.SNIPER_ACTIVE = True
        self.TREND_ACTIVE = True
        self.SCALPING_ACTIVE = False 

    def actualizar_macro(self, df_1h):
        self.zonas_macro = self.lab.detectar_zonas_macro(df_1h)

    def procesar_mercado(self, dfs):
        """
        Retorna UN diccionario de señal o None.
        Prioridad: Sniper > Trend > Scalp
        """
        if not dfs or '5m' not in dfs: return None

        # [CORRECCIÓN RIESGO 1] Actualizar Macro en cada ciclo lento (10s) 
        # para garantizar la frescura de las zonas S/R de 1H.
        if '1h' in dfs:
            self.actualizar_macro(dfs['1h'])

        idx_15 = len(dfs['15m']) - 1 if '15m' in dfs else 0
        idx_5 = len(dfs['5m']) - 1
        ts_now = dfs['5m'].iloc[idx_5]['ts']
        price_now = dfs['5m'].iloc[idx_5]['close']

        # 1. ESTRATEGIA SNIPER (Prioridad Alta)
        if self.SNIPER_ACTIVE and '15m' in dfs:
            sniper_ctx = self._check_sniper_context(dfs['15m'], idx_15)
            if sniper_ctx['valid']:
                # `analizar_gatillo` ahora existe en PrecisionLab.py
                sniper_signal = self._check_sniper_confirmation(dfs['5m'], idx_5, sniper_ctx['side'])
                if sniper_signal:
                    return {
                        'strategy': 'SNIPER',
                        'side': sniper_signal,
                        'price': price_now,
                        'ts': ts_now,
                        'confidence': 'HIGH'
                    }

        # 2. ESTRATEGIA TREND (Prioridad Media)
        if self.TREND_ACTIVE:
            trend_signal = self._check_trend_momentum(dfs['5m'], idx_5)
            if trend_signal:
                 return {
                    'strategy': 'TREND',
                    'side': trend_signal,
                    'price': price_now,
                    'ts': ts_now,
                    'confidence': 'MEDIUM'
                }

        return None

    # --- LÓGICA INTERNA ---
    def _check_sniper_context(self, df_15m, idx):
        curr_low = df_15m.iloc[idx]['low']
        curr_high = df_15m.iloc[idx]['high']
        
        zona_activa = None
        for z in self.zonas_macro:
            if z['type'] == 'DEMANDA' and curr_low <= z['top'] and curr_high >= z['bottom']:
                zona_activa = z; break
            elif z['type'] == 'OFERTA' and curr_high >= z['bottom'] and curr_low <= z['top']:
                zona_activa = z; break
        
        if not zona_activa: return {'valid': False}

        # [FIX CRÍTICO] La llamada a analizar_gatillo ahora es válida
        analisis = self.lab.analizar_gatillo(df_15m, idx)
        if not analisis: return {'valid': False}

        side = None
        if zona_activa['type'] == 'DEMANDA' and (analisis['rsi_val'] < 50 or analisis['rechazo_alcista']):
            side = 'LONG'
        elif zona_activa['type'] == 'OFERTA' and (analisis['rsi_val'] > 50 or analisis['rechazo_bajista']):
            side = 'SHORT'
            
        return {'valid': bool(side), 'side': side}

    def _check_sniper_confirmation(self, df_5m, idx, required_side):
        # [FIX CRÍTICO] La llamada a analizar_gatillo ahora es válida
        analisis = self.lab.analizar_gatillo(df_5m, idx)
        if not analisis: return None
        
        if required_side == 'LONG':
            if analisis['rechazo_alcista'] or (analisis['rsi_val'] < 45 and 'ALCISTA' in analisis['rsi_dinamica']):
                return 'LONG'
        elif required_side == 'SHORT':
            if analisis['rechazo_bajista'] or (analisis['rsi_val'] > 55 and 'BAJISTA' in analisis['rsi_dinamica']):
                return 'SHORT'
        return None

    def _check_trend_momentum(self, df_5m, idx):
        # Asume existencia de analizar_momentum_dinamico en PrecisionLab
        try:
            momentum = self.lab.analizar_momentum_dinamico(df_5m, idx)
            if momentum == 'LONG_TREND': return 'LONG'
            if momentum == 'SHORT_TREND': return 'SHORT'
        except AttributeError:
            pass # Si falta el metodo en Lab, ignora
        return None