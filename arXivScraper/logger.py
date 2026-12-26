import logging
def get_logger():
    logger = logging.getLogger("arXiv")
    if logger.handlers:
        return logger
    
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "[%(levelname)s %(asctime)s - %(message)s]"
    )
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)

    logger.addHandler(handler)
    return logger
