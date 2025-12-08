import os
from dotenv import load_dotenv

# Cargar variables de entorno desde el archivo .env
load_dotenv()

class Config:
    """
    Configuración Sentinel AI Pro V7.1 (Architecture V3 Multi-Modo + Compatibilidad).
    """
    
    # ==========================================
    # 1. CREDENCIALES Y RED
    # ==========================================
    API_KEY = os.getenv('BINANCE_API_KEY', '')
    API_SECRET = os.getenv('BINANCE_API_SECRET', '')
    TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN', '')
    TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '')
    
    # Configuración de Red
    REQUEST_TIMEOUT = 20    
    MAX_RETRIES = 3         
    SYNC_CYCLE_FAST = 1     
    SYNC_CYCLE_SLOW = 10    
    SYNC_CYCLE_SCAN = 300   # [RESTAURADO] Ciclo de Escáner FVG (5 min)
    
    # ==========================================
    # 2. CONFIGURACIÓN GENERAL
    # ==========================================
    MODE = 'TESTNET'        
    SYMBOL = 'AAVEUSDT'     
    LEVERAGE = 5            
    LOG_LEVEL = 'INFO'      

    # ==========================================
    # 3. PERFIL DE TRADING
    # ==========================================
    TRADING_MODE = 'SECURE' 

    PROFILES = {
        'SECURE': {
            'risk_per_trade': 0.01,     
            'sl_buffer': 0.003,         
            'max_vwap_dist': 1.5,       
            'tp_logic': 'INSTITUCIONAL' 
        },
        'AGGRESSIVE': {
            'risk_per_trade': 0.02,     
            'sl_buffer': 0.0,           
            'max_vwap_dist': 3.0,       
            'tp_logic': 'RUNNER'        
        }
    }

    # ==========================================
    # 4. GESTIÓN DE CAPITAL
    # ==========================================
    USE_FIXED_CAPITAL = True
    FIXED_CAPITAL_AMOUNT = 1000.0 
    ENABLE_COMPOUND_INTEREST = True  
    
    MAX_DAILY_LOSS_PCT = 0.05   
    MAX_OPEN_POSITIONS = 2      # [Swing + Intradía]

    # [COMPATIBILIDAD V6]
    # Mantenemos esta clase para que OrderManager antiguo no se rompa totalmente
    class ShooterConfig:
        # Definimos splits por defecto para evitar crash
        TP_SPLIT = [0.60, 0.40] 

    # ==========================================
    # 6. RUTAS DEL SISTEMA
    # ==========================================
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    
    LOGS_DIR = os.path.join(BASE_DIR, 'logs')
    DATA_DIR = os.path.join(LOGS_DIR, 'data_lab')      
    BITACORA_DIR = os.path.join(LOGS_DIR, 'bitacoras') 
    
    # [FIX] Alias para compatibilidad con SystemLogger V6
    LOG_PATH = BITACORA_DIR
    
    FILE_STATE = os.path.join(BITACORA_DIR, 'bot_state.json')
    FILE_METRICS = os.path.join(BITACORA_DIR, 'metrics_history.csv')
    FILE_WALLET = os.path.join(BITACORA_DIR, 'virtual_wallet.json')
    FILE_ORDERS = os.path.join(BITACORA_DIR, 'orders_positions.csv')
    FILE_ERRORS = os.path.join(BITACORA_DIR, 'system_errors.csv')
    FILE_ACTIVITY = os.path.join(BITACORA_DIR, 'bot_activity.log')

    # ==========================================
    # 7. ACCESOS DINÁMICOS
    # ==========================================
    @property
    def ACTIVE_PROFILE(self):
        return self.PROFILES[self.TRADING_MODE]

    @staticmethod
    def ensure_directories():
        dirs = [Config.LOGS_DIR, Config.DATA_DIR, Config.BITACORA_DIR]
        for d in dirs:
            if not os.path.exists(d): os.makedirs(d)

Config.ensure_directories()