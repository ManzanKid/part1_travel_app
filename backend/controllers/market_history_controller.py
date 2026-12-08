"""Operations for importing and reading immutable Yahoo daily datasets."""

from models.market_data import validate_symbol
from services.market_history_service import get_historical_data, load_historical_data


def get_history(symbol="AAPL", dataset_id=None, db_path=None):
    return get_historical_data(validate_symbol(symbol), dataset_id=dataset_id, db_path=db_path)


def load_history(symbol, start_date=None, end_date=None, refresh=False, db_path=None, **kwargs):
    return load_historical_data(
        validate_symbol(symbol),
        start_date=start_date,
        end_date=end_date,
        refresh=refresh,
        db_path=db_path,
        **kwargs,
    )
