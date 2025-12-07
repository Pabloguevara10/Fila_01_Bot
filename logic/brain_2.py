import pandas as pd
import numpy as np
from tools.precision_lab import PrecisionLab 

class Brain:
    """
    CEREBRO V1.0 (PRODUCCIÓN)
    -------------------------
    Estrategias Activas:
      1. SNIPER (V11): Reversión en Zonas 1H + Confirmación 5m.
      2. TREND (V12.2): Momentum EMA + ADX en 5m.
    
    Estrategia Dormida (Inactiva):
      3. SCALP (V17): Reversión de Medias en Rangos (BB Width).
    """
    def __init__(self, config):
        self.cfg = config
        self.lab = PrecisionLab()
        self.zonas_macro = []
        
        # --- INTERRUPTORES MAESTROS ---
        self.SNIPER_ACTIVE = True
        self.TREND_ACTIVE = True
        self.SCALPING_ACTIVE = False # <--- CÓDIGO DORMIDO (Cambiar a True para activar)

    def actualizar_macro(self, df_1h):
        """Actualiza zonas de Oferta/Demanda cada hora."""
        self.zonas_macro = self.lab.detectar_zonas_macro(df_1h)
        return len(self.zonas_macro)

    def procesar_mercado(self, dfs):
        """
        Analiza el mercado en tiempo real.
        dfs requiere: '1h', '15m', '5m', '1m'
        """
        if not dfs or '5m' not in dfs: return None

        # Actualizar Macro si está vacío
        if not self.zonas_macro and '1h' in dfs:
            self.actualizar_macro(dfs['1h'])

        # Datos actuales
        idx_15 = len(dfs['15m']) - 1
        idx_5 = len(dfs['5m']) - 1
        ts_now = dfs['5m'].iloc[idx_5]['ts']
        price_now = dfs['5m'].iloc[idx_5]['close']

        # ----------------------------------------------------
        # 1. ESTRATEGIA SNIPER (Prioridad Alta)
        # ----------------------------------------------------
        if self.SNIPER_ACTIVE:
            # A. Contexto (15m + Zona)
            sniper_ctx = self._check_sniper_context(dfs['15m'], idx_15)
            
            if sniper_ctx['valid']:
                # B. Confirmación (5m)
                sniper_signal = self._check_sniper_confirmation(dfs['5m'], idx_5, sniper_ctx['side'])
                
                if sniper_signal:
                    return {
                        'strategy': 'SNIPER',
                        'side': sniper_signal,
                        'price': price_now,
                        'ts': ts_now,
                        'confidence': 'HIGH'
                    }

        # ----------------------------------------------------
        # 2. ESTRATEGIA TREND (Prioridad Media)
        # ----------------------------------------------------
        if self.TREND_ACTIVE:
            # Solo si no hay señal Sniper activa
            trend_signal = self._check_trend_momentum(dfs['5m'], idx_5)
            
            if trend_signal:
                 return {
                    'strategy': 'TREND',
                    'side': trend_signal,
                    'price': price_now,
                    'ts': ts_now,
                    'confidence': 'MEDIUM'
                }

        # ----------------------------------------------------
        # 3. ESTRATEGIA SCALP (DORMIDA / Prioridad Baja)
        # ----------------------------------------------------
        if self.SCALPING_ACTIVE and '1m' in dfs:
            scalp_signal = self._check_scalp_logic(dfs, idx_15, idx_5)
            if scalp_signal:
                return {
                    'strategy': 'SCALP',
                    'side': scalp_signal,
                    'price': price_now,
                    'ts': ts_now,
                    'confidence': 'LOW'
                }

        return None

    # --- LÓGICA PRIVADA ---

    def _check_sniper_context(self, df_15m, idx):
        """Verifica Zona Macro + Gatillo 15m (RSI/Wick)."""
        curr_low = df_15m.iloc[idx]['low']
        curr_high = df_15m.iloc[idx]['high']
        
        zona_activa = None
        for z in self.zonas_macro:
            if z['type'] == 'DEMANDA' and curr_low <= z['top'] and curr_high >= z['bottom']:
                zona_activa = z; break
            elif z['type'] == 'OFERTA' and curr_high >= z['bottom'] and curr_low <= z['top']:
                zona_activa = z; break
        
        if not zona_activa: return {'valid': False}

        analisis = self.lab.analizar_gatillo(df_15m, idx)
        if not analisis: return {'valid': False}

        side = None
        if zona_activa['type'] == 'DEMANDA' and (analisis['rsi_val'] < 50 or analisis['rechazo_alcista']):
            side = 'LONG'
        elif zona_activa['type'] == 'OFERTA' and (analisis['rsi_val'] > 50 or analisis['rechazo_bajista']):
            side = 'SHORT'
            
        return {'valid': bool(side), 'side': side}

    def _check_sniper_confirmation(self, df_5m, idx, required_side):
        """Refinamiento en 5m para Sniper."""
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
        """Verifica Momentum V12.2 (EMA + ADX > 25)."""
        # Nota: Asumimos que PrecisionLab tiene el método 'analizar_momentum_dinamico'
        # que implementa la lógica V12.2 (ADX>25)
        momentum = self.lab.analizar_momentum_dinamico(df_5m, idx)
        
        if momentum == 'LONG_TREND': return 'LONG'
        if momentum == 'SHORT_TREND': return 'SHORT'
        return None

    def _check_scalp_logic(self, dfs, idx_15, idx_5):
        """
        LÓGICA DORMIDA (SCALP V17/Refinado)
        Requiere: Rango en 15m (ADX<25) + Gatillo BB en 5m + Confirmación 1m.
        """
        # 1. Filtro de Rango (15m)
        adx_15 = dfs['15m'].iloc[idx_15]['ADX'] if 'ADX' in dfs['15m'].columns else 0
        if adx_15 > 25: return None # Hay tendencia, abortar scalp

        # 2. Gatillo BB (5m)
        # Asumimos método 'analizar_gatillo_scalp' en Lab (BB Width > 1.0%)
        setup_5m = self.lab.analizar_gatillo_scalp(dfs['5m'], idx_5)
        if not setup_5m: return None

        # 3. Refinamiento 1m (Giro RSI 10/90)
        # Esto requiere iterar las ultimas velas de 1m, simplificado aquí para la señal actual
        idx_1 = len(dfs['1m']) - 1
        rsi_1m = dfs['1m'].iloc[idx_1]['RSI']
        
        if setup_5m == 'LONG_SETUP' and rsi_1m < 15: return 'LONG' # RSI Extremo
        if setup_5m == 'SHORT_SETUP' and rsi_1m > 85: return 'SHORT'
        
        return None