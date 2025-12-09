import time
import threading
import csv
from datetime import datetime

class OrderManager:
    """
    ORDER MANAGER V7.8 (ROBUST SL RETRY)
    Ejecuta con persistencia inteligente. No cierra la posición a menos que
    el riesgo sea inminente o se agoten todos los intentos de protección.
    """
    def __init__(self, config, api_conn, logger):
        self.cfg = config
        self.conn = api_conn
        self.log = logger
        self.lock = threading.Lock()
        self._verificar_archivo()

    def _verificar_archivo(self):
        try:
            with open(self.cfg.FILE_ORDERS, 'a') as f: pass
        except:
            with open(self.cfg.FILE_ORDERS, 'w') as f: f.write("ID,TS,Symbol,Side,Type,Price,Qty,Status\n")

    def ejecutar_paquete_completo(self, plan):
        """
        Orquesta: Entry -> SL (Persistente) -> TPs.
        Si falla SL tras múltiples intentos o riesgo extremo -> Rollback.
        """
        if not self.lock.acquire(blocking=False): return False, "Manager Ocupado"
        
        try:
            order_id = plan['id']
            side = plan['side']
            qty = plan['qty']
            sl_price = plan['stop_loss']
            
            self.log.log_operational("GESTOR", f"Iniciando secuencia para {order_id}...")

            # 1. ENTRADA (MARKET)
            action = 'BUY' if side == 'LONG' else 'SELL'
            ok, resp = self.conn.place_market_order(action, side, qty)
            
            if not ok: 
                return False, f"Fallo Entrada: {resp}"
            
            real_price = float(resp['avgPrice'])
            real_qty = float(resp['executedQty'])
            
            # Registrar Entrada
            self._registrar_csv(order_id, side, "ENTRY", real_price, real_qty, "FILLED")

            # 2. PROTECCIÓN (STOP LOSS) - LÓGICA ROBUSTA V7.8
            sl_side = 'SELL' if side == 'LONG' else 'BUY'
            
            # Llamamos a la nueva función de reintentos inteligentes
            ok_sl, resp_sl = self._colocar_sl_persistente(sl_side, side, sl_price, real_price)
            
            if not ok_sl:
                self.log.log_error("GESTOR", "❌ FALLO CRÍTICO EN SL -> EJECUTANDO ROLLBACK")
                # Cerrar posición inmediatamente para salvar capital
                self.conn.place_market_order(sl_side, side, real_qty)
                return False, "Abortado por fallo en protección SL"

            sl_id = resp_sl['orderId']
            self._registrar_csv(order_id, sl_side, "STOP_LOSS", sl_price, real_qty, "NEW")

            # 3. TAKE PROFITS (LIMITS)
            tp_ids = []
            for tp in plan.get('take_profit_plan', []):
                if tp['type'] == 'LIMIT':
                    qty_tp = real_qty * tp['qty_pct']
                    ok_tp, resp_tp = self.conn.place_limit_order(sl_side, side, qty_tp, tp['price'])
                    if ok_tp:
                        tp_ids.append(resp_tp['orderId'])
                        self._registrar_csv(order_id, sl_side, "TAKE_PROFIT", tp['price'], qty_tp, "NEW")

            # 4. CONFIRMACIÓN
            plan_confirmado = plan.copy()
            plan_confirmado['entry_price'] = real_price
            plan_confirmado['qty'] = real_qty
            plan_confirmado['sl_order_id'] = sl_id
            plan_confirmado['tp_order_ids'] = tp_ids
            plan_confirmado['status'] = 'RUNNING'
            
            return True, plan_confirmado

        except Exception as e:
            self.log.log_error("GESTOR", f"Excepción Crítica: {e}")
            return False, str(e)
        finally:
            self.lock.release()

    def _colocar_sl_persistente(self, sl_side, pos_side, sl_price, entry_price):
        """
        Intenta colocar el SL hasta 6 veces.
        Verifica el precio en cada fallo para no cerrar prematuramente 
        si el mercado aún no está en contra.
        """
        max_attempts = 6
        attempt = 0
        
        while attempt < max_attempts:
            attempt += 1
            
            # A. Intento de colocación
            ok, resp = self.conn.place_stop_loss(sl_side, pos_side, sl_price)
            if ok:
                if attempt > 1:
                    self.log.log_operational("GESTOR", f"✅ SL colocado exitosamente en intento {attempt}")
                return True, resp
            
            # B. Si falla, analizamos el riesgo
            self.log.log_operational("GESTOR", f"⚠️ Fallo SL intento {attempt}/{max_attempts}. Verificando riesgo...")
            
            try:
                # Obtenemos precio actual para ver si ya nos pasamos del SL
                # Usamos una llamada genérica, asumiendo que APIManager tiene get_ticker_price
                # Si no, intentamos obtenerlo de una vela reciente
                current_price = 0
                try:
                    current_price = float(self.conn.get_ticker_price(self.cfg.SYMBOL))
                except:
                    # Fallback si no existe get_ticker_price, pedimos vela rápida
                    candles = self.conn.get_historical_candles(self.cfg.SYMBOL, '1m', 1)
                    if candles: current_price = float(candles[0][4]) # Close

                if current_price > 0:
                    # Chequeo de Riesgo Extremo
                    is_long = (pos_side == 'LONG')
                    
                    # Si es LONG y el precio YA bajó más que el SL -> Peligro
                    risk_long = is_long and (current_price <= sl_price)
                    # Si es SHORT y el precio YA subió más que el SL -> Peligro
                    risk_short = not is_long and (current_price >= sl_price)
                    
                    if risk_long or risk_short:
                        self.log.log_error("GESTOR", f"🚨 RIESGO EXTREMO: Precio ({current_price}) cruzó SL ({sl_price}).")
                        return False, None # Abortar reintentos, activar Rollback
                
                # Si el precio es seguro, seguimos intentando
                
            except Exception as e:
                self.log.log_error("GESTOR", f"Error verificando precio: {e}")

            # Pausa inteligente entre intentos
            wait_time = 1.0 if attempt < 3 else 2.0
            time.sleep(wait_time)
            
            if attempt == 3:
                self.log.log_operational("GESTOR", "ℹ️ Iniciando segunda ronda de intentos SL...")

        return False, None

    def mover_sl_a_be(self, pos_data, new_price):
        """Solicitud del Contralor para mover SL"""
        old_sl_id = pos_data.get('sl_order_id')
        side = pos_data['side']
        sl_side = 'SELL' if side == 'LONG' else 'BUY'
        
        # 1. Cancelar Viejo
        if old_sl_id: self.conn.cancel_order(old_sl_id)
        
        # 2. Crear Nuevo
        ok, resp = self.conn.place_stop_loss(sl_side, side, new_price)
        if ok:
            self._registrar_csv(pos_data['id'], sl_side, "SL_UPDATE_BE", new_price, pos_data['qty'], "NEW")
            return True, resp['orderId']
        return False, None

    def _registrar_csv(self, oid, side, type_, price, qty, status):
        try:
            with open(self.cfg.FILE_ORDERS, 'a', newline='') as f:
                row = [oid, datetime.now().isoformat(), self.cfg.SYMBOL, side, type_, price, qty, status]
                csv.writer(f).writerow(row)
        except: pass
    
    def cancelar_todo(self):
        with self.lock:
            try:
                self.conn.cancel_all_orders()
            except: pass