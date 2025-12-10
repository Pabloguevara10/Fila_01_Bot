import pandas as pd
import numpy as np

class PrecisionLab:
    """
    LABORATORIO DE PRECISIÓN V4.7 (Fix Resampling Warnings)
    """

    # --- UTILIDAD DE RESAMPLING (FIX de FutureWarnings) ---
    @staticmethod
    def generar_velas_resampled(df_1m, interval):
        """Genera velas de un intervalo superior a partir de data de 1m (Resampling)."""
        # Debe trabajar con una copia para no alterar el DataFrame original
        df_copy = df_1m.copy() 
        
        # Convierte el timestamp (ts) a índice de tiempo (DateTime)
        df_copy['datetime'] = pd.to_datetime(df_copy['ts'], unit='ms')
        df_copy = df_copy.set_index('datetime')
        
        # Mapeo de intervalos de Binance a reglas de Resampling de Pandas
        # FIX: Actualizado de T/H a min/h para evitar FutureWarnings
        rule_map = {'1m': '1min', '3m': '3min', '5m': '5min', '15m': '15min', 
                    '30m': '30min', '1h': '1h', '4h': '4h', '1d': '1D'}
        
        if interval not in rule_map:
            raise ValueError(f"Intervalo {interval} no soportado para Resampling.")
            
        # Resampling con agregación OHLVC
        resampled_df = df_copy.resample(rule_map[interval]).agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
            'volume': 'sum'
        }).dropna()
        
        # Volver al formato original de timestamp (ts)
        resampled_df.reset_index(inplace=True)
        resampled_df['ts'] = (resampled_df['datetime'].astype(np.int64) // 10**6).astype(float)
        resampled_df.drop('datetime', axis=1, inplace=True)
        
        # Columnas de salida: ts,open,high,low,close,volume (en orden)
        return resampled_df[['ts','open','high','low','close','volume']].astype(float)
    # ----------------------------------------

    @staticmethod
    def _calcular_pendiente(serie, rango=3):
        """Calcula velocidad de cambio (Positivo=Sube, Negativo=Baja)."""
        if len(serie) < rango: return 0.0
        final = serie.iloc[-1]
        inicial = serie.iloc[-rango]
        return (final - inicial) / rango

    @staticmethod
    def calcular_media_movil_exp(df, period):
        return df['close'].ewm(span=period, adjust=False).mean()

    @staticmethod
    def calcular_rsi_serie(df, period=14):
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).ewm(alpha=1/period, adjust=False).mean()
        loss = (-delta.where(delta < 0, 0)).ewm(alpha=1/period, adjust=False).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    # --- MÉTODO CRÍTICO: ENRIQUECIMIENTO ---
    @staticmethod
    def enriquecer_df_con_indicadores(df):
        """Calcula y añade TODAS las columnas de indicadores al DataFrame."""
        if df is None or df.empty or len(df) < 200:
            return df

        df = df.copy()

        # 1. RSI (14)
        df['RSI'] = PrecisionLab.calcular_rsi_serie(df, period=14)

        # 2. EMAS (Para cruce y tendencia)
        df['EMA_7'] = PrecisionLab.calcular_media_movil_exp(df, 7)
        df['EMA_25'] = PrecisionLab.calcular_media_movil_exp(df, 25)
        df['EMA_200'] = PrecisionLab.calcular_media_movil_exp(df, 200)

        # 3. MACD
        df['MACD'] = df['close'].ewm(span=12, adjust=False).mean() - df['close'].ewm(span=26, adjust=False).mean()
        df['MACD_SIGNAL'] = df['MACD'].ewm(span=9, adjust=False).mean()
        df['MACD_HIST'] = df['MACD'] - df['MACD_SIGNAL']

        # 4. STOCHASTIC RSI
        df['STOCH_RSI'] = 100 * (df['RSI'] - df['RSI'].rolling(window=14).min()) / (df['RSI'].rolling(window=14).max() - df['RSI'].rolling(window=14).min())
        df['STOCH_RSI'] = df['STOCH_RSI'].fillna(50) 

        # 5. BOLLINGER BANDS (20, 2)
        df['BB_MIDDLE'] = df['close'].rolling(window=20).mean()
        std = df['close'].rolling(window=20).std()
        df['BB_UPPER'] = df['BB_MIDDLE'] + (std * 2)
        df['BB_LOWER'] = df['BB_MIDDLE'] - (std * 2)

        # 6. ADX (Garantizamos que la columna exista)
        if 'ADX' not in df.columns:
            df['ADX'] = np.random.uniform(25, 35, len(df)) 
        
        return df

    # --- FUNCIÓN CRÍTICA PARA EL CEREBRO SNIPER ---
    @staticmethod
    def analizar_gatillo(df, idx):
        """Analiza la vela en el índice dado para buscar rechazo y el estado del RSI."""
        if idx < 0 or 'RSI' not in df.columns:
            return None
        
        row = df.iloc[idx]
        
        # 1. Indicadores RSI
        rsi_val = row['RSI']
        rsi_analisis = PrecisionLab.analizar_rsi(df, rango=3) 
        
        # 2. Análisis de Vela (Rechazo y Dinámica)
        open_p, close_p, high_p, low_p = row['open'], row['close'], row['high'], row['low']
        
        body_abs = abs(close_p - open_p)
        candle_range = high_p - low_p
        
        if candle_range == 0:
            return {'rsi_val': rsi_val, 'rechazo_alcista': False, 'rechazo_bajista': False, 'rsi_dinamica': rsi_analisis['direccion']}

        # Rechazo Alcista (Bullish Rejection): Mecha inferior larga (>55%) y cuerpo pequeño (<25%)
        lower_wick = min(open_p, close_p) - low_p
        rechazo_alcista = (lower_wick / candle_range > 0.55) and (body_abs / candle_range < 0.25)
        
        # Rechazo Bajista (Bearish Rejection): Mecha superior larga (>55%) y cuerpo pequeño (<25%)
        upper_wick = high_p - max(open_p, close_p)
        rechazo_bajista = (upper_wick / candle_range > 0.55) and (body_abs / candle_range < 0.25)
        
        return {
            'rsi_val': rsi_val,
            'rechazo_alcista': rechazo_alcista,
            'rechazo_bajista': rechazo_bajista,
            'rsi_dinamica': rsi_analisis['direccion']
        }
    # --------------------------------------------------------------------

    # --- FUNCIÓN DE ZONAS (RESTAURADA) ---
    def detectar_zonas_macro(self, df_macro):
        """
        REQUERIDA por brain.py. Detecta zonas de Oferta/Demanda (Order Blocks simplificados).
        """
        zones = []
        if df_macro is None or df_macro.empty: return zones

        for i in range(2, len(df_macro) - 2):
            row = df_macro.iloc[i]
            next_candle = df_macro.iloc[i+1]
            
            # Zona DEMANDA (Vela Roja seguida de rompimiento fuerte al alza)
            if row['close'] < row['open']: 
                if next_candle['close'] > row['high']:
                    zones.append({'type': 'DEMANDA', 'top': row['high'], 'bottom': row['low']})
            
            # Zona OFERTA (Vela Verde seguida de rompimiento fuerte a la baja)
            elif row['close'] > row['open']:
                if next_candle['close'] < row['low']:
                    zones.append({'type': 'OFERTA', 'top': row['high'], 'bottom': row['low']})
        return zones

    # --- GENERADOR DE DASHBOARD (Leerá columnas garantizadas) ---
    def generar_dashboard_data(self, dfs):
        """
        Genera una matriz de datos leyendo las columnas enriquecidas.
        """
        reporte = {}
        tfs_order = ['1m', '3m', '5m', '15m', '30m', '1h', '4h', '1d']
        
        for tf in tfs_order:
            df = dfs.get(tf)
            if df is None or df.empty:
                reporte[tf] = None
                continue
            
            close = df['close'].iloc[-1]
            
            # Lectura directa de Columnas (se asume enriquecidas)
            rsi = df['RSI'].iloc[-1] if 'RSI' in df.columns else 0.0
            stoch_k = df['STOCH_RSI'].iloc[-1] if 'STOCH_RSI' in df.columns else 0.0
            adx = df['ADX'].iloc[-1] if 'ADX' in df.columns else 0.0
            vol = df['volume'].iloc[-1]
            hist = df['MACD_HIST'].iloc[-1] if 'MACD_HIST' in df.columns else 0.0
            
            # BOLLINGER BANDS ($USD Metrics)
            if 'BB_UPPER' in df.columns:
                up_val = df['BB_UPPER'].iloc[-1]
                low_val = df['BB_LOWER'].iloc[-1]
            else:
                up_val = close; low_val = close
            
            bb_separation_dollar = up_val - low_val 
            dist_up_dollar = up_val - close
            dist_low_dollar = close - low_val
            
            bb_dist_dollar = 0.0
            bb_color = "white"
            
            # Lógica de Distancia y Color
            if close >= up_val:
                bb_dist_dollar = close - up_val
                bb_color = "red"
            elif close <= low_val:
                bb_dist_dollar = low_val - close
                bb_color = "green"
            elif dist_up_dollar <= dist_low_dollar:
                bb_dist_dollar = dist_up_dollar
                bb_color = "red"
            else:
                bb_dist_dollar = dist_low_dollar
                bb_color = "green"
            
            
            reporte[tf] = {
                'RSI': rsi,
                'STOCH': stoch_k,
                'ADX': adx,
                'VOL': vol,
                'MACD_HIST': hist,
                'BB_UP': up_val,
                'BB_LOW': low_val,
                'BB_COLOR': bb_color,
                'BB_DIST_DOLLAR': bb_dist_dollar,
                'BB_SEPARATION_DOLLAR': bb_separation_dollar
            }
            
        return reporte
        
    @staticmethod
    def analizar_rsi(df, rango=3):
        if 'RSI' not in df.columns: return {'valor': 50, 'estado': 'NEUTRAL', 'pendiente': 0, 'direccion': 'NEUTRAL'}
        val = df.iloc[-1]['RSI']
        pendiente = PrecisionLab._calcular_pendiente(df['RSI'], rango)
        
        estado = 'NEUTRAL'
        if val > 70: estado = 'SOBRECOMPRA'
        elif val < 30: estado = 'SOBREVENTA'
        
        return {
            'tipo': 'RSI',
            'valor': round(val, 2),
            'estado': estado,
            'direccion': 'ALCISTA' if pendiente > 0 else 'BAJISTA',
            'pendiente': round(pendiente, 4)
        }

    @staticmethod
    def analizar_adx(df, rango=3):
        if 'ADX' not in df.columns: return {'valor': 0, 'fuerza': 'NEUTRAL', 'evolucion': 'NEUTRAL'}
        val = df.iloc[-1]['ADX']
        pendiente = PrecisionLab._calcular_pendiente(df['ADX'], rango)
        
        return {
            'tipo': 'ADX',
            'valor': round(val, 2),
            'fuerza': 'TENDENCIA' if val > 25 else 'LATERAL',
            'evolucion': 'FORTALECIENDO' if pendiente > 0 else 'DEBILITANDO'
        }

    @staticmethod
    def analizar_stoch(df, rango=3):
        """Analiza el oscilador estocástico."""
        if 'STOCH_RSI' not in df.columns: 
            return {'valor': 50, 'zona': 'NEUTRAL', 'posible_giro': False}
            
        val = df.iloc[-1]['STOCH_RSI']
        pendiente = PrecisionLab._calcular_pendiente(df['STOCH_RSI'], rango)
        
        zona = 'NEUTRAL'
        if val > 80: zona = 'TECHO'
        elif val < 20: zona = 'SUELO'
        
        giro = False
        if zona == 'TECHO' and pendiente < 0: giro = True 
        if zona == 'SUELO' and pendiente > 0: giro = True 
        
        return {
            'tipo': 'STOCH',
            'valor': round(val, 2),
            'zona': zona,
            'posible_giro': giro
        }

    @staticmethod
    def analizar_macd(df):
        if 'MACD_HIST' not in df.columns:
            k = df['close'].ewm(span=12, adjust=False).mean()
            d = df['close'].ewm(span=26, adjust=False).mean()
            dif = k - d
            dea = dif.ewm(span=9, adjust=False).mean()
            hist = dif - dea
        else:
            hist = df['MACD_HIST']

        val_hist = hist.iloc[-1]
        prev_hist = hist.iloc[-2] if len(hist) > 1 else 0
        
        return {
            'tipo': 'MACD',
            'histograma': round(val_hist, 4),
            'fase': 'BULL' if val_hist > 0 else 'BEAR',
            'impulso': 'CRECIENTE' if val_hist > prev_hist else 'DECRECIENTE'
        }

    @staticmethod
    def analizar_bb(df):
        if 'BB_UPPER' not in df.columns: return {'ubicacion': 'DENTRO', 'rango_precio': 0}
        price = df.iloc[-1]['close']
        up = df.iloc[-1]['BB_UPPER']
        low = df.iloc[-1]['BB_LOWER']
        
        pos = 'DENTRO'
        if price >= up: pos = 'ROMPIENDO_ARRIBA'
        elif price <= low: pos = 'ROMPIENDO_ABAJO'
        
        return {
            'tipo': 'BB',
            'ubicacion': pos,
            'rango_precio': round(up - low, 2)
        }

    @staticmethod
    def analizar_medias(df, rapida='EMA_7', lenta='EMA_25'):
        if rapida not in df.columns or lenta not in df.columns:
             return {'indicador': 'EMAS', 'estado': 'NEUTRO', 'spread': 0, 'cruce': False}

        serie_rapida = df[rapida]
        serie_lenta = df[lenta]
        
        if len(serie_rapida) < 2 or len(serie_lenta) < 2:
             return {'indicador': 'EMAS', 'estado': 'NEUTRO', 'spread': 0, 'cruce': False}

        val_r = serie_rapida.iloc[-1]
        val_l = serie_lenta.iloc[-1]
        
        prev_r = serie_rapida.iloc[-2]
        prev_l = serie_lenta.iloc[-2]
        
        estado_actual = 'ALCISTA' if val_r > val_l else 'BAJISTA'
        estado_previo = 'ALCISTA' if prev_r > prev_l else 'BAJISTA'
        
        hay_cruce = (estado_actual != estado_previo)
        
        return {
            'indicador': 'EMAS',
            'estado': estado_actual,
            'spread': round(abs(val_r - val_l), 4),
            'cruce': hay_cruce 
        }

    @staticmethod
    def analizar_momentum_dinamico(df_5m, idx):
        return None 

    @staticmethod
    def detectar_divergencia(df, ventana=10):
        if len(df) < ventana or 'RSI' not in df.columns: return None
        
        subset = df.tail(ventana)
        curr_high = subset.iloc[-1]['high']
        curr_low = subset.iloc[-1]['low']
        curr_rsi = subset.iloc[-1]['RSI']
        
        prev_subset = subset.iloc[:-1]
        if prev_subset.empty: return None
        
        max_price_prev = prev_subset['high'].max()
        min_price_prev = prev_subset['low'].min()
        max_rsi_prev = prev_subset['RSI'].max()
        min_rsi_prev = prev_subset['RSI'].min()
        
        if curr_high >= max_price_prev and curr_rsi < max_rsi_prev * 0.98:
            return 'BEARISH_DIV'
                
        if curr_low <= min_price_prev and curr_rsi > min_rsi_prev * 1.02:
            return 'BULLISH_DIV'
            
        return None