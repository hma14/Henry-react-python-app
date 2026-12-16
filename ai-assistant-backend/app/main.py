from typing import Any

from pydantic import BaseModel, Field

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import MetaData, Table, inspect, select
from sqlalchemy.exc import SQLAlchemyError

from .config import settings
from .database import engine, check_database_connection
from .services.historical import get_analytics, get_catalog, get_draws
from .services.assistant import ask_assistant
from .services.verification import verify_analysis
from .services.advanced import get_temperature, get_distribution, get_relationships
from .services.advanced_verification import verify_advanced

app = FastAPI(
    title="LottoTry AI Assistant API",
    description="Read-only API for verified LottoTry historical lottery data and advanced descriptive analytics.",
    version="0.4.0",
)

app.add_middleware(
    CORSMiddleware,
    #allow_origins=settings.allowed_origins,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",        
        "http://ep.lottotry.com:5001",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def _get_table(table_name: str) -> Table:
    try:
        return Table(table_name, MetaData(), schema=settings.db_schema, autoload_with=engine)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=404, detail=f"Table {settings.db_schema}.{table_name} was not found or could not be read.") from exc


def _column_name(table: Table, expected: str) -> str | None:
    for name in table.c.keys():
        if name.lower() == expected.lower():
            return name
    return None


def _coerce_for_column(column: Any, value: str) -> Any:
    try:
        python_type = column.type.python_type
        if python_type is int:
            return int(value)
    except (AttributeError, NotImplementedError, ValueError):
        pass
    return value


@app.get("/")
def root():
    return {"name": "LottoTry AI Assistant API", "docs": "/docs", "status": "running"}


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "lottotry-ai-backend"}


@app.get("/api/database/test")
def database_test():
    try:
        check_database_connection()
        return {"connected": True, "server": settings.db_server, "database": settings.db_database}
    except Exception as exc:
        raise HTTPException(status_code=503, detail={
            "connected": False,
            "message": "Could not connect to SQL Server. Check backend terminal output and .env settings.",
            "error_type": type(exc).__name__,
        }) from exc


