import asyncio
from contextlib import asynccontextmanager
from datetime import date
from typing import Optional

from fastapi import FastAPI, HTTPException, Path as PathParameter, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from pydantic import Field
from config import geoapify_config_status
from controllers.hotel_discovery_controller import discover_hotels

from models.database import initialize_database
from controllers.database_controller import (
    search_hotels,
    get_users,
    get_booking_history,
    create_booking,
    cancel_booking,
    delete_booking,
    save_api_hotel,
    get_saved_hotels,
    remove_saved_hotel,
    is_hotel_saved,
)
from controllers.geoapify_controller import (
    lookup_postcode,
    ZipNotFoundError,
    GeoapifyRequestError,
    GeoapifyConfigurationError,
      InvalidZipError,
)
from controllers.hotel_rag_controller import (
    ask_saved_hotels,
    RagError,
    RagConfigurationError,
    LLMRateLimitError,
    LLMProviderError,
    LLMInvalidResponseError,
    SQLRejectedError,
)
from controllers.pausepath_controller import (
    PausePathRecommendationError,
    create_session as create_pausepath_session,
    delete_all_history as delete_pausepath_history,
    delete_conversation as delete_pausepath_conversation,
    delete_session as delete_pausepath_session,
    get_history as get_pausepath_history,
    get_preferences as get_pausepath_preferences,
    recommend_skill as recommend_pausepath_skill,
    save_conversation as save_pausepath_conversation,
    set_simpler_view as set_pausepath_simpler_view,
)
from controllers.market_controller import (
    candles as get_market_candles,
    list_symbols as list_market_symbols,
    observations as get_market_observations,
    replay as get_market_replay,
    summary as get_market_summary,
)
from controllers.market_history_controller import (
    get_history as get_market_history,
    load_history as load_market_history,
)
from controllers.market_indicator_controller import indicators as get_market_indicators
from controllers.market_backtest_controller import (
    get_backtest as get_market_backtest,
    run_backtest as run_market_backtest,
)
from models.market_history import HistoricalDataError, HistoricalProviderUnavailable
from models.market_data import validate_symbol as validate_market_symbol
from services.market_stream_service import market_stream


initialize_database()


@asynccontextmanager
async def lifespan(_app):
    await market_stream.start()
    try:
        yield
    finally:
        await market_stream.stop()


