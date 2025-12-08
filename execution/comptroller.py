import json
import time
import os

class Comptroller:
    def __init__(self, config, order_manager, financials, logger):
        self.cfg = config
        self.om = order_manager
        self.fin = financials
        self.log = logger
        self.positions = {} 
        self._cargar_estado()

    def _cargar_estado(self):
        if os.path.exists(self.cfg.FILE_STATE):
            try:
                with open(self.cfg.FILE_STATE, 'r') as f: self.positions = json.load(f)
            except: self.positions = {}

    def _guardar_estado(self):
        try:
            with open(self.cfg.FILE_STATE, 'w') as f: json.dump(self.positions, f, indent=4)
        except: pass

    def registrar_posicion(self, paquete):
        pid = paquete['id']
        self.positions[pid] = {
            'data': paquete,
            'tp_idx': 0,
            'be_active': False,
            'sl_order_id': paquete.get('sl_order_id'),
            'status': 'RUNNING'
        }
        self._guardar_estado()

    def sincronizar_estado_externo(self):
        # Mantenemos lógica original de limpieza
        pass # (Simplificado para brevedad, mantener tu código original aquí si quieres limpieza de fantasmas)

    def auditar_memoria(self, current_price, metrics_1m):
        if not self.positions or current_price is None: return

        for pid, record in list(self.positions.items()):
            plan = record['data']
            side = plan['side']
            entry = plan['entry_price']
            
            # 1. Gestión TP Dinámico
            self._gestionar_tps(pid, record, current_price)

            # 2. Gestión Break Even (+2% Swing V3)
            # Solo si el plan tiene 'be_trigger' definido
            tp_plan = plan.get('take_profit_plan', [{}])[0]
            be_trig = tp_plan.get('be_trigger')
            
            if be_trig and not record['be_active']:
                pnl_pct = (current_price - entry)/entry if side == 'LONG' else (entry - current_price)/entry
                if pnl_pct >= be_trig:
                    self._activar_breakeven(pid, record, entry, side, tp_plan.get('be_offset', 0.002))

    def _gestionar_tps(self, pid, record, price):
        plan = record['data']
        tps = plan.get('take_profit_plan', [])
        idx = record['tp_idx']
        
        if idx < len(tps):
            tp_cfg = tps[idx]
            target = tp_cfg['price']
            side = plan['side']
            
            hit = (side == 'LONG' and price >= target) or (side == 'SHORT' and price <= target)
            if hit:
                pct = tp_cfg['qty_pct']
                # Si es 100%, es cierre total, si no, parcial.
                # Como usamos Hard Limits en OrderManager, Binance ya ejecutó la orden.
                # Aquí solo registramos contabilidad.
                
                realized = (target - plan['entry_price']) * (plan['qty'] * pct)
                if side == 'SHORT': realized *= -1 # (Entry - Target)
                
                self.fin.registrar_pnl(abs(realized))
                self.log.log_operational("CONTRALOR", f"💰 TP #{idx+1} Alcanzado: ${abs(realized):.2f}")
                
                record['tp_idx'] += 1
                if pct >= 1.0: 
                    del self.positions[pid] # Cierre total
                else:
                    plan['qty'] *= (1 - pct)
                
                self._guardar_estado()

    def _activar_breakeven(self, pid, record, entry, side, offset):
        be_price = entry * (1 + offset) if side == 'LONG' else entry * (1 - offset)
        be_price = self.om.formatear_precio(be_price)
        
        sl_side = 'SELL' if side == 'LONG' else 'BUY'
        old_id = record.get('sl_order_id')
        
        ok, resp = self.om.conn.place_stop_loss(sl_side, side, be_price)
        if ok:
            if old_id: self.om.cancelar_orden_por_id(old_id)
            record['be_active'] = True
            record['sl_order_id'] = resp.get('orderId')
            record['data']['sl_price'] = be_price
            self._guardar_estado()
            self.log.log_operational("CONTRALOR", f"🛡️ BE Activado en {be_price}")