@app.get("/api/database/schema")
def database_schema():
    try:
        inspector = inspect(engine)
        tables = []
        for table_name in inspector.get_table_names(schema=settings.db_schema):
            columns = inspector.get_columns(table_name, schema=settings.db_schema)
            foreign_keys = inspector.get_foreign_keys(table_name, schema=settings.db_schema)
            tables.append({
                "table": table_name,
                "columns": [
                    {"name": col["name"], "type": str(col["type"]), "nullable": col.get("nullable", True)}
                    for col in columns
                ],
                "foreign_keys": [
                    {
                        "columns": fk.get("constrained_columns", []),
                        "referred_table": fk.get("referred_table"),
                        "referred_columns": fk.get("referred_columns", []),
                    }
                    for fk in foreign_keys
                ],
            })
        return {"schema": settings.db_schema, "tables": tables, "table_count": len(tables)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Schema inspection failed: {type(exc).__name__}") from exc


@app.get("/api/lotteries")
def get_lotteries():
    table = _get_table("LottoTypes")
    preferred = ["Id", "LottoName", "DrawNumber", "DrawDate", "NumberRange"]
    selected = [table.c[name] for wanted in preferred if (name := _column_name(table, wanted))]
    if not selected:
        raise HTTPException(status_code=500, detail="LottoTypes exists, but none of the expected metadata columns were found.")
    try:
        with engine.connect() as connection:
            rows = connection.execute(select(*selected)).mappings().all()
        return {"count": len(rows), "lotteries": [dict(row) for row in rows]}
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Could not read LottoTypes.") from exc


@app.get("/api/lotteries/catalog")
def lottery_catalog():
    """Allow-listed historical draw tables found in the uploaded dbo schema."""
    return {"count": len(get_catalog()), "lotteries": get_catalog()}


@app.get("/api/lotteries/{lottery_key}/draws")
def historical_draws(
    lottery_key: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    return get_draws(lottery_key, limit=limit, offset=offset)


@app.get("/api/lotteries/{lottery_key}/verify")
def verify_lottery_analysis(
    lottery_key: str,
    last_n: int = Query(default=100, ge=1, le=5000),
):
    """Independently recalculate and verify historical main-number frequencies."""
    return verify_analysis(lottery_key, last_n=last_n)


@app.get("/api/lotteries/{lottery_key}/temperature")
def lottery_temperature(lottery_key: str, last_n: int = Query(default=100, ge=1, le=5000)):
    analysis = get_temperature(lottery_key, last_n)
    verification = verify_advanced(lottery_key, last_n, "temperature", analysis=analysis)
    if not verification["verified"]:
        raise HTTPException(status_code=409, detail={"message": "Temperature analysis failed verification.", "verification": verification})
    return {"analysis": analysis, "verification": verification}


@app.get("/api/lotteries/{lottery_key}/distribution")
def lottery_distribution(lottery_key: str, last_n: int = Query(default=100, ge=1, le=5000)):
    analysis = get_distribution(lottery_key, last_n)
    verification = verify_advanced(lottery_key, last_n, "distribution", analysis=analysis)
    if not verification["verified"]:
        raise HTTPException(status_code=409, detail={"message": "Distribution analysis failed verification.", "verification": verification})
    return {"analysis": analysis, "verification": verification}


@app.get("/api/lotteries/{lottery_key}/relationships")
def lottery_relationships(
    lottery_key: str,
    last_n: int = Query(default=100, ge=1, le=5000),
    top_k: int = Query(default=20, ge=1, le=100),
):
    analysis = get_relationships(lottery_key, last_n, top_k)
    verification = verify_advanced(lottery_key, last_n, "relationships", top_k, analysis)
    if not verification["verified"]:
        raise HTTPException(status_code=409, detail={"message": "Relationship analysis failed verification.", "verification": verification})
    return {"analysis": analysis, "verification": verification}


@app.get("/api/lotteries/{lottery_key}/analytics")
def lottery_analytics(
    lottery_key: str,
    last_n: int = Query(default=100, ge=1, le=5000),
):
    return get_analytics(lottery_key, last_n=last_n)


@app.get("/api/lotteries/{lottery_id}/numbers")
def get_lottery_numbers(
    lottery_id: str,
    limit: int = Query(default=100, ge=1, le=500),
):
    table = _get_table("Numbers")
    fk_name = _column_name(table, "LottoTypeId")
    if not fk_name:
        raise HTTPException(status_code=500, detail="Numbers table does not contain the expected LottoTypeId column.")
    id_name = _column_name(table, "Id")
    value_name = _column_name(table, "Value")
    order_column = table.c[value_name] if value_name else (table.c[id_name] if id_name else list(table.c)[0])
    try:
        typed_id = _coerce_for_column(table.c[fk_name], lottery_id)
        statement = select(table).where(table.c[fk_name] == typed_id).order_by(order_column).limit(limit)
        with engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        return {"lotto_id": lottery_id, "count": len(rows), "limit": limit, "rows": [dict(row) for row in rows]}
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Could not read Numbers for this lottery.") from exc


class ChatMessage(BaseModel):
    role: str
    content: str


class AssistantChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=8)
    lottery_key: str = "bc49"
    last_n: int = Field(default=100, ge=1, le=5000)


@app.post("/api/assistant/chat")
def assistant_chat(request: AssistantChatRequest):
    """Ask DeepSeek a question; database access is limited to read-only allow-listed tools."""
    available = {item["key"] for item in get_catalog()}
    lottery_key = request.lottery_key.lower()
    if lottery_key not in available:
        raise HTTPException(status_code=400, detail=f"Unsupported lottery. Available: {', '.join(sorted(available))}")
    history = [item.model_dump() for item in request.history]
    return ask_assistant(request.message, history, lottery_key, request.last_n)
