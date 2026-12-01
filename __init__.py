from .nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

try:
    from .video_nodes import NODE_CLASS_MAPPINGS as _V_NODES, NODE_DISPLAY_NAME_MAPPINGS as _V_NAMES

    NODE_CLASS_MAPPINGS.update(_V_NODES)
    NODE_DISPLAY_NAME_MAPPINGS.update(_V_NAMES)
except Exception as e:  # pragma: no cover - very old ComfyUI without comfy_api video types
    print(f"[ComfyUI-EncryptedPNG] video nodes disabled: {e}")

WEB_DIRECTORY = "./web"

# --- HTTP routes used by the front-end (dropdown refresh + in-node preview) ---
try:
    from aiohttp import web
    from server import PromptServer

    from .encpng_core import ALL_FORMATS, DecryptError, detect_format
    from .nodes import decrypt_named_file, list_encrypted_files

    routes = PromptServer.instance.routes

    @routes.get("/encrypted_png/list")
    async def _encpng_list(request):
        kind = "video" if request.rel_url.query.get("kind") == "video" else "image"
        return web.json_response({"files": list_encrypted_files(kind)})

    @routes.post("/encrypted_png/preview")
    async def _encpng_preview(request):
        try:
            body = await request.json()
            png = decrypt_named_file(body.get("file", ""), body.get("password", ""))
        except DecryptError as e:
            return web.json_response({"error": str(e)}, status=403)
        except Exception as e:
            return web.json_response({"error": str(e)}, status=400)
        mime = ALL_FORMATS.get(detect_format(png) or "png")[2]
        return web.Response(body=png, content_type=mime,
                            headers={"Cache-Control": "no-store"})
except Exception as e:  # pragma: no cover
    print(f"[ComfyUI-EncryptedPNG] preview routes not registered: {e}")

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
