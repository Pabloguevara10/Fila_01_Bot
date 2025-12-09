import ccxt
import pandas as pd
import os
import time

# CONFIGURACIÓN SWING
SYMBOL = "AAVE/USDT"
TIMEFRAMES = ['1d', '4h', '15m'] # Necesitamos estos 3
DAYS = 365 # 1 Año de historia (Swing necesita más tiempo)

def fetch_and_save(symbol, timeframe):
    print(f"⬇️ Descargando {symbol} [{timeframe}] para Swing...")
    exchange = ccxt.binance()
    limit = 1000
    
    # Calcular timestamp de inicio
    since = exchange.milliseconds() - (86400000 * DAYS)
    all_ohlcv = []
    
    while since < exchange.milliseconds():
        try:
            ohlcv = exchange.fetch_ohlcv(symbol, timeframe, since, limit)
            if not ohlcv: break
            
            all_ohlcv.extend(ohlcv)
            since = ohlcv[-1][0] + 1
            time.sleep(0.1) 
            print(f"   ... {len(all_ohlcv)} velas")
        except Exception as e:
            print(f"   ❌ Error: {e}")
            break
            
    df = pd.DataFrame(all_ohlcv, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
    
    # Guardar en la ruta correcta del Lab
    directory = os.path.join('logs', 'data_lab')
    if not os.path.exists(directory): os.makedirs(directory)
    
    clean_symbol = symbol.replace('/', '')
    filename = os.path.join(directory, f"history_{clean_symbol}_{timeframe}.csv")
    df.to_csv(filename, index=False)
    print(f"✅ Guardado: {filename}")

if __name__ == "__main__":
    for tf in TIMEFRAMES:
        fetch_and_save(SYMBOL, tf)