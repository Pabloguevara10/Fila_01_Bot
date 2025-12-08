import csv
import time
import threading
import math
from datetime import datetime

class OrderManager:
    """
    ORDER MANAGER V7.1 (ADAPTADO)
    Acepta planes de tiro dinámicos del Shooter Híbrido.
    """
    def __init__(self, config, api_conn, logger):
        self.cfg = config
        self.conn = api_conn
        self.log = logger
        self.lock = threading.Lock()
        
        self.qty_precision = 3
        self.price_precision = 2
        
        self._verificar_archivo_ordenes()
        self._configurar_cuenta()
        self._calibrar_precision_simbolo()

    def _verificar_archivo_ordenes(self):
        try:
            with open(self.cfg.FILE_ORDERS, 'a') as f: pass
        except:
            with open(self.cfg.FILE_ORDERS, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['ID', 'Timestamp', 'Symbol', 'Side', 'Type', 'Price', 'Qty', 'Status', 'Message'])

    def _configurar_cuenta(self):
        if self.cfg.MODE == 'SIMULATION': return
        try:
            self.conn.client.futures_change_position_mode(dualSidePosition=True)
        except Exception as e:
            if "No need" not in str(e): self.log.log_operational("GESTOR", f"Config cuenta: {e}")

    def _calibrar_precision_simbolo(self):
        if self.cfg.MODE == 'SIMULATION': return
        try:
            info = self.conn.client.futures_exchange_info()
            for s in info['symbols']:
                if s['symbol'] == self.cfg.SYMBOL:
                    for f in s['filters']:
                        if f['filterType'] == 'LOT_SIZE':
                            self.qty_precision = int(round(-math.log(float(f['stepSize']), 10), 0))
                        if f['filterType'] == 'PRICE_FILTER':
                            self.price_precision = int(round(-math.log(float(f['tickSize']), 10), 0))
        except: pass

    def formatear_precio(self, price):
        return round(price, self.price_precision)

    def formatear_cantidad(self, qty):
        factor = 10 ** self.qty_precision
        return math.floor(qty * factor) / factor

    def cancelar_orden_por_id(self, order_id):
        if self.cfg.MODE == 'SIMULATION': return True
        try:
            self.conn.client.futures_cancel_order(symbol=self.cfg.SYMBOL, orderId=order_id)
            return True
        except: return False

    def _colocar_tp_dinamicos(self, side, pos_side, qty_total, tp_plan):
        """
        Coloca TPs basados en el plan dinámico del Shooter V7.
        """
        if self.cfg.MODE == 'SIMULATION': return []
        
        ids_tps = []
        qty_acumulada = 0
        
        for i, tp in enumerate(tp_plan):
            # tp es {'price': x, 'qty_pct': 0.5, ...}
            qty_escalon = self.formatear_cantidad(qty_total * tp['qty_pct'])
            
            # Ajuste final
            if i == len(tp_plan) - 1:
                qty_escalon = self.formatear_cantidad(qty_total - qty_acumulada)
            
            if qty_escalon <= 0: continue
            qty_acumulada += qty_escalon
            
            precio_final = self.formatear_precio(tp['price'])
            
            try:
                params = {
                    'symbol': self.cfg.SYMBOL,
                    'side': side,
                    'positionSide': pos_side,
                    'type': 'LIMIT',
                    'timeInForce': 'GTC',
                    'quantity': qty_escalon,
                    'price': str(precio_final)
                }
                order = self.conn.client.futures_create_order(**params)
                ids_tps.append(order['orderId'])
                self.log.log_operational("GESTOR", f"TP Hard: {qty_escalon} @ {precio_final}")
            except Exception as e:
                self.log.log_error("GESTOR", f"Fallo TP {i+1}: {e}")
                
        return ids_tps

    def ejecutar_estrategia(self, plan):
        if not self.lock.acquire(blocking=False): return False, "Gestor ocupado"
        try:
            order_id = plan['id']
            pos_side = plan['side']
            
            qty = self.formatear_cantidad(plan['qty'])
            sl_price = self.formatear_precio(plan['stop_loss']) # [FIX] Compatibilidad llave V7
            
            self.log.log_operational("GESTOR", f"Exec {order_id} ({pos_side}) Q:{qty}")

            # 1. ENTRY
            action_side = 'BUY' if pos_side == 'LONG' else 'SELL'
            ok, resp = self.conn.place_market_order(action_side, pos_side, qty)
            if not ok: return False, f"Err Entry: {resp}"

            real_price, real_qty = self._esperar_fill(resp)
            if real_price == 0: 
                self.conn.cancel_all_orders()
                return False, "Timeout"

            self._reg_csv(order_id, pos_side, "ENTRY", real_price, real_qty, "FILLED")

            # 2. SL
            sl_side = 'SELL' if pos_side == 'LONG' else 'BUY'
            ok_sl, resp_sl = self.conn.place_stop_loss(sl_side, pos_side, sl_price)
            if not ok_sl:
                self._rollback(sl_side, pos_side, real_qty)
                return False, "Err SL"

            sl_id = resp_sl.get('orderId')
            self._reg_csv(order_id, sl_side, "STOP_LOSS", sl_price, real_qty, "NEW")
            
            # 3. TP (Dinámicos V7)
            tp_plan = plan.get('take_profit_plan', [])
            tp_ids = self._colocar_tp_dinamicos(sl_side, pos_side, real_qty, tp_plan)
            
            # Retorno enriquecido
            plan['entry_price'] = real_price
            plan['qty'] = real_qty
            plan['sl_price'] = sl_price
            plan['sl_order_id'] = sl_id
            plan['tp_order_ids'] = tp_ids
            plan['status'] = 'OPEN'
            
            return True, plan
        except Exception as e:
            return False, str(e)
        finally:
            self.lock.release()

    def _esperar_fill(self, resp):
        if self.cfg.MODE == 'SIMULATION': return float(resp.get('avgPrice',0) or 0), float(resp.get('cumQty',0) or 0)
        for _ in range(5):
            try:
                o = self.conn.client.futures_get_order(symbol=self.cfg.SYMBOL, orderId=resp['orderId'])
                if o['status'] == 'FILLED': return float(o['avgPrice']), float(o['executedQty'])
            except: pass
            time.sleep(1)
        return 0.0, 0.0

    def _rollback(self, side, pos_side, qty):
        self.conn.place_market_order(side, pos_side, qty)
        self.conn.cancel_all_orders()

    def _reg_csv(self, oid, side, type_, price, qty, st):
        try:
            with open(self.cfg.FILE_ORDERS, 'a', newline='') as f:
                csv.writer(f).writerow([oid, datetime.now().isoformat(), self.cfg.SYMBOL, side, type_, price, qty, st, ""])
        except: pass

    def ejecutar_cierre_parcial(self, pos_data, pct):
        if not self.lock.acquire(blocking=False): return False
        try:
            qty = self.formatear_cantidad(pos_data['qty'] * pct)
            if qty <= 0: return False
            side = 'SELL' if pos_data['side'] == 'LONG' else 'BUY'
            ok, _ = self.conn.place_market_order(side, pos_data['side'], qty)
            if ok: self._reg_csv(pos_data['id'], side, "TP_PARTIAL", 0, qty, "FILLED")
            return ok
        finally: self.lock.release()
        
    def cancelar_todo(self):
        with self.lock: self.conn.cancel_all_orders()