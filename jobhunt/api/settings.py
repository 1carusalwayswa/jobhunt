from fastapi import APIRouter, Request

router = APIRouter(tags=["settings"])


@router.get("")
def get_settings(request: Request):
    config = request.app.state.config
    return {
        "llm": {
            "provider": config.get("llm.provider"),
            "api_key": _mask_key(config.get("llm.api_key")),
            "claude_url": config.get("llm.claude_url"),
            "ollama_url": config.get("llm.ollama_url"),
            "models": {
                "scoring": config.get("llm.models.scoring"),
                "generation": config.get("llm.models.generation"),
            },
        },
        "server": {"port": config.get("server.port")},
        "scanner": {
            "auto_scan": config.get("scanner.auto_scan"),
            "interval_hours": config.get("scanner.interval_hours"),
        },
    }


@router.put("")
def update_settings(request: Request, body: dict):
    config = request.app.state.config
    for section, values in body.items():
        if isinstance(values, dict):
            for k, v in values.items():
                config.set(f"{section}.{k}", v)
        else:
            config.set(section, values)
    config.save()
    return {"status": "ok"}


@router.post("/test-connection")
async def test_connection(request: Request):
    from jobhunt.llm import get_provider
    config = request.app.state.config
    try:
        provider = get_provider(config)
    except ValueError as e:
        return {"connected": False, "error": str(e)}
    ok = await provider.test_connection()
    return {"connected": ok}


def _mask_key(key: str | None) -> str | None:
    if not key or len(key) < 8:
        return key
    return key[:4] + "..." + key[-4:]
