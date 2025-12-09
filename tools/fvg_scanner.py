import pandas as pd
import os
import sys

# Ajuste de path para que encuentre config
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path:
    sys.path.append(project_root)

from config.config import Config

class FVGScanner:
    """
    Escáner de Fair Value Gaps (FVG) - Versión Sincronizada V2.1
    Escanea la historia completa disponible en data_lab para mapear todas las zonas.
    """
    def __init__(self):
        # CORRECCIÓN: Usar las rutas centralizadas del nuevo Config
        self.data_path = Config.DATA_DIR       # Antes: os.path.join(..., 'data_lab')
        self.db_path = os.path.join(Config.BITACORA_DIR, 'fvg_registry.csv') # Antes: LOG_PATH
        self.symbol = Config.SYMBOL

    def cargar_datos(self, timeframe):
        try:
            path = os.path.join(self.data_path, f"history_{self.symbol}_{timeframe}.csv")
            if os.path.exists(path):
                return pd.read_csv(path)
            # Solo advertencia en debug, no spam en consola
            # print(f"⚠️ Archivo no encontrado: {path}") 
            return None
        except Exception as e: 
            print(f"❌ Error cargando {timeframe}: {e}")
            return None

    def detectar_fvg(self, df):
        fvgs = []
        if df is None or len(df) < 3: return []
        
        # Vectorización básica para velocidad
        highs = df['high'].values
        lows = df['low'].values
        closes = df['close'].values
        # timestamps (intentamos 'ts', si no index)
        ts = df['ts'].values if 'ts' in df.columns else df.index.values

        for i in range(2, len(df)):
            # BULLISH FVG: Low de vela actual > High de vela (i-2)
            if lows[i] > highs[i-2]:
                gap_size = lows[i] - highs[i-2]
                # Filtro de tamaño mínimo (0.1% del precio) para evitar ruido
                if gap_size > (closes[i] * 0.001):
                    fvgs.append({
                        'Type': 'LONG',
                        'Top': lows[i],
                        'Bottom': highs[i-2],
                        'Ts_Start': ts[i],
                        'Active': True
                    })
            
            # BEARISH FVG: High de vela actual < Low de vela (i-2)
            elif highs[i] < lows[i-2]:
                gap_size = lows[i-2] - highs[i]
                if gap_size > (closes[i] * 0.001):
                    fvgs.append({
                        'Type': 'SHORT',
                        'Top': lows[i-2],
                        'Bottom': highs[i],
                        'Ts_Start': ts[i],
                        'Active': True
                    })
        return fvgs

    def escanear_y_guardar(self):
        # print("🔍 ESCÁNER FVG: Iniciando barrido masivo...") 
        # Comentado para no saturar log operativo
        all_fvgs = []
        
        # Escaneamos Timeframes clave
        # Nota: Asegúrate de que estos archivos existan en data_lab
        timeframes = ['15m', '1h', '4h'] 
        
        for tf in timeframes:
            df = self.cargar_datos(tf)
            if df is not None:
                # print(f"   -> Analizando {tf} ({len(df)} velas)...")
                zonas = self.detectar_fvg(df)
                # Añadir etiqueta de timeframe
                for z in zonas: z['Timeframe'] = tf
                all_fvgs.extend(zonas)
        
        # Guardar en CSV
        if all_fvgs:
            df_result = pd.DataFrame(all_fvgs)
            # Ordenar por fecha reciente
            df_result = df_result.sort_values('Ts_Start', ascending=False)
            
            # Guardamos TODO el historial
            df_result.to_csv(self.db_path, index=False)
            # print(f"✅ Base de Datos FVG Actualizada: {len(df_result)} zonas.")
        else:
            pass # print("⚠️ No se encontraron FVGs significativos.")

if __name__ == "__main__":
    scanner = FVGScanner()
    scanner.escanear_y_guardar()