import pandas as pd
import numpy as np
import os
import time
from datetime import datetime, timedelta

# Se asume que Config, APIManager y PrecisionLab son accesibles vía sys.path
from config.config import Config

class HistoricalDataManager:
    """
    HistoricalDataManager V1.1 (Arquitectura Centralizada 1m)
    Gestiona la descarga, resampling y enriquecimiento de todos los datos históricos.
    La fuente única de verdad es la data de 1 minuto, generada localmente.
    """
    
    TFS = ['1m', '3m', '5m', '15m', '30m', '1h', '4h', '1d']
    
    def __init__(self, cfg, conn, log, lab):
        self.cfg = cfg
        self.conn = conn
        self.log = log
        self.lab = lab
        self.dfs = {} # Caché para todos los DataFrames enriquecidos (En Memoria)

    @staticmethod
    def _get_price_file_path(cfg, tf):
        return os.path.join(cfg.DATA_DIR, f"{cfg.SYMBOL}_{tf}_price.csv")

    @staticmethod
    def _get_metrics_file_path(cfg, tf):
        return os.path.join(cfg.DATA_DIR, f"{cfg.SYMBOL}_{tf}_metrics.csv")

    def _cargar_data_local(self, file_path):
        if os.path.exists(file_path):
            try:
                # Lectura rápida y conversión a float
                df = pd.read_csv(file_path).astype(float)
                return df
            except Exception as e:
                self.log.log_error("DATA_LOAD", f"Fallo al cargar {file_path}: {e}")
        return None

    def _guardar_data_local(self, df, file_path):
        # Asegura que solo guardamos las columnas OHLVC + ts
        df_to_save = df[['ts', 'open', 'high', 'low', 'close', 'volume']]
        df_to_save.to_csv(file_path, index=False)
        self.log.log_operational("DATA_SAVE", f"Data Price Guardada: {os.path.basename(file_path)}")

    def _guardar_metricas_local(self, df, file_path):
        # Guarda las columnas relevantes de indicadores (ts + columnas de PrecisionLab)
        price_cols = ['ts', 'open', 'high', 'low', 'close', 'volume']
        cols_to_save = [col for col in df.columns if col not in price_cols or col == 'ts']
        
        # FIX CRÍTICO: Reemplazar NaN con 0 en columnas seleccionadas antes de guardar para evitar errores 
        # de tipo al escribir el CSV.
        df_metrics = df[cols_to_save].fillna(0) 
        
        df_metrics.to_csv(file_path, index=False)
        self.log.log_operational("DATA_SAVE", f"Métricas Guardadas: {os.path.basename(file_path)}")
        
    def _descargar_data_1m_paginada(self, start_time_ms):
        """Descarga data de 1m desde start_time_ms hasta la fecha actual, con paginación."""
        klines = []
        MAX_LIMIT = 1500
        end_time_ms = int(time.time() * 1000)
        
        while start_time_ms < end_time_ms:
            # FIX: El timestamp de inicio debe ser siempre un entero
            start_time_int = int(start_time_ms) 
            self.log.log_operational("API_PAG", f"Descargando bloque de 1m desde {datetime.fromtimestamp(start_time_int/1000)}...")
            
            # Solicitamos bloques de MAX_LIMIT
            res = self.conn.get_historical_candles(
                symbol=self.cfg.SYMBOL,
                interval='1m',
                limit=MAX_LIMIT,
                start_time=start_time_int
            )
            
            if not res:
                self.log.log_error("API_PAG", "Fallo la descarga paginada. Retornando data parcial.")
                # Si falla, salimos del bucle y usamos la data que se pudo descargar
                break

            klines.extend(res)
            
            # Avanzamos al siguiente bloque
            last_ts = res[-1][0]
            start_time_ms = last_ts + 60000 
            
            if len(klines) > 550000: # Límite de seguridad para 1 año
                break

            time.sleep(0.1) # Pausa mínima para evitar rate limits

        if not klines: return None
        
        df = pd.DataFrame([row[:6] for row in klines], 
                          columns=['ts','open','high','low','close','volume']).astype(float)
        
        return df.drop_duplicates(subset='ts', keep='last')

    # --- FUNCIÓN PRINCIPAL DE GESTIÓN DE DATA ---
    def sincronizar_y_enriquecer_masivo(self):
        self.log.log_operational("DATA_SYNC", "Iniciando Sincronización Masiva y Enriquecimiento Local (Arquitectura 1m).")
        
        # --- FASE 1: Sincronización y Resampling de Data de Precio (Base 1m) ---
        
        # 1. Gestionar Data de 1m (La única descarga real de velas)
        path_1m_price = self._get_price_file_path(self.cfg, '1m')
        df_1m = self._cargar_data_local(path_1m_price)
        
        if df_1m is None or df_1m.empty:
            self.log.log_operational("DATA_SYNC", "COLD START: Descargando 1 año de 1m data (Bloqueante).")
            # 1 año en ms (aprox. 365 días)
            start_ms = int((datetime.now() - timedelta(days=365)).timestamp() * 1000)
            df_new = self._descargar_data_1m_paginada(start_ms)
            if df_new is None: raise Exception("Fallo la descarga de data de 1m. Imposible operar.")
            df_1m = df_new
        else:
            self.log.log_operational("DATA_SYNC", "WARM START: Actualizando data de 1m.")
            last_ts = df_1m['ts'].max()
            df_update = self._descargar_data_1m_paginada(last_ts + 60000) # + 1 min
            if df_update is not None and not df_update.empty:
                df_1m = pd.concat([df_1m, df_update]).drop_duplicates(subset='ts', keep='last').sort_values(by='ts')
                self.log.log_operational("DATA_SYNC", f"Actualización de 1m completada ({len(df_update)} velas nuevas).")
            
        self._guardar_data_local(df_1m, path_1m_price)
        
        # 2. Generar Temporalidades Superiores (Resampling Local)
        all_price_dfs = {'1m': df_1m}
        for tf in self.TFS:
            if tf == '1m': continue
            self.log.log_operational("DATA_SYNC", f"Generando velas de {tf} via Resampling Local.")
            df_resampled = self.lab.generar_velas_resampled(df_1m.copy(), tf)
            self._guardar_data_local(df_resampled, self._get_price_file_path(self.cfg, tf))
            all_price_dfs[tf] = df_resampled
            
        # --- FASE 2: Enriquecimiento y Persistencia de Métricas ---
        
        for tf, df_price in all_price_dfs.items():
            if df_price.empty: continue
            
            self.log.log_operational("DATA_SYNC", f"Calculando y enriqueciendo Métricas para {tf}.")
            
            # Enriquecer toda la data histórica
            df_enriched = self.lab.enriquecer_df_con_indicadores(df_price)
            
            # Guardar Métricas Históricas
            self._guardar_metricas_local(df_enriched, self._get_metrics_file_path(self.cfg, tf))
            
            # Almacenar data enriquecida en la caché
            self.dfs[tf] = df_enriched

        self.log.log_operational("DATA_SYNC", "Sincronización Completa. Caché de Data cargada en memoria.")
        
        return self.dfs # Retorna la caché de DataFrames enriquecidos

    # --- FUNCIÓN PARA ACTUALIZACIÓN LIGERA (Ciclo Lento del Bot) ---
    def actualizar_cache_ligero(self, new_1m_candles):
        """
        Actualiza la caché de DataFrames (self.dfs) con nuevas velas de 1m, 
        realizando resampling localmente y re-enriqueciendo solo el borde derecho.
        """
        if not new_1m_candles: return self.dfs
        
        df_1m_new = pd.DataFrame([row[:6] for row in new_1m_candles], 
                                 columns=['ts','open','high','low','close','volume']).astype(float)
        
        # 1. Actualizar el DataFrame 1m
        if '1m' not in self.dfs or self.dfs['1m'].empty: return self.dfs
            
        # Usamos el DataFrame completo de 1m para el Resampling
        df_1m_local = pd.read_csv(self._get_price_file_path(self.cfg, '1m')).astype(float)
        df_1m_updated = pd.concat([df_1m_local, df_1m_new]).drop_duplicates(subset='ts', keep='last').sort_values(by='ts')
        
        # Persistencia de 1m actualizado
        self._guardar_data_local(df_1m_updated, self._get_price_file_path(self.cfg, '1m'))
        
        # 2. Resampling Local, Enriquecimiento y Actualización de Cache
        for tf in self.TFS:
            
            # Generar el DataFrame de Precio actualizado via Resampling del 1m completo
            df_resampled = self.lab.generar_velas_resampled(df_1m_updated.copy(), tf)
            self._guardar_data_local(df_resampled, self._get_price_file_path(self.cfg, tf))
            
            # Enriquecer el borde derecho (ej. las últimas 250 velas) para la caché en memoria
            df_enriched_tail = self.lab.enriquecer_df_con_indicadores(df_resampled.tail(250)) 
            self.dfs[tf] = df_enriched_tail # Actualiza la caché en memoria

        self.log.log_operational("CACHE_UPDATE", "Actualización de caché ligero completada.")
        return self.dfs