import pandas as pd
import numpy as np
from scipy.signal import argrelextrema

class PrecisionLab:
    """
    LABORATORIO DE PRECISIÓN (Toolbox)
    ----------------------------------
    Contiene todos los algoritmos de detección técnica validados:
    1. SMC (Order Blocks y FVG).
    2. Anatomía de Vela (Mechas de Rechazo).
    3. Dinámica de Indicadores (RSI, ADX, EMAs).
    4. Divergencias y Patrones de Scalping.
    """
    def __init__(self):
        pass

    # ==========================================================
    # 1. HERRAMIENTAS GENERALES (CÁLCULOS)
    # ==========================================================
    
    def evaluar_dinamica(self, serie, periodo=3):
        """
        Calcula la velocidad/pendiente de un indicador en los últimos periodos.
        Retorna: 'ALCISTA_FUERTE', 'ALCISTA_DEBIL', 'BAJISTA_FUERTE', 'BAJISTA_DEBIL', 'PLANO'
        """
        if len(serie) < periodo + 1: return 'NEUTRAL'
        
        # Tomamos los últimos N valores
        recientes = serie.iloc[-periodo:]
        # Diferencial
        delta = recientes.iloc[-1] - recientes.iloc[0]
        velocidad = delta / periodo
        
        # Umbrales (Calibrados para RSI estándar 0-100)
        if velocidad > 2.0: return 'ALCISTA_FUERTE'
        elif velocidad > 0: return 'ALCISTA_DEBIL'
        elif velocidad < -2.0: return 'BAJISTA_FUERTE'
        elif velocidad < 0: return 'BAJISTA_DEBIL'
        return 'PLANO'

    def calcular_adx(self, df, window=14):
        """Calcula el ADX Vectorizado para medir fuerza de tendencia."""
        df = df.copy()
        df['H-L'] = df['high'] - df['low']
        df['H-PC'] = abs(df['high'] - df['close'].shift(1))
        df['L-PC'] = abs(df['low'] - df['close'].shift(1))
        df['TR'] = df[['H-L', 'H-PC', 'L-PC']].max(axis=1)
        
        df['UpMove'] = df['high'] - df['high'].shift(1)
        df['DownMove'] = df['low'].shift(1) - df['low']
        
        df['+DM'] = np.where((df['UpMove'] > df['DownMove']) & (df['UpMove'] > 0), df['UpMove'], 0)
        df['-DM'] = np.where((df['DownMove'] > df['UpMove']) & (df['DownMove'] > 0), df['DownMove'], 0)
        
        # Suavizado Wilder
        df['TR14'] = df['TR'].ewm(alpha=1/window, adjust=False).mean()
        df['+DI14'] = (df['+DM'].ewm(alpha=1/window, adjust=False).mean() / df['TR14']) * 100
        df['-DI14'] = (df['-DM'].ewm(alpha=1/window, adjust=False).mean() / df['TR14']) * 100
        
        df['DX'] = (abs(df['+DI14'] - df['-DI14']) / (df['+DI14'] + df['-DI14'])) * 100
        df['ADX'] = df['DX'].ewm(alpha=1/window, adjust=False).mean()
        return df['ADX']

    # ==========================================================
    # 2. SMC: ZONAS MACRO (Order Blocks + FVG)
    # ==========================================================

    def detectar_zonas_macro(self, df_macro):
        """
        Escanea el gráfico (usualmente 1H/4H) buscando Order Blocks.
        Retorna una lista de diccionarios con las zonas activas.
        """
        zones = []
        df = df_macro.copy()
        
        # Iteramos buscando el patrón de OB (Vela contraria antes de rompimiento fuerte)
        # Nota: Dejamos un margen al final para no salirnos del index
        for i in range(2, len(df) - 2):
            
            # --- BULLISH OB (Demanda) ---
            # Vela Roja seguida de Vela Verde que rompe el máximo anterior
            if df.iloc[i]['close'] < df.iloc[i]['open']: # Roja
                if df.iloc[i+1]['close'] > df.iloc[i]['high']: # Rompimiento alcista
                    zones.append({
                        'type': 'DEMANDA', 
                        'start_ts': df.iloc[i+1]['ts'],
                        'top': df.iloc[i]['high'], # El alto de la vela roja
                        'bottom': df.iloc[i]['low'] # El bajo de la vela roja
                    })
            
            # --- BEARISH OB (Oferta) ---
            # Vela Verde seguida de Vela Roja que rompe el mínimo anterior
            elif df.iloc[i]['close'] > df.iloc[i]['open']: # Verde
                if df.iloc[i+1]['close'] < df.iloc[i]['low']: # Rompimiento bajista
                    zones.append({
                        'type': 'OFERTA', 
                        'start_ts': df.iloc[i+1]['ts'],
                        'top': df.iloc[i]['high'],
                        'bottom': df.iloc[i]['low']
                    })
        return zones

    def detectar_fvg(self, df):
        """
        Detecta Fair Value Gaps (Huecos de liquidez).
        Útil para confluencia adicional.
        """
        fvgs = []
        # Bullish FVG: Low(i) > High(i-2)
        # Bearish FVG: High(i) < Low(i-2)
        
        highs = df['high'].values
        lows = df['low'].values
        closes = df['close'].values
        ts = df['ts'].values
        
        for i in range(2, len(df)):
            # Bullish
            if lows[i] > highs[i-2]:
                gap = lows[i] - highs[i-2]
                if gap > (closes[i] * 0.001): # Filtro minimo 0.1%
                    fvgs.append({'type': 'FVG_BULL', 'top': lows[i], 'bottom': highs[i-2], 'ts': ts[i]})
            
            # Bearish
            elif highs[i] < lows[i-2]:
                gap = lows[i-2] - highs[i]
                if gap > (closes[i] * 0.001):
                    fvgs.append({'type': 'FVG_BEAR', 'top': lows[i-2], 'bottom': highs[i], 'ts': ts[i]})
                    
        return fvgs

    # ==========================================================
    # 3. LÓGICA SNIPER (V11) - GATILLOS
    # ==========================================================

    def analizar_gatillo(self, df, idx):
        """
        Analiza una vela específica para detectar:
        1. RSI Dinámico (Velocidad y Nivel).
        2. Patrón de Mecha (Rechazo).
        Usado tanto en 15m (Contexto) como en 5m (Confirmación).
        """
        if idx < 5: return None
        
        # A. RSI Dinámico
        rsi_window = df['RSI'].iloc[idx-5:idx+1]
        dinamica_rsi = self.evaluar_dinamica(rsi_window, periodo=5)
        rsi_valor = df.iloc[idx]['RSI']
        
        # B. Anatomía de Vela (Mechas)
        row = df.iloc[idx]
        open_p, close_p = row['open'], row['close']
        high, low = row['high'], row['low']
        total_len = high - low
        
        rechazo_alcista = False
        rechazo_bajista = False
        
        if total_len > 0:
            body_top = max(open_p, close_p)
            body_bottom = min(open_p, close_p)
            
            wick_upper = high - body_top
            wick_lower = body_bottom - low
            
            # Si la mecha es más del 40% del rango total, es un rechazo fuerte
            if (wick_lower / total_len) > 0.40: rechazo_alcista = True
            if (wick_upper / total_len) > 0.40: rechazo_bajista = True

        return {
            'rsi_val': rsi_valor,
            'rsi_dinamica': dinamica_rsi,
            'rechazo_alcista': rechazo_alcista,
            'rechazo_bajista': rechazo_bajista
        }

    def detectar_divergencias(self, df, order=3):
        """
        Detecta divergencias RSI usando extremos locales (scipy).
        Retorna la última divergencia encontrada si es reciente.
        """
        # Encontrar picos locales
        hh_idx = argrelextrema(df['high'].values, np.greater, order=order)[0]
        ll_idx = argrelextrema(df['low'].values, np.less, order=order)[0]
        
        last_idx = len(df) - 1
        result = None
        
        # Bearish Div Check (Últimos 2 picos)
        if len(hh_idx) >= 2:
            curr, prev = hh_idx[-1], hh_idx[-2]
            # Si el último pico está cerca del precio actual
            if (last_idx - curr) < 5: 
                price_hh = df.iloc[curr]['high'] > df.iloc[prev]['high']
                rsi_lh = df.iloc[curr]['RSI'] < df.iloc[prev]['RSI']
                if price_hh and rsi_lh:
                    result = 'BEARISH_DIV'

        # Bullish Div Check
        if len(ll_idx) >= 2:
            curr, prev = ll_idx[-1], ll_idx[-2]
            if (last_idx - curr) < 5:
                price_ll = df.iloc[curr]['low'] < df.iloc[prev]['low']
                rsi_hl = df.iloc[curr]['RSI'] > df.iloc[prev]['RSI']
                if price_ll and rsi_hl:
                    result = 'BULLISH_DIV'
        
        return result

    # ==========================================================
    # 4. LÓGICA TREND (V12.2) - MOMENTUM
    # ==========================================================

    def analizar_momentum_dinamico(self, df, idx):
        """
        Evalúa si hay tendencia fuerte (Momentum) en la vela idx.
        Requiere columnas pre-calculadas: EMA_9, EMA_21, ADX.
        """
        if idx < 5: return None
        
        ema9 = df.iloc[idx]['EMA_9']
        ema21 = df.iloc[idx]['EMA_21']
        adx = df.iloc[idx]['ADX']
        prev_adx = df.iloc[idx-1]['ADX']
        
        # 1. Filtro de Fuerza (V12.2: ADX > 25 y subiendo)
        fuerza_trend = (adx > 25) and (adx > prev_adx)
        if not fuerza_trend: return None
        
        # 2. Dirección y Aceleración (Spread de EMAs)
        spread_actual = ema9 - ema21
        spread_previo = df.iloc[idx-1]['EMA_9'] - df.iloc[idx-1]['EMA_21']
        
        # Tendencia Alcista
        if ema9 > ema21 and spread_actual > spread_previo:
            return 'LONG_TREND'
            
        # Tendencia Bajista
        if ema9 < ema21 and spread_actual < spread_previo:
            return 'SHORT_TREND'
            
        return None

    def calcular_macd(self, df):
        """Calcula MACD clásico (12, 26, 9) y añade columnas al DF."""
        df = df.copy()
        ema12 = df['close'].ewm(span=12, adjust=False).mean()
        ema26 = df['close'].ewm(span=26, adjust=False).mean()
        df['MACD_LINE'] = ema12 - ema26
        df['MACD_SIGNAL'] = df['MACD_LINE'].ewm(span=9, adjust=False).mean()
        df['MACD_HIST'] = df['MACD_LINE'] - df['MACD_SIGNAL']
        return df

    # ==========================================================
    # 5. LÓGICA SCALP (V17) - BANDAS BOLLINGER
    # ==========================================================

    def calcular_indicadores_scalp(self, df):
        """Añade Bandas de Bollinger y RSI para scalping."""
        df = df.copy()
        # BB (20, 2)
        df['SMA_20'] = df['close'].rolling(window=20).mean()
        df['STD_20'] = df['close'].rolling(window=20).std()
        df['BB_UPPER'] = df['SMA_20'] + (df['STD_20'] * 2)
        df['BB_LOWER'] = df['SMA_20'] - (df['STD_20'] * 2)
        df['BB_MID'] = df['SMA_20']
        
        # BB Width %
        df['BB_WIDTH'] = ((df['BB_UPPER'] - df['BB_LOWER']) / df['BB_MID']) * 100
        
        # RSI 14 (Si no existe)
        if 'RSI' not in df.columns:
            delta = df['close'].diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
            rs = gain / loss
            df['RSI'] = 100 - (100 / (1 + rs))
            
        return df

    def analizar_gatillo_scalp(self, df_5m, idx):
        """
        Busca toque de bandas en 5m con filtro de volatilidad.
        """
        if idx < 20: return None
        row = df_5m.iloc[idx]
        
        # Filtro: Evitar rangos muy comprimidos (Width < 1.0%)
        if row['BB_WIDTH'] < 1.0: return None
        
        # LONG: Toque abajo + RSI Sobrevendido
        if row['low'] <= row['BB_LOWER'] and row['RSI'] < 35:
            return 'LONG_SETUP'
            
        # SHORT: Toque arriba + RSI Sobrecomprado
        if row['high'] >= row['BB_UPPER'] and row['RSI'] > 65:
            return 'SHORT_SETUP'
            
        return None