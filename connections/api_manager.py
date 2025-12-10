import time
import requests
from binance.client import Client
from binance.exceptions import BinanceAPIException
import math

class APIManager:
    """
    APIManager V7.10 (Soporte de Precios de Alta Frecuencia + Fix reduceOnly)
    """
    def __init__(self, config, logger):
        self.cfg = config
        self.log = logger
        self.client = self._iniciar_cliente()

    def _iniciar_cliente(self):
        try:
            if self.cfg.MODE == 'TESTNET':
                client = Client(self.cfg.API_KEY, self.cfg.API_SECRET, tld='com', testnet=True)
                self.log.log_operational("API", "Conectado a Binance (TESTNET)")
            else:
                client = Client(self.cfg.API_KEY, self.cfg.API_SECRET, tld='com')
                self.log.log_operational("API", "Conectado a Binance (PRODUCCIÓN)")
            return client
        except Exception as e:
            self.log.log_error("API_CLIENT", f"Error al iniciar cliente: {e}")
            return None

    # --- FUNCIÓN CRÍTICA PARA LECTURA DE PRECIO A 1s (CORREGIDO) ---
    def get_ticker_price(self, symbol):
        """Obtiene el precio más reciente usando el ticker de futuros."""
        if not self.client: raise Exception("Cliente de Binance no inicializado.")
        
        try:
            # futures_symbol_ticker es más rápido que el klines
            ticker = self.client.futures_symbol_ticker(symbol=symbol)
            return float(ticker['price'])
        except Exception as e:
            self.log.log_error("API_PRICE", f"Fallo obteniendo precio: {e}")
            raise e 
    # -----------------------------------------------------------

    # --- FUNCIÓN MODIFICADA PARA SOPORTAR DESCARGA MASIVA Y ACTUALIZACIÓN ---
    def get_historical_candles(self, symbol, interval, limit=None, start_time=None):
        if not self.client: return None
        try:
            kwargs = {'symbol': symbol, 'interval': interval}
            if limit: kwargs['limit'] = limit
            if start_time is not None: kwargs['startTime'] = start_time
                
            return self.client.futures_klines(**kwargs)
            
        except BinanceAPIException as e:
            self.log.log_error("API_KLINE", f"Error {e.code}: {e.message}")
            return None
        except requests.exceptions.RequestException as e:
            self.log.log_error("API_NET", f"Error Red: {e}")
            return None
        except Exception as e:
            self.log.log_error("API_UNKNOWN", f"Error desconocido: {e}")
            return None

    def get_account_balance(self):
        if not self.client: return self.cfg.FIXED_CAPITAL_AMOUNT
        try:
            balance = self.client.futures_account_balance()
            for asset in balance:
                if asset['asset'] == 'USDT':
                    return float(asset['balance'])
        except Exception as e:
            self.log.log_error("API_BALANCE", f"Error al obtener balance: {e}")
        return self.cfg.FIXED_CAPITAL_AMOUNT
        
    # --- MÉTODOS REQUERIDOS POR ORDER MANAGER (FIX CRÍTICO reduceOnly) ---

    def place_market_order(self, side, pos_side, quantity, reduce_only=False):
        if not self.client: return False, "Simulación: Orden no colocada"
        
        try:
            kwargs = {
                'symbol': self.cfg.SYMBOL,
                'side': side,
                'positionSide': pos_side,
                'type': 'MARKET',
                'quantity': quantity
            }
            # FIX CRÍTICO: Solo se incluye reduceOnly si es True
            if reduce_only:
                kwargs['reduceOnly'] = True
                
            order = self.client.futures_create_order(**kwargs)
            return True, order
        except BinanceAPIException as e:
            self.log.log_error("API_ORDER", f"Fallo Market: {e.message}")
            return False, e.message

    def place_stop_loss(self, side, pos_side, stop_price):
        if not self.client: return False, "Simulación: SL no colocado"
        try:
            order = self.client.futures_create_order(
                symbol=self.cfg.SYMBOL,
                side=side,
                positionSide=pos_side,
                type='STOP_MARKET',
                stopPrice=stop_price,
                closePosition='true'
            )
            return True, order
        except BinanceAPIException as e:
            self.log.log_error("API_ORDER", f"Fallo SL: {e.message}")
            return False, e.message

    def place_limit_order(self, side, pos_side, quantity, price):
        if not self.client: return False, "Simulación: Limit no colocado"
        try:
            order = self.client.futures_create_order(
                symbol=self.cfg.SYMBOL,
                side=side,
                positionSide=pos_side,
                type='LIMIT',
                quantity=quantity,
                price=price,
                timeInForce='GTC'
            )
            return True, order
        except BinanceAPIException as e:
            self.log.log_error("API_ORDER", f"Fallo Limit: {e.message}")
            return False, e.message
            
    def cancel_all_orders(self):
        if not self.client: return
        try:
            self.client.futures_cancel_all_open_orders(symbol=self.cfg.SYMBOL)
        except Exception as e:
            self.log.log_error("API_CANCEL", f"Fallo cancelar todo: {e}")