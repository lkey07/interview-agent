import logging
from datetime import datetime
from typing import ClassVar


class CleanConsoleFormatter(logging.Formatter):
    
    # ANSI Color codes
    COLORS: ClassVar[dict[int, str]] = {
        logging.DEBUG: "\033[36m",     # Cyan
        logging.INFO: "\033[32m",      # Green
        logging.WARNING: "\033[33m",   # Yellow
        logging.ERROR: "\033[31m",     # Red
        logging.CRITICAL: "\033[41m",  # Red Background
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelno, self.RESET)
        timestamp = datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
        
        header = f"{self.RESET}[{timestamp}] {color}{record.levelname:<7}{self.RESET} [{record.module}:{record.funcName}:{record.lineno}]"
        message = f"{header} -> {record.getMessage()}"

        if record.exc_info:
            message += f"\n{self.formatException(record.exc_info)}"

        return message


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(CleanConsoleFormatter())
        logger.addHandler(handler)

    return logger