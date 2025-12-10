import uuid
import pandas as pd

class OrderManager:
    """
    OrderManager V7.11 (Fix de Precisión y Ejecución Centralizada)
    Se encarga de ejecutar el plan de tiro (entrada, SL, TPs) y registrar la orden.
    """
    def __init__(self, config, api_conn, logger):
        self.cfg = config
        self.conn = api_conn
        self.log = logger
        
    def _redondear_orden(self, plan):
        """Aplica las reglas de precisión requeridas por el exchange (AAVEUSDT)."""
        
        # [FIX CRÍTICO #1]: Verificar que las claves existen antes de redondear (ROBUSTEZ)
        if 'qty' not in plan or plan['qty'] is None or plan['qty'] <= 0.0001:
            self.log.log_error("OM", f"Plan de tiro inválido: La cantidad ('qty') es cero ({plan.get('qty')}) o falta en el plan.")
            raise ValueError(f"Plan de tiro inválido: La cantidad ('qty') es cero ({plan.get('qty')}) o falta en el plan.")
            
        if 'entry_price' not in plan or plan['entry_price'] is None or \
           'sl_price' not in plan or plan['sl_price'] is None:
             self.log.log_error("OM", "Plan de tiro inválido: Faltan precios de entrada/SL o son None.")
             raise ValueError("Plan de tiro inválido: Faltan precios de entrada/SL o son None.")


        # Regla de Precisión: Cantidad (qty) a 3 decimales, Precios a 2 decimales.
        
        # Redondeo de Cantidad (Qty)
        plan['qty'] = round(plan['qty'], 3)
        
        # Redondeo de Precios
        plan['entry_price'] = round(plan['entry_price'], 2)
        plan['sl_price'] = round(plan['sl_price'], 2)
        
        # Redondeo de TPs
        if 'take_profit_plan' in plan:
            for tp in plan['take_profit_plan']:
                # tp['qty'] ya viene en unidades del Shooter (FIX DE SINCRONÍA)
                tp['price'] = round(tp['price'], 2)
                tp['qty'] = round(tp['qty'], 3)
        
        return plan

    def ejecutar_paquete_completo(self, plan_de_tiro):
        """
        Ejecuta la orden de entrada, SL y TPs.
        """
        self.log.log_operational("OM", f"Procesando plan {plan_de_tiro.get('strategy', 'N/A')} ({plan_de_tiro.get('side', 'N/A')}).")

        # 1. Aplicar FIX CRÍTICO de Precisión y Robustez
        try:
            plan_redondeado = self._redondear_orden(plan_de_tiro)
        except ValueError as e:
            self.log.log_error("OM", str(e))
            return False, None # Fallo en el plan
        
        qty = plan_redondeado['qty']
        side = 'BUY' if plan_redondeado['side'] == 'LONG' else 'SELL'
        pos_side = plan_redondeado['side']
        
        # 2. Ejecutar Orden de Mercado (Entrada)
        # La función place_market_order contiene el fix de reduce_only.
        ok_entrada, res_entrada = self.conn.place_market_order(side, pos_side, qty, reduce_only=False)

        if not ok_entrada:
            self.log.log_error("OM", f"Fallo ENTRADA: {res_entrada}")
            return False, None

        # 3. Ejecutar Stop Loss (Detiene el sistema si falla, ya que es la protección)
        sl_side = 'SELL' if pos_side == 'LONG' else 'BUY'
        ok_sl, res_sl = self.conn.place_stop_loss(sl_side, pos_side, plan_redondeado['sl_price'])
        
        if not ok_sl:
            self.log.log_error("OM", f"Fallo SL. CANCELANDO TODO: {res_sl}")
            self.conn.cancel_all_orders()
            return False, None
            
        # 4. Ejecutar Take Profits
        for tp in plan_redondeado['take_profit_plan']:
            ok_tp, res_tp = self.conn.place_limit_order(sl_side, pos_side, tp['qty'], tp['price'])
            if not ok_tp:
                self.log.log_error("OM", f"Fallo TP. La orden continuará con TP parciales: {res_tp}")
                # El fallo de TP no es crítico, solo se registra.

        # 5. Construir Paquete de Confirmación para el Comptroller
        paquete_confirmado = {
            'id': str(uuid.uuid4()),
            'strategy': plan_redondeado['strategy'],
            'side': pos_side,
            'qty': plan_redondeado['qty'],
            'entry_price': plan_redondeado['entry_price'],
            'sl_order_id': res_sl.get('orderId') if isinstance(res_sl, dict) else 'N/A',
            # Se añade el plan completo para el controlador
            'plan': plan_redondeado 
        }
        
        self.log.log_operational("OM", f"Orden {paquete_confirmado['id'][:8]} ejecutada con éxito.")
        return True, paquete_confirmado