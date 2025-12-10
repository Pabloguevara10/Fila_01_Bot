import json
import os

class Comptroller:
    """
    CONTRALOR V7.9 (FIX Sincronía y Atributo)
    Auditor con capacidad de persecución de precio (Trailing Stop) post-TP2.
    """
    def __init__(self, config, order_manager, financials, logger):
        self.cfg = config
        self.om = order_manager
        self.fin = financials
        self.log = logger
        self.positions = {}
        self._cargar_estado()

    # [FIX CRÍTICO 1]: Implementación del método faltante para el Shooter/Supervisor
    def get_open_positions_count(self):
        """Retorna el número de posiciones activas."""
        return len(self.positions)
    # -------------------------------------------------------------------

    def aceptar_custodia(self, plan_confirmado):
        """Recibe el paquete VALIDADO del Gestor."""
        pid = plan_confirmado['id']
        self.positions[pid] = {
            'data': plan_confirmado,
            'be_active': False,         # Break Even Base
            'trailing_active': False,   # Trailing Avanzado
            'tp_idx': 0,
            'pnl_acumulado': 0.0
        }
        self._guardar_estado()
        self.log.log_operational("CONTRALOR", f"Custodia aceptada: {pid[:8]}")

    def auditar_posiciones(self, current_price):
        """Ciclo de monitoreo llamado por Main."""
        if not self.positions: return

        for pid, record in list(self.positions.items()):
            # 1. Verificación de Break Even Base (Seguridad)
            self._verificar_breakeven_base(pid, record, current_price)
            
            # 2. Verificación de Trailing Stop (Acorralamiento)
            if self.cfg.TRAILING_ENABLED:
                self._gestion_trailing_tactico(pid, record, current_price)
            
            # 3. Verificación de Take Profits (Contabilidad)
            self._verificar_tps(pid, record, current_price)

    def _verificar_breakeven_base(self, pid, record, price):
        """Mueve el SL a Entrada cuando el precio toca el Trigger (TP1 aprox)."""
        if record['be_active']: return 
        
        plan = record['data']
        entry = plan['entry_price']
        side = plan['side']
        
        # Trigger definido en Shooter (ej: 4% o nivel de TP1)
        tp_cfg = plan.get('take_profit_plan', [{}])[0]
        trigger_pct = tp_cfg.get('be_trigger') 
        
        if not trigger_pct: return

        avance = (price - entry) / entry if side == 'LONG' else (entry - price) / entry
        
        if avance >= trigger_pct:
            # Calcular precio B/E con pequeño offset para fees
            new_sl = entry * 1.002 if side == 'LONG' else entry * 0.998 
            # new_sl = self.om.conn.formatear_precio(new_sl) # Asume la función formatear_precio existe
            
            ok, new_id = self.om.mover_sl_a_be(plan, new_sl)
            
            if ok:
                record['be_active'] = True
                plan['sl_order_id'] = new_id
                plan['sl_price'] = new_sl
                self._guardar_estado()
                self.log.log_operational("CONTRALOR", f"🛡️ Posición {pid[:8]} asegurada a B/E base.")

    def _gestion_trailing_tactico(self, pid, record, price):
        """
        Lógica de Acorralamiento:
        Si Precio > TP2 -> Mueve el SL persiguiendo al precio.
        Nunca retrocede el SL (Solo sube en Long, Solo baja en Short).
        """
        plan = record['data']
        tps = plan.get('take_profit_plan', [])
        
        # Validar que exista TP2 para activar
        idx_trigger = self.cfg.TRAILING_ACTIVATION_TP_IDX
        if len(tps) <= idx_trigger: return

        tp_trigger_price = tps[idx_trigger]['price']
        side = plan['side']
        current_sl = plan['sl_price']
        
        # 1. VERIFICAR ACTIVACIÓN (Precio cruzó TP2?)
        activado = False
        if side == 'LONG' and price >= tp_trigger_price: activado = True
        elif side == 'SHORT' and price <= tp_trigger_price: activado = True
        
        if not activado: return

        if not record['trailing_active']:
            record['trailing_active'] = True
            self.log.log_operational("CONTRALOR", f"⚡ TRAILING ACTIVADO para {pid[:8]} (Superó TP2)")

        # 2. CALCULAR NUEVO SL PROPUESTO (Precio - Distancia)
        dist_pct = self.cfg.TRAILING_DIST_PCT
        proposed_sl = 0.0
        
        if side == 'LONG':
            proposed_sl = price * (1 - dist_pct)
            # REGLA DE ORO: El SL solo sube.
            if proposed_sl <= current_sl: return 
            
        elif side == 'SHORT':
            proposed_sl = price * (1 + dist_pct)
            # REGLA DE ORO: El SL solo baja.
            if proposed_sl >= current_sl: return

        # Formatear precio para Binance
        # proposed_sl = self.om.conn.formatear_precio(proposed_sl) # Se asume formatear_precio existe
        
        # 3. FILTRO DE RUIDO (Evitar mover el SL por centavos insignificantes)
        diff_pct = abs(proposed_sl - current_sl) / current_sl
        if diff_pct < 0.002: return 

        # 4. EJECUTAR MOVIMIENTO
        ok, new_id = self.om.mover_sl_a_be(plan, proposed_sl)
        
        if ok:
            plan['sl_order_id'] = new_id
            plan['sl_price'] = proposed_sl
            self._guardar_estado()
            self.log.log_operational("CONTRALOR", f"⛓️ Trailing Update: SL movido a {proposed_sl} (Acorralando)")

    def _verificar_tps(self, pid, record, price):
        plan = record['data']
        tps = plan.get('take_profit_plan', [])
        idx = record['tp_idx']
        
        if idx < len(tps):
            tp_cfg = tps[idx]
            target = tp_cfg['price']
            side = plan['side']
            
            # Detectar cruce
            hit = (side == 'LONG' and price >= target) or (side == 'SHORT' and price <= target)
            
            if hit:
                # [FIX SINCRONÍA]: Usar la cantidad absoluta (qty) que viene del Shooter
                tp_qty_realized = tp_cfg['qty'] 
                realized = (target - plan['entry_price']) * tp_qty_realized
                if side == 'SHORT': realized *= -1 
                
                self.fin.registrar_pnl(abs(realized))
                self.log.log_operational("CONTRALOR", f"💰 TP #{idx+1} Alcanzado: ${abs(realized):.2f}")
                
                record['tp_idx'] += 1
                
                # Si es el último TP, cerramos el registro contable
                if record['tp_idx'] >= len(tps):
                    self.log.log_operational("CONTRALOR", f"🏆 Operación {pid[:8]} Completada (Target Final).")
                    del self.positions[pid] 
                else:
                    # Reducimos cantidad teórica restante
                    plan['qty'] = plan['qty'] - tp_qty_realized
                
                self._guardar_estado()

    def _cargar_estado(self):
        if os.path.exists(self.cfg.FILE_STATE):
            try:
                with open(self.cfg.FILE_STATE, 'r') as f: self.positions = json.load(f)
            except: self.positions = {}
    
    def _guardar_estado(self):
        try:
            with open(self.cfg.FILE_STATE, 'w') as f: json.dump(self.positions, f, indent=4)
        except: pass