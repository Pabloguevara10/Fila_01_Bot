import os
import datetime
from collections import deque

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.layout import Layout
    from rich.text import Text
    from rich import box
    RICH_AVAILABLE = True
except ImportError:
    # Modo Fallback si Rich no está instalado
    RICH_AVAILABLE = False

class Dashboard:
    """
    DASHBOARD V3.3 (Visualización Optimizada para Operador)
    Implementa logs de sistema, PnL diario y lógica de color ADX.
    """
    def __init__(self):
        # [RESPETO] Máximo de 4 líneas para logs del sistema
        self.logs = deque(maxlen=4) 
        if RICH_AVAILABLE:
            self.console = Console()
        
    def add_log(self, message):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.logs.append(f"[{ts}] {message}")
        # Mostrar el mensaje en consola también para feedback inmediato
        if RICH_AVAILABLE:
            self.console.print(f"[bold blue]LOG[/bold blue]: {self.logs[-1]}", style="dim")


    def render(self, ctx):
        if RICH_AVAILABLE:
            self._render_rich(ctx)
        else:
            self._render_basic(ctx)

    def _render_rich(self, ctx):
        # Limpiar y re-renderizar para el modo Rich
        os.system('cls' if os.name == 'nt' else 'clear') 
        
        # 1. HEADER: CONEXIONES Y CUENTA
        grid_header = Table.grid(expand=True)
        grid_header.add_column(justify="left", ratio=1)
        grid_header.add_column(justify="center", ratio=1)
        grid_header.add_column(justify="right", ratio=1)
        
        bin_color = "green" if ctx.get('conn_binance') else "red"
        tel_color = "green" if ctx.get('conn_telegram') else "red"
        status_txt = f"[bold]BINANCE:[/bold] [{bin_color}]●[/{bin_color}]  [bold]TELEGRAM:[/bold] [{tel_color}]●[/{tel_color}]"
        
        price_txt = f"[bold yellow]PRECIO: ${ctx['price']:,.2f}[/bold yellow]"
        bal_txt = f"[bold green]CAPITAL: ${ctx['balance']:,.2f}[/bold green]"

        # [AJUSTE: PnL Diario]
        daily_pnl = ctx.get('daily_pnl', 0.0)
        pnl_color = "green" if daily_pnl >= 0 else "red"
        pnl_prefix = "+" if daily_pnl >= 0 else ""
        pnl_txt = f"[bold {pnl_color}]PnL HOY: {pnl_prefix}${daily_pnl:.2f}[/bold {pnl_color}]"
        
        grid_header.add_row(status_txt, price_txt, Text.assemble(bal_txt, " | ", pnl_txt))
        
        self.console.print(Panel(grid_header, style="blue", title="🤖 SENTINEL AI PRO - COMMAND CENTER", box=box.DOUBLE_EDGE))

        # 2. GRID DE INDICADORES (1m - 1d)
        tfs = ['1m', '3m', '5m', '15m', '30m', '1h', '4h', '1d']
        
        # [AJUSTE: BORDES GRUESOS/FINOS] Usamos box.SIMPLE que se adapta bien al diseño de terminal.
        table_market = Table(title="📊 ESCÁNER MULTI-TIMEFRAME", box=box.SIMPLE, expand=True) 
        
        table_market.add_column("INDICADOR", style="cyan bold")
        for tf in tfs: table_market.add_column(tf, justify="center")
        
        mkt = ctx.get('market_data', {})
        
        # Función de recuperación segura y lógica de color
        def get_safe_metric(tf, metric, fmt, color_logic=None):
            tf_data = mkt.get(tf)
            if tf_data is None: return "-"
            
            val = tf_data.get(metric, 0)
            
            color = 'white' # Default color
            
            if color_logic == 'RSI':
                color = "red" if val > 70 else "green" if val < 30 else "white"
            elif color_logic == 'MACD':
                color = "green" if val > 0 else "red"
            elif color_logic == 'BB_DIST':
                color = tf_data.get('BB_COLOR', 'white')
            elif color_logic == 'ADX':
                # [AJUSTE: Lógica de Color ADX]
                if val >= 75: color = "red"
                elif val >= 50: color = "orange3"
                elif val >= 25: color = "yellow"
                else: color = "white"
            
            # Formatear el valor
            if metric == 'VOL':
                txt = f"{val:,.0f}"
            elif fmt == 'f':
                txt = f"{val:.2f}"
            else:
                txt = f"{val:.1f}"
            
            return f"[{color}]{txt}[/{color}]"

        # Fila RSI
        row_rsi = ["RSI (14)"]
        for tf in tfs: row_rsi.append(get_safe_metric(tf, 'RSI', '1f', 'RSI'))
        table_market.add_row(*row_rsi)
        
        # Fila Stoch
        row_stoch = ["StochRSI"]
        for tf in tfs: row_stoch.append(get_safe_metric(tf, 'STOCH', '1f'))
        table_market.add_row(*row_stoch)
        
        # Fila MACD
        row_macd = ["MACD Hist"]
        for tf in tfs: row_macd.append(get_safe_metric(tf, 'MACD_HIST', '4f', 'MACD'))
        table_market.add_row(*row_macd)
        
        # Fila ADX (Usa la nueva lógica de color)
        row_adx = ["ADX"]
        for tf in tfs: row_adx.append(get_safe_metric(tf, 'ADX', '1f', 'ADX'))
        table_market.add_row(*row_adx)
        
        # Fila VOL
        row_vol = ["Volume"]
        for tf in tfs: row_vol.append(get_safe_metric(tf, 'VOL', '0f'))
        table_market.add_row(*row_vol)

        # Fila Bandas (Distancia $USD)
        row_bb_dist = ["BB Dist ($)"]
        for tf in tfs:
            txt = get_safe_metric(tf, 'BB_DIST_DOLLAR', '2f', 'BB_DIST')
            row_bb_dist.append(txt)
        table_market.add_row(*row_bb_dist)
        
        # Fila BB Separation ($USD)
        row_bb_sep = ["BB Sep ($)"]
        for tf in tfs: row_bb_sep.append(get_safe_metric(tf, 'BB_SEPARATION_DOLLAR', '2f'))
        table_market.add_row(*row_bb_sep)

        self.console.print(table_market)

        # 3. POSICIONES ACTIVAS
        table_pos = Table(title="🛡️ GESTIÓN DE POSICIONES", expand=True, box=box.DOUBLE_EDGE, border_style="magenta")
        table_pos.add_column("ID", width=8)
        table_pos.add_column("Estrategia")
        table_pos.add_column("Lado", justify="center")
        table_pos.add_column("Entrada")
        table_pos.add_column("Qty", style="yellow") # QTY
        table_pos.add_column("S/L (Prot)", style="red")
        table_pos.add_column("B/E (Status)", style="yellow")
        table_pos.add_column("TPs Alcanzados", style="green")
        table_pos.add_column("PNL Actual", justify="right")

        positions = ctx.get('positions', {})
        if not positions:
            table_pos.add_row("-", "SIN POSICIONES", "-", "-", "-", "-", "-", "-", "-")
        else:
            for pid, record in positions.items():
                d = record['data']
                curr_pnl = (ctx['price'] - d['entry_price']) * d['qty']
                if d['side'] == 'SHORT': curr_pnl *= -1
                
                be_txt = "🔒 ACTIVO" if record.get('be_active') else "INACTIVO"
                if record.get('trailing_active'): be_txt = "⛓️ TRAILING"
                
                tps_hit = record.get('tp_idx', 0)
                total_tps = len(d.get('take_profit_plan', []))
                tp_txt = f"{tps_hit}/{total_tps}"
                
                pnl_color = "green" if curr_pnl >= 0 else "red"

                table_pos.add_row(
                    pid[:8],
                    d['strategy'],
                    d['side'],
                    f"${d['entry_price']:.2f}",
                    f"{d['qty']:.3f}", # QTY
                    f"${d.get('sl_price', 0):.2f}",
                    be_txt,
                    tp_txt,
                    f"[{pnl_color}]${curr_pnl:.2f}[/{pnl_color}]"
                )
        
        self.console.print(table_pos)

        # 4. VENTANA DE MENSAJES DEL SISTEMA
        log_content = Text()
        for log_line in self.logs:
            log_content.append(log_line + "\n")
            
        self.console.print(Panel(
            log_content, 
            title="📜 LOGS DEL SISTEMA (Últimas 4 Líneas)", 
            border_style="dim", 
            box=box.SIMPLE
        ))


    def _render_basic(self, ctx):
        os.system('cls' if os.name == 'nt' else 'clear')
        print(f"--- SENTINEL AI PRO (MODO BÁSICO) ---")
        print(f"Precio: {ctx['price']} | Capital: {ctx['balance']} | PnL Hoy: {ctx.get('daily_pnl', 0.0)}")
        print(f"Posiciones: {len(ctx['positions'])}")
        print("\n--- Logs ---")
        for line in self.logs:
            print(line)
        print("Instale 'rich' para ver el dashboard completo.")