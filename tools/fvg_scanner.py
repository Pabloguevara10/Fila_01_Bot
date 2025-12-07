import sys
import os
import pandas as pd
import numpy as np

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.abspath(os.path.join(current_dir, '..'))
if project_root not in sys.path:
    sys.path.append(project_root)

from config.config import Config

class FVGScanner:
    """
    Escáner FVG V2 (Con Refinamiento Fractal).
    Prioriza zonas de 15m dentro de estructuras de 1h/4h.
    """
    def __init__(self):
        self.cfg = Config()
        self.data_path = os.path.join(self.cfg.BASE_DIR, 'logs', 'data_lab')
        self.registry_path = os.path.join(self.cfg.LOG_PATH, 'fvg_registry.csv')

    def _detect_fvgs(self, df, timeframe):
        if len(df) < 3: return []
        fvgs = []
        subset = df.tail(1000).reset_index(drop=True) # Analizar más velas
        
        for i in range(2, len(subset)):
            curr_low = subset.loc[i, 'low']
            curr_high = subset.loc[i, 'high']
            prev2_low = subset.loc[i-2, 'low']
            prev2_high = subset.loc[i-2, 'high']
            
            # Bullish FVG
            if curr_low > prev2_high:
                gap = curr_low - prev2_high
                if gap > (curr_low * 0.001):
                    fvgs.append({
                        'Symbol': self.cfg.SYMBOL,
                        'Timeframe': timeframe,
                        'Type': 'LONG',
                        'Top': float(curr_low),
                        'Bottom': float(prev2_high),
                        'Created_At': subset.loc[i, 'ts'],
                        'Gap_Size': round(gap, 4)
                    })
            
            # Bearish FVG
            elif curr_high < prev2_low:
                gap = prev2_low - curr_high
                if gap > (curr_high * 0.001):
                    fvgs.append({
                        'Symbol': self.cfg.SYMBOL,
                        'Timeframe': timeframe,
                        'Type': 'SHORT',
                        'Top': float(prev2_low),
                        'Bottom': float(curr_high),
                        'Created_At': subset.loc[i, 'ts'],
                        'Gap_Size': round(gap, 4)
                    })
        return fvgs

    def _refinar_zonas(self, macro_fvgs, micro_fvgs):
        """
        Si un FVG Macro (1h/4h) contiene un FVG Micro (15m),
        reemplaza el Macro con el Micro (Entrada Refinada).
        """
        refinados = []
        usados_micro = set()

        for macro in macro_fvgs:
            mejor_opcion = macro
            encontrado_ref = False
            
            # Buscar coincidencia en 15m
            for idx, micro in enumerate(micro_fvgs):
                if idx in usados_micro: continue
                
                # Misma dirección
                if macro['Type'] != micro['Type']: continue
                
                # Micro dentro de Macro (Intersección)
                # LONG: Micro Bottom >= Macro Bottom
                if macro['Type'] == 'LONG':
                    if micro['Bottom'] >= macro['Bottom'] and micro['Top'] <= macro['Top']:
                        mejor_opcion = micro # Nos quedamos con la zona pequeña
                        mejor_opcion['Timeframe'] = f"{macro['Timeframe']}+15m" # Marca de refinado
                        usados_micro.add(idx)
                        encontrado_ref = True
                        break
                else: # SHORT
                    if micro['Top'] <= macro['Top'] and micro['Bottom'] >= macro['Bottom']:
                        mejor_opcion = micro
                        mejor_opcion['Timeframe'] = f"{macro['Timeframe']}+15m"
                        usados_micro.add(idx)
                        encontrado_ref = True
                        break
            
            refinados.append(mejor_opcion)
            
        # Agregar los micros que no sirvieron para refinar (son zonas independientes 15m)
        for idx, micro in enumerate(micro_fvgs):
            if idx not in usados_micro:
                refinados.append(micro)
                
        return refinados

    def escanear_y_guardar(self):
        # 1. Cargar Dataframes
        dfs = {}
        for tf in ['15m', '1h', '4h']:
            try:
                path = os.path.join(self.data_path, f"history_{self.cfg.SYMBOL}_{tf}.csv")
                if os.path.exists(path):
                    dfs[tf] = pd.read_csv(path)
            except: pass

        if not dfs: return

        # 2. Detectar FVGs Crudos
        fvgs_15m = self._detect_fvgs(dfs.get('15m', pd.DataFrame()), '15m')
        fvgs_1h = self._detect_fvgs(dfs.get('1h', pd.DataFrame()), '1h')
        fvgs_4h = self._detect_fvgs(dfs.get('4h', pd.DataFrame()), '4h')

        print(f"📡 FVGs Detectados: 15m({len(fvgs_15m)}) 1h({len(fvgs_1h)}) 4h({len(fvgs_4h)})")

        # 3. Refinamiento en Cascada
        # Primero refinamos 4h con 15m
        ref_4h = self._refinar_zonas(fvgs_4h, fvgs_15m)
        # Luego refinamos 1h con 15m (usando los que queden libres idealmente, pero simplificamos)
        ref_1h = self._refinar_zonas(fvgs_1h, fvgs_15m)
        
        # Consolidar (Priorizando refinados y 15m puros)
        # Nota: La función _refinar devuelve MacroRefinado + MicrosSueltos.
        # Para evitar duplicados de micros, tomamos una estrategia de unión limpia.
        
        final_list = ref_4h + ref_1h
        # Eliminar duplicados exactos de coordenadas
        seen = set()
        unique_list = []
        for f in final_list:
            sig = (f['Type'], round(f['Top'], 2), round(f['Bottom'], 2))
            if sig not in seen:
                seen.add(sig)
                unique_list.append(f)

        # 4. Guardar
        if unique_list:
            df_res = pd.DataFrame(unique_list)
            df_res = df_res.sort_values('Created_At', ascending=False).head(50)
            df_res.to_csv(self.registry_path, index=False)
            print(f"✅ Base de Datos Refinada: {len(df_res)} zonas optimizadas.")

if __name__ == "__main__":
    scanner = FVGScanner()
    scanner.escanear_y_guardar()