app = FastAPI(title="Expedia Lite, PausePath, and Market Workstation", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class BookingCreate(BaseModel):
    user_id: str
    trip_id: str


class SavedHotelCreate(BaseModel):
    hotel: dict
    postcode: str
    location: dict


class HotelQuestion(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


class PausePathSessionCreate(BaseModel):
    skill_id: str = Field(..., min_length=1, max_length=20)
    started_at: str = Field(..., min_length=1, max_length=50)
    finished_at: str = Field(..., min_length=1, max_length=50)
    duration_ms: int = Field(..., ge=0, le=3_600_000)
    status: str = Field(..., min_length=1, max_length=20)


class PausePathScenario(BaseModel):
    scenario: str = Field(..., min_length=1, max_length=160)
    personalization_consent: bool = False


class PausePathConversationCreate(BaseModel):
    scenario: str = Field(..., min_length=1, max_length=160)
    skill_id: str = Field(..., min_length=1, max_length=20)


class PausePathPreferenceUpdate(BaseModel):
    simpler_view: bool


class MarketHistoryLoad(BaseModel):
    symbol: str = "AAPL"
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    refresh: bool = False


class MarketBacktestRequest(BaseModel):
    symbol: str
    dataset_id: str = Field(..., min_length=32, max_length=128)
    start_date: date
    end_date: date
    initial_cash_cents: int = Field(default=1_000_000, gt=0, le=1_000_000_000_000)
    commission_bps: int = Field(default=0, ge=0, le=10_000)
    slippage_bps: int = Field(default=0, ge=0, le=9_999)


@app.get("/")
def root():
    return {"message": "Expedia Lite Part 2 API is running"}


@app.get("/api/search")
def api_search(hotel_name: str = Query(..., min_length=1)):
    results = search_hotels(hotel_name)

    return {
        "query": hotel_name,
        "count": len(results),
        "results": results,
    }


@app.get("/api/users")
def api_users():
    return {"users": get_users()}


@app.get("/api/bookings")
def api_booking_history(user_id: str = Query(..., min_length=1)):
    bookings = get_booking_history(user_id)

    return {
        "user_id": user_id,
        "count": len(bookings),
        "bookings": bookings,
    }


@app.post("/api/bookings")
def api_create_booking(booking: BookingCreate):
    try:
        return create_booking(
            booking.user_id,
            booking.trip_id,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.patch("/api/bookings/{booking_id}/cancel")
def api_cancel_booking(booking_id: str):
    try:
        return cancel_booking(booking_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


@app.delete("/api/bookings/{booking_id}")
def api_delete_booking(booking_id: str):
    try:
        return delete_booking(booking_id)
    except ValueError as error:
          raise HTTPException(status_code=404, detail=str(error))


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "geoapify": geoapify_config_status()
    }


@app.get("/api/market/symbols")
def api_market_symbols():
    return list_market_symbols()


@app.get("/api/market/candles")
def api_market_candles(
    symbol: str = Query("AAPL", min_length=1, max_length=12),
    limit: int = Query(500, ge=1, le=1000),
):
    try:
        return get_market_candles(symbol, limit)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.get("/api/market/observations")
def api_market_observations(
    symbol: str = Query("AAPL", min_length=1, max_length=12),
    limit: int = Query(200, ge=1, le=1000),
):
    try:
        return get_market_observations(symbol, limit)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.get("/api/market/replay")
def api_market_replay(
    symbol: str = Query("AAPL", min_length=1, max_length=12),
    limit: int = Query(500, ge=1, le=2000),
):
    try:
        return get_market_replay(symbol, limit)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.get("/api/market/summary")
def api_market_summary(symbol: str = Query("AAPL", min_length=1, max_length=12)):
    try:
        return get_market_summary(symbol)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.get("/api/market/history")
def api_market_history(
    symbol: str = Query("AAPL", min_length=1, max_length=12),
    dataset_id: Optional[str] = Query(None, min_length=32, max_length=128),
):
    try:
        return get_market_history(symbol, dataset_id=dataset_id)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.post("/api/market/history/load")
async def api_load_market_history(request: MarketHistoryLoad):
    try:
        return await asyncio.to_thread(
            load_market_history,
            request.symbol,
            request.start_date,
            request.end_date,
            request.refresh,
        )
    except (HistoricalDataError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except HistoricalProviderUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@app.get("/api/market/indicators")
def api_market_indicators(
    symbol: str = Query("AAPL", min_length=1, max_length=12),
    timeframe: str = Query("1m", min_length=2, max_length=2),
    dataset_id: Optional[str] = Query(None, min_length=32, max_length=128),
    limit: int = Query(1000, ge=1, le=1000),
):
    try:
        return get_market_indicators(symbol, timeframe, dataset_id, limit)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.post("/api/market/backtest")
def api_run_market_backtest(request: MarketBacktestRequest):
    try:
        return run_market_backtest(
            request.symbol,
            request.dataset_id,
            request.start_date.isoformat(),
            request.end_date.isoformat(),
            initial_cash_cents=request.initial_cash_cents,
            commission_bps=request.commission_bps,
            slippage_bps=request.slippage_bps,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.get("/api/market/backtests/{backtest_id}")
def api_get_market_backtest(
    backtest_id: str = PathParameter(..., min_length=32, max_length=128),
):
    result = get_market_backtest(backtest_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Paper backtest was not found.")
    return result


@app.get("/api/market/status")
def api_market_status(symbol: str = Query("AAPL", min_length=1, max_length=12)):
    try:
        symbol = validate_market_symbol(symbol)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    return {"symbol": symbol, **market_stream.status_payload(symbol)}


@app.websocket("/ws/market")
async def websocket_market(websocket: WebSocket):
    requested_symbol = websocket.query_params.get("symbol", "AAPL")
    try:
        symbol = validate_market_symbol(requested_symbol)
    except ValueError as error:
        await websocket.accept()
        await websocket.send_json({"type": "error", "message": str(error)})
        await websocket.close(code=1008)
        return

    await websocket.accept()
    queue = await market_stream.subscribe(symbol)
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                event = {"type": "status", "symbol": symbol, **market_stream.status_payload(symbol)}
            await websocket.send_json(event)
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
    finally:
        market_stream.unsubscribe(symbol, queue)


@app.get("/api/local/hotels")
def api_saved_hotels(postcode: str = Query(..., min_length=5, max_length=5)):
    if not postcode.isdigit():
        raise HTTPException(status_code=422, detail="Enter a valid five-digit U.S. ZIP code.")
    hotels = get_saved_hotels(postcode)
    if hotels:
        first = hotels[0]
        location = {"postcode": postcode, "locality": first["locality"], "country_code": first["country_code"], "latitude": first["location_latitude"], "longitude": first["location_longitude"]}
    else:
        location = None
    return {"location": location, "count": len(hotels), "hotels": hotels}


@app.post("/api/local/hotels")
def api_save_hotel(payload: SavedHotelCreate):
    try:
        saved = save_api_hotel(payload.hotel, payload.postcode, payload.location)
        return saved
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.delete("/api/local/hotels/{hotel_id}")
def api_remove_hotel(hotel_id: str):
    try:
        return remove_saved_hotel(hotel_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None


@app.get("/api/local/hotels/{hotel_id}/saved")
def api_hotel_saved(hotel_id: str):
    return {"saved": is_hotel_saved(hotel_id)}


@app.post("/api/chatbot/ask")
def api_ask_saved_hotels(payload: HotelQuestion):
    try:
        return ask_saved_hotels(payload.question)
    except RagConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except LLMRateLimitError as error:
        raise HTTPException(status_code=429, detail=str(error)) from None
    except (LLMProviderError, LLMInvalidResponseError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from None
    except SQLRejectedError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except RagError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None


@app.post("/api/pausepath/sessions")
def api_create_pausepath_session(payload: PausePathSessionCreate):
    try:
        return create_pausepath_session(payload.dict())
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.delete("/api/pausepath/sessions/{session_id}")
def api_delete_pausepath_session(session_id: str):
    try:
        return delete_pausepath_session(session_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None


@app.post("/api/pausepath/conversations")
def api_save_pausepath_conversation(payload: PausePathConversationCreate):
    try:
        return save_pausepath_conversation(payload.scenario, payload.skill_id)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.delete("/api/pausepath/conversations/{thread_id}")
def api_delete_pausepath_conversation(thread_id: str):
    try:
        return delete_pausepath_conversation(thread_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None


@app.get("/api/pausepath/history")
def api_pausepath_history():
    return get_pausepath_history()


@app.delete("/api/pausepath/history")
def api_delete_pausepath_history():
    return delete_pausepath_history()


@app.get("/api/pausepath/preferences")
def api_pausepath_preferences():
    return get_pausepath_preferences()


@app.put("/api/pausepath/preferences")
def api_set_pausepath_preferences(payload: PausePathPreferenceUpdate):
    return set_pausepath_simpler_view(payload.simpler_view)


@app.post("/api/pausepath/recommend")
def api_pausepath_recommend(payload: PausePathScenario):
    try:
        return recommend_pausepath_skill(
            payload.scenario,
            personalization_consent=payload.personalization_consent,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except PausePathRecommendationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@app.get("/api/demo/zip-location")
def demo_zip_location():
    try:
        return lookup_postcode("16802")

    except GeoapifyConfigurationError:
        raise HTTPException(
            status_code=503,
            detail="Location lookup is not configured"
        ) from None

    except ZipNotFoundError:
     raise HTTPException(
            status_code=404,
            detail="ZIP code 16802 could not be resolved"
        ) from None

    except GeoapifyRequestError:
        raise HTTPException(
            status_code=502,
            detail="Location lookup service is unavailable"
        ) from None
    
@app.get("/api/discovery/hotels")
def discover_nearby_hotels(postcode: str):
    try:
        return discover_hotels(postcode)

    except InvalidZipError:
        raise HTTPException(
            status_code=422,
            detail="Enter a valid five-digit U.S. ZIP code."
        ) from None

    except ZipNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="The requested U.S. ZIP code could not be resolved."
        ) from None

    except GeoapifyConfigurationError:
        raise HTTPException(
            status_code=503,
            detail="Hotel discovery is not configured."
        ) from None

    except GeoapifyRequestError:
        raise HTTPException(
            status_code=502,
            detail="Hotel discovery service is unavailable."
        ) from None
