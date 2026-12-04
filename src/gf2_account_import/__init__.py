"""Local CSV-only account import entry points. No capture or GUI integration."""
from .account_import_session import read_account_session
from .backup_preflight import check_backup, exit_code
__version__ = "1.6.0"
__all__ = ["read_account_session", "check_backup", "exit_code"]
