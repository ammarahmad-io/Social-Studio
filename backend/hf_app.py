"""Hugging Face Spaces entrypoint: mounts Gradio (CSR mode) on our FastAPI app."""

import os

import gradio as gr
import uvicorn

from app.main import app as fastapi_app

with gr.Blocks(title="Social Studio API") as status_page:
    gr.Markdown(
        "# Social Studio API\n\n"
        "The FastAPI backend is running.\n\n"
        "- Health check: `/health`\n"
        "- Interactive API docs: `/docs`"
    )

# ssr_mode=False prevents Gradio 6 from spawning a Node SSR server on port 7860.
app = gr.mount_gradio_app(fastapi_app, status_page, path="/", ssr_mode=False)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    uvicorn.run(app, host="0.0.0.0", port=port)
