import uuid
import time

class Shooter:
    def __init__(self, config, financials, order_manager, comptroller, logger):
        self.cfg = config
        self.fin = financials
        self.om = order_manager
        self.comp = comptroller
        self.log = logger

    def ejecutar_senal(self, senal):
        mode = senal['mode']
        side = senal['side']
        price = senal['price']
        
        # 1. Validaciones de Posición
        if len(self.comp.positions) >= self.cfg.MAX_OPEN_POSITIONS:
            return "⛔ Max Posiciones."
        
        for p in self.comp.positions.values():
            if p['data']['mode'] == mode and p['data']['side'] == side:
                return f"⛔ Duplicado {mode} {side}."

        # 2. BLOQUEO DE SEGURIDAD (SNIPER PROTECTION)
        # Si la señal NO es Sniper, verificar si hay Sniper en riesgo
        if mode != 'SNIPER_FVG':
            for pid, pos in self.comp.positions.items():
                if pos['data']['mode'] == 'SNIPER_FVG' and not pos.get('be_active', False):
                    return f"⛔ Bloqueado por Sniper activo sin B/E."

        # 3. Capital
        ok, msg = self.fin.puedo_operar()
        if not ok and mode != 'MANUAL': return msg

        # 4. Configuración
        mode_cfg = self.cfg.ShooterConfig.MODES.get(mode, self.cfg.ShooterConfig.MODES['MANUAL'])
        capital = self.fin.obtener_capital_total()
        
        wallet_pct = mode_cfg['wallet_pct']
        margin = capital * wallet_pct
        
        # Precio de Entrada (Market vs Limit)
        offset = mode_cfg.get('entry_offset_pct', 0.0)
        entry_price = price * (1 - offset) if side == 'LONG' else price * (1 + offset)
        entry_price = self.om.formatear_precio(entry_price)
        
        qty = round((margin * self.cfg.LEVERAGE) / entry_price, 3)
        
        if qty <= 0: return "⛔ Cantidad 0."

        # 5. Stop Loss & TP
        sl_ref = senal.get('sl_ref', 0.0)
        if sl_ref != 0.0:
            sl_price = sl_ref
        else:
            pct = mode_cfg['stop_loss_pct']
            sl_price = entry_price * (1 - pct) if side == 'LONG' else entry_price * (1 + pct)
        
        sl_price = self.om.formatear_precio(sl_price)
        
        # TP Fijo del Config
        tp_pct = mode_cfg.get('take_profit_pct', 0.06)
        tp_final = entry_price * (1 + tp_pct) if side == 'LONG' else entry_price * (1 - tp_pct)
        tps = [self.om.formatear_precio(tp_final)]

        # 6. Ejecutar
        plan = {
            'id': str(uuid.uuid4())[:8].upper(),
            'side': side, 'mode': mode, 'qty': qty,
            'sl_price': sl_price, 'tps': tps,
            'leverage': self.cfg.LEVERAGE, 'timestamp': time.time(),
            'entry_price': entry_price
        }
        
        ok, res = self.om.ejecutar_estrategia(plan)
        if ok:
            self.comp.registrar_posicion(res)
            return f"✅ ORDEN {res['id']} ({mode}) Qty:{qty} @ {entry_price}"
        return f"❌ Error: {res}"