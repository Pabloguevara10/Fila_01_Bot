import pandas as pd
import os
import time
from datetime import datetime
from tools.precision_lab import PrecisionLab as Lab

class Brain:
    """
    CEREBRO V6.0 (Tríada Estratégica)
    1. Sniper (FVG)
    2. Trend (Momentum 15m)
    3. Scalp (Reversión 5m)
    """
    def __init__(self, config, shooter, logger):
        self.cfg = config
        self.shooter = shooter
        self.log = logger
        
        self.fvg_db = []
        self.last_fvg_reload = 0
        self._cargar_fvgs()

    def _cargar_fvgs(self):
        try:
            path = os.path.join(self.cfg.LOG_PATH, 'fvg_registry.csv')
            if os.path.exists(path):
                self.fvg_db = pd.read_csv(path).to_dict('records')
            else:
                self.fvg_db = []
        except: pass

    def procesar_mercado(self, mtf_data, current_price):
        if not mtf_data: return "Esperando Datos..."
        
        # 1. Recuperar Datos
        df_1m = mtf_data.get('1m')
        df_5m = mtf_data.get('5m')
        df_15m = mtf_data.get('15m')
        df_1h = mtf_data.get('1h')
        df_4h = mtf_data.get('4h')
        
        required = [df_1m, df_5m, df_15m, df_1h, df_4h]
        if any(d is None or (isinstance(d, pd.DataFrame) and d.empty) or isinstance(d, dict) for d in required):
            return "Cargando Buffer MTF..."

        if time.time() - self.last_fvg_reload > 60:
            self._cargar_fvgs()
            self.last_fvg_reload = time.time()

        # Contexto Macro
        try:
            ema200_1h = df_1h['close'].ewm(span=200).mean().iloc[-1]
            trend_1h = 'ALCISTA' if current_price > ema200_1h else 'BAJISTA'
            msg_estado = f"Macro 1H: {trend_1h} | Escaneando..."
        except: return "Calculando..."

        # =================================================================
        # PRIORIDAD 1: SNIPER FVG (Limit Entry)
        # =================================================================
        for fvg in self.fvg_db:
            try:
                tipo = fvg['Type']
                top, bottom = float(fvg['Top']), float(fvg['Bottom'])
                
                en_zona = (tipo=='LONG' and bottom <= current_price <= top) or \
                          (tipo=='SHORT' and top >= current_price >= bottom)
                
                if en_zona:
                    # Filtro Básico de Tendencia
                    if (tipo == 'LONG' and trend_1h == 'BAJISTA') or (tipo == 'SHORT' and trend_1h == 'ALCISTA'):
                        continue
                        
                    # Gatillo: Divergencia 1m
                    div = Lab.detectar_divergencia(df_1m, ventana=15)
                    if (tipo == 'LONG' and div == 'BULLISH_DIV') or (tipo == 'SHORT' and div == 'BEARISH_DIV'):
                        senal = {
                            'side': tipo, 'mode': 'SNIPER_FVG', 
                            'price': current_price, 'sl_ref': 0.0, 'size_factor': 1.0
                        }
                        return self.shooter.ejecutar_senal(senal)
            except: continue

        # =================================================================
        # PRIORIDAD 2: TREND MOMENTUM (Market Entry)
        # =================================================================
        # Lógica: Alineación 15m + Fuerza ADX + Ruptura Estructura
        try:
            ema7_15 = df_15m['close'].ewm(span=7).mean().iloc[-1]
            ema25_15 = df_15m['close'].ewm(span=25).mean().iloc[-1]
            ema99_15 = df_15m['close'].ewm(span=99).mean().iloc[-1]
            adx_15 = Lab.analizar_adx(df_15m)
            
            # ¿Alineación Perfecta?
            bull_align = ema7_15 > ema25_15 > ema99_15
            bear_align = ema7_15 < ema25_15 < ema99_15
            
            # ¿Fuerza Explosiva?
            fuerte = adx_15['valor'] > 25 and adx_15['evolucion'] == 'FORTALECIENDO'
            
            if fuerte:
                senal_trend = None
                # Ruptura de Estructura (10 velas)
                if bull_align and current_price > df_15m['high'].iloc[-11:-1].max():
                    senal_trend = {'side': 'LONG', 'mode': 'TREND_FOLLOWING', 'price': current_price}
                
                elif bear_align and current_price < df_15m['low'].iloc[-11:-1].min():
                    senal_trend = {'side': 'SHORT', 'mode': 'TREND_FOLLOWING', 'price': current_price}
                
                if senal_trend:
                    return self.shooter.ejecutar_senal(senal_trend)
        except: pass

        # =================================================================
        # PRIORIDAD 3: SCALP REVERSION (Limit Entry)
        # =================================================================
        # Lógica Heredada: Reversión en Bandas 5m
        try:
            # Solo si mercado NO está explotando (ADX < 30)
            if adx_15['valor'] < 30:
                bb_5m = Lab.analizar_bb(df_5m)
                rsi_5m = Lab.analizar_rsi(df_5m)
                macd_5m = Lab.analizar_macd(df_5m)
                
                # Chequeo de Ancho de Banda (Filtro de Ruido)
                up, low, mid = df_5m.iloc[-1]['BB_UPPER'], df_5m.iloc[-1]['BB_LOWER'], df_5m.iloc[-1]['BB_MID']
                width_pct = ((up - low) / mid) * 100
                
                if width_pct >= self.cfg.BrainConfig.SCALP_BB_WIDTH_MIN:
                    
                    # Toque Reciente (3 velas)
                    touch_up = any(df_5m['high'].iloc[-3:] >= df_5m['BB_UPPER'].iloc[-3:])
                    touch_down = any(df_5m['low'].iloc[-3:] <= df_5m['BB_LOWER'].iloc[-3:])
                    
                    senal_scalp = None
                    
                    # SHORT (Toque Arriba + Cruce Bajista + RSI Alto)
                    if touch_up and macd_5m['impulso'] == 'DECRECIENTE' and rsi_5m['valor'] > 65:
                         senal_scalp = {'side': 'SHORT', 'mode': 'SCALP_BB', 'price': current_price}

                    # LONG (Toque Abajo + Cruce Alcista + RSI Bajo)
                    elif touch_down and macd_5m['impulso'] == 'CRECIENTE' and rsi_5m['valor'] < 35:
                         senal_scalp = {'side': 'LONG', 'mode': 'SCALP_BB', 'price': current_price}
                    
                    if senal_scalp:
                        return self.shooter.ejecutar_senal(senal_scalp)
        except: pass

        return msg_estado