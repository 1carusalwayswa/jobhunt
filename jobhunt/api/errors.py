from fastapi.responses import JSONResponse

LLM_NOT_CONFIGURED = "LLM not configured — set your API key in Settings"


def llm_not_configured() -> JSONResponse:
    return JSONResponse(status_code=400, content={"error": LLM_NOT_CONFIGURED})
