import pandas as pd
from tools.precision_lab_2 import PrecisionLab 

class Brain:
    """
    CEREBRO V4.0 (HÍBRIDO)
    Coordina señales Intradía (5m) y Swing (15m/4H).
    """
    def __init__(self, config, shooter=None, logger=None):
        self.cfg = config
        self.lab = PrecisionLab()
        self.zonas_1h = []
        self.zonas_4h = []

    def procesar_mercado(self, dfs, current_price=0):
        """
        Retorna lista de señales detectadas.
        dfs: Diccionario con DataFrames de todas las temporalidades.
        """
        signals = []
        if not dfs: return signals

        # 1. ACTUALIZAR ZONAS
        if '1h' in dfs: self.zonas_1h = self.lab.detectar_zonas_macro(dfs['1h'])
        if '4h' in dfs: self.zonas_4h = self.lab.detectar_zonas_macro(dfs['4h'])

        # 2. MOTOR SWING (15m + 1D)
        if '1d' in dfs and '15m' in dfs:
            sig_swing = self._check_swing(dfs)
            if sig_swing: signals.append(sig_swing)

        # 3. MOTOR INTRADÍA (5m + 1H)
        if '1h' in dfs and '5m' in dfs:
            sig_intra = self._check_intraday(dfs)
            if sig_intra: signals.append(sig_intra)

        return signals

    def _check_intraday(self, dfs):
        # Filtro Macro 1H
        trend = self.lab.analizar_filtro_macro(dfs['1h'])
        
        # Zona
        row = dfs['5m'].iloc[-1]
        side = None
        for z in self.zonas_1h:
            if trend == 'ALCISTA' and z['type'] == 'DEMANDA' and row['low'] <= z['top'] and row['high'] >= z['bottom']:
                side = 'LONG'; ref = z['bottom']; break
            elif trend == 'BAJISTA' and z['type'] == 'OFERTA' and row['high'] >= z['bottom'] and row['low'] <= z['top']:
                side = 'SHORT'; ref = z['top']; break
        
        if not side: return None

        # Gatillo
        vwap = self.lab.calcular_vwap(dfs['5m']).iloc[-1]
        # Anti-FOMO (1.5%)
        if (abs(row['close'] - vwap) / row['close'] * 100) > 1.5: return None
        
        if self.lab.analizar_gatillo_pro(dfs['5m'], -1, side, vwap):
            return {'strategy': 'INTRADAY_SNIPER', 'side': side, 'price': row['close'], 'ts': row['ts'], 'sl_ref': ref}
        return None

    def _check_swing(self, dfs):
        # Filtro Macro 1D
        r1d = dfs['1d'].iloc[-1]
        ema = self.lab.calcular_ema(dfs['1d'], 200).iloc[-1]
        rsi = self.lab.calcular_rsi(dfs['1d']).iloc[-1]
        
        trend = 'NEUTRAL'
        if r1d['close'] > ema: trend = 'BULLISH'
        elif r1d['close'] < ema and rsi < 50: trend = 'BEARISH'
        
        if trend == 'NEUTRAL': return None

        # Zona 4H
        row = dfs['15m'].iloc[-1]
        side = None
        for z in self.zonas_4h:
            if trend == 'BULLISH' and z['type'] == 'DEMANDA' and row['low'] <= z['top'] and row['high'] >= z['bottom']:
                side = 'LONG'; ref = z['bottom']; break
            elif trend == 'BEARISH' and z['type'] == 'OFERTA' and row['high'] >= z['bottom'] and row['low'] <= z['top']:
                side = 'SHORT'; ref = z['top']; break
        
        if not side: return None

        # Gatillo Swing (VWAP + RSI Slope)
        vwap = self.lab.calcular_vwap(dfs['15m']).iloc[-1]
        rsi_curr = self.lab.calcular_rsi(dfs['15m']).iloc[-1]
        rsi_prev = self.lab.calcular_rsi(dfs['15m']).iloc[-2]
        
        slope_ok = (side == 'LONG' and rsi_curr > rsi_prev) or (side == 'SHORT' and rsi_curr < rsi_prev)
        level_ok = (side == 'LONG' and rsi_curr > 45) or (side == 'SHORT' and rsi_curr < 55)
        vwap_ok = (side == 'LONG' and row['close'] > vwap) or (side == 'SHORT' and row['close'] < vwap)
        
        if slope_ok and level_ok and vwap_ok:
            return {'strategy': 'SWING_HUNTER', 'side': side, 'price': row['close'], 'ts': row['ts'], 'sl_ref': ref}
        return None