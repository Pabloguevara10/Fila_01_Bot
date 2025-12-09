import pandas as pd
import os
import time
from .calculator import MetricCalculator

class MetricsManager:
    def __init__(self, config, api_conn):
        self.cfg = config
        self.conn = api_conn
        self.calc = MetricCalculator()
        self._ensure_file()

    def _ensure_file(self):
        # CORRECTION: Use BITACORA_DIR instead of LOG_PATH
        if not os.path.exists(self.cfg.BITACORA_DIR): 
            os.makedirs(self.cfg.BITACORA_DIR)
            
        if not os.path.exists(self.cfg.FILE_METRICS):
            # UTF-8 encoding for universal compatibility
            pd.DataFrame(columns=['ts','open','high','low','close','volume']).to_csv(self.cfg.FILE_METRICS, index=False, encoding='utf-8')

    def sincronizar_y_calcular(self):
        last_ts = 0
        try:
            # Read only the last line to know where we left off (fast)
            with open(self.cfg.FILE_METRICS, 'r', encoding='utf-8') as f:
                last_line = f.readlines()[-1]
                if "ts" not in last_line:
                    last_ts = float(last_line.split(',')[0])
        except: pass

        # Download logic
        now = time.time() * 1000
        # If a lot of data is missing (>24h), ask for a large block (1500), otherwise just an update (100)
        limit_req = 1500 if (last_ts == 0 or (now - last_ts) > 86400000) else 100
        start_time = (int(last_ts) + 60000) if last_ts > 0 else None
        
        data = self.conn.get_historical_candles(self.cfg.SYMBOL, '1m', limit=limit_req, start_time=start_time)
        
        if data:
            df_new = pd.DataFrame(data, columns=['ts','open','high','low','close','volume','x','y','z','w','v','u'])
            df_new = df_new[['ts','open','high','low','close','volume']].astype(float)
            mode = 'w' if limit_req == 1500 else 'a' # If initial massive load, overwrite
            header = (mode == 'w')
            df_new.to_csv(self.cfg.FILE_METRICS, mode=mode, header=header, index=False, encoding='utf-8')
        
        try:
            # --- CRITICAL CORRECTION HERE ---
            # Before: tail(3000) -> 50 hours (Insufficient for 4H/1D)
            # Now: tail(50000) -> ~35 days. 
            # Sufficient for 4H indicators. For full 1D, more RAM would be required,
            # but 50,000 is a good performance/visibility balance.
            # NOTE: To see 1D EMA200 you need 288,000 candles. If you have lots of RAM, increase this number.
            
            df_full = pd.read_csv(self.cfg.FILE_METRICS, encoding='utf-8').astype(float).tail(60000) 
            
            return self.calc.generar_mtf_completo(df_full)
        except Exception as e:
            print(f"Error calculating metrics: {e}")
            return {}, {}